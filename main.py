"""Quiver creator agent.
  python main.py find    # night: find creators until DAILY_SEND_LIMIT, write emails to 'Agent queue'
  python main.py send    # 08:00 Warsaw: send queued emails + due follow-ups, log to Creators
  python main.py report  # 09:00 Warsaw: email report to yulia@
Env DRY_RUN=1 -> emails go to Gmail drafts instead of being sent."""
import threading, os, signal, re, sys, time, random, datetime, json, traceback
from concurrent.futures import ThreadPoolExecutor
THREADS = int(os.environ.get('THREADS') or 16)
import config as C, tiktok, filters, crm, writer, gmail, pinger, card

C_SKIP_DAYS = set()   # no skip days: Yulia asked to send on 25 Dec


def _txt(m):
    return next(b.text for b in m.content if getattr(b, "type", "") == "text")


DRY = os.environ.get("DRY_RUN") == "1"
MAX_CALLS = int(os.environ.get("MAX_API_CALLS", "45000"))   # safety cap per night
STATS = "stats.json"


def _yield(st):
    """Expected passes per request, with optimism for tags we know little about."""
    return (st["passes"] + 1) / (st["requests"] + 50)


_GENERIC_TAGS = {"fyp", "foryou", "foryoupage", "viral", "trending", "fy", "xyzbca", "tiktok", "reels", "explore", "mom", "momsoftiktok", "womenshealth", "health", "wellness", "fitness", "motivation", "love", "life", "lifestyle", "tiktokmademebuyit", "ad", "sponsored"}


def minetags():
    """B: learn from the creators who ANSWERED (In talk / Agreed / Posted): take the hashtags they use in their latest videos,
    keep the ones several of them share, and add them to the search (flag 'mined_tags'). Cheap: ~2 API calls per creator."""
    import re as _re
    cws = crm._client().worksheet(crm.TAB)
    handles = [r[0] for r in cws.get_all_values()[3:] if len(r) > 9 and r[0].startswith("@") and r[9] in ("In talk", "Agreed", "Posted")][-70:]
    from collections import Counter
    cnt, who = Counter(), 0
    for h in handles:
        try:
            uid = tiktok.profile(h.lstrip("@"))["uid"]
            vids = tiktok.recent_videos(uid, pages=1)
        except Exception:
            continue
        tags = {t.lower() for v in vids for t in _re.findall(r"#([A-Za-z][A-Za-z0-9_]{3,30})", v["desc"])}
        cnt.update(tags - _GENERIC_TAGS); who += 1
    known = set(C.HASHTAGS)
    rel = _re.compile(r"pelvi|postpartum|prenatal|pregnan|trimester|birth|labor|doula|midwi|nurs|newborn|firsttime|fourthtri|breastf|lactat|menopaus|hormone|cycle|pcos|endo|core|diastasis|pilates|strength|somatic|breath|women|mama|motherhood|kegel|incontin|prolapse|intimacy|sexual", _re.I)
    mined = [t for t, n in cnt.most_common(300) if n >= 2 and t not in known and rel.search(t)][:40]   # only on-topic tags (first run gave christmas, skincare, haul...)
    crm.set_flag("mined_tags", mined)
    print(f"minetags: {who} creators read, {len(mined)} new tags: {mined}", flush=True)


def find(target=None):
    try:
        for _t in (crm.get_flags().get("mined_tags") or []):
            if _t not in C.HASHTAGS:
                C.HASHTAGS.append(_t)
    except Exception:
        traceback.print_exc()
    handles, emails = crm.known_handles_and_emails()
    seen_before = crm.load_seen()
    stats = crm.load_tag_stats()
    for t in C.HASHTAGS:
        stats.setdefault(t, {"requests": 0, "profiles": 0, "passes": 0, "replies": 0})
    target = target or (C.DAILY_SEND_LIMIT + 30)   # buffer: ~30 extra so 140 is reached even if some fall out
    ok, reasons, seen, rejected = [], {}, set(), []
    def check(p):
        h = p["handle"]
        fc = p["followers"]
        if fc and not (C.FOLLOWERS_MIN <= fc <= C.FOLLOWERS_MAX):
            return p, False, f"followers {fc}", None, None
        if not p["bio"] or not fc:
            try:
                full = tiktok.profile(h, uid=p["uid"])
                p.update({k: v for k, v in full.items() if v})
            except RuntimeError:
                raise
            except Exception:
                pass
        good, why = filters.precheck(p)
        if good and p["email"] in emails:
            good, why = False, "email in CRM"
        med = vids = None
        if good:
            try:
                vids = tiktok.recent_videos(p["uid"])
                med = tiktok.median_views(vids)
                good, why = filters.full_check(p, med, vids)
                if good:
                    a_ = writer.age_check(p, vids)
                    if a_.get("adult_content") or a_.get("age") == "under28":
                        good, why = False, "age/adult"
                    elif a_.get("creator") not in ("woman", "couple"):
                        good, why = False, f"not woman ({a_.get('creator')})"
            except RuntimeError:
                raise
            except Exception as e:
                good, why = False, f"error {type(e).__name__}: {str(e)[:150]}"
        print(f"  CHECK @{h} f={p['followers']} email={'yes' if p.get('email') else 'no'} med={med} -> {'OK' if good else why}", flush=True)
        return p, good, why, med, vids

    saved = [0]

    def _flush():
        # write found creators to the queue right away, so a timeout/cancel never loses them
        new = ok[saved[0]:]
        if new:
            new.sort(key=lambda p: (p.get("paid", 0) >= 3, -(p["median"] or 0)))
            crm.add_to_queue(new)
            saved[0] = len(ok)

    def _keep(p):
        ok.append(p)
        if len(ok) - saved[0] >= 5:
            try:
                _flush()
            except Exception:
                traceback.print_exc()

    def _video(q, page, users=None):
        print(f"video '{q}' p{page}: found so far {len(ok)}, calls {tiktok.CALLS}", flush=True)
        if users is None:
            try:
                users = tiktok.search_videos(q, offset=page * 30)
            except RuntimeError:
                raise
            except Exception as e:
                print("  video search error", e, flush=True); return

        fresh = []
        for p in users:
            h = p["handle"]
            if h in seen or h in handles or h in seen_before:
                continue
            seen.add(h); fresh.append(p)
        with ThreadPoolExecutor(max_workers=THREADS) as pool:
            results = list(pool.map(check, fresh))
        for p, good, why, med, vids in results:
            h = p["handle"]
            if not good:
                k = why.split(" ")[0]
                reasons[k] = reasons.get(k, 0) + 1
                rejected.append([h, str(datetime.date.today()), why])
                continue
            if len(ok) >= target:
                break
            p["median"], p["tag"] = med, "video:" + q
            p["paid"] = filters.paid_partnerships(vids)
            try:
                p["subject"], p["body"] = writer.first_email(p, vids)
            except Exception as e:
                print("  email writing failed, skip", h, e, flush=True); continue
            _keep(p); emails.add(p["email"])
            print(f"PASS @{h} {p['followers']} med {int(med)} via video '{q}'", flush=True)

    try:
        # ---- Phase 1: account search (1 request = ~20 profiles with followers + bio) ----
        _pri = [q for q in C.USER_QUERIES if q in getattr(C, "PRIORITY_USER_QUERIES", ())]
        _rest = [q for q in C.USER_QUERIES if q not in _pri]
        # Yulia's own tags/queries first and in her order (no shuffle); the other priority queries shuffled after them
        _y = [q for q in getattr(C, "YULIA_FIRST_QUERIES", []) if q in _pri]
        _pri = _y + [q for q in _pri if q not in _y]
        _rp = [q for q in _pri if q not in _y]; random.shuffle(_rp); _pri = _y + _rp
        random.shuffle(_rest)
        uq = _pri + _rest   # priority (professionals / niche experts) first, then the rest
        _lock = threading.Lock()
        _PRI = set(getattr(C, "PRIORITY_USER_QUERIES", ()))

        def _run_uq(q):
            """One account-search query: pages are fetched in chunks of 10 and every chunk is checked at once (results appear early);
            several queries run side by side (C.QUERY_PARALLEL)."""
            if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                return
            print(f"search '{q}': found so far {len(ok)}, calls {tiktok.CALLS}", flush=True)
            pages = getattr(C, "PRIORITY_PAGES", 1) if q in _PRI else getattr(C, "USER_QUERY_PAGES", 1)
            _cur, _pg, total = 0, 0, 0
            while _pg < pages:
                users = []
                for _ in range(10):
                    if _pg >= pages:
                        break
                    try:
                        _u, _more, _nxt = tiktok.search_users(q, offset=_cur)
                    except RuntimeError:
                        raise
                    except Exception as e:
                        print("  search error", e, flush=True); _more = False; _u = []
                    _pg += 1
                    users += _u
                    if not _more or not _u:
                        _pg = pages; break
                    _cur = _nxt if isinstance(_nxt, int) and _nxt > _cur else _cur + 20
                total += len(users)
                with _lock:
                    fresh = []
                    for p in users:
                        h = p["handle"]
                        if h in seen or h in handles or h in seen_before:
                            continue
                        seen.add(h); fresh.append(p)
                if fresh:
                    with ThreadPoolExecutor(max_workers=THREADS) as pool:
                        results = list(pool.map(check, fresh))
                    for p, good, why, med, vids in results:
                        h = p["handle"]
                        if not good:
                            k = why.split(" ")[0]
                            with _lock:
                                reasons[k] = reasons.get(k, 0) + 1
                                rejected.append([h, str(datetime.date.today()), why])
                            continue
                        if len(ok) >= target:
                            return
                        with _lock:
                            if p["email"] in emails:
                                continue
                            emails.add(p["email"])
                        p["median"], p["tag"] = med, "search:" + q
                        p["paid"] = filters.paid_partnerships(vids)
                        try:
                            p["subject"], p["body"] = writer.first_email(p, vids)
                        except Exception as e:
                            print("  email writing failed, skip", h, e, flush=True); continue
                        with _lock:
                            _keep(p)
                        print(f"PASS @{h} {p['followers']} med {int(med)} via '{q}'", flush=True)
                if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                    return
            print(f"  '{q}': {_pg} pages, {total} accounts", flush=True)

        with ThreadPoolExecutor(max_workers=getattr(C, "QUERY_PARALLEL", 3)) as _qp:
            _futs = [_qp.submit(_run_uq, q) for q in ([] if getattr(C, "GRAPH_FIRST", False) else uq)]
            for _f in _futs:
                _f.result()   # a RuntimeError (deadline / plan used up) stops the search as before


        # ---- Phase 1b: follow graph. Niche creators follow other niche creators; 1 request = 30 accounts with bio + followers ----
        def _graph_seed(sh):
            if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                return
            try:
                suid = tiktok.uid_for(sh)
            except RuntimeError:
                raise
            except Exception:
                return
            if not suid:
                return
            off = 0
            for _pg in range(4):
                if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                    return
                try:
                    stubs, more = tiktok.followings(suid, offset=off)
                except RuntimeError:
                    raise
                except Exception as e:
                    print("  followings error", repr(e)[:100], flush=True); return
                if not stubs:
                    return
                with _lock:
                    _video("graph:@" + sh, _pg, users=stubs)
                if not more:
                    return
                off += 30
        try:
            _gs = crm.good_seeds()
            print(f"graph seeds: {len(_gs)} strong creators from CRM", flush=True)
        except Exception:
            traceback.print_exc(); _gs = []
        if len(_gs) < 20:
            _gs = sorted(handles); random.shuffle(_gs)
        _off = int(getattr(C, "GRAPH_OFFSET", 0))
        for _sh in _gs[_off:_off + int(os.environ.get("GRAPH_SEEDS", "150"))]:
            if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                break
            _graph_seed(_sh)
        if getattr(C, "GRAPH_ONLY", False):
            target = 0   # parallel helper run: only the follow graph, skip hashtags and the rest


        # ---- Phase 1c (1 Jan 2027): commenters under niche videos (Yulia approved). Warm audience, 1 request = ~20-30 people ----
        def _comment_phase():
            qs = list(getattr(C, "COMMENT_QUERIES", []))
            random.shuffle(qs)
            max_videos = int(os.environ.get("COMMENT_VIDEOS", "40"))
            used = 0
            for q in qs:
                if len(ok) >= target or tiktok.CALLS >= MAX_CALLS or used >= max_videos:
                    return
                try:
                    ids = tiktok.search_video_ids(q, offset=random.choice([0, 30, 60]))
                except RuntimeError:
                    raise
                except Exception as e:
                    print("  comment seed error", repr(e)[:100], flush=True); continue
                for vid in ids[:10]:
                    if len(ok) >= target or tiktok.CALLS >= MAX_CALLS or used >= max_videos:
                        return
                    used += 1
                    cur = 0
                    for _pg in range(2):
                        try:
                            stubs, more, cur = tiktok.commenters(vid, cursor=cur)
                        except RuntimeError:
                            raise
                        except Exception as e:
                            print("  commenters error", repr(e)[:100], flush=True); break
                        if not stubs:
                            break
                        with _lock:
                            _video("comments:" + q, _pg, users=stubs)
                        if not more:
                            break
        if os.environ.get("COMMENTERS", "0") == "1" and not getattr(C, "GRAPH_ONLY", False) and not getattr(C, "TAG_PAGES", 0):
            _comment_phase()

        # ---- Phase 2: hashtags (only if still short) ----
        rounds = 0
        _deep = int(getattr(C, "TAG_PAGES", 0) or 0)
        while len(ok) < target and tiktok.CALLS < MAX_CALLS and rounds < (1 if _deep else 6):
            rounds += 1
            # 1) best tags first; 2) tags with 0 passes after 1500 requests are skipped,
            #    except a 10% exploration slot so new/forgotten tags still get a chance
            _yt = [t for t in getattr(C, "YULIA_PRIORITY_HASHTAGS", []) if t in stats]
            ranked = _yt + sorted([t for t in C.HASHTAGS if t not in _yt], key=lambda t: -_yield(stats[t]))   # her tags first, in her order
            dead = [t for t in ranked if stats[t]["passes"] == 0 and stats[t]["requests"] > 1500]
            live = [t for t in ranked if t not in dead or t in _yt]
            explore = random.sample(dead, k=min(len(dead), max(1, len(live) // 10))) if dead else []
            _tags = (ranked if _deep else live + explore)
            _ts = getattr(C, "TAG_SET", "all")
            _hers = list(getattr(C, "YULIA_PRIORITY_HASHTAGS", []))
            if _deep and _ts == "her":
                _tags = [t for t in _tags if t in _hers]
            elif _deep and _ts == "rest":
                _bm = set(getattr(C, "_BROAD_MOM_TAGS", []))
                _tags = [t for t in _tags if t not in _hers and t not in _bm]
            if _deep and getattr(C, "TAG_SLICE", None):
                _i, _n = C.TAG_SLICE
                _tags = _tags[_i::_n]
                print(f"deep tags run {_i}/{_n}: {len(_tags)} tags, {_deep} pages each", flush=True)
            for tag in _tags:
                if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                    break
                st = stats[tag]
                c0 = tiktok.CALLS
                print(f"#{tag} round {rounds}: found so far {len(ok)}, calls {tiktok.CALLS}", flush=True)
                try:
                    authors = tiktok.authors_for_hashtag(tag, pages=_deep if _deep else (max(rounds * 2, 8) if tag in _yt else rounds * 2))
                except RuntimeError:
                    raise
                except Exception:
                    reasons["api error"] = reasons.get("api error", 0) + 1; continue
                for h, stub in authors.items():
                    if tiktok.CALLS >= MAX_CALLS:
                        break
                    if h in seen or h in handles or h in seen_before or len(ok) >= target:
                        continue
                    seen.add(h)
                    # 3) free precheck from the post's author data: skip the profile request
                    fc = stub.get("follower_count") or stub.get("followerCount")
                    if fc and not (C.FOLLOWERS_MIN <= fc <= C.FOLLOWERS_MAX):
                        reasons["followers"] = reasons.get("followers", 0) + 1
                        rejected.append([h, str(datetime.date.today()), "followers"])
                        continue
                    st["profiles"] += 1
                    try:
                        p = tiktok.profile(h, uid=stub.get("uid"))
                        good, why = filters.precheck(p)
                        if good and p["email"] in emails:
                            good, why = False, "email in CRM"
                        if good:
                            vids = tiktok.recent_videos(p["uid"])
                            med = tiktok.median_views(vids)
                            good, why = filters.full_check(p, med, vids)
                        if good:
                            a = writer.age_check(p, vids)
                            if a.get("adult_content") or a.get("age") == "under28":
                                good, why = False, "age/adult"
                            elif a.get("creator") not in ("woman", "couple"):
                                good, why = False, f"not woman ({a.get('creator')})"
                        if not good:
                            k = why.split(" ")[0]
                            reasons[k] = reasons.get(k, 0) + 1
                            rejected.append([h, str(datetime.date.today()), why])
                            continue
                        p["median"], p["tag"] = med, tag
                        p["paid"] = filters.paid_partnerships(vids)
                        p["subject"], p["body"] = writer.first_email(p, vids)
                        _keep(p)
                        emails.add(p["email"])
                        st["passes"] += 1
                        print(f"PASS @{h} {p['followers']} med {int(med)} tag #{tag}")
                    except Exception:
                        reasons["error"] = reasons.get("error", 0) + 1
                st["requests"] += tiktok.CALLS - c0
        # ---- Phase 0b: VIDEO search (generic, now AFTER Yulia's tags/queries; used to run first and eat the whole 5-hour window) ----
        vq = C.VIDEO_QUERIES[:]
        random.shuffle(vq)
        def _fetch(job):
            q_, pg_ = job
            try:
                return tiktok.search_videos(q_, offset=pg_ * 30)
            except RuntimeError:
                raise
            except Exception as e:
                print("  video search error", e, flush=True); return None
        jobs = [(q, page) for page in range(5) for q in vq]
        for i in range(0, len(jobs), 4):
            if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                break
            batch = jobs[i:i + 4]
            with ThreadPoolExecutor(max_workers=4) as sp:
                fetched = list(sp.map(_fetch, batch))
            for (q, page), users_ in zip(batch, fetched):
                if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                    break
                if users_ is None:
                    continue
                _video(q, page, users_)

        # ---- Phase 3: still short -> Claude invents new relevant search phrases, repeat until 60 or deadline ----
        used = set(C.VIDEO_QUERIES)
        rounds = 0
        while len(ok) < target and tiktok.CALLS < MAX_CALLS and rounds < 20:
            rounds += 1
            new_q = [q for q in writer.more_queries(sorted(used)) if q not in used and C.ON_TOPIC_RE.search(q)]   # off-topic inventions (skin care, organizing) are dropped
            if not new_q:
                break
            used.update(new_q)
            print(f"phase 3 round {rounds}: {len(new_q)} new queries", flush=True)
            for page in range(3):
                for q in new_q:
                    if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                        break
                    _video(q, page)
    except BaseException as e:  # incl. SIGTERM on timeout/cancel -> still save below
        traceback.print_exc()
        print('STOPPED:', e, flush=True)
        reasons['STOPPED: ' + str(e)[:60]] = 1
    # Nadia: write first to creators with the highest median and views > followers
    # many #ad/#sponsored posts = pricier creator -> send them last
    _flush()
    crm.add_seen(rejected)
    crm.save_tag_stats(stats)
    top = sorted(((t, v["passes"]) for t, v in stats.items() if v["passes"]), key=lambda x: -x[1])[:5]
    crm.save_stats({"date": str(datetime.date.today()), "found": len(ok),
               "profiles": len(seen), "api_calls": tiktok.CALLS, "reasons": reasons, "top_tags": top})
    print(f"found {len(ok)} / checked {len(seen)} / calls {tiktok.CALLS}")


def paused():
    if os.environ.get("PAUSE") == "1":
        return True
    md = datetime.date.today().strftime("%m-%d")
    for a, b in C.PAUSE_DATES:
        if (a <= b and a <= md <= b) or (a > b and (md >= a or md <= b)):
            return True
    return False


def _sent_last_24h(hours=72):
    since = datetime.datetime.utcnow() - datetime.timedelta(hours=hours)
    n = 0
    for r in crm.queue_ws().get_all_values()[1:]:
        try:
            if r[9] not in ("queued", "error", "removed") and datetime.datetime.strptime(r[10], "%Y-%m-%d %H:%M UTC") >= since:
                n += 1
        except Exception:
            pass
    return n


def _box_of(r):
    """Which mailbox sent this queue row (column M): 2 = second mailbox, anything else = main mailbox."""
    return 2 if len(r) > 12 and str(r[12]).strip() == "2" else 1

def _plan():
    """How many first emails each mailbox may send per day."""
    plan = {1: C.PER_BOX1}
    if gmail.box2_enabled():
        plan[2] = C.PER_BOX2
    return plan

def _sent_today_by_box():
    today = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    used = {1: 0, 2: 0}
    for r in crm.queue_ws().get_all_values()[1:]:
        if len(r) > 10 and r[9] in ("sent", "draft", "followed up", "replied", "reply drafted", "yulia replied",
                                    "declined", "closed") and r[10][:10] == today:
            used[_box_of(r)] += 1
    return used

def send():
    if str(datetime.date.today()) in C_SKIP_DAYS:
        print("no sending today (holiday)"); return
    if paused():
        print("paused"); return
    rows = crm.queued_today()
    plan = _plan()
    if not gmail.box2_enabled():
        print("mailbox 2 is NOT configured (MAILBOX2_EMAIL / app password): sending from mailbox 1 only", flush=True)
    used = _sent_today_by_box()
    left = {b: max(plan[b] - used[b], 0) for b in plan}
    capacity = sum(left.values())
    pause = (lambda: 1) if DRY else (lambda: random.uniform(*C.SEND_PAUSE)) # 2-6 s between emails (Yulia, 25 Dec)
    sent, fails = 0, {b: 0 for b in plan}
    for row_no, r in rows:
        open_boxes = [b for b in left if left[b] > 0 and fails[b] < 3]
        if not open_boxes:
            print("daily limit of every mailbox reached (or a mailbox keeps failing): rest stays queued", flush=True)
            break
        box = max(open_boxes, key=lambda b: (left[b], -b)) # alternate: the box with more room goes next
        if sent and sent % 10 == 0:
            total = _sent_last_24h()
            if total >= 20 and (gmail.bounces_since(72) + _bounced_24h_rows()) / total > C.BOUNCE_STOP_RATE:
                _alert("остановка: много недоставленных писем",
                       f"За 3 суток отправлено {total}, вернулось больше {int(C.BOUNCE_STOP_RATE*100)}%. Отправка остановлена, остальные остались в очереди.")
                print("bounce rate too high, stopping"); break
        try:
            tid = gmail.send(r[3].strip().lstrip("._%+-"), r[7], r[8], draft_only=DRY, box=box)
        except Exception:
            fails[box] += 1
            crm.mark_queue(row_no, "error", box=box); traceback.print_exc()
            if fails[box] >= 3:
                _alert(f"ящик {box} не отправляет письма",
                       f"3 ошибки подряд при отправке из ящика {box} ({gmail.sender_email(box)}). Этот ящик остановлен на сегодня, письма остались в очереди.\n"
                       + traceback.format_exc()[-1500:])
            time.sleep(pause()); continue
        fails[box] = 0
        left[box] -= 1
        sent += 1
        crm.mark_queue(row_no, "draft" if DRY else "sent", tid, box)
        if not DRY:
            try:
                crm.add_sent_to_crm(r, mailbox=gmail.sender_email(box))
            except Exception:
                traceback.print_exc()
                gmail.send_report("⚠️ Quiver agent: CRM не обновилась", f"Письмо {r[1]} отправлено, но строку в Creators записать не удалось:\n" + traceback.format_exc()[-1500:])
        time.sleep(pause())
    print(f"sent {sent}")
    return sent

FOLLOWUP = ('Hey {first}, just checking my last message didn\'t get buried. '
            'If the timing or the budget doesn\'t work, a quick "no" is totally fine!\n\nYulia')


def followups():
    """One reminder per creator: first email sent >= C.FOLLOWUP_MIN_HOURS ago (exact time), nobody but us in the thread.
    Every step is guarded: one failing reminder never stops the others and never stops the rest of the day.
    Returns dict(sent, crm_fail, errors[list of str], eligible)."""
    res = {"sent": 0, "crm_fail": 0, "errors": [], "eligible": 0}
    ws = crm.queue_ws()
    rows = ws.get_all_values()
    now = datetime.datetime.utcnow()
    limit = datetime.timedelta(hours=C.FOLLOWUP_MIN_HOURS)
    todo = []
    for n, r in enumerate(rows):
        if not n or len(r) < 12 or r[9] != "sent" or not r[11]:
            continue
        try:
            age = now - datetime.datetime.strptime(r[10], "%Y-%m-%d %H:%M UTC")
        except Exception:
            continue
        if age >= limit:
            todo.append((age, n + 1, r))
    todo.sort(key=lambda x: -x[0].total_seconds()) # oldest first
    try: # never remind someone in 'Do not contact' or whose Creators status moved on (declined, in talk, agreed ...)
        blocked = crm.reminder_blocked()
    except Exception:
        traceback.print_exc()
        res["errors"].append("could not read Do not contact / Creators status: reminders skipped today")
        return res
    todo = [t for t in todo if t[2][1].strip().lstrip("@").lower() not in blocked]
    res["eligible"] = len(todo)
    boxes = (1, 2) if gmail.box2_enabled() else (1,)
    answered, box_ok = {}, {}
    for b in boxes:
        mine = [r[11] for _, _, r in todo if _box_of(r) == b]
        if not mine:
            box_ok[b] = True
            continue
        try: # if we cannot read a mailbox, we cannot know who replied -> no reminders from it today (never remind a creator who answered)
            answered.update(gmail.replies(mine, box=b))
            box_ok[b] = True
        except Exception:
            box_ok[b] = False
            traceback.print_exc()
            res["errors"].append(f"mailbox {b} ({gmail.sender_email(b)}): cannot read replies, its reminders skipped today: " + traceback.format_exc()[-300:])
    fails = {b: 0 for b in boxes}
    for age, row_no, r in todo:
        box = _box_of(r)
        if box not in box_ok or not box_ok[box] or fails[box] >= 3:
            continue
        if res["sent"] >= C.FOLLOWUP_MAX_PER_RUN:
            break
        if r[11] in answered:
            continue
        try: # more than our first email in the thread = already reminded or someone wrote: skip (protects from double reminders)
            st = gmail.thread_state(r[11], box=box)
            if st["creator_replied"] or st["n"] > 1:
                continue
        except Exception:
            traceback.print_exc(); fails[box] += 1
            res["errors"].append(f"{r[1]}: thread check failed")
            continue
        hi = re.match(r"Hi ([^,\n]+),", r[8] or "")
        first = hi.group(1).strip() if hi else "there"
        try: # same mailbox as the first email, same conversation
            gmail.send_followup(r[11], r[3], "Re: " + r[7], FOLLOWUP.format(first=first), draft_only=DRY, box=box)
        except Exception:
            traceback.print_exc(); fails[box] += 1
            res["errors"].append(f"{r[1]}: reminder not sent ({gmail.sender_email(box)})")
            if fails[box] >= 3:
                res["errors"].append(f"mailbox {box} ({gmail.sender_email(box)}) stopped for reminders after 3 errors in a row")
            time.sleep(random.uniform(*C.FOLLOWUP_PAUSE)); continue
        fails[box] = 0
        res["sent"] += 1
        marked = False
        for _try in range(3): # the reminder is out: mark it, retry, so tomorrow it is not sent twice
            try:
                ws.update(f"J{row_no}", [["followed up"]]); marked = True; break
            except Exception:
                traceback.print_exc(); time.sleep(5)
        if not marked:
            res["crm_fail"] += 1
            res["errors"].append(f"{r[1]}: reminder sent but queue status NOT updated (thread guard prevents a second reminder)")
        if not DRY:
            try:
                crm.update_creator(r[1], reminder=str(datetime.date.today()), note="reminder sent by agent")
            except Exception:
                traceback.print_exc(); res["crm_fail"] += 1
                res["errors"].append(f"{r[1]}: reminder sent but Creators row NOT updated")
        time.sleep(random.uniform(*C.FOLLOWUP_PAUSE))
    return res

CLASSIFY = """Classify this creator reply to our paid collab email (we asked her rate for one short video).
Return ONLY JSON: {{"kind": K, "conf": 0.0-1.0, "agency_like": bool, "many_paid": bool}}
K is one of:
YES = clearly agrees to OUR terms or to the price we named (not just "interested")
PRICE = names a rate, package or asks our budget
INTEREST = interested / asks for details but names no price
NO = declines politely or says not interested / can't, INCLUDING soft declines: "not the right/perfect time", "not a good time", "maybe later", "I'm busy right now", "not taking collabs"
AGENCY = manager/agency/talent team answers, or sends a UGC rate card / media kit
QUESTION = asks something specific about the app, terms or us
OTHER = auto-reply, out of office, unclear, only an attachment or image, OR she says she works ONLY with paid brand partnerships / asks whether we have a budget (Yulia decides these by hand)
agency_like = email/signature looks like an agency; many_paid = she says she does many paid partnerships.
Reply: {t}"""


def classify(text):
    """Returns dict(kind, conf, agency_like, many_paid). Unknown or broken answer -> OTHER, conf 0 (goes to Yulia)."""
    out = {"kind": "OTHER", "conf": 0.0, "agency_like": False, "many_paid": False}
    try:
        m = writer.client.messages.create(model=writer.MODEL, max_tokens=2000,
            messages=[{"role": "user", "content": CLASSIFY.format(t=text[:2000])}])
        t = _txt(m)
        d = json.loads(t[t.find("{"): t.rfind("}") + 1])
        k = str(d.get("kind", "OTHER")).upper()
        if k in ("YES", "PRICE", "INTEREST", "NO", "AGENCY", "QUESTION", "OTHER"):
            out.update(kind=k, conf=float(d.get("conf", 0)),
                       agency_like=bool(d.get("agency_like")), many_paid=bool(d.get("many_paid")))
    except Exception:
        traceback.print_exc()
    return out


THANKS_NO = ("Hi {first}, totally understand, and thank you for taking a look and for letting me know! "
             "If anything changes down the road, the door is always open. Wishing you a lovely holiday season!\n\nYulia")
DECLINE_AGENCY = ("Hi {first}, thank you for getting back to me! We're a tiny family company and, at this stage, "
                  "we can only work with creators directly, so we'll have to pass for now. "
                  "Wishing you and your creators a great season!\n\nYulia")


def sync():
    """Daily CRM sync from Gmail: replies, Yulia's sent answers, closing silent threads."""
    ws = crm.queue_ws()
    rows = ws.get_all_values()
    today = datetime.date.today()
    changes = []
    for n, r in enumerate(rows):
        if n and len(r) > 11 and not r[11] and r[9] in ("sent", "error", "followed up"):
            try:
                tid = gmail.find_sent_thread(r[3], r[7], box=_box_of(r))
                if tid:
                    ws.update(f"J{n + 1}:L{n + 1}", [["sent", r[10], tid]])
                    r[9], r[11] = "sent", tid
                elif r[9] == "error":   # really not sent (temporary Gmail error) -> try again today
                    ws.update(f"J{n + 1}", [["queued"]])
                    r[9] = "queued"
                    changes.append(f"{r[1]}: письмо не ушло из-за ошибки, поставлено в очередь снова")
            except Exception:
                traceback.print_exc()
        if not n or len(r) < 12 or not r[11] or r[9] in ("closed", "declined"):
            continue
        try:
            st = gmail.thread_state(r[11], box=_box_of(r))
        except Exception:
            traceback.print_exc(); continue
        if st["creator_replied"] and r[9] in ("sent", "followed up"):
            txt = gmail.last_reply_text(r[11], box=_box_of(r))
            kind = "NO" if re.search(r"\b(stop|unsubscribe|remove me|don'?t (email|contact))\b", txt, re.I) else "REPLY"
            status = {"NO": "Declined"}.get(kind, "In talk")
            crm.update_creator(r[1], status=status, note=f"{today}: replied ({kind})")
            ws.update(f"J{n + 1}", [["declined" if kind == "NO" else "replied"]])
            changes.append(f"{r[1]}: ответила ({kind}) → {status}")
        elif st["creator_replied"] and not st["yulia_replied_after"] and r[9] == "yulia replied":
            ws.update(f"J{n + 1}", [["replied"]])
            changes.append(f"{r[1]}: снова ответила после вашего письма")
        elif st["yulia_replied_after"] and r[9] in ("replied", "reply drafted"):
            crm.update_creator(r[1], note=f"{today}: Yulia replied")
            ws.update(f"J{n + 1}", [["yulia replied"]])
            changes.append(f"{r[1]}: вы ответили → отмечено в CRM")
        elif r[9] == "followed up" and r[0] <= str(today - datetime.timedelta(days=C.FOLLOWUP_AFTER_DAYS + 7)):
            crm.update_creator(r[1], status="Closed", note=f"{today}: no reply after 1 reminder")
            ws.update(f"J{n + 1}", [["closed"]])
            changes.append(f"{r[1]}: нет ответа после фолоу-апа → Closed")
    return changes


def _indent(t):
    return "\n".join("       " + l for l in str(t).strip().splitlines())


_NOT_NAMES = {"i", "im", "i'm", "i’m", "actually", "ms", "mrs", "mr", "the", "just", "mama", "mom", "mommy", "hello", "hi", "official", "real", "its", "it's", "it’s", "your"}


def _first(r):
    """Greeting name: a clean first name from the profile name, otherwise 'there' (never a handle, emoji, ALL CAPS or 'I'm')."""
    raw = (r[2] if len(r) > 2 else "") or ""
    tok = raw.split()[0] if raw.split() else ""
    n = re.sub(r"[^A-Za-z'’\-]", "", tok)
    if len(n) < 2 or n.lower() in _NOT_NAMES or "." in tok or "@" in tok or "_" in tok:
        return "there"
    return n.capitalize() if (n.islower() or n.isupper()) else n


def _act_on_reply(r, n, tid, full, info, ws):
    """One creator reply -> action. Variant B: only declines/agency are sent by the agent (and only if AUTO_REPLY=1);
    prices, yes, questions and anything unclear are drafts for Yulia. Returns (action, note)."""
    k, conf, box = info["kind"], info["conf"], _box_of(r)
    handle, to, subj = r[1], r[3], r[7]
    auto_ok = C.AUTO_REPLY and not DRY and conf >= 0.85
    flags = [x for x, v in (("похоже на агентство", info["agency_like"]),
                            ("много платных коллабораций → дороже", info["many_paid"])) if v]
    if k in ("NO", "AGENCY"):
        body = (THANKS_NO if k == "NO" else DECLINE_AGENCY).format(first=_first(r))
        status = "Declined"
        if auto_ok:
            gmail.send_followup(tid, to, "Re: " + subj if not subj.startswith("Re:") else subj, body, box=box)
            ws.update(f"J{n}", [["declined"]])
            crm.update_creator(handle, status=status, note=f"{datetime.date.today()}: {k}, agent sent a polite decline")
            return "auto", f"{k}: отправлен вежливый отказ"
        gmail.draft_reply(tid, to, subj, body, box=box)
        ws.update(f"J{n}", [["reply drafted"]])
        crm.update_creator(handle, note=f"{datetime.date.today()}: {k} (draft decline waiting)")
        return "wait", f"{k}: черновик отказа (отправьте или удалите)" + (", " + ", ".join(flags) if flags else "") + "\n    ✉️ Черновик:\n" + _indent(body)
    try:
        card_txt = card.build(handle, full, r[4], r[5], k)
    except Exception:
        card_txt = ''
    body = writer.reply_draft(handle, r[5], r[4], full)
    gmail.draft_reply(tid, to, subj, body, box=box)
    ws.update(f"J{n}", [["reply drafted"]])
    if k == "YES" and conf >= 0.8:
        crm.update_creator(handle, status="Agreed", note=f"{datetime.date.today()}: agreed (agent), draft waiting")
        ws.update(f"J{n}", [["agreed"]])
        try:
            crm.highlight_creator(handle)
        except Exception:
            traceback.print_exc()
        try:
            gmail.send_report(f"✅ Согласилась: {handle}",
                              f"{handle} ({to}) согласилась.\nЕё письмо:\n{full[:600]}\n\n"
                              "Черновик ответа лежит в Gmail → Черновики. Строка в CRM помечена Agreed и подсвечена зелёным.")
        except Exception:
            traceback.print_exc()
        return "agreed", "согласие, черновик ответа готов\n    " + card_txt + "\n    ✉️ Черновик:\n" + _indent(body)
    label = {"PRICE": "назвала цену", "INTEREST": "интерес, цены нет", "QUESTION": "вопрос", "YES": "возможное согласие, проверьте",
             "OTHER": "неясно / автоответ"}.get(k, k)
    return "wait", f"{label}; черновик готов" + (", " + ", ".join(flags) if flags else "") + "\n    " + card_txt + "\n    ✉️ Черновик:\n" + _indent(body)


def report():
    changes = sync()
    ws = crm.queue_ws()
    rows = ws.get_all_values()[1:]
    today = str(datetime.date.today())
    since = datetime.datetime.utcnow() - datetime.timedelta(hours=24)
    def _recent(r):
        try:
            return datetime.datetime.strptime(r[10], "%Y-%m-%d %H:%M UTC") >= since
        except Exception:
            return False
    sent_today = [r for r in rows if len(r) > 10 and r[9] not in ("queued", "error") and _recent(r)]
    rows = [r + [""] * (13 - len(r)) for r in rows]
    threads = [r[11] for r in rows if r[11]]
    answered = {}
    for b in (1, 2):
        if b == 2 and not gmail.box2_enabled():
            continue
        try:
            answered.update(gmail.replies([r[11] for r in rows if r[11] and _box_of(r) == b], box=b))
        except Exception:
            traceback.print_exc()
            _alert(f"не удалось прочитать ответы в ящике {b}", traceback.format_exc()[-1500:])
    st = crm.load_stats()
    by_tid = {r[11]: r for r in rows if r[11]}
    lines = []
    agreed, auto_sent, waiting = [], [], []
    for t, snip in answered.items():
        r = by_tid.get(t)
        if not r or r[9] != "replied":   # only new, not yet handled replies
            continue
        lines.append(f"{r[1]} ({r[3]}): {snip[:160]}")
        try:
            n = next(i for i, x in enumerate(rows) if x is r) + 2
            full = gmail.last_reply_text(t, box=_box_of(r))
            act, note = _act_on_reply(r, n, t, full, classify(full), ws)
            {"agreed": agreed, "auto": auto_sent}.get(act, waiting).append(f"{r[1]}: {note}")
        except Exception:
            traceback.print_exc()
            waiting.append(f"{r[1]}: ошибка обработки, прочитайте письмо сами")
    cnt = {}
    for r in rows:
        cnt[r[9]] = cnt.get(r[9], 0) + 1
    funnel = [("Отправлено (всего в очереди)", sum(v for k, v in cnt.items() if k not in ("queued", "error", "removed"))),
              ("Ответили (в работе)", cnt.get("replied", 0) + cnt.get("reply drafted", 0) + cnt.get("yulia replied", 0)),
              ("Согласились", cnt.get("agreed", 0)), ("Отказали", cnt.get("declined", 0)),
              ("Закрыты без ответа", cnt.get("closed", 0))]
    total = len(agreed) + len(waiting) + len(auto_sent)
    out = [f"💬 Quiver agent · ответы креаторов · {today}", "", f"Новых ответов: {total}", ""]
    if not total:
        out += ["Новых ответов нет."]
    out += ([f"✅ СОГЛАСИЛИСЬ ({len(agreed)})"] + [f"\n👉 {x}" for x in agreed] + [""]) if agreed else []
    out += ([f"⏳ ЖДУТ ВАШЕГО РЕШЕНИЯ ({len(waiting)})"] + [f"\n👉 {x}" for x in waiting] + [""]) if waiting else []
    out += ([f"🤖 АГЕНТ САМ ОТВЕТИЛ ({len(auto_sent)})"] + [f"   • {x}" for x in auto_sent] + [""]) if auto_sent else []
    if total:
        out += ["✍️ Черновики лежат также в Gmail → Черновики (ящик 1: " + C.SENDER_EMAIL + ", ящик 2: " + (gmail.box2_email() or "не подключён") + "). Отправляете вы."]
    gmail.send_report(f"Quiver agent: новых ответов {total}" + (f", согласились {len(agreed)}" if agreed else ""), "\n".join(out))


DIAG = ["jenijazminn", "lifewithleahnyc", "groovyrockinchick", "farahalexandrak", "brookesand", "elizabethvolo"]


def diag():
    import traceback
    for h in DIAG:
        print(f"\n===== @{h}", flush=True)
        try:
            p = tiktok.profile(h)
            print(f"followers={p['followers']} region={p['region']!r} lang={p['language']!r} email={'yes' if p['email'] else 'no'} bio_len={len(p['bio'])}", flush=True)
            print("precheck:", filters.precheck(p), flush=True)
            vids = tiktok.recent_videos(p["uid"])
            print(f"videos={len(vids)} pinned={sum(v['pinned'] for v in vids)} ages={[round(v['age_days']) for v in vids[:40]]}", flush=True)
            print(f"views={[v['views'] for v in vids[:12]]}", flush=True)
            med = tiktok.median_views(vids)
            print("median:", med, flush=True)
            print("full_check:", filters.full_check(p, med, vids), flush=True)
            print("age_check:", writer.age_check(p, vids), flush=True)
        except Exception:
            traceback.print_exc()



def _warsaw_now():
    from zoneinfo import ZoneInfo
    return datetime.datetime.now(ZoneInfo(C.TIMEZONE))


def _stamp():
    return _warsaw_now().strftime("%Y-%m-%d %H:%M")


def _at(hour, minute=0):
    return _warsaw_now().replace(hour=hour, minute=minute, second=0, microsecond=0)


def _sleep_until(t):
    wait = (t - _warsaw_now()).total_seconds()
    if wait > 0:
        print(f"waiting {int(wait/60)} min until {t:%H:%M} Warsaw", flush=True)
        time.sleep(wait)


def _today_count():
    """Today's sent/queued + leftovers from earlier days still waiting (so one day never exceeds the limit)."""
    today = str(datetime.date.today())
    rows = crm.queue_ws().get_all_values()[1:]
    return sum(1 for r in rows if len(r) > 9 and ((r[0] == today and r[9] in ("queued", "sent", "draft"))
                                                    or (r[0] < today and r[9] == "queued")))


def _top_up(deadline):
    tiktok.DEADLINE = deadline
    need = C.DAILY_SEND_LIMIT - _today_count()
    print(f"queue for today needs {need} more", flush=True)
    if need > 0:
        try:
            find(need)
        except Exception:
            traceback.print_exc()


def _alert(subject, body):
    try:
        gmail.send_report("⚠️ Quiver agent: " + subject, body)
    except Exception:
        traceback.print_exc()


def _guard(fn):
    def run():
        try:
            fn()
        except Exception:
            _alert(f"ошибка в шаге {fn.__name__}", traceback.format_exc()[-3000:])
            raise
    run.__name__ = fn.__name__
    return run


def pingdry():
    pinger.run(False)


def pingnow():
    lines = pinger.run(True)
    crm.set_flag("ping", str(datetime.date.today()))
    gmail.send_report(f"Quiver agent: пинги отправлены ({max(len(lines) - 1, 0)})", "\n".join(lines))


def _queued_count():
    """First emails ready and waiting in the queue (tomorrow's batch)."""
    return sum(1 for r in crm.queue_ws().get_all_values()[1:] if len(r) > 9 and r[9] == "queued")


def keep_full():
    """Non-stop search (Yulia, 28 Dec): keep the queue at QUEUE_TARGET ready emails so the 15:00 send always has 140.
    Started every few hours by cron-job.org; exits at once when the queue is full. Paces itself to the RapidAPI plan."""
    try:   # once a week: refresh the tags learned from creators who answered (minetags)
        _last = crm.get_flags().get("minetags_date", "")
        if not _last or (datetime.date.today() - datetime.date.fromisoformat(_last)).days >= 7:
            crm.set_flag("minetags_date", str(datetime.date.today()))   # mark first: a failure never loops
            minetags()
    except Exception:
        traceback.print_exc()
    target = getattr(C, "QUEUE_TARGET", C.DAILY_SEND_LIMIT + 30)
    need = target - _queued_count()
    print(f"keepfull: queue has {_queued_count()} of {target}, needs {need}", flush=True)
    if need <= 0:
        print("queue is full, nothing to search"); return
    # probe: one cheap call tells us how many requests the RapidAPI plan has left (response header)
    try:
        tiktok.search_users("pelvic floor", offset=0)
    except Exception as e:
        print("probe failed:", str(e)[:150], flush=True)
    global MAX_CALLS
    rem = tiktok.REMAINING
    if rem is not None:
        today = datetime.date.today()
        end = datetime.date(today.year, today.month, 17)
        if end <= today:
            end = datetime.date(today.year + (today.month == 12), today.month % 12 + 1, 17)
        days = max(1, (end - today).days)
        per_day = max(0, rem - C.API_RESERVE) / days
        per_run = int(per_day / getattr(C, "KEEPFULL_RUNS_PER_DAY", 4))
        print(f"plan has {rem} requests left, {days} days to renewal -> {int(per_day)}/day, {per_run} for this run", flush=True)
        if per_run < 500:
            print("not enough plan requests left for a run"); return
        MAX_CALLS = min(MAX_CALLS, per_run)
    tiktok.DEADLINE = time.time() + 5 * 3600
    find(need)

def _crm_check(handles):
    """How many of these handles are in the Creators tab. Used so that 'CRM updated' is only written when it is true."""
    ws = crm._client().worksheet(crm.TAB)
    have = {c.strip().lstrip("@").lower() for c in ws.col_values(1)}
    return sum(1 for h in handles if h.strip().lstrip("@").lower() in have)

def _first_email_stats():
    """First emails sent today (UTC date): total, per mailbox, handles. Read from the queue."""
    today = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    per, handles = {1: 0, 2: 0}, []
    for r in crm.queue_ws().get_all_values()[1:]:
        if len(r) > 10 and r[9] in ("sent", "draft", "followed up", "replied", "reply drafted", "yulia replied",
                                    "declined", "closed", "agreed") and r[10][:10] == today:
            per[_box_of(r)] += 1
            handles.append(r[1])
    return per, handles

def _day_funnel():
    """Honest 'what did the search find today' block for the daily mail: rows added to the queue today + why the others fell out."""
    from collections import Counter
    import re as _re
    today = str(datetime.date.today())
    try:
        q = crm.queue_ws().get_all_values()[1:]
        added = [r for r in q if r and r[0].startswith(today)]
        removed = sum(1 for r in added if len(r) > 9 and r[9] == "removed")
        seen = crm._tab(crm.SEEN_TAB, ["handle", "date", "reason"]).get_all_values()[1:]
        why = Counter(_re.sub(r"[\d.,]+", "N", r[2])[:26] for r in seen if len(r) > 2 and r[1].startswith(today))
        lines = [f"Found today (added to queue): {len(added)}, of them removed by niche screening: {removed}.",
                 f"Profiles checked and rejected today: {sum(why.values())}"]
        lines += [f"  - {k}: {v}" for k, v in why.most_common(7)]
        return "\n".join(lines)
    except Exception as e:
        return f"(funnel unavailable: {type(e).__name__})"


def _report_first_emails():
    """Mail 1 to Yulia, right after the first emails: count + 'CRM updated' only if it is true."""
    limit = C.DAILY_SEND_LIMIT
    per, handles = _first_email_stats()
    n = per[1] + per[2]
    in_crm = _crm_check(handles) if handles else 0
    left = _queued_count()
    detail = (f"{gmail.sender_email(1)}: {per[1]}, {gmail.sender_email(2) if gmail.box2_enabled() else 'mailbox 2 (not configured)'}: {per[2]}")
    if in_crm < n:
        gmail.send_report(f"⚠️ {n} sent, CRM NOT updated",
                          f"{n} Tiktok creators messages sent, but only {in_crm} are in the Creators tab.\n{detail}\nCheck the Creators tab.")
    elif n < limit:
        gmail.send_report(f"⚠️ Only {n} of {limit} Tiktok creators messages sent",
                          f"{n} of {limit} sent. CRM updated ✅\n{detail}\nStill in the queue: {left}.\n"
                          "Possible reasons: a mailbox stopped after errors, bounces, or the queue was short (see other alerts).\n\n" + _day_funnel())
    else:
        gmail.send_report(f"🚀 {n} Tiktok creators messages sent", f"{n} Tiktok creators messages sent. CRM updated ✅\n\n" + _day_funnel())
    return n

def _report_reminders(res):
    """Mail 2 to Yulia, right after the reminders."""
    n = res["sent"]
    if res["errors"]:
        gmail.send_report(f"⚠️ {n} Tiktok creators reminders sent, with errors",
                          f"{n} reminders sent (eligible: {res['eligible']}). Problems:\n" + "\n".join("• " + e for e in res["errors"][:30]))
    elif res["crm_fail"]:
        gmail.send_report(f"⚠️ {n} reminders sent, CRM NOT fully updated", f"{n} reminders sent, CRM missed {res['crm_fail']}.")
    elif n:
        gmail.send_report(f"🔔 {n} Tiktok creators reminders sent",
                          f"{n} Tiktok creators reminders sent (no reply for about 2 days). CRM updated ✅")
    else:
        gmail.send_report("🔔 0 Tiktok creators reminders sent",
                          f"0 reminders today: no one is past 2 days without a reply.")

def _build_tomorrow(search=True):
    """Search until the queue holds DAILY_SEND_LIMIT ready emails for tomorrow (+20 buffer, some fall out at the pre-send check).
    Silent unless it falls short."""
    need = C.DAILY_SEND_LIMIT - _queued_count()
    print(f"tomorrow's queue needs {need} more", flush=True)
    if need <= 0:
        return
    if search:
        tiktok.DEADLINE = time.time() + 4.5 * 3600
        try:
            find(need + 20)
        except Exception:
            traceback.print_exc()
            _alert("поиск на завтра упал", traceback.format_exc()[-1500:])
    have = _queued_count()
    if have < C.DAILY_SEND_LIMIT:
        gmail.send_report(f"⚠️ Tomorrow: only {have} of {C.DAILY_SEND_LIMIT} ready",
                          f"The queue for tomorrow holds {have} of {C.DAILY_SEND_LIMIT}. Tomorrow's send will be smaller.\n"
                          f"Rejected reasons: {crm.load_stats().get('reasons', {})}\n"
                          f"TikTok API requests used: {tiktok.CALLS}")

@_guard
def daily():
    """The daily run, 15:00 Warsaw: 1) first emails  2) mail to Yulia  3) bounce cleanup  4) search for tomorrow.
    (Reminders run separately at 14:00 Warsaw, step "reminders".) Each stage is isolated: a failure in one never blocks the next."""
    if str(datetime.date.today()) in C_SKIP_DAYS or paused():
        print("not sending today (pause)"); return
    try:
        send()
    except BaseException as e:
        traceback.print_exc()
        _alert("отправка первых писем упала", traceback.format_exc()[-2500:])
        if not isinstance(e, Exception):
            raise
    try:
        _report_first_emails()
    except Exception:
        traceback.print_exc(); _alert("не удалось отправить итог по первым письмам", traceback.format_exc()[-1500:])
    # reminders and the bounce cleanup run at 14:00 Warsaw (step "reminders"); here only the check letter for tomorrow
    # search runs non-stop in its own job (step keepfull); no 'Tomorrow: only N of 140' letter any more (Yulia, 28 Dec)

def _bounced_24h_rows(hours=72):
    since = datetime.datetime.utcnow() - datetime.timedelta(hours=hours)
    n = 0
    for r in crm.queue_ws().get_all_values()[1:]:
        try:
            if len(r) > 10 and r[9] == "bounced" and datetime.datetime.strptime(r[10], "%Y-%m-%d %H:%M UTC") >= since:
                n += 1
        except Exception:
            pass
    return n


def cleanup_bounces():
    """Hard bounces ("address not found"): trash the thread (our email + the bounce) in the mailbox it came to, mark the
    queue row 'bounced', put the handle on 'Do not contact' and delete the Creators row. Never touches threads where the
    creator really wrote back, nor Creators rows that are not plain 'Sent'. Returns a summary dict."""
    res = {"removed": 0, "mail_trashed": 0, "mail_failed": 0, "skipped": [], "errors": []}
    rows = crm.queue_ws().get_all_values()
    by_thread = {}
    for n, r in enumerate(rows):
        if n and len(r) > 11 and r[11].strip():
            by_thread[(_box_of(r), r[11].strip())] = (n + 1, r)
    for box in ([1, 2] if gmail.box2_enabled() else [1]):
        try:
            found = gmail.find_bounce_threads(box)
        except Exception:
            traceback.print_exc(); res["errors"].append(f"box {box}: cannot read bounces"); continue
        for b in found:
            if not b["hard"]:
                continue
            hit = by_thread.get((box, b["thread"]))
            if b["human_reply"]:
                res["skipped"].append(f"{hit[1][1] if hit else b['thread']}: the creator also wrote back, left as is"); continue
            if not hit:
                continue  # not one of our queue emails: do not touch
            row_no, r = hit
            try:
                if DRY:
                    print("DRY bounce", r[1]); continue
                if r[9] != "bounced":   # CRM part only once; a retry only re-tries the mailbox trash
                    state = crm.do_not_contact(r[1], r[3])
                    if state != "removed":
                        res["skipped"].append(f"{r[1]}: {state}"); continue
                    crm.queue_ws().update(f"J{row_no}", [["bounced"]])
                    res["removed"] += 1
            except Exception:
                traceback.print_exc(); res["errors"].append(f"{r[1]}: CRM"); continue
            try:
                gmail.trash_thread(b["thread"], box)
                res["mail_trashed"] += 1
            except Exception as e:
                traceback.print_exc(); res["mail_failed"] += 1
                res.setdefault("failed_threads", []).append((box, b["thread"], str(e)[:120]))
    print("bounce cleanup:", res, flush=True)
    txt = "\n".join(res["errors"] + res["skipped"])
    if res["mail_failed"]:
        scope = any(("insufficient" in f[2].lower() or "403" in f[2]) for f in res.get("failed_threads", []))
        if not scope:  # a missing permission is not mailed to Yulia (she asked for no such letters)
            txt += (f"\n{res['mail_failed']} bounce threads could not be moved to Trash (the CRM was cleaned): "
                    + str(res.get("failed_threads", [])[:3]))
    if txt.strip():
        _alert("bounce cleanup needs a look", txt.strip())
    return res


def reminders():
    """Manual retry: ONLY reminders (48h, no reply) + the mail to Yulia. No first emails, no search.
    Safe to run repeatedly: anyone already reminded or who replied is skipped.
    First handles clear declines (thank-you reply, CRM Declined, archive), then reminders, then bounce cleanup."""
    if os.environ.get("DECLINES_LIVE") == "1" or getattr(C, "DECLINES_LIVE", False):
        try:
            declines(legacy=False)
        except Exception:
            traceback.print_exc()
        try:
            first_reply_drafts()
        except Exception:
            traceback.print_exc()
    try:
        res = followups()
    except Exception:
        traceback.print_exc()
        res = {"sent": 0, "crm_fail": 0, "eligible": 0, "errors": ["reminders crashed: " + traceback.format_exc()[-500:]]}
    try:
        _report_reminders(res)
    except Exception:
        traceback.print_exc()
    try:
        cleanup_bounces()   # also clean bounces of yesterday's batch before the 15:00 send
    except Exception:
        traceback.print_exc()
    if os.environ.get("DECLINES_LIVE") == "1" or getattr(C, "DECLINES_LIVE", False):
        try:
            declines(queue=False, legacy=True)   # slow part (older hand-written threads) runs LAST, once a day
        except Exception:
            traceback.print_exc()

afternoon = daily            # cron-job.org 15:00 job still calls step "afternoon"


DECLINE_REPLY = "Hi {first},\n\nThank you for letting me know, wishing you all the best!"
_STOP_RE = re.compile(r"\b(stop|unsubscribe|remove me|don'?t (email|contact)|do not (email|contact)|spam)\b", re.I)


_LATER_RE = re.compile(r"\b(january|february|next (month|year|week)|in a (few )?(weeks?|months?)|not right now|not at the moment|maybe later|come back|reach out again|check back|try again|circle back|busy|holiday|bank holiday|after (the )?(new year|christmas|holidays))\b", re.I)


def declines(dry=False, legacy=True, queue=True, fast=False):
    """Clear declines (Yulia, 28 Dec, variant A): reply 'Thank you for letting me know...', CRM -> Declined,
    archive the thread with label 'Declined' (nothing is deleted). 'stop/unsubscribe' -> Do not contact, no reply.
    Everything else (prices, questions, interest, unclear) is left untouched for Yulia."""
    ws = crm.queue_ws()
    rows = ws.get_all_values()
    cutoff = str(datetime.date.today() - datetime.timedelta(days=21))
    out = []
    boxes = (1, 2) if gmail.box2_enabled() else (1,)
    items, seen_h = [], set()
    inbound = {}
    if fast:   # every-10-minutes mode: only threads that got mail in the last 3 days
        legacy = False
        for b in boxes:
            try:
                inbound[b] = gmail.inbound_thread_ids(b, days=3)
            except Exception:
                traceback.print_exc(); inbound[b] = None
    if legacy and not queue:
        for r in rows[1:]:
            if len(r) > 11 and r[11].strip():
                seen_h.add(r[1].lstrip('@').lower())
    for n, r in enumerate(rows):
        if not queue:
            break
        if not n or len(r) < 12 or r[9] not in ("sent", "followed up") or not r[11].strip() or r[0] < cutoff:
            continue
        if _box_of(r) not in boxes:
            continue
        if fast and (inbound.get(_box_of(r)) is None or r[11].strip() not in inbound[_box_of(r)]):
            continue
        seen_h.add(r[1].lstrip("@").lower())
        items.append((n, r))
    # older creators written to by hand before the agent (only in the Creators tab): find their thread by e-mail
    try:
        if not legacy:
            raise StopIteration
        cws = crm._client().worksheet(crm.TAB)
        cutoff_old = str(datetime.date.today() - datetime.timedelta(days=35))
        for cn, cr in enumerate(cws.get_all_values()):
            if cn < 3 or len(cr) < 11 or not cr[0].startswith("@") or cr[9] not in ("Sent", "In talk"):
                continue
            if cr[0].lstrip("@").lower() in seen_h or not cr[7].strip() or cr[10] < cutoff_old:
                continue
            box = 2 if "ravavaya" in cr[8] else 1
            if box not in boxes:
                continue
            tid = gmail.find_sent_thread(cr[7].strip(), f"Collab {cr[0]} x Quiver", box=box)
            if tid:
                # fake queue row: [date, handle, name, email, .., .., .., subject, .., status, .., thread, box]
                fr = [cr[10], cr[0], "", cr[7].strip(), "", "", "", f"Collab {cr[0]} x Quiver", "", "sent", "", tid, str(box)]
                items.append((None, fr))
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    for n, r in items:
        box = _box_of(r)
        tid, handle = r[11].strip(), r[1]
        try:
            st = gmail.thread_state(tid, box=box)
            if not st["creator_replied"] or st["yulia_replied_after"]:
                continue
            txt = gmail.last_reply_text(tid, box=box)
            if _STOP_RE.search(txt):
                kind, conf, agency = "STOP", 1.0, False
            else:
                info = classify(txt)
                kind, conf, agency = info["kind"], info["conf"], info["agency_like"]
            if kind == "STOP":
                action = "stop: no reply, Do not contact"
            elif kind == "NO" and conf >= 0.85 and not agency and not _LATER_RE.search(txt):
                action = "decline: thank-you reply sent, thread trashed, CRM Declined, Do not contact"
            else:
                continue   # not a clear decline -> Yulia handles it
            if dry:
                out.append(f"{handle}: {action}  |  her words: {txt[:160]!r}"); continue
            if kind == "NO":
                subj = r[7] if str(r[7]).startswith("Re:") else "Re: " + r[7]
                gmail.send_followup(tid, r[3], subj, DECLINE_REPLY.format(first=writer.her_name(txt, _first(r), gmail.last_creator_name(tid, box))), box=box)
                crm.update_creator(handle, status="Declined", note=f"{datetime.date.today()}: declined (her words: {txt[:100]!r}), thank-you sent by agent, thread trashed")
                try:
                    crm.do_not_contact(handle, r[3], "declined")
                except Exception:
                    traceback.print_exc()
            else:
                try:
                    crm.do_not_contact(handle, r[3], "asked to stop")
                except Exception:
                    traceback.print_exc()
            if n is not None:
                ws.update(f"J{n + 1}", [["declined"]])
            try:
                gmail.trash_thread(tid, box=box)
            except Exception:
                traceback.print_exc(); out.append(f"{handle}: {action}, but trashing failed")
                continue
            out.append(f"{handle}: {action}")
        except Exception:
            traceback.print_exc()
            out.append(f"{handle}: error, left as is")
    print("declines:", out, flush=True)
    if out and not fast:
        try:
            gmail.send_report(("🧪 " if dry else "🙅 ") + f"{len(out)} declines " + ("found (test, nothing sent)" if dry else "handled"),
                              "\n".join("• " + x for x in out))
        except Exception:
            traceback.print_exc()
    return out

def declines_dry():
    declines(dry=True)


def first_reply_drafts(dry=False):
    """First reply that is not a decline (interest / question / price / yes): a PERSONAL draft in the same Gmail thread that thanks her,
    answers her question and asks for an audience screenshot (age, gender, countries). Never sends: Yulia presses Send.
    Prices are not discussed before the screenshot. CRM -> 'In talk'; queue -> 'reply drafted'."""
    ws = crm.queue_ws()
    rows = ws.get_all_values()
    cutoff = str(datetime.date.today() - datetime.timedelta(days=21))
    out = []
    boxes = (1, 2) if gmail.box2_enabled() else (1,)
    for n, r in enumerate(rows):
        if not n or len(r) < 12 or r[9] not in ("sent", "followed up") or not r[11].strip() or r[0] < cutoff:
            continue
        box = _box_of(r)
        if box not in boxes:
            continue
        tid, handle = r[11].strip(), r[1]
        try:
            st = gmail.thread_state(tid, box=box)
            if not st["creator_replied"] or st["yulia_replied_after"]:
                continue
            txt = gmail.last_reply_text(tid, box=box)
            if _STOP_RE.search(txt):
                continue
            info = classify(txt)
            if info["kind"] not in ("YES", "PRICE", "INTEREST", "QUESTION"):
                continue   # declines, agencies, auto-replies and unclear ones are not drafted here
            if info["agency_like"]:
                continue
            body = writer.screenshot_reply(handle, _first(r), txt, gmail.last_creator_name(tid, box))
            if dry:
                out.append((handle, info["kind"], txt[:200], body)); continue
            gmail.draft_reply(tid, r[3], r[7], body, box=box)
            ws.update(f"J{n + 1}", [["reply drafted"]])
            crm.update_creator(handle, status="In talk", note=f"{datetime.date.today()}: replied ({info['kind']}), draft asking for audience screenshot")
            out.append((handle, info["kind"], txt[:200], body))
        except Exception:
            traceback.print_exc()
            out.append((handle, "ERROR", "", "draft failed, left as is"))
    print("first_reply_drafts:", len(out), flush=True)
    if out:
        try:
            lines = []
            for h, k, her, body in out:
                lines.append(f"{h} ({k})\nHer words: {her.strip()}\n--- draft ---\n{body}\n")
            gmail.send_report(("🧪 " if dry else "✍️ ") + f"{len(out)} reply drafts " + ("(test, nothing saved)" if dry else "ready in Gmail → Drafts"),
                              "\n".join(lines))
        except Exception:
            traceback.print_exc()
    return out


_GUARD_RE = re.compile(r"\b(contract|lawyer|legal|attorney|exclusiv\w*|nda|invoice|my manager|management|talent|agency|agencia|scam|report you|sue)\b", re.I)
_NONEN_RE = re.compile(r"\b(hola|gracias|obrigad[oa]|ol[aá]|danke|bitte|merci|bonjour|ciao|grazie|dzi[eę]kuj[eę]|cze[sś][cć]|привет|спасибо)\b", re.I)


def auto_first_replies(max_per_run=15):
    """Runs every ~10 minutes. A creator's FIRST reply that is not a decline (interest / question / price / yes):
    the agent answers it itself in Yulia's tone (style samples in writer._STYLE), asks for the audience screenshot, saves her price,
    sets CRM 'In talk' and the queue row to 'auto replied'. Anything risky (contract/legal/agency, other language, low confidence, failed
    self-check) becomes a DRAFT, the CRM row is highlighted orange and its note starts with 'NEEDS YULIA'. Switch off: Agent stats flag auto_first_reply = 0."""
    flags = crm.get_flags()
    if str(flags.get("auto_first_reply", "1")) == "0":
        print("auto_first_replies: switched off by flag", flush=True); return
    ws = crm.queue_ws()
    rows = ws.get_all_values()
    cutoff = str(datetime.date.today() - datetime.timedelta(days=21))
    cands = [(n + 1, r) for n, r in enumerate(rows)
             if n and len(r) >= 12 and r[9] in ("sent", "followed up") and r[11].strip() and r[0] >= cutoff]
    boxes = (1, 2) if gmail.box2_enabled() else (1,)
    inbound = {}
    for b in boxes:
        try:
            inbound[b] = gmail.inbound_thread_ids(b, days=3)
        except Exception:
            traceback.print_exc(); inbound[b] = None
    done = 0
    seen = 0
    print(f"auto_first_replies: {len(cands)} candidates; inbox threads last 3d: " + ", ".join(f"box{b}={None if v is None else len(v)}" for b, v in inbound.items()) + f"; DRY={DRY}", flush=True)
    for n, r in cands:
        if done >= max_per_run:
            break
        box, tid, handle = _box_of(r), r[11].strip(), r[1]
        if box not in boxes or inbound.get(box) is None or tid not in inbound[box]:
            continue
        seen += 1
        try:
            st = gmail.thread_state(tid, box=box)
            if not st["creator_replied"] or st["yulia_replied_after"] or st.get("me_after_first_reply"):
                print("  skip", handle, "state", st, flush=True)
                continue   # only her FIRST reply: if we (Yulia or the agent) already wrote after it, never again
            txt = gmail.last_reply_text(tid, box=box)
            if _STOP_RE.search(txt):
                continue
            info = classify(txt)
            if info["kind"] not in ("YES", "PRICE", "INTEREST", "QUESTION") or info["agency_like"]:
                continue   # declines / agencies / unclear are handled by their own steps
            risky = []
            _g = _GUARD_RE.search(txt)
            if _g: risky.append(f"stop word: \"{_g.group(0)}\"")
            if _NONEN_RE.search(txt) or sum(ch.isalpha() and ord(ch) > 0x24F for ch in txt) > 8: risky.append("not English")
            if info["conf"] < 0.5: risky.append(f"low confidence {info['conf']:.2f}")
            try:
                n_att = gmail.creator_attachments(tid, box)
            except Exception:
                traceback.print_exc(); n_att = 0
            if n_att:
                risky.append(f"she attached {n_att} image(s)/PDF (analytics?): read them yourself, do not ask for a screenshot again")
                body, problem = None, None
            else:
                body, problem = writer.autoreply(handle, _first(r), txt, gmail.last_creator_name(tid, box))
            if problem: risky.append("self-check: " + problem)
            price = writer.extract_price(txt)
            subj = r[7]
            today = datetime.date.today()
            if risky or DRY or not body:
                if body:
                    gmail.draft_reply(tid, r[3], subj, body, box=box)
                ws.update(f"J{n}", [["reply drafted"]])
                crm.update_creator(handle, status="In talk", note=f"{today}: NEEDS YULIA ({'; '.join(risky) or 'dry run'})" + (", draft in Gmail" if body else ", no draft"))
                try: crm.highlight_creator(handle, rgb=(1.0, 0.85, 0.5))
                except Exception: traceback.print_exc()
                if price: crm.set_price(handle, price)
                print("auto_first_replies: DRAFT", handle, risky, flush=True)
                continue
            ws.update(f"J{n}", [["auto replied"]])   # mark BEFORE sending: never twice
            try:
                gmail.send_followup(tid, r[3], "Re: " + subj if not subj.startswith("Re:") else subj, body, box=box)
            except Exception:
                traceback.print_exc()
                ws.update(f"J{n}", [[r[9]]])
                continue
            done += 1
            note = f"{today}: replied ({info['kind']}); agent answered and asked for the audience screenshot"
            for _try in range(3):
                try:
                    crm.update_creator(handle, status="In talk", note=note)
                    if price: crm.set_price(handle, price)
                    break
                except Exception:
                    traceback.print_exc(); time.sleep(5)
            print("auto_first_replies: SENT", handle, info["kind"], flush=True)
            time.sleep(random.uniform(15, 45))
        except Exception:
            traceback.print_exc()
    print(f"auto_first_replies: looked at {seen} threads with fresh mail, sent {done}", flush=True)


NICHE_PROMPT = """Is this TikTok creator a good fit for outreach by Quiver, a pelvic floor / women's wellness app (audience: women 28+)?
FIT = the account's main topics are any of: pelvic floor / pelvic health, nurse / nursing / doctor / physio / PT / coach, strength training,
postpartum trainer or postpartum fitness, somatic yoga / somatic movement, women's sexual health / sexual wellness, women's health,
pregnancy, birth, motherhood / mom life, fitness, pilates, yoga, mobility, menopause, hormones, cycle, wellness or self-care,
and tips / lifehacks for women aged 30, 40, 50 or 60+ (health, body, aging well, lifestyle for that age group).
Any nurse (any specialty) or health professional is FIT even if the captions are mostly lifestyle.
NOT FIT = a company / brand / app / official account or a company employee posting for their employer's account (support, brand pages), or mainly beauty/makeup/skincare/hair, food/recipes, home/DIY/decor, fashion/shopping/thrift, travel, church/religion, gaming, entertainment, news, UGC or business tips.
Name: {name}
Bio: {bio}
Recent captions: {caps}
CREATOR GENDER: our audience is women and the creator should be a woman. If the creator is clearly a man (name, bio, pronouns, captions), set "male": true, and he is NOT FIT,
except a doctor / physio / pelvic health professional whose content is women's pelvic health (then male may be true but fit stays true). If unsure, "male": false.
Return JSON only: {{"fit": true or false, "male": true or false, "topic": "<2-4 words>"}}"""


def screen_niche():
    """Remove from the queue every waiting creator whose bio/captions are not our niche (status 'removed'). Reads bio + captions, asks Claude."""
    import json as _json
    rows = crm.queued_today()
    _her = {"#" + t for t in getattr(C, "YULIA_PRIORITY_HASHTAGS", [])} | set(getattr(C, "YULIA_PRIORITY_HASHTAGS", []))
    _skip = [x for x in rows if len(x[1]) > 13 and x[1][13].strip().lstrip("#") in {t.lstrip("#") for t in _her}]
    _skip_ids = {id(x) for x in _skip}
    print(f"screening {len(rows)} queued creators ({len(_skip)} found by Yulia's own tags: only the male-creator rule applies)", flush=True)

    def one(item):
        n, r = item
        h = r[1].lstrip("@")
        try:
            p = tiktok.profile(h)
            vids = tiktok.recent_videos(p["uid"], pages=1)
            caps = " | ".join((v["desc"] or "")[:120] for v in vids[:8])
            m_ = writer.client.messages.create(model=writer.MODEL, max_tokens=2000, messages=[{"role": "user",
                 "content": NICHE_PROMPT.format(name=p.get("name", ""), bio=(p.get("bio") or "")[:300], caps=caps)}])
            t = writer._txt(m_)
            d = _json.loads(t[t.find("{"): t.rfind("}") + 1])
            fit = bool(d.get("fit"))
            if id(item) in _skip_ids:  # Yulia's own tags: topic is trusted, only the gender rule applies
                fit = not (d.get("male") and not fit)
            return n, h, fit, d.get("topic", "")
        except RuntimeError:
            raise
        except Exception as e:
            print(f"  screen error @{h}: {type(e).__name__} {str(e)[:100]}", flush=True)
            return n, h, True, "error-kept"
    with ThreadPoolExecutor(max_workers=6) as pool:
        res = list(pool.map(one, rows))
    keep = [x for x in res if x[2]]
    drop = [x for x in res if not x[2]]
    for n, h, fit, topic in drop:
        try:
            crm.mark_queue(n, "removed")
        except Exception as e:
            print("  mark failed", h, e, flush=True)
        print(f"  REMOVED @{h}: {topic}", flush=True)
    for n, h, fit, topic in keep:
        print(f"  KEEP @{h}: {topic}", flush=True)
    print(f"screening done: kept {len(keep)}, removed {len(drop)}", flush=True)


def count_queue():
    n = len(crm.queued_today())
    print(f"QUEUED_COUNT {n}", flush=True)
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"queued={n}\n")
    return n


def deep_step(spec):
    """deep:PAGES:I:N[:relax] - search only Yulia's hashtags (all niche tags), PAGES pages deep, slice I of N; strict filters unless 'relax'."""
    parts = spec.split(":")
    pages, i, n = int(parts[1]), int(parts[2]), int(parts[3])
    C.GRAPH_FIRST = True; C.GRAPH_OFFSET = 99999
    C.TAG_PAGES = pages; C.TAG_SLICE = (i, n)
    C.TAG_SET = parts[5] if len(parts) > 5 else "all"
    if len(parts) > 4 and parts[4] == "relax":
        C.MEDIAN_MIN = 1500; C.VIEWS_PER_FOLLOWER_MIN = 0.5
    find()


def shortfall():
    n = len(crm.queued_today())
    need = C.DAILY_SEND_LIMIT
    print(f"QUEUED_COUNT {n} / need {need}", flush=True)
    if n < need:
        _alert(f"в очереди {n} из {need}", f"После ночного поиска по хэштегам и отсева по нише в очереди {n} создателей, нужно {need}. Не хватает {need - n}. Агент уже прошёл все теги в два прохода (50 и 120 страниц).")


def probe2():
    """Read-only: which Tokapi endpoints can expand from a niche creator to similar accounts (following / followers / related)?"""
    seeds = [h for h in os.environ.get("PROBE_HANDLES", "pelvicfloorpt,thestrengthco").split(",") if h]
    paths = ["/v1/user/{u}/followings", "/v1/user/{u}/following", "/v1/user/{u}/followers", "/v1/user/{u}/relation/followings",
             "/v1/user/{u}/related", "/v1/user/{u}/suggested", "/v1/user/{u}/similar", "/v1/discover/user/{u}", "/v1/user/recommend/{u}"]
    for h in seeds:
        try:
            uid = tiktok.uid_for(h)
        except Exception as e:
            print("PROBE2", h, "uid error", repr(e)[:100]); continue
        for pth in paths:
            try:
                d = tiktok._get(pth.format(u=uid), count=30, offset=0)
                keys = sorted(d.keys()) if isinstance(d, dict) else type(d).__name__
                lst = next((d[k] for k in ("followings", "followers", "user_list", "users", "data") if isinstance(d, dict) and isinstance(d.get(k), list)), None)
                print("PROBE2", h, pth, "OK keys:", ",".join(map(str, keys))[:160], "list_len:", None if lst is None else len(lst), "has_more:", d.get("has_more") if isinstance(d, dict) else None)
            except Exception as e:
                print("PROBE2", h, pth, "FAIL", repr(e)[:110])

def probe3():
    """Read-only (about 30 API calls): which Tokapi endpoint lists the COMMENTERS of a video?"""
    d = tiktok._get(tiktok.P_SEARCH_POSTS, keyword=os.environ.get("PROBE_Q", "pelvic floor exercises"), count=10, offset=0, region="US")
    items = d.get("aweme_list") or d.get("search_item_list") or d.get("data") or []
    ids = []
    for it in items:
        post = it.get("aweme_info") or it
        if post.get("aweme_id"):
            ids.append(post["aweme_id"])
    print("PROBE3 videos:", len(ids), flush=True)
    paths = ["/v1/post/{id}/comments", "/v1/post/comments/{id}", "/v1/comment/list/{id}", "/v1/comments/{id}", "/v1/post/{id}/comment", "/v1/comment/{id}"]
    for vid in ids[:2]:
        for pth in paths:
            try:
                r = tiktok._get(pth.format(id=vid), count=20, cursor=0, offset=0)
                lst = next((r[k] for k in ("comments", "comment_list", "data") if isinstance(r, dict) and isinstance(r.get(k), list)), None)
                sample = None
                if lst:
                    c0 = lst[0]; u = c0.get("user") or {}
                    sample = {"text": (c0.get("text") or "")[:40], "user_keys": sorted(u.keys())[:12], "handle": u.get("unique_id"), "followers": u.get("follower_count"), "bio": (u.get("signature") or "")[:40]}
                print("PROBE3", pth, "OK keys:", ",".join(sorted(r.keys()))[:120] if isinstance(r, dict) else type(r).__name__, "list_len:", None if lst is None else len(lst), "sample:", sample, flush=True)
            except Exception as e:
                print("PROBE3", pth, "FAIL", repr(e)[:100], flush=True)

def probe():
    try:
        import requests as _rq
        _r = _rq.get(f"https://{tiktok.HOST}/v1/user/username/pelvicfloorpt", headers=tiktok.H, timeout=20)
        print("PROBE_HDR", {k: v for k, v in _r.headers.items() if "ratelimit" in k.lower() or "quota" in k.lower()}, flush=True)
    except Exception as e:
        print("PROBE_HDR error", repr(e)[:100])
    try:
        tiktok.uid_for("pelvicfloorpt"); print("PROBE_QUOTA remaining:", tiktok.REMAINING, "calls:", tiktok.CALLS, flush=True)
    except Exception as e:
        print("PROBE_QUOTA error", repr(e)[:120])
    """Read-only: what contact fields does Tokapi return for profiles WITHOUT an email in the bio? (keys + bio link / instagram handle only)"""
    import json
    handles = [h for h in os.environ.get("PROBE_HANDLES", "thestrengthco,nursey.secrets,_nurse_2.0,impactstrengthsports,strengthgainers0").split(",") if h]
    for h in handles:
        try:
            uid = tiktok.uid_for(h)
            d = tiktok._get(tiktok.P_USER.format(u=uid), region="US")
            u = d.get("user") or d.get("data", {}).get("user") or {}
            keys = sorted(k for k in u.keys())
            pick = {k: u.get(k) for k in ("bio_url", "bio_link", "ins_id", "twitter_id", "youtube_channel_id", "bio_email", "category", "commerce_user_info", "is_business_account", "profile_tab_type", "show_contact") if k in u}
            print("PROBE", h, "keys:", ",".join(keys)[:700])
            print("PROBE", h, "pick:", json.dumps(pick, ensure_ascii=False)[:500])
            try:
                pp = tiktok.profile(h, uid=uid)
                print("PROBE", h, "profile emails:", pp.get("emails") or pp.get("email"), "from_link:", pp.get("email_from_link"), "bio_url:", (pp.get("bio_url") or "")[:80])
            except Exception as e2:
                print("PROBE", h, "profile error", repr(e2)[:150])
            print("PROBE", h, "bio:", (u.get("signature") or "")[:160].replace("\n", " / "))
        except Exception as e:
            print("PROBE", h, "error", repr(e)[:200])

def autoreply_step():
    try:
        if str(crm.get_flags().get("auto_decline", "1")) != "0":
            declines(dry=DRY, fast=True)   # clear declines first: thank-you, trash, CRM, Do not contact
    except Exception:
        traceback.print_exc()
    try:
        import mailtool; mailtool.run()   # commands Claude wrote for Yulia (Agent mail tab)
    except Exception:
        traceback.print_exc()
    try:
        auto_first_replies()
    except Exception:
        traceback.print_exc()   # quiet: runs every 10 minutes, no e-mail on a failed run

def first_reply_drafts_dry():
    first_reply_drafts(dry=True)

def fix_greetings():
    """Repeatable: correct the 'Hi NAME,' line in our screenshot drafts (ALL CAPS names, emoji, 'I'm', handles)."""
    ws = crm.queue_ws()
    rows = ws.get_all_values()
    cutoff = str(datetime.date.today() - datetime.timedelta(days=30))
    out, errs = [], []
    for n, r in enumerate(rows):
        if not n or len(r) < 12 or r[9] != "reply drafted" or not r[11].strip() or r[0] < cutoff:
            continue
        try:
            k = gmail.replace_draft_greeting(r[11].strip(), _box_of(r), r[3], r[7], _first(r))
            if k:
                out.append(f"{r[1]}: Hi {_first(r)},")
        except Exception:
            traceback.print_exc(); errs.append(r[1])
    print("fix_greetings:", out, "errors:", errs, flush=True)
    if out or errs:
        gmail.send_report(f"✏️ Greetings fixed in {len(out)} drafts", "\n".join(["• " + x for x in out] + [f"error: {e}" for e in errs]))

def redraft():
    """Rewrite our screenshot drafts with the current (simpler) text. Same thread, same recipient; only drafts that contain 'TikTok Analytics'."""
    ws = crm.queue_ws()
    rows = ws.get_all_values()
    cutoff = str(datetime.date.today() - datetime.timedelta(days=30))
    out, errs = [], []
    for n, r in enumerate(rows):
        if not n or len(r) < 12 or r[9] != "reply drafted" or not r[11].strip() or r[0] < cutoff:
            continue
        box, tid = _box_of(r), r[11].strip()
        try:
            her = gmail.last_reply_text(tid, box=box)
            def tr(old, _her=her, _r=r):
                if "TikTok Analytics" not in old:
                    return None
                return writer.screenshot_reply(_r[1], _first(_r), _her, gmail.last_creator_name(tid, box))
            k = gmail.replace_draft_greeting(tid, box, r[3], r[7], _first(r), transform=tr)
            if k:
                out.append(r[1])
        except Exception:
            traceback.print_exc(); errs.append(r[1])
    print("redraft:", len(out), "errors:", errs, flush=True)
    gmail.send_report(f"✏️ {len(out)} drafts rewritten" + (f", {len(errs)} errors" if errs else ""), "\n".join(["• " + x for x in out] + [f"error: {e}" for e in errs]))

def morning():
    print("morning step is switched off (one daily run at 15:00, see daily)", flush=True)

def boxtest():
    """End-to-end check of both mailboxes: each one writes a test email to the other, then we read it back.
    Touches no creators and no queue rows."""
    stamp = datetime.datetime.utcnow().strftime("%H:%M:%S")
    log = []
    def step(name, fn):
        try:
            out = fn()
            log.append(f"OK   {name}: {out}")
        except Exception:
            log.append(f"FAIL {name}: {traceback.format_exc()[-600:]}")
        print(log[-1], flush=True)
        return None
    for box in (1, 2):
        if box == 2 and not gmail.box2_enabled():
            log.append("FAIL box 2 is not configured (MAILBOX2_EMAIL variable or app password secret missing)")
            print(log[-1], flush=True)
            continue
        to = gmail.sender_email(2 if box == 1 else 1)
        subj = f"Quiver agent test, mailbox {box}, {stamp}"
        tid = {}
        def _send():
            tid["t"] = gmail.send(to, subj, "Test from the Quiver agent. Please ignore.\n\nYulia\nQuiver - pelvic floor exercises app", box=box)
            return f"{gmail.sender_email(box)} -> {to}, thread {tid['t'] or '(not indexed yet)'}"
        step(f"box {box} send", _send)
        time.sleep(5)
        step(f"box {box} find_sent_thread", lambda: gmail.find_sent_thread(to, subj, box=box) or "NOT FOUND")
        t = tid.get("t") or gmail.find_sent_thread(to, subj, box=box)
        if t:
            step(f"box {box} thread_state", lambda: gmail.thread_state(t, box=box))
            step(f"box {box} replies", lambda: gmail.replies([t], box=box))
            step(f"box {box} first_message_id", lambda: gmail.first_message_id(t, box=box) or "EMPTY")
            step(f"box {box} last_reply_text", lambda: gmail.last_reply_text(t, box=box)[:80])
            step(f"box {box} draft_reply", lambda: gmail.draft_reply(t, to, subj, "Test draft, delete it.", box=box) or "draft saved")
            step(f"box {box} followup draft", lambda: gmail.send_followup(t, to, "Re: " + subj, "Test follow-up draft, delete it.", draft_only=True, box=box) or "draft saved")
        step(f"box {box} bounces_since", lambda: gmail.bounces_since(24, box=box))
    gmail.send_report("Quiver agent: тест двух ящиков", "\n".join(log))
    if any(l.startswith("FAIL") for l in log):
        raise SystemExit("boxtest: some steps failed")

def backlog():
    """One-time (re-runnable) read-only scan of both mailboxes: creator threads nobody answered yet.
    For each: her message, scenario, her TikTok numbers and our base by Nadia's formula. Sends ONE table to Yulia.
    Writes nothing to CRM or Gmail drafts."""
    import email.utils
    qrows = crm.queue_ws().get_all_values()[1:]
    by_email = {r[3].strip().lower(): r for r in qrows if len(r) > 3 and r[3]}
    items = []
    for b in (1, 2):
        if b == 2 and not gmail.box2_enabled():
            continue
        try:
            got = gmail.unanswered(b)
            print(f"box {b}: {len(got)} unanswered threads", flush=True)
            items += [(b, x) for x in got]
        except Exception:
            traceback.print_exc()
            _alert(f"backlog: не удалось прочитать ящик {b}", traceback.format_exc()[-1500:])
    lines = [f"Неотвеченные письма креаторов за 30 дней: {len(items)}", "",
             "Ничего не отправлено и не изменено. Формула базы: медиана × $2 за 1000 просмотров (до $5 при сильном США).", ""]
    for i, (b, x) in enumerate(items, 1):
        addr = email.utils.parseaddr(x["frm"])[1].lower()
        q = by_email.get(addr)
        m = re.search(r"@([A-Za-z0-9_.]+)", x["subject"])
        handle = (q[1].lstrip("@") if q else (m.group(1) if m else ""))
        info = classify(x["text"])
        nums = "TikTok не найден (нет handle в теме/CRM)"
        if handle:
            try:
                p = tiktok.profile(handle)
                vids = tiktok.recent_videos(p["uid"])
                med = tiktok.median_views(vids)
                if med and p["followers"]:
                    nums = (f"{p['followers']} подп., медиана {int(med)}, просм./подп. {med / p['followers']:.2f}, "
                            f"наша база ~${med * 2 / 1000:.0f} (до ${med * 5 / 1000:.0f} при сильном США)")
                else:
                    nums = f"{p['followers']} подп., мало видео для медианы"
            except Exception as e:
                nums = f"TikTok не проверился ({e.__class__.__name__})"
        flags = ", ".join(t for t, v in (("похоже на агентство", info["agency_like"]),
                                         ("много платных коллабораций", info["many_paid"])) if v)
        link = f"https://mail.google.com/mail/u/{b}/#inbox/{x['tid']}"
        lines += [f"{i}. @{handle or '?'} — {x['frm'][:60]} — ящик {b}{' [' + q[9] + ' в CRM]' if q else ' [нет в очереди агента]'}",
                  f"   Сценарий: {info['kind']} ({info['conf']:.2f}){'; ' + flags if flags else ''}",
                  f"   Цифры: {nums}",
                  f"   Пишет: {re.sub(chr(10) + '+', ' ', x['text'])[:300]}",
                  f"   {link}", ""]
    gmail.send_report(f"Quiver agent: неотвеченные письма креаторов ({len(items)})", "\n".join(lines))
    print("\n".join(lines)[:3000], flush=True)


def watchdog():
    """Independent check (separate GitHub schedule): if the run did not send C.DAILY_SEND_LIMIT first emails, mail an alarm.
    Alert only, never sends emails itself (a second sender could double-send)."""
    now = _warsaw_now()
    if os.environ.get("SCHED"): # scheduled run: only inside the window (cron fires twice a day to follow summer/winter time)
        if not (now.replace(hour=15, minute=45) <= now <= now.replace(hour=16, minute=15)):
            print("watchdog: outside the window, skipped", now); return
    per, _ = _first_email_stats()
    n = per[1] + per[2]
    left = _queued_count()
    if n >= C.DAILY_SEND_LIMIT:
        print("watchdog: all fine", n); return
    _alert(f"only {n} of {C.DAILY_SEND_LIMIT} first emails sent (check {now:%H:%M})",
           f"{n} of {C.DAILY_SEND_LIMIT} first emails sent today; {left} still in the queue.\n"
           f"{gmail.sender_email(1)}: {per[1]}, mailbox 2: {per[2]}.\n"
           "The 15:00 run may not have started, may have crashed or may still be sending. Claude is checking it.")

def _term(*a):
    raise SystemExit("terminated")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _term)
    if len(sys.argv) > 1 and sys.argv[1].startswith("findgraph@"):
        _off = int(sys.argv[1].split("@")[1])
        C.GRAPH_FIRST = True; C.GRAPH_ONLY = True; C.GRAPH_OFFSET = _off
        _guard(find)()
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1].startswith("deep:"):
        _guard(lambda: deep_step(sys.argv[1]))()
        sys.exit(0)
    {"find": _guard(find), "findgraph": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), find())[1]), "findgraph4": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 450), find())[3]), "findgraph5": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 600), find())[3]), "findgraph6": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 750), find())[3]), "findgraph7": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 900), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph8": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 1050), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph9": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 1200), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph10": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 1350), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph11": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 1500), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph12": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 1650), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph13": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 1800), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph14": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 1950), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph15": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 2100), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph16": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 2250), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph17": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 2400), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "findgraph18": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 2550), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[5]), "deeptags1": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_OFFSET", 99999), setattr(C, "TAG_PAGES", 40), setattr(C, "TAG_SLICE", (0, 8)), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[6]), "deeptags2": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_OFFSET", 99999), setattr(C, "TAG_PAGES", 40), setattr(C, "TAG_SLICE", (1, 8)), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[6]), "deeptags3": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_OFFSET", 99999), setattr(C, "TAG_PAGES", 40), setattr(C, "TAG_SLICE", (2, 8)), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[6]), "deeptags4": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_OFFSET", 99999), setattr(C, "TAG_PAGES", 40), setattr(C, "TAG_SLICE", (3, 8)), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[6]), "deeptags5": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_OFFSET", 99999), setattr(C, "TAG_PAGES", 40), setattr(C, "TAG_SLICE", (4, 8)), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[6]), "deeptags6": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_OFFSET", 99999), setattr(C, "TAG_PAGES", 40), setattr(C, "TAG_SLICE", (5, 8)), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[6]), "deeptags7": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_OFFSET", 99999), setattr(C, "TAG_PAGES", 40), setattr(C, "TAG_SLICE", (6, 8)), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[6]), "deeptags8": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_OFFSET", 99999), setattr(C, "TAG_PAGES", 40), setattr(C, "TAG_SLICE", (7, 8)), setattr(C, "MEDIAN_MIN", 1500), setattr(C, "VIEWS_PER_FOLLOWER_MIN", 0.5), find())[6]), "screen": _guard(screen_niche), "count": count_queue, "shortfall": shortfall, "findgraph2": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 150), find())[3]), "findgraph3": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_ONLY", True), setattr(C, "GRAPH_OFFSET", 300), find())[3]), "probe": probe, "probe3": probe3, "findnewtags": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_OFFSET", 99999), setattr(C, "HASHTAGS", list(C.NEW_TAGS_JAN)), setattr(C, "YULIA_PRIORITY_HASHTAGS", list(C.NEW_TAGS_JAN)), find())[4]), "findcomments": _guard(lambda: (setattr(C, "GRAPH_FIRST", True), setattr(C, "GRAPH_OFFSET", 99999), find())[2]), "probe2": probe2, "minetags": _guard(minetags), "keepfull": _guard(keep_full), "declines": _guard(declines), "fixgreetings": _guard(fix_greetings), "redraft": _guard(redraft), "drafts": _guard(first_reply_drafts), "autoreply": autoreply_step, "drafts_dry": _guard(first_reply_drafts_dry), "declines_dry": _guard(declines_dry), "send": _guard(send), "daily": daily, "reminders": _guard(reminders), "cleanup": _guard(cleanup_bounces), "afternoon": daily, "morning": morning, "watchdog": _guard(watchdog), "mailtool": _guard(lambda: __import__("mailtool").run()), "diag": diag, "boxtest": boxtest}[sys.argv[1]]()
