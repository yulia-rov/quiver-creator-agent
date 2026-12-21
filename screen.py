"""Screen a list of creators on TikTok (Nadia's rules). Trigger: tab 'Agent posts', cell A1 = 'screen:<first row>' (rows of tab Deals).
Writes one row per creator into tab 'Agent posts' A2... Never writes to creators."""
import os, json, datetime, re, statistics


def run():
    import gspread
    from google.oauth2.service_account import Credentials
    sid = os.environ.get("CRM_SHEET_ID", "1bl2mYzrt79GgzxzFsd4l4AyDdWYaH9c9iiWAS369-XU")
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sh = gspread.authorize(creds).open_by_key(sid)
    try:
        ws = sh.worksheet("Agent posts")
    except gspread.WorksheetNotFound:
        return
    a1 = (ws.acell("A1").value or "").strip().lower()
    if not a1.startswith("screen"):
        return
    first = int(re.findall(r"\d+", a1)[0]) if re.findall(r"\d+", a1) else 18
    ws.update("A1", [["screening"]])
    import tiktok
    deals = sh.worksheet("Deals").get_all_values()
    handles = []
    for r in deals[first - 1:]:
        h = (r[0] if r else "").strip().lstrip("@")
        if h and h not in handles:
            handles.append(h)
    out = []
    for h in handles:
        try:
            p = tiktok.profile(h)
            vids = tiktok.recent_videos(p["uid"], count=10, pages=2)
            unp = [v for v in vids if not v["pinned"]]
            m10 = statistics.median([v["views"] for v in unp[:10]]) if len(unp) >= 5 else None
            m5 = statistics.median([v["views"] for v in unp[:5]]) if len(unp) >= 5 else None
            f = p["followers"] or 0
            vf = round(m10 / f, 2) if (m10 is not None and f) else None
            last = round(min(v["age_days"] for v in unp), 1) if unp else None
            why = []
            if not (1500 <= f <= 60000):
                why.append("followers")
            if m10 is None or m10 < 2000:
                why.append("median<2K")
            if vf is None or not (0.7 <= vf <= 15):
                why.append("v/f")
            if last is None or last > 30:
                why.append("inactive")
            out.append([h, f, int(m10) if m10 is not None else "", int(m5) if m5 is not None else "", vf if vf is not None else "",
                        last if last is not None else "", p.get("region") or "", "FIT" if not why else "NO: " + ",".join(why)])
        except Exception as e:
            out.append([h, "", "", "", "", "", "", "ERROR " + str(e)[-100:]])
    ws.batch_clear(["A2:H600"])
    ws.update("A2", [["handle", "followers", "median last10", "median last5", "views/followers", "days since last post", "region", "verdict"]] + out)
    ws.update("A1", [["screened " + datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")]])
    print("screen:", len(out), "done", flush=True)
