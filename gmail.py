"""Gmail API for yulia@beachheadapps.com (OAuth refresh token stored as GitHub secret)."""
import os, base64, datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import html as htmllib
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
import config as C


def _svc():
    creds = Credentials(
        None, refresh_token=os.environ["GMAIL_REFRESH_TOKEN"],
        client_id=os.environ["GMAIL_CLIENT_ID"], client_secret=os.environ["GMAIL_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token")
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _html(body):
    h = htmllib.escape(body)
    sig = "Quiver - pelvic floor exercises app"
    h = h.replace(sig, f'<a href="{C.APP_LINK}">Quiver</a> - pelvic floor exercises app')
    return '<div dir="ltr">' + h.replace("\n", "<br>") + "</div>"


def _raw(to, subject, body):
    m = MIMEMultipart("alternative")
    m.attach(MIMEText(body, "plain", "utf-8"))
    m.attach(MIMEText(_html(body), "html", "utf-8"))
    m["to"], m["from"], m["subject"] = to, f"{C.SENDER_NAME} <{C.SENDER_EMAIL}>", subject
    return base64.urlsafe_b64encode(m.as_bytes()).decode()


def send(to, subject, body, draft_only=False):
    s = _svc().users()
    if draft_only:
        d = s.drafts().create(userId="me", body={"message": {"raw": _raw(to, subject, body)}}).execute()
        return d["message"]["threadId"]
    m = s.messages().send(userId="me", body={"raw": _raw(to, subject, body)}).execute()
    return m["threadId"]


def bounces_since(hours=24):
    q = f"from:mailer-daemon newer_than:{max(1, hours // 24)}d"
    r = _svc().users().messages().list(userId="me", q=q).execute()
    return r.get("resultSizeEstimate", 0)


def replies(thread_ids):
    """Return {thread_id: last reply snippet} for threads where the creator answered."""
    s = _svc().users()
    out = {}
    for t in thread_ids:
        if not t:
            continue
        th = s.threads().get(userId="me", id=t, format="metadata",
                             metadataHeaders=["From"]).execute()
        msgs = [m for m in th.get("messages", []) if "DRAFT" not in m.get("labelIds", [])]
        theirs = [m for m in msgs if "SENT" not in m.get("labelIds", []) and C.SENDER_EMAIL.lower() not in
                  next((h["value"] for h in m["payload"]["headers"] if h["name"] == "From"), "").lower()]
        if theirs:
            out[t] = theirs[-1].get("snippet", "")
    return out


def send_report(subject, body):
    send(C.SENDER_EMAIL, subject, body)


def last_reply_text(thread_id):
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


def draft_reply(thread_id, to, subject, body):
    m = MIMEText(body, "plain", "utf-8")
    m["to"], m["subject"] = to, subject if subject.startswith("Re:") else "Re: " + subject
    raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
    _svc().users().drafts().create(userId="me", body={"message": {"raw": raw, "threadId": thread_id}}).execute()


def thread_state(thread_id):
    """Who wrote last and when: returns dict(creator_replied, yulia_replied_after, last_from, n)."""
    th = _svc().users().threads().get(userId="me", id=thread_id, format="metadata",
                                      metadataHeaders=["From"]).execute()
    froms = []
    for m in th.get("messages", []):
        if "DRAFT" in m.get("labelIds", []):
            continue
        f = next((h["value"] for h in m["payload"]["headers"] if h["name"] == "From"), "")
        mine = "SENT" in m.get("labelIds", []) or C.SENDER_EMAIL.lower() in f.lower()
        froms.append("me" if mine else "them")
    creator = "them" in froms
    yulia_after = creator and froms[-1] == "me" and froms.index("them") < len(froms) - 1
    return {"creator_replied": creator, "yulia_replied_after": yulia_after, "n": len(froms)}


def find_sent_thread(to, subject):
    """Thread id of our sent email to this address (used when the id was not saved)."""
    q = f'in:sent to:{to} subject:"{subject}"'
    r = _svc().users().messages().list(userId="me", q=q, maxResults=1).execute()
    msgs = r.get("messages") or []
    return msgs[0]["threadId"] if msgs else ""


def first_message_id(thread_id):
    th = _svc().users().threads().get(userId="me", id=thread_id, format="metadata",
                                      metadataHeaders=["Message-ID", "Message-Id"]).execute()
    for h in th["messages"][0]["payload"]["headers"]:
        if h["name"].lower() == "message-id":
            return h["value"]
    return ""
