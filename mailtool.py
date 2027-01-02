"""Remote mail desk: lets Claude read / send for Yulia without her computer (no Chrome).
Tab 'Agent mail' (private Google Sheet): A command, B handle, C argument, D status, E result, F created.
  read      -> E = her last message (quotes stripped, password lines removed) + our waiting draft + thread state
  senddraft -> sends OUR waiting draft in that thread (C = optional new first name for the greeting 'Hi X,'), then deletes the draft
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


def _do(cmd, handle, arg):
    r = _find(handle)
    if not r:
        return "error: no sent thread for this handle in Agent queue"
    tid, box, to, subj = r[11].strip(), (2 if len(r) > 12 and r[12].strip() == "2" else 1), r[3].strip(), r[7]
    if cmd == "read":
        st = gmail.thread_state(tid, box=box)
        txt = _clean(gmail.last_reply_text(tid, box=box))
        d = _draft(tid, box)
        out = f"state={st}; attachments from creator={gmail.creator_attachments(tid, box)}; box={box}; to={to}\n--- HER LAST MESSAGE ---\n{txt}"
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
