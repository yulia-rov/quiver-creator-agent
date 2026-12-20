"""Quiver creator agent.
  python main.py find    # night: find creators until DAILY_SEND_LIMIT, write emails to 'Agent queue'
  python main.py send    # 08:00 Warsaw: send queued emails + due follow-ups, log to Creators
  python main.py report  # 09:00 Warsaw: email report to yulia@
Env DRY_RUN=1 -> emails go to Gmail drafts instead of being sent."""
import os, signal, re, sys, time, random, datetime, json, traceback
from concurrent.futures import ThreadPoolExecutor
THREADS = int(os.environ.get('THREADS', '4'))
import config as C, tiktok, filters, crm, writer, gmail


def _txt(m):
    return next(b.text for b in m.content if getattr(b, "type", "") == "text")


DRY = os.environ.get("DRY_RUN") == "1"
MAX_CALLS = int(os.environ.get("MAX_API_CALLS", "40000"))   # safety cap per night
STATS = "stats.json"


def _yield(st):
    """Expected passes per request, with optimism for tags we know little about."""
    return (st["passes"] + 1) / (st["requests"] + 50)


def find(target=None):
    handles, emails = crm.known_handles_and_emails()
    seen_before = crm.load_seen()
    stats = crm.load_tag_stats()
    for t in C.HASHTAGS:
        stats.setdefault(t, {"requests": 0, "profiles": 0, "passes": 0, "replies": 0})
    target = target or C.DAILY_SEND_LIMIT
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

    def _video(q, page):
        print(f"video '{q}' p{page}: found so far {len(ok)}, calls {tiktok.CALLS}", flush=True)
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
        # ---- Phase 0: VIDEO search (authors of videos that currently get views) ----
        vq = C.VIDEO_QUERIES[:]
        random.shuffle(vq)
        for page in range(5):
            for q in vq:
                if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                    break
                _video(q, page)

        # ---- Phase 1: account search (1 request = ~20 profiles with followers + bio) ----
        uq = C.USER_QUERIES[:]
        random.shuffle(uq)
        for q in uq:
            if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                break
            print(f"search '{q}': found so far {len(ok)}, calls {tiktok.CALLS}", flush=True)
            try:
                users, _, _ = tiktok.search_users(q)
            except RuntimeError:
                raise
            except Exception as e:
                print("  search error", e, flush=True); continue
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
                p["median"], p["tag"] = med, "search:" + q
                p["paid"] = filters.paid_partnerships(vids)
                try:
                    p["subject"], p["body"] = writer.first_email(p, vids)
                except Exception as e:
                    print("  email writing failed, skip", h, e, flush=True); continue
                _keep(p); emails.add(p["email"])
                print(f"PASS @{h} {p['followers']} med {int(med)} via '{q}'", flush=True)

        # ---- Phase 2: hashtags (only if still short) ----
        rounds = 0
        while len(ok) < target and tiktok.CALLS < MAX_CALLS and rounds < 6:
            rounds += 1
            # 1) best tags first; 2) tags with 0 passes after 1500 requests are skipped,
            #    except a 10% exploration slot so new/forgotten tags still get a chance
            ranked = sorted(C.HASHTAGS, key=lambda t: -_yield(stats[t]))
            dead = [t for t in ranked if stats[t]["passes"] == 0 and stats[t]["requests"] > 1500]
            live = [t for t in ranked if t not in dead]
            explore = random.sample(dead, k=min(len(dead), max(1, len(live) // 10))) if dead else []
            for tag in live + explore:
                if len(ok) >= target or tiktok.CALLS >= MAX_CALLS:
                    break
                st = stats[tag]
                c0 = tiktok.CALLS
                print(f"#{tag} round {rounds}: found so far {len(ok)}, calls {tiktok.CALLS}", flush=True)
                try:
                    authors = tiktok.authors_for_hashtag(tag, pages=rounds * 2)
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
        # ---- Phase 3: still short -> Claude invents new relevant search phrases, repeat until 60 or deadline ----
        used = set(C.VIDEO_QUERIES)
        rounds = 0
        while len(ok) < target and tiktok.CALLS < MAX_CALLS and rounds < 20:
            rounds += 1
            new_q = [q for q in writer.more_queries(sorted(used)) if q not in used]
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


def _sent_last_24h():
    since = datetime.datetime.utcnow() - datetime.timedelta(hours=24)
    n = 0
    for r in crm.queue_ws().get_all_values()[1:]:
        try:
            if r[9] not in ("queued", "error", "removed") and datetime.datetime.strptime(r[10], "%Y-%m-%d %H:%M UTC") >= since:
                n += 1
        except Exception:
            pass
    return n


def send():
    if paused():
        print("paused"); return
    rows = crm.queued_today()
    gap = 5 if DRY else C.SEND_WINDOW_MIN * 60 / max(len(rows), 1)
    sent = 0
    for row_no, r in rows:
        if sent and sent % 10 == 0:
            total = _sent_last_24h()
            if total >= 20 and gmail.bounces_since(24) / total > C.BOUNCE_STOP_RATE:
                _alert("остановка: много недоставленных писем",
                       f"За сутки отправлено {total}, вернулось больше {int(C.BOUNCE_STOP_RATE*100)}%. Отправка остановлена, остальные остались в очереди.")
                print("bounce rate too high, stopping"); break
        try:
            tid = gmail.send(r[3], r[7], r[8], draft_only=DRY)
        except Exception:
            crm.mark_queue(row_no, "error"); traceback.print_exc()
            time.sleep(gap); continue
        sent += 1
        crm.mark_queue(row_no, "draft" if DRY else "sent", tid)
        if not DRY:
            try:
                crm.add_sent_to_crm(r)
            except Exception:
                traceback.print_exc()
                gmail.send_report("⚠️ Quiver agent: CRM не обновилась", f"Письмо {r[1]} отправлено, но строку в Creators записать не удалось:\n" + traceback.format_exc()[-1500:])
        time.sleep(gap * random.uniform(0.6, 1.4))
    followups()
    print(f"sent {sent}")
    return sent


FOLLOWUP = ('Hey {first}, just checking my last message didn\'t get buried. '
            'If the timing or the budget doesn\'t work, a quick "no" is totally fine!\n\nYulia')


def followups():
    """One follow-up, 4 days after first email, only if no reply. Uses the queue tab."""
    ws = crm.queue_ws()
    rows = ws.get_all_values()
    due = (datetime.date.today() - datetime.timedelta(days=C.FOLLOWUP_AFTER_DAYS)).isoformat()
    # <= due: if a day was missed, the follow-up still goes out (only once: status becomes "followed up")
    todo = [(n + 1, r) for n, r in enumerate(rows)
            if n and len(r) > 11 and r[9] == "sent" and r[11] and (r[10][:10] or r[0]) <= due]
    answered = gmail.replies([r[11] for _, r in todo])
    for row_no, r in todo:
        if r[11] in answered:
            continue
        hi = re.match(r"Hi ([^,\n]+),", r[8] or "")
        first = hi.group(1).strip() if hi else "there"   # same name as in the first email
        svc = gmail._svc().users()
        import base64
        from email.mime.text import MIMEText
        m = MIMEText(FOLLOWUP.format(first=first), "plain", "utf-8")
        m["to"], m["subject"] = r[3], "Re: " + r[7]
        mid = gmail.first_message_id(r[11])
        if mid:  # so the creator sees it in the same conversation
            m["In-Reply-To"] = m["References"] = mid
        raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
        body = {"raw": raw, "threadId": r[11]}
        if DRY:
            svc.drafts().create(userId="me", body={"message": body}).execute()
        else:
            svc.messages().send(userId="me", body=body).execute()
        ws.update(f"J{row_no}", [["followed up"]])
        if not DRY:
            crm.update_creator(r[1], reminder=str(datetime.date.today()), note="follow-up sent by agent")
        time.sleep(random.uniform(20, 60))


CLASSIFY = """Classify this creator reply to a paid collab email. Return one word:
YES (agrees / interested), PRICE (names a rate or asks budget), NO (declines), AGENCY (manager/agency/UGC rate card), QUESTION.
Reply: {t}"""


def classify(text):
    m = writer.client.messages.create(model=writer.MODEL, max_tokens=2000,
        messages=[{"role": "user", "content": CLASSIFY.format(t=text[:2000])}])
    w = re.sub(r"[^A-Z]", " ", _txt(m).upper()).split()
    for k in ("YES", "PRICE", "NO", "AGENCY", "QUESTION"):
        if k in w:
            return k
    return "QUESTION"


def sync():
    """Daily CRM sync from Gmail: replies, Yulia's sent answers, closing silent threads."""
    ws = crm.queue_ws()
    rows = ws.get_all_values()
    today = datetime.date.today()
    changes = []
    for n, r in enumerate(rows):
        if n and len(r) > 11 and not r[11] and r[9] in ("sent", "error", "followed up"):
            try:
                tid = gmail.find_sent_thread(r[3], r[7])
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
            st = gmail.thread_state(r[11])
        except Exception:
            traceback.print_exc(); continue
        if st["creator_replied"] and r[9] in ("sent", "followed up"):
            txt = gmail.last_reply_text(r[11])
            kind = "NO" if re.search(r"\b(stop|unsubscribe|remove me|don'?t (email|contact))\b", txt, re.I) else classify(txt)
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
    rows = [r + [""] * (12 - len(r)) for r in rows]
    threads = [r[11] for r in rows if r[11]]
    answered = gmail.replies(threads)
    st = crm.load_stats()
    by_tid = {r[11]: r for r in rows if r[11]}
    lines = [f"Отчёт агента Quiver, {today}", "",
             f"Отправлено за последние 24 часа: {len(sent_today)} из {C.DAILY_SEND_LIMIT}",
             f"Проверено профилей за ночь: {st.get('profiles', '?')}, запросов API: {st.get('api_calls', '?')}"
             f" (≈${st.get('api_calls', 0) * 12.99 / 1_500_000:.2f})",
             f"Почему отсеяны: {st.get('reasons', {})}",
             f"Лучшие хештеги (всего подходящих): {st.get('top_tags', [])}", "",
             f"Новые ответы (всего ответили: {len(answered)}):"]
    for t, snip in answered.items():
        r = by_tid.get(t)
        if not r or r[9] != "replied":   # draft only for new, not yet answered replies
            continue
        lines.append(f"- {r[1]} ({r[3]}): {snip[:200]}")
        if True:
            try:
                full = gmail.last_reply_text(t)
                body = writer.reply_draft(r[1], r[5], r[4], full)
                gmail.draft_reply(t, r[3], r[7], body)
                n = next(i for i, x in enumerate(rows) if x is r) + 2
                ws.update(f"J{n}", [["reply drafted"]])
            except Exception:
                traceback.print_exc()
    lines += ["", "Изменения в CRM:"] + ([f"- {c}" for c in changes] or ["- нет"])
    pinged = [r for r in rows if r[9] == "followed up" and r[0] == str(datetime.date.today() - datetime.timedelta(days=C.FOLLOWUP_AFTER_DAYS))]
    lines += ["", f"Фолоу-ап отправлен сегодня ({len(pinged)}):"] + [f"- {r[1]}" for r in pinged]
    lines += ["", "Кому отправлено за 24 часа:"] + [f"- {r[1]}, {r[4]} подп., медиана {r[5]}" for r in sent_today]
    lines += ["", "Черновики ответов по правилам Нади лежат в Gmail → Черновики. Отправляете вы."]
    gmail.send_report(f"Quiver agent: {len(sent_today)} отправлено, {sum(1 for t in answered if by_tid.get(t) and by_tid[t][9] == 'replied')} новых ответов", "\n".join(lines))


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


@_guard
def morning():
    """09:00 Warsaw report (yesterday's sends + overnight US replies), then search today's creators."""
    today = str(datetime.date.today())
    fl = crm.get_flags()
    if fl.get("report") != today:
        try:
            report()
            crm.set_flag("report", today)
        except Exception:
            _alert("утренний отчёт не собрался", traceback.format_exc()[-3000:])
    if fl.get("find") != today:
        # search until 60 are queued (stops as soon as 60 found); hard stop 14:30 Warsaw
        _top_up(max(_at(14, 30).timestamp(), time.time() + 45 * 60))
        crm.set_flag("find", today)
        have = _today_count()
        if have < 30:
            _alert(f"найдено только {have} креаторов на сегодня",
                   f"В очереди на сегодня {have} из {C.DAILY_SEND_LIMIT}. Отправка в 15:00 уйдёт этим {have}.\n"
                   f"Причины отсева: {crm.load_stats().get('reasons', {})}")


@_guard
def afternoon():
    """15:00-16:00 Warsaw = 9-10 am New York: send today's first emails + follow-ups."""
    today = str(datetime.date.today())
    if crm.get_flags().get("send") == today:
        # a later run (e.g. GitHub backup) must still send rows left in the queue
        if crm.queued_today():
            print("send flag set but queue not empty -> sending leftovers"); send()
        else:
            print("already sent today")
        return
    have = _today_count()
    if have < C.DAILY_SEND_LIMIT:
        # morning search failed or fell short: search longer if far below the target
        _top_up(time.time() + (60 if have < 30 else 20) * 60)
    start = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    sent = send()
    crm.set_flag("send", today)
    rows = crm.queue_ws().get_all_values()[1:]
    # only what this run sent (not an earlier catch-up send on the same UTC day)
    names = [f"- {r[1]}, {r[4]} подп., медиана {r[5]}" for r in rows
             if len(r) > 10 and r[9] in ("sent", "draft") and r[10] >= start]
    gmail.send_report(f"Quiver agent: отправлено {len(names)} писем",
                      f"Сегодня отправлено первых писем: {len(names)}\n\n" + "\n".join(names) +
                      "\n\nОтветы и черновики ответов будут в отчёте завтра в 9:00.")


def _term(*a):
    raise SystemExit("terminated")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _term)
    {"find": find, "send": send, "report": report, "diag": diag, "morning": morning, "afternoon": afternoon}[sys.argv[1]]()
