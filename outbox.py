"""Outbox: Claude writes replies into the tab 'Agent outbox' of the CRM sheet, this module (called at the end of every
deploy.py run, every 15 minutes) sends them from the main mailbox inside the right Gmail thread.
Tab layout, row 1 = header, from row 2: A handle (without @), B body, C status, D result.
Status 'send' = send now, 'draft' = only save a Gmail draft. Anything else is ignored.
Only mailbox 1 (yulia@beachheadapps.com) via the Gmail API."""
import os, re, json, base64, datetime, subprocess, sys, traceback
import email.utils
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

SHEET_ID = os.environ.get("CRM_SHEET_ID", "1bl2mYzrt79GgzxzFsd4l4AyDdWYaH9c9iiWAS369-XU")
TAB = "Agent outbox"


def _ws():
    import gspread
    from google.oauth2.service_account import Credentials
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sh = gspread.authorize(creds).open_by_key(SHEET_ID)
    try:
        return sh.worksheet(TAB)
    except gspread.WorksheetNotFound:
        return None


def _svc():
    try:
        import googleapiclient  # noqa
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "google-api-python-client"], check=True)
    import gmail
    return gmail._svc().users()


def _hdr(msg, name):
    for h in msg["payload"]["headers"]:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def _send_one(s, me, handle, body, draft):
    import gmail
    res = s.threads().list(userId="me", q=f"in:anywhere subject:@{handle}", maxResults=5).execute()
    threads = res.get("threads") or []
    if len(threads) != 1:
        raise RuntimeError(f"expected 1 thread for @{handle}, found {len(threads)}")
    tid = threads[0]["id"]
    th = s.threads().get(userId="me", id=tid, format="metadata",
                         metadataHeaders=["From", "Reply-To", "Subject", "Message-ID", "Message-Id", "References"]).execute()
    msgs = th["messages"]
    last = msgs[-1]
    theirs = [m for m in msgs if email.utils.parseaddr(_hdr(m, "From"))[1].lower() != me.lower()]
    if not theirs:
        raise RuntimeError("no message from the creator in the thread")
    src = theirs[-1]
    to = email.utils.parseaddr(_hdr(src, "Reply-To") or _hdr(src, "From"))[1]
    subj = _hdr(msgs[0], "Subject")
    subj = subj if subj.lower().startswith("re:") else "Re: " + subj
    mid = _hdr(last, "Message-ID") or _hdr(last, "Message-Id")
    refs = (_hdr(last, "References") + " " + mid).strip()
    m = MIMEMultipart("alternative")
    m.attach(MIMEText(body, "plain", "utf-8"))
    m.attach(MIMEText(gmail._html(body), "html", "utf-8"))
    m["to"], m["from"], m["subject"] = to, f"Yulia <{me}>", subj
    if mid:
        m["In-Reply-To"], m["References"] = mid, refs
    raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
    payload = {"raw": raw, "threadId": tid}
    if draft:
        s.drafts().create(userId="me", body={"message": payload}).execute()
        return f"draft saved in thread {tid}"
    s.messages().send(userId="me", body=payload).execute()
    return f"sent to thread {tid}"


def _send_box2(handle, body, draft):
    """Mailbox 2 (y.ravavaya) via IMAP lookup + SMTP, inside the same Gmail thread."""
    import gmail
    c = gmail._all_mail()
    uids = gmail._gm_raw(c, f'in:anywhere subject:"@{handle}"')
    tids = []
    for u in uids:
        t = gmail._thrid_of(c, u)
        if t and t not in tids:
            tids.append(t)
    if len(tids) != 1:
        raise RuntimeError(f"expected 1 thread for @{handle} in box 2, found {len(tids)}")
    tid = tids[0]
    msgs = [m for m in gmail._thread_msgs(tid) if "\\draft" not in m["labels"]]
    theirs = [m for m in msgs if not gmail._is_mine(m, 2)]
    if not theirs:
        raise RuntimeError("no message from the creator in the thread")
    to = email.utils.parseaddr(theirs[-1]["from"])[1]
    subj = msgs[0]["subject"]
    subj = subj if subj.lower().startswith("re:") else "Re: " + subj
    last = next((x["msgid"] for x in reversed(msgs) if x["msgid"]), "")
    m = MIMEMultipart("alternative")
    m.attach(MIMEText(body, "plain", "utf-8"))
    m.attach(MIMEText(gmail._html(body), "html", "utf-8"))
    m["to"], m["from"], m["subject"] = to, f"Yulia <{gmail.box2_email()}>", subj
    m["Message-ID"], m["Date"] = email.utils.make_msgid(domain="gmail.com"), email.utils.formatdate(localtime=True)
    if last:
        m["In-Reply-To"] = m["References"] = last
    if draft:
        gmail._append_draft(m)
        return f"draft saved in box 2 thread {tid}"
    gmail._smtp_send(m)
    return f"sent from box 2 to thread {tid}"


SCAN_TAB = "Agent inbox"
_NOISE = ("reacted via gmail", "auto reply", "automatic reply", "out of office", "autoreply")


def scan():
    """Tab 'Agent inbox': put 'scan' (box 2) / 'scan1' (box 1) / 'scan both' in A1 -> unanswered creator threads are listed."""
    import gspread
    from google.oauth2.service_account import Credentials
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sh = gspread.authorize(creds).open_by_key(SHEET_ID)
    try:
        ws = sh.worksheet(SCAN_TAB)
    except gspread.WorksheetNotFound:
        return
    cmd = (ws.acell("A1").value or "").strip().lower()
    if not cmd.startswith("scan"):
        return
    ws.update("A1", [["scanning"]])
    boxes = [1, 2] if "both" in cmd else ([1] if cmd.startswith("scan1") else [2])
    import gmail
    rows = [["box", "handle", "from", "messages", "last message (cut)"]]
    for b in boxes:
        try:
            for x in gmail.unanswered(b, days=14, limit=100):
                low = (x["text"] + " " + x["subject"]).lower()
                if any(k in low for k in _NOISE):
                    continue
                h = re.search(r"@([\w.]+)", x["subject"])
                rows.append([b, h.group(1) if h else x["subject"][:40], x["frm"][:60], x["n"],
                             re.sub(r"\s+", " ", x["text"])[:900]])
        except Exception as e:
            traceback.print_exc()
            rows.append([b, "ERROR", str(e)[-200:], 0, ""])
    ws.batch_clear(["A2:E500"])
    ws.update("A2", rows[1:] or [["", "none", "", "", ""]])
    ws.update("A1", [["done " + datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")]])


POSTS_TAB = "Agent posts"


def check_posts():
    """Tab 'Agent posts': put 'check' in A1 -> for every creator in Deals (rows from 5) with an 'I agree' date, list the newest
    TikTok videos of the last 14 days (date, age in hours, views, link, start of the caption). Claude then updates Deals."""
    import gspread
    from google.oauth2.service_account import Credentials
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sh = gspread.authorize(creds).open_by_key(SHEET_ID)
    try:
        ws = sh.worksheet(POSTS_TAB)
    except gspread.WorksheetNotFound:
        return
    if (ws.acell("A1").value or "").strip().lower() != "check":
        return
    ws.update("A1", [["checking"]])
    deals = sh.worksheet("Deals").get_all_values()
    import tiktok
    rows = []
    for r in deals[4:]:
        h = (r[0] if r else "").strip().lstrip("@")
        agree = r[9].strip() if len(r) > 9 else ""
        posted = r[11].strip() if len(r) > 11 else ""
        if not h or not agree:
            continue
        try:
            p = tiktok.profile(h)
            vids = tiktok.recent_videos(p["uid"], count=10, pages=1)
            fresh = [v for v in vids if v["age_days"] <= 14]
            if not fresh:
                rows.append([h, posted, "no video in 14 days", "", "", "", ""])
            for v in fresh[:4]:
                d = datetime.datetime.utcnow() - datetime.timedelta(days=v["age_days"])
                rows.append([h, posted, d.strftime("%Y-%m-%d %H:%M UTC"), round(v["age_days"] * 24, 1), v["views"], v["url"][:90],
                             re.sub(r"\s+", " ", v["desc"])[:100]])
        except Exception as e:
            rows.append([h, posted, "ERROR " + str(e)[-120:], "", "", "", ""])
    ws.batch_clear(["A2:G400"])
    ws.update("A2", [["handle", "Posted (Deals)", "video time", "age hours", "views", "link", "caption"]] + rows)
    ws.update("A1", [["done " + datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")]])


def deals_watch():
    """Automatic, runs inside the agent cron: for every Deals row with an 'I agree' date and no Posted date, look at the creator's newest
    TikToks. A new video with 'quiver' in the caption (after the agree date) -> fill F link, L Posted, M Keep live until (+14 days); G = Instagram post link (not touched).
    No video and the deadline (col K) passed -> one summary e-mail to Yulia. Never writes to creators."""
    import gspread
    from google.oauth2.service_account import Credentials
    import tiktok, gmail
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sh = gspread.authorize(creds).open_by_key(SHEET_ID)
    ws = sh.worksheet("Deals")
    rows = ws.get_all_values()
    today = datetime.datetime.utcnow().date()
    fmt = lambda d: d.strftime("%B ") + str(d.day)

    def pdate(txt):
        txt = (txt or "").strip()
        for f in ("%B %d %Y", "%b %d %Y", "%Y-%m-%d", "%d.%m.%Y", "%m/%d/%Y"):
            try:
                return datetime.datetime.strptime(txt if f in ("%Y-%m-%d", "%d.%m.%Y", "%m/%d/%Y") else f"{txt} {today.year}", f).date()
            except ValueError:
                pass
        return None

    found, overdue, errors = [], [], []
    for n, r in enumerate(rows[4:], start=5):
        h = (r[0] if r else "").strip().lstrip("@")
        agree = pdate(r[9] if len(r) > 9 else "")
        posted = (r[11] if len(r) > 11 else "").strip()
        if not h or not agree or posted:
            continue
        try:
            p = tiktok.profile(h)
            vids = tiktok.recent_videos(p["uid"], count=10, pages=1)
        except Exception as e:
            errors.append(f"@{h}: {e.__class__.__name__}")
            continue
        hits = []
        for v in vids:
            d = datetime.datetime.utcnow() - datetime.timedelta(days=v["age_days"])
            if "quiver" in (v.get("desc") or "").lower() and d.date() >= agree:
                hits.append((d, v))
        if hits:
            d, v = sorted(hits, key=lambda x: x[0])[0]       # the first Quiver video
            link = re.sub(r"\?.*$", "", v["url"])
            ws.update(f"F{n}", [[link]])
            ws.update(f"L{n}:M{n}", [[fmt(d.date()), fmt(d.date() + datetime.timedelta(days=14))]])
            found.append(f"@{h}: video {link}, Posted {fmt(d.date())}, keep live until {fmt(d.date() + datetime.timedelta(days=14))} (written to Deals row {n})")
            continue
        dl = pdate(r[10] if len(r) > 10 else "")
        if dl and dl < today:
            overdue.append(f"@{h}: deadline {fmt(dl)} passed ({(today - dl).days} d), no Quiver video on TikTok. Paid {r[3] if len(r) > 3 else '?'}. Deals row {n}")
    if found or overdue or errors:
        body = ""
        if found:
            body += "NEW VIDEOS (Deals updated automatically):\n" + "\n".join(found) + "\n\n"
        if overdue:
            body += "DEADLINE PASSED, NO VIDEO (nothing was sent to the creators):\n" + "\n".join(overdue) + "\n\n"
        if errors:
            body += "Could not check: " + ", ".join(errors) + "\n"
        gmail.send_report("Quiver agent: videos and deadlines (Deals)", body)
    print("deals_watch:", len(found), "found,", len(overdue), "overdue", flush=True)


def run():
    try:
        scan()
    except Exception:
        traceback.print_exc()
    try:
        check_posts()
    except Exception:
        traceback.print_exc()
    ws = _ws()
    if ws is None:
        return
    vals = ws.get_all_values()
    todo = [(i + 1, r) for i, r in enumerate(vals) if i and len(r) > 2 and r[2].strip().lower() in ("send", "draft")]
    if not todo:
        print("outbox: nothing to send")
        return
    s = me = None
    now = lambda: datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    for n, r in todo:
        handle = r[0].strip().lstrip("@")
        draft = r[2].strip().lower() == "draft"
        ws.update(f"C{n}", [["sending"]])      # never twice: mark before the API call
        try:
            if not handle or not r[1].strip():
                raise RuntimeError("empty handle or body")
            if len(r) > 4 and r[4].strip() == "2":
                info = _send_box2(handle, r[1].strip(), draft)
            else:
                if s is None:
                    s = _svc()
                    me = s.getProfile(userId="me").execute()["emailAddress"]
                info = _send_one(s, me, handle, r[1].strip(), draft)
            ws.update(f"C{n}:D{n}", [["drafted" if draft else "sent", f"{now()}: {info}"]])
        except Exception as e:
            traceback.print_exc()
            ws.update(f"C{n}:D{n}", [["FAILED", f"{now()}: {str(e)[-250:]}"]])
