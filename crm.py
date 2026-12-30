"""CRM = Google Sheet, tab Creators.
Columns: A handle, B story, C followers, D median, E views/followers, F US%, G max price,
H email, I mailbox, J status, K first email, L reminder, M her price, N notes."""
import os, json, datetime
import gspread
from google.oauth2.service_account import Credentials

SHEET_ID = os.environ.get("CRM_SHEET_ID", "1bl2mYzrt79GgzxzFsd4l4AyDdWYaH9c9iiWAS369-XU")
TAB = "Creators"
QUEUE_TAB = "Agent queue"
DNC_TAB = "Do not contact"   # handle, email, date, reason (bounced addresses: the search never picks them again)


def _client():
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    return gspread.authorize(creds).open_by_key(SHEET_ID)


def known_handles_and_emails():
    """Dedupe across ALL tabs that hold creators: Creators, Deals, Payments, Agent queue."""
    sh = _client()
    handles, emails = set(), set()
    norm = lambda s: s.strip().lstrip("@").lower()
    for tab, h_col, e_col in [("Creators", 0, 7), ("Deals", 0, None),
                              ("Payments", 0, 5), (QUEUE_TAB, 1, 3), (DNC_TAB, 0, 1)]:
        try:
            rows = sh.worksheet(tab).get_all_values()
        except gspread.WorksheetNotFound:
            continue
        for r in rows:
            if r and r[h_col].strip().startswith("@") or (tab == QUEUE_TAB and r and r[h_col]):
                handles.add(norm(r[h_col]))
            if e_col is not None and len(r) > e_col and "@" in r[e_col]:
                emails.add(r[e_col].strip().lower())
    return handles, emails


def good_seeds(min_median=1500, limit=4000):
    """Handles of creators in the CRM with a strong median (best niche performers), best first. Used as starting points for the follow graph."""
    sh = _client()
    out = {}
    def num(x):
        try:
            return float(str(x).replace(",", "").replace("$", "").strip() or 0)
        except Exception:
            return 0
    for tab, h_col, m_col in [("Creators", 0, 3), (QUEUE_TAB, 1, 5)]:
        try:
            rows = sh.worksheet(tab).get_all_values()
        except gspread.WorksheetNotFound:
            continue
        for r in rows:
            if len(r) > max(h_col, m_col):
                h = r[h_col].strip().lstrip("@").lower()
                m = num(r[m_col])
                if h and m >= min_median:
                    out[h] = max(out.get(h, 0), m)
    return [h for h, _ in sorted(out.items(), key=lambda kv: -kv[1])][:limit]


def queue_ws():
    sh = _client()
    try:
        ws = sh.worksheet(QUEUE_TAB)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(QUEUE_TAB, rows=2000, cols=13)
        ws.update("A1:M1", [["date", "handle", "name", "email", "followers", "median",
                             "views/followers", "subject", "body", "status", "sent_at", "thread_id", "mailbox"]])
        return ws
    if ws.col_count < 13: # column M = which mailbox sent the email (1 or 2; empty = 1)
        ws.add_cols(13 - ws.col_count)
        ws.update("M1", [["mailbox"]])
    if ws.col_count < 14: # column N = the hashtag / query the creator was found by
        ws.add_cols(14 - ws.col_count)
        ws.update("N1", [["found by"]])
    return ws


def add_to_queue(items):
    ws = queue_ws()
    today = datetime.date.today().isoformat()
    try:   # parallel searches may find the same person: never queue the same handle/email twice
        _rows = ws.get_all_values()
        _h = {r[1].strip().lstrip("@").lower() for r in _rows if len(r) > 1}
        _e = {r[3].strip().lower() for r in _rows if len(r) > 3 and r[3]}
        items = [i for i in items if i["handle"].lower() not in _h and (i.get("email") or "").lower() not in _e]
    except Exception:
        pass
    if not items:
        return
    ws.append_rows([[today, "@" + i["handle"], i["name"], i["email"], i["followers"],
                     int(i["median"]), round(i["median"] / i["followers"], 2),
                     i["subject"], i["body"], "queued", "", "", "", str(i.get("tag") or "")] for i in items],
                   value_input_option="RAW")


def queued_today():
    """All rows still waiting to be sent (today's and any left over from days when sending failed)."""
    ws = queue_ws()
    rows = ws.get_all_values()
    return [(n + 1, r) for n, r in enumerate(rows) if n and len(r) > 9 and r[9] == "queued"]


def mark_queue(row_no, status, thread_id="", box=None):
    now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    if box:
        queue_ws().update(f"J{row_no}:M{row_no}", [[status, now, thread_id, str(box)]])
    else:
        queue_ws().update(f"J{row_no}:L{row_no}", [[status, now, thread_id]])


def _ensure_rows(ws, row):
    if row > ws.row_count:
        ws.add_rows(max(1000, row - ws.row_count))


def add_sent_to_crm(r, mailbox="yulia@beachheadapps.com"):
    """r = queue row. Writes to the first empty row of Creators (explicit range, never A1)."""
    ws = _client().worksheet(TAB)
    next_row = len(ws.col_values(1)) + 1
    _ensure_rows(ws, next_row)
    today = datetime.date.today().isoformat()
    remind = ""  # filled when the follow-up is actually sent
    ws.update(f"A{next_row}:N{next_row}", [[
        r[1], "", r[4], r[5], r[6], "", "", r[3], mailbox,
        "Sent", today, remind, "", "added by agent"]], value_input_option="USER_ENTERED")


def creators_row(handle):
    ws = _client().worksheet(TAB)
    col = [c.strip().lower() for c in ws.col_values(1)]
    h = "@" + handle.lstrip("@").lower()
    return (ws, col.index(h) + 1) if h in col else (ws, None)


def set_price(handle, price):
    """Her price (column M of Creators), only if the cell is still empty or says 'Not given'."""
    ws, row = creators_row(handle)
    if not row or not price:
        return
    cur = (ws.acell(f"M{row}").value or "").strip()
    if not cur or cur.lower().startswith("not given"):
        ws.update(f"M{row}", [[price]])


def update_creator(handle, status=None, reminder=None, note=None):
    """Update status (J), reminder date (L) and append to notes (N) for one creator."""
    ws, row = creators_row(handle)
    if not row:
        return
    if status:
        ws.update(f"J{row}", [[status]])
    if reminder:
        ws.update(f"L{row}", [[reminder]])
    if note:
        old = ws.acell(f"N{row}").value or ""
        ws.update(f"N{row}", [[(old + " | " if old else "") + note]])


def highlight_creator(handle, rgb=(0.72, 0.88, 0.72)):
    """Colour the whole Creators row (A:N) so Yulia sees it at once."""
    ws, row = creators_row(handle)
    if not row:
        return
    r, g, b = rgb
    ws.format(f"A{row}:N{row}", {"backgroundColor": {"red": r, "green": g, "blue": b}})


# ---- Learning memory: tag stats + profiles already checked ----
TAGS_TAB, SEEN_TAB = "Agent tags", "Agent seen"


def _tab(name, header):
    sh = _client()
    try:
        return sh.worksheet(name)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(name, rows=5000, cols=len(header))
        ws.update(values=[header], range_name="A1")
        return ws


def load_tag_stats():
    ws = _tab(TAGS_TAB, ["tag", "requests", "profiles", "passes", "replies", "last_run"])
    return {r[0]: {"requests": int(r[1] or 0), "profiles": int(r[2] or 0),
                   "passes": int(r[3] or 0), "replies": int(r[4] or 0)}
            for r in ws.get_all_values()[1:] if r and r[0]}


def save_tag_stats(stats):
    ws = _tab(TAGS_TAB, ["tag", "requests", "profiles", "passes", "replies", "last_run"])
    today = datetime.date.today().isoformat()
    rows = [[t, v["requests"], v["profiles"], v["passes"], v.get("replies", 0), today]
            for t, v in sorted(stats.items(), key=lambda x: -x[1]["passes"])]
    ws.batch_clear(["A2:F5000"])
    if rows:
        ws.update(values=rows, range_name="A2")


def load_seen(days=60):
    """Handles rejected in the last N days -> skip without spending a request.
    Old rows are pruned so the sheet never hits Google's 10M-cell limit."""
    ws = _tab(SEEN_TAB, ["handle", "date", "reason"])
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    rows = ws.get_all_values()[1:]
    keep = [r[:3] for r in rows if r and len(r) > 1 and r[1] >= cutoff]
    if len(rows) - len(keep) > 20000:
        ws.batch_clear([f"A2:C{len(rows) + 1}"])
        for i in range(0, len(keep), 20000):
            ws.update(values=keep[i:i + 20000], range_name=f"A{i + 2}")
        ws.resize(rows=max(len(keep) + 1000, 2000))
    return {r[0] for r in keep}


def add_seen(items):
    if items:
        _tab(SEEN_TAB, ["handle", "date", "reason"]).append_rows(items, value_input_option="RAW")


def save_stats(d):
    _tab("Agent stats", ["json"]).update(values=[[json.dumps(d)]], range_name="A2")


def load_stats():
    try:
        return json.loads(_tab("Agent stats", ["json"]).acell("A2").value or "{}")
    except Exception:
        return {}


def get_flags():
    try:
        return json.loads(_tab("Agent stats", ["json"]).acell("A3").value or "{}")
    except Exception:
        return {}


def set_flag(key, value):
    f = get_flags(); f[key] = value
    _tab("Agent stats", ["json"]).update(values=[[json.dumps(f)]], range_name="A3")


# --- Google Sheets limit: 60 writes/min. On 429 wait and retry instead of crashing. ---
import time as _time
from gspread.exceptions import APIError as _APIError
_orig_update = gspread.Worksheet.update
_orig_append = gspread.Worksheet.append_rows


def _with_retry(fn):
    def wrapped(*a, **k):
        for i in range(6):
            try:
                out = fn(*a, **k)
                _time.sleep(1.1)  # stay under 60 writes/minute
                return out
            except _APIError as e:
                if "429" in str(e) and i < 5:
                    _time.sleep(30 * (i + 1)); continue
                raise
    return wrapped


gspread.Worksheet.update = _with_retry(_orig_update)
gspread.Worksheet.append_rows = _with_retry(_orig_append)


def _read_retry(fn):  # reads have their own 60/min limit
    def wrapped(*a, **k):
        for i in range(6):
            try:
                return fn(*a, **k)
            except _APIError as e:
                if "429" in str(e) and i < 5:
                    _time.sleep(30 * (i + 1)); continue
                raise
    return wrapped


for _cls, _names in [(gspread.Worksheet, ["get_all_values", "acell", "col_values", "batch_clear", "resize"]),
                     (gspread.Spreadsheet, ["worksheet", "add_worksheet"]),
                     (gspread.Client, ["open_by_key"])]:
    for _n in _names:
        setattr(_cls, _n, _read_retry(getattr(_cls, _n)))


def do_not_contact(handle, email, reason="bounced (address not found)"):
    """Add to the hidden 'Do not contact' list, then DELETE the creator's row from Creators (only if still plain 'Sent').
    Returns 'removed' | 'skipped: <why>'."""
    sh = _client()
    try:
        d = sh.worksheet(DNC_TAB)
    except gspread.WorksheetNotFound:
        d = sh.add_worksheet(DNC_TAB, rows=500, cols=4)
        d.update("A1:D1", [["handle", "email", "date", "reason"]])
        try:
            d.hide()
        except Exception:
            pass
    h = "@" + handle.lstrip("@").lower()
    if h not in [x.strip().lower() for x in d.col_values(1)]:
        d.append_rows([[h, email, datetime.date.today().isoformat(), reason]], value_input_option="RAW")
    ws, row = creators_row(handle)
    if not row:
        return "removed"  # nothing in Creators
    status = (ws.acell(f"J{row}").value or "").strip().lower()
    if status not in ("sent", ""):
        return f"skipped: Creators status is '{status}'"
    ws.delete_rows(row)
    return "removed"

def reminder_blocked():
    """Handles that must NOT get a reminder: everyone in 'Do not contact', and every creator whose Creators status is no longer plain 'Sent'
    (In talk, Declined, We declined, Agreed ... = the conversation moved on or was closed). Returns a set of lowercase handles without @."""
    sh = _client()
    norm = lambda s: s.strip().lstrip("@").lower()
    blocked = set()
    try:
        for r in sh.worksheet(DNC_TAB).get_all_values():
            if r and r[0].strip().startswith("@"):
                blocked.add(norm(r[0]))
    except gspread.WorksheetNotFound:
        pass
    for r in sh.worksheet(TAB).get_all_values()[3:]:
        if r and r[0].strip().startswith("@") and len(r) > 9 and r[9].strip().lower() not in ("", "sent", "new", "followed up"):
            blocked.add(norm(r[0]))
    return blocked
