"""Two mailboxes.
Box 1: yulia@beachheadapps.com via Gmail API (OAuth refresh token stored as GitHub secret).
Box 2: a personal Gmail via SMTP (send) + IMAP (replies, threads, drafts) with an app password.
Every function takes box=1|2; replies, follow-ups and drafts must use the same box as the first email."""
import re, os, base64, datetime, re, time, smtplib, imaplib, email, email.utils
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import html as htmllib
import config as C

# ---------------------------------------------------------------- box 1 (Gmail API)

def _svc():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    creds = Credentials(
        None, refresh_token=os.environ["GMAIL_REFRESH_TOKEN"],
        client_id=os.environ["GMAIL_CLIENT_ID"], client_secret=os.environ["GMAIL_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token")
    from googleapiclient.http import HttpRequest

    class _Retry(HttpRequest):
        # Gmail "Units per minute" quota: wait and retry (up to ~8 times, backoff) instead of crashing
        def execute(self, http=None, num_retries=0):
            return super().execute(http=http, num_retries=max(num_retries, 8))

    return build("gmail", "v1", credentials=creds, cache_discovery=False, requestBuilder=_Retry)

def _sign(body):
    """Every reply/follow-up ends with the standard signature (linked to the App Store in the HTML part)."""
    lines = body.rstrip().splitlines()
    while lines and re.match(r"^\s*(yulia|founder,?.*|quiver.*|warmly,?|best,?|best wishes,?)\s*$", lines[-1], re.I):
        lines.pop()
    while lines and not lines[-1].strip():
        lines.pop()
    closing = ""
    if lines and re.match(r"^[A-Za-z ,'!]{3,40},$", lines[-1].strip()):
        closing = lines.pop().strip()
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines) + "\n\n" + (closing or "Warmly,") + "\nYulia\nFounder, Quiver - pelvic floor exercises app"


def _html(body):
    h = htmllib.escape(body)
    sig = "Quiver - pelvic floor exercises app"
    h = h.replace(sig, f'<a href="{C.APP_LINK}">{sig}</a>')
    return '<div dir="ltr">' + h.replace("\n", "<br>") + "</div>"

# ---------------------------------------------------------------- box 2 settings

def box2_email():
    return (os.environ.get("MAILBOX2_EMAIL") or "").strip()

def _box2_pw():
    pw = os.environ.get("MAILBOX2_APP_PASSWORD") or os.environ.get("AILBOX2_APP_PASSWORD") or ""
    return "".join(pw.split())

def box2_enabled():
    return bool(box2_email() and _box2_pw())

def sender_email(box=1):
    return box2_email() if box == 2 else C.SENDER_EMAIL

def _mime(to, subject, body, box=1):
    m = MIMEMultipart("alternative")
    m.attach(MIMEText(body, "plain", "utf-8"))
    m.attach(MIMEText(_html(body), "html", "utf-8"))
    m["to"], m["from"], m["subject"] = to, f"{C.SENDER_NAME} <{sender_email(box)}>", subject
    return m

def _raw(to, subject, body):
    return base64.urlsafe_b64encode(_mime(to, subject, body, 1).as_bytes()).decode()

# ---------------------------------------------------------------- box 2 (IMAP / SMTP)

_IMAP, _FOLDERS = {}, {}

def _imap():
    c = _IMAP.get("c")
    if c is not None:
        try:
            c.noop()
            return c
        except Exception:
            _IMAP.pop("c", None)
            _FOLDERS.clear()
    c = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    c.login(box2_email(), _box2_pw())
    _IMAP["c"] = c
    return c

def _folders(c):
    """Gmail folder names depend on the account language: find them by special-use flags."""
    if not _FOLDERS:
        typ, data = c.list()
        for line in data or []:
            s = line.decode("ascii", "ignore") if isinstance(line, bytes) else str(line)
            mt = re.match(r'\((?P<fl>[^)]*)\)\s+(?:"[^"]*"|NIL)\s+"?(?P<name>.*?)"?$', s)
            if not mt:
                continue
            for key, flag in (("all", "\\All"), ("sent", "\\Sent"), ("drafts", "\\Drafts"), ("trash", "\\Trash")):
                if flag.lower() in mt.group("fl").lower().split():
                    _FOLDERS[key] = mt.group("name")
        _FOLDERS.setdefault("all", "[Gmail]/All Mail")
        _FOLDERS.setdefault("sent", "[Gmail]/Sent Mail")
        _FOLDERS.setdefault("drafts", "[Gmail]/Drafts")
        _FOLDERS.setdefault("trash", "[Gmail]/Trash")
    return _FOLDERS

def _quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

def _all_mail():
    c = _imap()
    typ, _ = c.select(_quote(_folders(c)["all"]), readonly=True)
    if typ != "OK":
        raise RuntimeError("IMAP: cannot open All Mail")
    return c

def _search(c, *criteria):
    typ, d = c.uid("SEARCH", *criteria)
    if typ != "OK":
        raise RuntimeError(f"IMAP search failed: {criteria}")
    return d[0].split() if d and d[0] else []

def _gm_raw(c, query):
    return _search(c, "X-GM-RAW", _quote(query))

def _thrid_of(c, uid):
    typ, d = c.uid("FETCH", uid, "(X-GM-THRID)")
    for item in d or []:
        s = item.decode("ascii", "ignore") if isinstance(item, bytes) else (item[0].decode("ascii", "ignore") if item else "")
        mt = re.search(r"X-GM-THRID (\d+)", s)
        if mt:
            return format(int(mt.group(1)), "x")
    return ""

def _hdr(msg, name):
    from email.header import decode_header, make_header
    v = msg.get(name, "") or ""
    try:
        return str(make_header(decode_header(v)))
    except Exception:
        return v

def _text(msg):
    plain, htm = "", ""
    for part in msg.walk():
        ct = part.get_content_type()
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        if ct not in ("text/plain", "text/html"):
            continue
        try:
            raw = part.get_payload(decode=True) or b""
            txt = raw.decode(part.get_content_charset() or "utf-8", "ignore")
        except Exception:
            continue
        if ct == "text/plain" and not plain:
            plain = txt
        elif ct == "text/html" and not htm:
            htm = txt
    if plain:
        return plain
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", htm)
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", t)
    return htmllib.unescape(re.sub(r"<[^>]+>", " ", t))

def _strip_quote(text):
    out = []
    for line in text.splitlines():
        if line.lstrip().startswith(">") or re.match(r"^On .{5,200}wrote:\s*$", line.strip()):
            break
        out.append(line)
    return "\n".join(out).strip()

def _thread_msgs(tid):
    """All messages of a thread, oldest first: dict(from, labels, msgid, text, subject)."""
    c = _all_mail()
    out = []
    for u in _search(c, "X-GM-THRID", str(int(tid, 16))):
        typ, data = c.uid("FETCH", u, "(X-GM-LABELS BODY.PEEK[])")
        for item in data or []:
            if not isinstance(item, tuple):
                continue
            meta = item[0].decode("ascii", "ignore")
            mt = re.search(r"X-GM-LABELS \((.*?)\)", meta)
            labels = {l.strip('"').lower() for l in re.findall(r'"[^"]*"|\S+', mt.group(1))} if mt else set()
            msg = email.message_from_bytes(item[1])
            try:
                ts = email.utils.parsedate_to_datetime(msg.get("Date")).timestamp()
            except Exception:
                ts = 0
            imgs = 0
            for part in msg.walk():
                if part.get_content_maintype() == "image" or (part.get_filename() or "").lower().endswith((".png", ".jpg", ".jpeg", ".heic", ".pdf")):
                    try:
                        if len(part.get_payload(decode=True) or b"") > 20000:   # skip tiny signature logos
                            imgs += 1
                    except Exception:
                        pass
            out.append({"from": _hdr(msg, "From"), "labels": labels, "msgid": (msg.get("Message-ID") or "").strip(),
                        "text": _text(msg), "subject": _hdr(msg, "Subject"), "ts": ts, "images": imgs})
    return out

def _is_mine(m, box):
    return "\\sent" in m["labels"] or sender_email(box).lower() in m["from"].lower()

def _snippet(text, n=200):
    return re.sub(r"\s+", " ", _strip_quote(text)).strip()[:n]

def _msgid_to_thread(msgid):
    mid = msgid.strip("<>")
    for _ in range(8):
        c = _all_mail()
        uids = _gm_raw(c, f"rfc822msgid:{mid}")
        if uids:
            return _thrid_of(c, uids[-1])
        time.sleep(3)
    return ""

def _smtp_send(m):
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
        s.login(box2_email(), _box2_pw())
        s.send_message(m)

def _append_draft(m):
    c = _imap()
    typ, _ = c.append(_quote(_folders(c)["drafts"]), "(\\Draft)", imaplib.Time2Internaldate(time.time()), m.as_bytes())
    if typ != "OK":
        raise RuntimeError("IMAP: draft not saved")

# ---------------------------------------------------------------- public API

def send(to, subject, body, draft_only=False, box=1):
    if box == 2:
        m = _mime(to, subject, body, 2)
        mid = email.utils.make_msgid(domain="gmail.com")
        m["Message-ID"], m["Date"] = mid, email.utils.formatdate(localtime=True)
        if draft_only:
            _append_draft(m)
            return ""
        _smtp_send(m)
        return _msgid_to_thread(mid)  # "" if Gmail has not indexed it yet; sync() fills it later
    s = _svc().users()
    if draft_only:
        d = s.drafts().create(userId="me", body={"message": {"raw": _raw(to, subject, body)}}).execute()
        return d["message"]["threadId"]
    m = s.messages().send(userId="me", body={"raw": _raw(to, subject, body)}).execute()
    return m["threadId"]

def bounces_since(hours=24, box=None):
    """Bounces in the last day. box=None -> all configured mailboxes together."""
    days = max(1, hours // 24)
    n = 0
    if box in (None, 1):
        r = _svc().users().messages().list(userId="me", q=f"from:mailer-daemon newer_than:{days}d").execute()
        n += r.get("resultSizeEstimate", 0)
    if box in (None, 2) and box2_enabled():
        try:
            n += len(_gm_raw(_all_mail(), f"from:mailer-daemon newer_than:{days}d"))
        except Exception:
            pass
    return n

def inbound_thread_ids(box=1, days=3):
    """Thread ids that had any mail in the inbox in the last N days (cheap pre-filter for the 10-minute reply check)."""
    out = set()
    if box == 2:
        c = _all_mail()
        for u in _gm_raw(c, f"in:inbox newer_than:{days}d"):
            t = _thrid_of(c, u)
            if t:
                out.add(t)
        return out
    s = _svc().users()
    tok = None
    while True:
        r = s.threads().list(userId="me", q=f"in:inbox newer_than:{days}d", maxResults=100, pageToken=tok).execute()
        out |= {t["id"] for t in r.get("threads", [])}
        tok = r.get("nextPageToken")
        if not tok:
            return out

def replies(thread_ids, box=1):
    """Return {thread_id: last reply snippet} for threads where the creator answered."""
    out = {}
    if box == 2:
        for t in thread_ids:
            if not t:
                continue
            msgs = [m for m in _thread_msgs(t) if "\\draft" not in m["labels"]]
            theirs = [m for m in msgs if not _is_mine(m, 2) and not _DSN_FROM.search(m["from"])]
            if theirs:
                out[t] = _snippet(theirs[-1]["text"])
        return out
    s = _svc().users()
    for t in thread_ids:
        if not t:
            continue
        th = s.threads().get(userId="me", id=t, format="metadata",
                             metadataHeaders=["From"]).execute()
        msgs = [m for m in th.get("messages", []) if "DRAFT" not in m.get("labelIds", [])]
        theirs = [m for m in msgs if "SENT" not in m.get("labelIds", []) and C.SENDER_EMAIL.lower() not in
                  next((h["value"] for h in m["payload"]["headers"] if h["name"] == "From"), "").lower()
                  and not _DSN_FROM.search(next((h["value"] for h in m["payload"]["headers"] if h["name"] == "From"), ""))]
        if theirs:
            out[t] = theirs[-1].get("snippet", "")
    return out

def send_report(subject, body):
    send(C.SENDER_EMAIL, subject, body)

def last_reply_text(thread_id, box=1):
    if box == 2:
        msgs = [m for m in _thread_msgs(thread_id) if "\\draft" not in m["labels"]]
        theirs = [m for m in msgs if not _is_mine(m, 2)]
        m = (theirs or msgs)[-1]
        return _strip_quote(m["text"])[:3000]
    th = _svc().users().threads().get(userId="me", id=thread_id, format="full").execute()
    theirs = [x for x in th["messages"] if not ({"SENT", "DRAFT"} & set(x.get("labelIds", [])))]
    msg = (theirs or th["messages"])[-1]
    def walk(part):
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            return base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", "ignore")
        for p in part.get("parts", []) or []:
            t = walk(p)
            if t:
                return t
        return ""
    return walk(msg["payload"])[:3000] or msg.get("snippet", "")

def first_message_id(thread_id, box=1):
    if box == 2:
        msgs = _thread_msgs(thread_id)
        return msgs[0]["msgid"] if msgs else ""
    th = _svc().users().threads().get(userId="me", id=thread_id, format="metadata",
                                      metadataHeaders=["Message-ID", "Message-Id"]).execute()
    for h in th["messages"][0]["payload"]["headers"]:
        if h["name"].lower() == "message-id":
            return h["value"]
    return ""

def draft_reply(thread_id, to, subject, body, box=1):
    body = _sign(body)
    subject = subject if subject.startswith("Re:") else "Re: " + subject
    if box == 2:
        m = _mime(to, subject, body, 2)
        msgs = _thread_msgs(thread_id)
        last = next((x["msgid"] for x in reversed(msgs) if x["msgid"]), "")
        if last:
            m["In-Reply-To"] = m["References"] = last
        _append_draft(m)
        return
    m = _mime(to, subject, body, 1)
    raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
    _svc().users().drafts().create(userId="me", body={"message": {"raw": raw, "threadId": thread_id}}).execute()

def send_followup(thread_id, to, subject, body, draft_only=False, box=1):
    """Reminder inside the same conversation, from the same mailbox as the first email."""
    body = _sign(body)
    m = _mime(to, subject, body, box)
    mid = first_message_id(thread_id, box)
    if mid:
        m["In-Reply-To"] = m["References"] = mid
    if box == 2:
        m["Message-ID"], m["Date"] = email.utils.make_msgid(domain="gmail.com"), email.utils.formatdate(localtime=True)
        if draft_only:
            _append_draft(m)
        else:
            _smtp_send(m)
        return
    raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
    payload = {"raw": raw, "threadId": thread_id}
    s = _svc().users()
    if draft_only:
        s.drafts().create(userId="me", body={"message": payload}).execute()
    else:
        s.messages().send(userId="me", body=payload).execute()

def thread_state(thread_id, box=1):
    """Who wrote last and when: returns dict(creator_replied, yulia_replied_after, n)."""
    if box == 2:
        froms = ["me" if _is_mine(m, 2) else "them"
                 for m in _thread_msgs(thread_id)
                 if "\\draft" not in m["labels"] and not _DSN_FROM.search(m["from"])]   # bounces are not replies
    else:
        th = _svc().users().threads().get(userId="me", id=thread_id, format="metadata",
                                          metadataHeaders=["From"]).execute()
        froms = []
        for m in th.get("messages", []):
            if "DRAFT" in m.get("labelIds", []):
                continue
            f = next((h["value"] for h in m["payload"]["headers"] if h["name"] == "From"), "")
            if _DSN_FROM.search(f):   # a bounce (mailer-daemon) is not a creator reply
                continue
            mine = "SENT" in m.get("labelIds", []) or C.SENDER_EMAIL.lower() in f.lower()
            froms.append("me" if mine else "them")
    creator = "them" in froms
    yulia_after = creator and froms[-1] == "me" and froms.index("them") < len(froms) - 1
    me_after = creator and "me" in froms[froms.index("them") + 1:]   # we already wrote after her first reply (manual or agent) -> not a FIRST reply any more
    return {"creator_replied": creator, "yulia_replied_after": yulia_after, "n": len(froms), "me_after_first_reply": bool(me_after)}

def find_sent_thread(to, subject, box=1):
    """Thread id of our sent email to this address (used when the id was not saved)."""
    if box == 2:
        subj = subject.encode("ascii", "ignore").decode().replace('"', "")
        c = _all_mail()
        uids = _gm_raw(c, f'in:sent to:{to} subject:"{subj}"')
        return _thrid_of(c, uids[-1]) if uids else ""
    q = f'in:sent to:{to} subject:"{subject}"'
    r = _svc().users().messages().list(userId="me", q=q, maxResults=1).execute()
    msgs = r.get("messages") or []
    return msgs[0]["threadId"] if msgs else ""


# ---------------------------------------------------------------- unanswered creator threads (read-only)

def _gmail_body(msg):
    def walk(part):
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            return base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", "ignore")
        for p in part.get("parts", []) or []:
            t = walk(p)
            if t:
                return t
        return ""
    return walk(msg["payload"]) or msg.get("snippet", "")

def unanswered(box=1, days=30, limit=100):
    """Quiver/Collab threads of the last N days whose last real message is from the other side (nobody answered).
    Returns list of dict(tid, frm, subject, text, n). Read-only."""
    q = (f"in:inbox newer_than:{days}d subject:(quiver OR collab) "
         "-category:promotions -category:social -category:updates -category:forums")
    out = []
    if box == 2:
        c = _all_mail()
        seen = set()
        for u in reversed(_gm_raw(c, q)):
            tid = _thrid_of(c, u)
            if not tid or tid in seen:
                continue
            seen.add(tid)
            msgs = [m for m in _thread_msgs(tid) if "\\draft" not in m["labels"]]
            if not msgs or _is_mine(msgs[-1], 2):
                continue
            m = msgs[-1]
            out.append({"tid": tid, "frm": m["from"], "subject": msgs[0]["subject"],
                        "text": _strip_quote(m["text"])[:2000], "n": len(msgs)})
            if len(out) >= limit:
                break
        return out
    s = _svc().users()
    q1 = f"in:inbox newer_than:{days}d subject:(quiver OR collab)"
    ids, tok = [], None
    while len(ids) < 400:
        kw = dict(userId="me", q=q1, maxResults=100)
        if tok:
            kw["pageToken"] = tok
        r = s.threads().list(**kw).execute()
        ids += [t["id"] for t in r.get("threads", []) or []]
        tok = r.get("nextPageToken")
        if not tok:
            break
    stat = {"threads": len(ids), "mine_last": 0, "draft_only": 0, "err": 0}
    for tid in ids:
        try:
            th = s.threads().get(userId="me", id=tid, format="full").execute()
            msgs = [m for m in th.get("messages", []) if "DRAFT" not in m.get("labelIds", [])]
            if not msgs:
                stat["draft_only"] += 1
                continue
            last = msgs[-1]
            hd = lambda m, n: next((h["value"] for h in m["payload"]["headers"] if h["name"].lower() == n.lower()), "")
            frm = hd(last, "From")
            if "SENT" in last.get("labelIds", []) or "beachheadapps.com" in frm.lower() or "ravavaya" in frm.lower():
                stat["mine_last"] += 1
                continue
            out.append({"tid": tid, "frm": frm, "subject": hd(msgs[0], "Subject"),
                        "text": _strip_quote(_gmail_body(last))[:2000], "n": len(msgs)})
        except Exception as e:
            stat["err"] += 1
            print("unanswered box1 err", tid, repr(e)[:200], flush=True)
    print("box1 scan stat:", stat, flush=True)
    return out


# ---------------------------------------------------------------- bounces: find + trash

_DSN_FROM = re.compile(r"mailer-daemon|postmaster", re.I)
_HARD = re.compile(r"couldn.?t be found|could not be found|wasn.?t delivered|was not delivered|does not exist|user unknown|"
                   r"no such user|unable to receive|address not found|invalid recipient|recipient address rejected|5\.1\.1|550", re.I)
_SOFT = re.compile(r"delayed|temporar|try again|mailbox full|over quota|too many|4\.\d\.\d", re.I)

_RETRYING = re.compile(r"delivery incomplete|will retry|retry for|delayed|temporar|try again|\b4\.\d\.\d\b|\b45\d\b", re.I)
_FULL_FINAL = re.compile(r"mailbox (is )?full|over ?quota|out of storage|storage space|\b5\.2\.2\b|\b552\b", re.I)

def _is_hard_bounce(text):
    t = text or ""
    if _RETRYING.search(t):          # Gmail is still retrying: not final yet
        return False
    if _FULL_FINAL.search(t):        # FINAL failure because her inbox is full: she cannot be reached -> same as a hard bounce
        return True
    return bool(_HARD.search(t)) and not _SOFT.search(t)

def find_bounce_threads(box=1, days=10):
    """Hard-bounced threads of the last days: [{thread, hard, human_reply}]. A thread holds our email + the bounce."""
    out = {}
    if box == 2:
        if not box2_enabled():
            return []
        c = _all_mail()
        tids = {_thrid_of(c, u) for u in _gm_raw(c, f"(from:mailer-daemon OR from:postmaster) newer_than:{days}d -in:trash")}
        for t in filter(None, tids):
            dsn, human = [], False
            for m in _thread_msgs(t):
                if "\\draft" in m["labels"]:
                    continue
                if _DSN_FROM.search(m["from"]):
                    dsn.append(m["text"][:1500])
                elif not _is_mine(m, 2):
                    human = True
            out[t] = {"thread": t, "hard": any(_is_hard_bounce(x) for x in dsn), "human_reply": human}
        return list(out.values())
    s = _svc().users()
    ids, tok = [], None
    while True:
        r = s.messages().list(userId="me", q=f"(from:mailer-daemon OR from:postmaster) newer_than:{days}d -in:trash",
                              maxResults=200, pageToken=tok).execute()
        ids += [m["threadId"] for m in r.get("messages", [])]
        tok = r.get("nextPageToken")
        if not tok:
            break
    for t in dict.fromkeys(ids):
        th = s.threads().get(userId="me", id=t, format="metadata", metadataHeaders=["From"]).execute()
        dsn, human = [], False
        for m in th.get("messages", []):
            if "DRAFT" in m.get("labelIds", []):
                continue
            f = next((h["value"] for h in m["payload"]["headers"] if h["name"] == "From"), "")
            if _DSN_FROM.search(f):
                dsn.append(m.get("snippet", ""))
            elif "SENT" not in m.get("labelIds", []) and C.SENDER_EMAIL.lower() not in f.lower():
                human = True
        out[t] = {"thread": t, "hard": any(_is_hard_bounce(x) for x in dsn), "human_reply": human}
    return list(out.values())

def trash_thread(thread_id, box=1):
    """Move the whole thread (our email + the bounce) to Trash (recoverable). Box 1 needs the gmail.modify scope."""
    if box == 2:
        c = _imap()
        typ, _ = c.select(_quote(_folders(c)["all"]))
        if typ != "OK":
            raise RuntimeError("IMAP: cannot open All Mail for writing")
        uids = _search(c, "X-GM-THRID", str(int(thread_id, 16)))
        if uids:
            typ, _ = c.uid("COPY", b",".join(uids).decode(), _quote(_folders(c)["trash"]))
            if typ != "OK":
                raise RuntimeError("IMAP: copy to Trash failed")
        return len(uids)
    _svc().users().threads().trash(userId="me", id=thread_id).execute()
    return 1


def archive_thread(thread_id, box=1, label="Declined"):
    """Take the thread out of the Inbox (archive) and put the label on it. Nothing is deleted."""
    if box == 2:
        c = _imap()
        try:
            c.create(_quote(label))      # exists already -> harmless NO
        except Exception:
            pass
        typ, _ = c.select(_quote(_folders(c)["all"]))
        if typ != "OK":
            raise RuntimeError("IMAP: cannot open All Mail for writing")
        uids = _search(c, "X-GM-THRID", str(int(thread_id, 16)))
        if not uids:
            return 0
        ids = b",".join(uids).decode()
        typ, _ = c.uid("COPY", ids, _quote(label))
        if typ != "OK":
            raise RuntimeError("IMAP: label copy failed")
        typ, _ = c.select("INBOX")
        if typ == "OK":
            inb = _search(c, "X-GM-THRID", str(int(thread_id, 16)))
            if inb:
                c.uid("STORE", b",".join(inb).decode(), "+FLAGS", "(\\Deleted)")
                c.expunge()   # in Gmail this only removes the Inbox label = archive
        return len(uids)
    s = _svc().users()
    lid = None
    for l in s.labels().list(userId="me").execute().get("labels", []):
        if l["name"].lower() == label.lower():
            lid = l["id"]; break
    if not lid:
        lid = s.labels().create(userId="me", body={"name": label}).execute()["id"]
    s.threads().modify(userId="me", id=thread_id, body={"addLabelIds": [lid], "removeLabelIds": ["INBOX"]}).execute()
    return 1


_GREET_RE = re.compile(r"^Hi (.+?),\s*$")
_DRAFTS_CACHE = {}


def _fix_body(body, new_first):
    """Returns the body with a corrected first line, or None if it is not one of our screenshot drafts / already right."""
    lines = body.replace("\r\n", "\n").split("\n")
    if not lines or "TikTok Analytics" not in body:
        return None
    mt = _GREET_RE.match(lines[0].strip())
    if not mt or mt.group(1) == new_first:
        return None
    lines[0] = f"Hi {new_first},"
    return "\n".join(lines)


def replace_draft_greeting(thread_id, box, to, subject, new_first, transform=None):
    """Fix the greeting line ('Hi LYNDSIE,' -> 'Hi Lyndsie,') in OUR screenshot drafts of this thread. New draft first, old one deleted after."""
    done = 0
    if box == 2:
        c = _imap()
        typ, _ = c.select(_quote(_folders(c)["drafts"]))
        if typ != "OK":
            raise RuntimeError("IMAP: cannot open Drafts")
        uids = _search(c, "X-GM-THRID", str(int(thread_id, 16)))
        todo = []
        for u in uids:
            typ, data = c.uid("FETCH", u, "(BODY.PEEK[])")
            raw = next((it[1] for it in data or [] if isinstance(it, tuple)), None)
            if raw is None:
                continue
            nb = (transform or (lambda b: _fix_body(b, new_first)))(_text(email.message_from_bytes(raw)))
            if nb:
                todo.append((u, nb))
        for u, nb in todo:
            draft_reply(thread_id, to, subject, nb, box=2)
            c = _imap()
            c.select(_quote(_folders(c)["drafts"]))
            c.uid("STORE", u, "+FLAGS", "(\\Deleted)")
            c.expunge()
            done += 1
        return done
    s = _svc().users()
    if "list" not in _DRAFTS_CACHE:
        items, tok = [], None
        while True:
            r = s.drafts().list(userId="me", maxResults=500, **({"pageToken": tok} if tok else {})).execute()
            items += r.get("drafts", [])
            tok = r.get("nextPageToken")
            if not tok:
                break
        _DRAFTS_CACHE["list"] = items
    for d in _DRAFTS_CACHE["list"]:
        if d.get("message", {}).get("threadId") != thread_id:
            continue
        full = s.drafts().get(userId="me", id=d["id"], format="full").execute()
        body = ""
        stack = [full["message"]["payload"]]
        while stack:
            p = stack.pop(0)
            if p.get("mimeType") == "text/plain" and p.get("body", {}).get("data"):
                body = base64.urlsafe_b64decode(p["body"]["data"]).decode("utf-8", "ignore"); break
            stack += p.get("parts", [])
        nb = (transform or (lambda b: _fix_body(b, new_first)))(body)
        if not nb:
            continue
        draft_reply(thread_id, to, subject, nb, box=1)
        s.drafts().delete(userId="me", id=d["id"]).execute()
        done += 1
    return done


def last_creator_name(thread_id, box=1):
    """First word of the display name of her last message (From header), '' if none."""
    try:
        if box == 2:
            theirs = [m for m in _thread_msgs(thread_id) if "\\draft" not in m["labels"] and not _is_mine(m, 2)]
            frm = theirs[-1]["from"] if theirs else ""
        else:
            th = _svc().users().threads().get(userId="me", id=thread_id, format="metadata", metadataHeaders=["From"]).execute()
            frm = ""
            for m in th.get("messages", []):
                if {"SENT", "DRAFT"} & set(m.get("labelIds", [])):
                    continue
                frm = next((h["value"] for h in m["payload"]["headers"] if h["name"] == "From"), frm)
        name = email.utils.parseaddr(frm)[0].strip()
        tok = re.sub(r"[^A-Za-z\u00C0-\u024F]", "", name.split()[0]) if name.split() else ""
        return tok[:1].upper() + tok[1:].lower() if 2 <= len(tok) <= 20 else ""
    except Exception:
        return ""


def creator_attachments(thread_id, box=1):
    """How many image/PDF attachments (bigger than a signature logo) the CREATOR sent in this thread. The agent cannot read them,
    so a reply that asks for a screenshot she already attached would be wrong -> such threads go to Yulia."""
    if box == 2:
        return sum(m.get("images", 0) for m in _thread_msgs(thread_id) if not _is_mine(m, 2) and "\\draft" not in m["labels"])
    th = _svc().users().threads().get(userId="me", id=thread_id, format="full").execute()
    n = 0
    def walk(p):
        nonlocal n
        fn = (p.get("filename") or "").lower()
        if fn and (p.get("mimeType", "").startswith("image/") or fn.endswith((".png", ".jpg", ".jpeg", ".heic", ".pdf"))) \
                and p.get("body", {}).get("size", 0) > 20000:
            n += 1
        for q in p.get("parts", []) or []:
            walk(q)
    for m in th.get("messages", []):
        lab = set(m.get("labelIds", []))
        f = next((h["value"] for h in m["payload"]["headers"] if h["name"] == "From"), "")
        if lab & {"SENT", "DRAFT"} or C.SENDER_EMAIL.lower() in f.lower():
            continue
        walk(m["payload"])
    return n
