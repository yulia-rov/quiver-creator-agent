"""Remote mail desk: lets Claude read / send for Yulia without her computer (no Chrome).
Tab 'Agent mail' (private Google Sheet): A command, B handle, C argument, D status, E result, F created.
  read      -> E = her last message (quotes stripped, password lines removed) + our waiting draft + thread state
  senddraft -> sends OUR waiting draft in that thread (C = optional new first name for the greeting 'Hi X,'), then deletes the draft
  trash / archive -> move the whole thread to Trash / out of the Inbox (label Declined); crm -> C = 'status=..;reminder=..;note=..'; dnc -> Do not contact, C = reason
  queue     -> C = new status in Agent queue; crmread -> Creators row + queue row
  reply     -> sends C as a reply in the thread (signature added)
Rows are written only after Yulia's explicit go-ahead. Results go into the sheet, never into the (public) GitHub log."""
import re, base64, email, datetime, traceback
import crm, gmail

TAB = "Agent mail"
HEAD = ["command", "handle", "argument", "status", "result", "created"]
_SECRET = re.compile(r"pass(word)?|token|secret|hash", re.I)


def _clean(text):
    return "\n".join(l for l in text.splitlines() if not _SECRET.search(l))


def _find(handle):
    h = handle.strip().lstrip("@").lower()
    for r in crm.queue_ws().get_all_values()[1:]:
        if len(r) > 11 and r[1].strip().lstrip("@").lower() == h and r[11].strip():
            return r
    return None


def _draft(tid, box):
    """(id, to, subject, body) of our waiting draft in this thread, or None."""
    if box == 2:
        c = gmail._imap()
        typ, _ = c.select(gmail._quote(gmail._folders(c)["drafts"]))
        if typ != "OK":
            raise RuntimeError("cannot open Drafts")
        for u in gmail._search(c, "X-GM-THRID", str(int(tid, 16))):
            typ, data = c.uid("FETCH", u, "(BODY.PEEK[])")
            raw = next((it[1] for it in data or [] if isinstance(it, tuple)), None)
            if raw:
                m = email.message_from_bytes(raw)
                return u, gmail._hdr(m, "To"), gmail._hdr(m, "Subject"), gmail._text(m), (m.get("Message-ID") or "").strip()
        return None
    s = gmail._svc().users()
    r = s.drafts().list(userId="me", maxResults=500).execute()
    for d in r.get("drafts", []):
        if d.get("message", {}).get("threadId") != tid:
            continue
        full = s.drafts().get(userId="me", id=d["id"], format="full").execute()
        hd = {h["name"].lower(): h["value"] for h in full["message"]["payload"]["headers"]}
        body, stack = "", [full["message"]["payload"]]
        while stack:
            p = stack.pop(0)
            if p.get("mimeType") == "text/plain" and p.get("body", {}).get("data"):
                body = base64.urlsafe_b64decode(p["body"]["data"]).decode("utf-8", "ignore"); break
            stack += p.get("parts", [])
        return d["id"], hd.get("to", ""), hd.get("subject", ""), body, hd.get("message-id", "").strip()
    return None


def _delete_draft(did, box):
    if box == 2:
        c = gmail._imap(); c.select(gmail._quote(gmail._folders(c)["drafts"]))
        c.uid("STORE", did, "+FLAGS", "(\\Deleted)"); c.expunge()
    else:
        gmail._svc().users().drafts().delete(userId="me", id=did).execute()


def _addr(s):
    return email.utils.parseaddr(s)[1].lower()


# ---------------------------------------------------------------- full thread + attachments

_IMG = ("image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif")


def _b64(b):
    return base64.standard_b64encode(b).decode()


def _read_attachment(name, mime, data):
    """Ask Claude to transcribe an image / PDF the creator attached (analytics screenshots etc.)."""
    import writer
    if len(data) > 4_500_000:
        return "[too large to read: %d KB]" % (len(data) // 1024)
    if mime in _IMG:
        block = {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg" if mime == "image/jpg" else mime, "data": _b64(data)}}
    elif mime == "application/pdf":
        block = {"type": "document", "source": {"type": "base64", "media_type": mime, "data": _b64(data)}}
    else:
        return f"[{mime}, not readable here]"
    q = ("Transcribe everything in this file that is text or numbers. If it is a TikTok Analytics / audience screenshot, list exactly: "
         "which tab it is, gender split, age groups with %, top countries/territories with %, and any view or follower numbers, as plain lines. "
         "If it is something else, say what it is in one sentence and transcribe the text. Never guess numbers you cannot read; write 'unclear'.")
    r = writer.client.messages.create(model=writer.MODEL, max_tokens=900, messages=[{"role": "user", "content": [block, {"type": "text", "text": q}]}])
    return writer._txt(r)[:1800]


def _parts_box2(tid):
    """[(from, date, text, [(name, mime, bytes)])] oldest first, drafts left out."""
    c = gmail._all_mail()
    out = []
    for u in gmail._search(c, "X-GM-THRID", str(int(tid, 16))):
        typ, data = c.uid("FETCH", u, "(X-GM-LABELS BODY.PEEK[])")
        for item in data or []:
            if not isinstance(item, tuple):
                continue
            if "\\draft" in item[0].decode("ascii", "ignore").lower():
                continue
            msg = email.message_from_bytes(item[1])
            atts = []
            for p in msg.walk():
                mt = p.get_content_type()
                if p.get_content_maintype() == "multipart" or (mt.startswith("text/") and not p.get_filename()):
                    continue
                try:
                    b = p.get_payload(decode=True) or b""
                except Exception:
                    continue
                if len(b) > 20000:
                    atts.append((p.get_filename() or "inline", mt, b))
            out.append((gmail._hdr(msg, "From"), gmail._hdr(msg, "Date"), gmail._text(msg), atts))
    return out


def _parts_box1(tid):
    s = gmail._svc().users()
    th = s.threads().get(userId="me", id=tid, format="full").execute()
    out = []
    for m in th.get("messages", []):
        if "DRAFT" in m.get("labelIds", []):
            continue
        hd = {h["name"].lower(): h["value"] for h in m["payload"]["headers"]}
        text, htm, atts = "", "", []
        stack = [m["payload"]]
        while stack:
            p = stack.pop(0)
            body = p.get("body", {})
            if p.get("mimeType") == "text/plain" and body.get("data") and not p.get("filename") and not text:
                text = base64.urlsafe_b64decode(body["data"]).decode("utf-8", "ignore")
            elif p.get("mimeType") == "text/html" and body.get("data") and not p.get("filename") and not htm:
                htm = base64.urlsafe_b64decode(body["data"]).decode("utf-8", "ignore")
            elif body.get("size", 0) > 20000 and not p.get("mimeType", "").startswith("text/") and not p.get("mimeType", "").startswith("multipart"):
                data = body.get("data")
                if data:
                    b = base64.urlsafe_b64decode(data)
                else:
                    b = base64.urlsafe_b64decode(s.messages().attachments().get(userId="me", messageId=m["id"], id=body["attachmentId"]).execute()["data"])
                atts.append((p.get("filename") or "inline", p.get("mimeType", ""), b))
            stack += p.get("parts", []) or []
        if not text and htm:
            import html as _h
            t = re.sub(r"(?is)<(script|style).*?</\\1>", " ", htm)
            t = re.sub(r"(?i)<br\\s*/?>|</p>|</div>", "\\n", t)
            text = _h.unescape(re.sub(r"<[^>]+>", " ", t))
        out.append((hd.get("from", ""), hd.get("date", ""), text or m.get("snippet", ""), atts))
    return out


def full_thread(tid, box, me):
    parts = _parts_box2(tid) if box == 2 else _parts_box1(tid)
    lines, n_read = [], 0
    for frm, date, text, atts in parts:
        who = "US (Yulia)" if me.lower() in frm.lower() else "CREATOR"
        lines.append(f"=== {who} | {date[:31]} | {email.utils.parseaddr(frm)[1]} ===")
        lines.append(_clean(gmail._strip_quote(text)).strip()[:3500] or "(empty)")
        for name, mt, b in atts:
            if who != "CREATOR" or n_read >= 8:
                lines.append(f"[attachment {name} {mt} {len(b)//1024}KB, not read]")
                continue
            n_read += 1
            try:
                lines.append(f"[ATTACHMENT {name} ({mt}) READ BY CLAUDE]:\n" + _read_attachment(name, mt, b))
            except Exception as e:
                lines.append(f"[attachment {name}: could not read: {type(e).__name__}]")
    return "\n".join(lines)


def _do(cmd, handle, arg):
    r = _find(handle)
    if not r:
        return "error: no sent thread for this handle in Agent queue"
    tid, box, to, subj = r[11].strip(), (2 if len(r) > 12 and r[12].strip() == "2" else 1), r[3].strip(), r[7]
    if cmd == "read":
        st = gmail.thread_state(tid, box=box)
        txt = full_thread(tid, box, gmail.sender_email(box))
        d = _draft(tid, box)
        out = f"state={st}; box={box}; to={to}\n--- WHOLE THREAD, oldest first ---\n{txt}"
        if d:
            out += f"\n--- OUR WAITING DRAFT (to {d[1]}) ---\n{_clean(d[3])[:3000]}"
        return "ok\n" + out
    if cmd == "senddraft":
        d = _draft(tid, box)
        if not d:
            return "error: no draft waiting in this thread"
        did, dto, dsubj, body, dmid = d
        if _addr(dto) != _addr(to):
            return f"error: draft To ({_addr(dto)}) differs from the address we emailed ({_addr(to)}); not sent"
        if arg.strip():
            lines = body.replace("\r\n", "\n").split("\n")
            if re.match(r"^Hi .+,\s*$", lines[0].strip()):
                lines[0] = f"Hi {arg.strip()},"
                body = "\n".join(lines)
        if re.search(r"\$\s?\d|€\s?\d|USD\s?\d", body):
            return "error: draft contains a price; not sent (check by hand)"
        if box == 2:   # IMAP drafts show up in the thread: look at the last message that is not our draft
            real = [x for x in gmail._thread_msgs(tid) if "\\draft" not in x["labels"] and x["msgid"] != dmid and x["text"].strip() != d[3].strip()]
            if not real or gmail._is_mine(real[-1], 2):
                return "error: we already replied after her last message; not sent"
        else:
            st = gmail.thread_state(tid, box=box)
            if st.get("yulia_replied_after"):
                return "error: we already replied after her last message; not sent"
        gmail.send_followup(tid, to, dsubj or subj, body, box=box)
        _delete_draft(did, box)
        return f"ok: draft sent to {to}, draft deleted"
    if cmd == "reply":
        if not arg.strip():
            return "error: empty body"
        gmail.send_followup(tid, to, subj if subj.startswith("Re:") else "Re: " + subj, arg, box=box)
        return f"ok: reply sent to {to}"
    if cmd == "trash":
        return f"ok: thread moved to Trash ({gmail.trash_thread(tid, box)} msgs)"
    if cmd == "archive":
        return f"ok: thread archived with label Declined ({gmail.archive_thread(tid, box)} msgs)"
    if cmd == "crm":   # arg: status=...;reminder=YYYY-MM-DD;note=...   (any part optional)
        kv = dict(x.split("=", 1) for x in re.split(r";\s*(?=status=|reminder=|note=)", arg) if "=" in x)
        crm.update_creator(handle, status=kv.get("status"), reminder=kv.get("reminder"), note=kv.get("note"))
        return f"ok: Creators row updated: {list(kv)}"
    if cmd == "dnc":   # arg = reason
        return "ok: Do not contact: " + crm.do_not_contact(handle, to, arg or "declined")
    if cmd == "queue":   # arg = new status for the Agent queue column J
        for n, row in enumerate(crm.queue_ws().get_all_values(), start=1):
            if n > 1 and len(row) > 11 and row[11].strip() == tid:
                crm.queue_ws().update(f"J{n}", [[arg.strip()]])
                return f"ok: queue row {n} -> {arg.strip()}"
        return "error: queue row not found"
    if cmd == "crmread":
        ws, row = crm.creators_row(handle)
        cr = ws.row_values(row) if row else []
        return "ok\nCreators row %s: %s\nQueue row: %s" % (row, " | ".join(cr)[:3000], " | ".join(x[:150] for x in r[:14]))
    return "error: unknown command"


def run():
    ws = crm._tab(TAB, HEAD)
    rows = ws.get_all_values()
    n_done = 0
    for i, r in enumerate(rows[1:], start=2):
        r += [""] * (6 - len(r))
        if r[3].strip().lower() != "pending":
            continue
        ws.update(f"D{i}", [["running"]])   # mark first: never send twice
        try:
            res = _do(r[0].strip().lower(), r[1], r[2])
        except Exception as e:
            traceback.print_exc()
            res = f"error: {type(e).__name__}: {str(e)[:200]}"
        ws.update(f"D{i}:E{i}", [["done" if res.startswith("ok") else "error", res[:45000]]])
        n_done += 1
    print(f"mailtool: processed {n_done} row(s)")   # no content in the public log
