"""One polite ping (Nadia style) to creators who answered us once and then went silent for 24h+.
Decisions come ONLY from reading the e-mail threads. The CRM is used only as a stop list."""
import re, time, random, datetime, base64, email.utils, traceback
import config as C, gmail, crm

MAX_PER_DAY = 30
MIN_AGE_H, MAX_AGE_D = 24, 30
MARK = re.compile(r"get buried|got buried", re.I)                       # our ping phrase -> already pinged
AUTO = re.compile(r"mailer-daemon|postmaster|no-?reply|donotreply", re.I)
AUTO_TXT = re.compile(r"auto-?reply|automatic reply|out of (the )?office|vacation responder|undeliverable", re.I)
THEY_NO = re.compile(r"won(?:'|’)t work|not going to work|doesn(?:'|’)t work for me|not interested|no thank|pass on|not a fit|unsubscribe|stop (emailing|contacting|writing)|remove me|not comfortable", re.I)
WE_CLOSED = re.compile(r"no rush|we(?:'|’)ll wait|we will wait|take your time|whenever you(?:'|’)re ready|can(?:'|’)?t afford|cannot afford|"
                       r"focus(?:ed)? on (?:the )?us|merry christmas|happy holidays|all the best|wish you|we(?:'|’)ll be in touch|"
                       r"let(?:'|’)s (?:revisit|reconnect)|talk (?:in|after) (?:january|the new year)", re.I)
STOP_STATUS = {"we declined", "declined", "closed", "agreed", "posted", "backlog"}
STOP_NOTE = re.compile(r"agency|talent manager|\block\b|do not (?:write|ping)|не писать|wait until|after the holidays", re.I)
SCREENSHOT = re.compile(r"screenshot|audience by country|viewers", re.I)
OFFER = re.compile(r"\$\s?\d|upfront|per full|25k|10k|premium|one organic", re.I)

ENDING = ('If the timing or the budget doesn\'t work, a quick "no" is totally fine. And thank you for your time either way!\n\n'
          "Warmly,\nYulia\nFounder, Quiver - pelvic floor exercises app")
LINES = {
    "screenshot": "Whenever you have a minute, a screenshot of your audience by country and gender (TikTok Analytics → Viewers) is all I need to move forward.",
    "offer": "Happy to answer any questions about the offer.",
    "other": "",
}

def body_for(name, variant):
    mid = LINES[variant]
    return f"Hi {name},\n\njust checking my last message didn't get buried!" + (f" {mid}" if mid else "") + "\n\n" + ENDING


NOT_NAMES = {"the", "miss", "mrs", "mr", "dr", "team", "official", "frugal", "mama", "mom", "mommy", "life", "diary", "journey", "hello", "info", "contact", "collab", "collabs"}

def _first_name(frm):
    n, _ = email.utils.parseaddr(frm)
    m = re.match(r"[A-Za-zÀ-ÿ'’-]{3,}", n.strip())
    w = m.group(0).capitalize() if m else ""
    if not w or w.lower() in NOT_NAMES or not re.search(r"[aeiouyà-ÿ]", w.lower()):
        return "there"
    return w


def _is_auto(m):
    return bool(AUTO.search(m["from"]) or AUTO_TXT.search(m["text"][:600]))


def judge(msgs, now):
    """(candidate dict | None, reason)."""
    msgs = sorted(msgs, key=lambda m: m["ts"])
    them = [i for i, m in enumerate(msgs) if not m["mine"] and not _is_auto(m)]
    if not them:
        return None, "no human reply"
    last_them = them[-1]
    after = msgs[last_them + 1:]
    if len(after) != 1 or not after[0]["mine"]:
        return None, "not exactly one of ours after her last reply"
    mine = after[0]
    if any(MARK.search(m["text"]) for m in msgs if m["mine"]):
        return None, "already pinged"
    age = now - mine["ts"]
    if age < MIN_AGE_H * 3600:
        return None, "<24h"
    if age > MAX_AGE_D * 86400:
        return None, "too old"
    if THEY_NO.search(msgs[last_them]["text"]):
        return None, "she declined"
    if WE_CLOSED.search(mine["text"]):
        return None, "our last message closed/paused the thread"
    variant = "screenshot" if SCREENSHOT.search(mine["text"]) else ("offer" if OFFER.search(mine["text"]) else "other")
    return {"variant": variant, "age_d": age / 86400, "mine_ts": mine["ts"], "to": email.utils.parseaddr(msgs[last_them]["from"])[1],
            "name": _first_name(msgs[last_them]["from"]), "last_msgid": mine["msgid"] or msgs[-1]["msgid"],
            "her": msgs[last_them]["text"], "ours": mine["text"]}, "ok"


# ------------------------------------------------------------------ reading threads

QUERY = "subject:Quiver -from:me -from:mailer-daemon -from:postmaster -in:trash -in:spam newer_than:%dd older_than:1d" % MAX_AGE_D

def _handle(subject):
    m = re.search(r"collab\s+(@[\w.]+)", subject or "", re.I)
    return m.group(1).lower() if m else ""

def _threads_box1(limit=500):
    s = gmail._svc().users()
    ids, tok = [], None
    while len(ids) < limit:
        kw = dict(userId="me", q=QUERY, maxResults=100)
        if tok:
            kw["pageToken"] = tok
        r = s.threads().list(**kw).execute()
        ids += [t["id"] for t in r.get("threads", []) or []]
        tok = r.get("nextPageToken")
        if not tok:
            break
    for tid in ids:
        try:
            th = s.threads().get(userId="me", id=tid, format="full").execute()
        except Exception:
            traceback.print_exc(); continue
        msgs, subj = [], ""
        for m in th.get("messages", []):
            if "DRAFT" in m.get("labelIds", []):
                continue
            hd = {h["name"].lower(): h["value"] for h in m["payload"]["headers"]}
            subj = subj or hd.get("subject", "")
            frm = hd.get("from", "")
            mine = "SENT" in m.get("labelIds", []) or C.SENDER_EMAIL.lower() in frm.lower()
            msgs.append({"mine": mine, "ts": int(m["internalDate"]) / 1000, "text": gmail._strip_quote(gmail._gmail_body(m)),
                         "from": frm, "msgid": hd.get("message-id", ""), "subject": hd.get("subject", "")})
        yield tid, subj, msgs

def _threads_box2(limit=400):
    c = gmail._all_mail()
    q = QUERY + " -in:drafts"
    seen, n = set(), 0
    for u in reversed(gmail._gm_raw(c, q)):
        tid = gmail._thrid_of(c, u)
        if not tid or tid in seen:
            continue
        seen.add(tid); n += 1
        if n > limit:
            break
        try:
            raw = [m for m in gmail._thread_msgs(tid) if "\\draft" not in m["labels"]]
        except Exception:
            traceback.print_exc(); continue
        msgs = [{"mine": gmail._is_mine(m, 2), "ts": m["ts"], "text": gmail._strip_quote(m["text"]), "from": m["from"],
                 "msgid": m["msgid"], "subject": m["subject"]} for m in raw]
        yield tid, (raw[0]["subject"] if raw else ""), msgs


def _crm_stop():
    ws = crm._client().worksheet(crm.TAB)
    out = {}
    for r in ws.get_all_values()[3:]:
        r = r + [""] * (14 - len(r))
        h = r[0].strip().lower()
        if h:
            out[h] = (r[9].strip().lower(), r[13])
    return out


def scan():
    """Returns (candidates, skipped_counts)."""
    now = time.time()
    stop = _crm_stop()
    cands, skipped = [], {}
    def skip(why):
        skipped[why] = skipped.get(why, 0) + 1
    for box in (1, 2):
        if box == 2 and not gmail.box2_enabled():
            continue
        gen = _threads_box1() if box == 1 else _threads_box2()
        for tid, subj, msgs in gen:
            h = _handle(subj)
            if not h:
                skip("subject is not a creator thread"); continue
            c, why = judge(msgs, now)
            if not c:
                skip(why); continue
            st, note = stop.get(h, ("", ""))
            if st in STOP_STATUS:
                skip(f"CRM status {st}"); continue
            if STOP_NOTE.search(note or ""):
                skip("CRM note stop word"); continue
            c.update(handle=h, box=box, tid=tid, subject=subj)
            cands.append(c)
    cands.sort(key=lambda c: c["mine_ts"])
    return cands, skipped


# ------------------------------------------------------------------ sending

def _send_reply(c, body):
    subj = c["subject"] if c["subject"].lower().startswith("re:") else "Re: " + c["subject"]
    m = gmail._mime(c["to"], subj, body, c["box"])
    if c["last_msgid"]:
        m["In-Reply-To"] = m["References"] = c["last_msgid"]
    if c["box"] == 2:
        m["Message-ID"], m["Date"] = email.utils.make_msgid(domain="gmail.com"), email.utils.formatdate(localtime=True)
        gmail._smtp_send(m)
    else:
        raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
        gmail._svc().users().messages().send(userId="me", body={"raw": raw, "threadId": c["tid"]}).execute()


def _short(t, n=140):
    return re.sub(r"\s+", " ", t).strip()[:n]


def dry_report(cands, skipped):
    lines = [f"🔔 ПРОБНЫЙ ПРОГОН пингов (ничего не отправлено)", "",
             f"Кандидатов на пинг: {len(cands)} (лимит в день {MAX_PER_DAY})", ""]
    for c in cands[:80]:
        lines += [f"👉 {c['handle']} · {c['name']} · ящик {c['box']} · наше последнее {c['age_d']:.1f} дн. назад · текст: {c['variant']}",
                  f"   её: {_short(c['her'])}", f"   наше: {_short(c['ours'])}", ""]
    lines += ["Пример письма:", "", body_for(cands[0]["name"], cands[0]["variant"]) if cands else "—", "",
              "Почему остальных не пингуем:"] + [f"   {k}: {v}" for k, v in sorted(skipped.items(), key=lambda x: -x[1])]
    gmail.send_report(f"Пинги: пробный прогон, {len(cands)} кандидатов", "\n".join(lines))


def run(live):
    cands, skipped = scan()
    if not live:
        dry_report(cands, skipped)
        return ["🔔 Пинги: пробный прогон, письма не отправлялись"]
    batch = cands[:MAX_PER_DAY]
    sent, fails = [], 0
    for c in batch:
        try:
            _send_reply(c, body_for(c["name"], c["variant"]))
            sent.append(c)
            try:
                crm.update_creator(c["handle"], note=f"Ping sent {datetime.date.today()} (box {c['box']}, {c['variant']})")
            except Exception:
                traceback.print_exc()
        except Exception:
            traceback.print_exc(); fails += 1
            if fails >= 3:
                break
        time.sleep(random.uniform(1, 3))
    out = [f"🔔 Пингов отправлено: {len(sent)} из {len(cands)} кандидатов" + (f" (ошибок {fails})" if fails else "")]
    out += [f"   • {c['handle']} ({c['name']}), ящик {c['box']}, {c['variant']}" for c in sent]
    if len(cands) > len(batch):
        out.append(f"   Остальные {len(cands) - len(batch)} уйдут завтра (лимит {MAX_PER_DAY} в день).")
    return out
