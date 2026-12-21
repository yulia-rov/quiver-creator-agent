import os, json, time, datetime, collections, requests
H = os.environ.get("TOKAPI_HOST", "tokapi-mobile-version.p.rapidapi.com")
HD = {"x-rapidapi-key": os.environ["RAPIDAPI_KEY"], "x-rapidapi-host": H}
HANDLES = ["sofia.garcia.st", "reel.magic.mama", "menopause.survival", "daniamurray"]
def get(path, **pr):
    r = requests.get(f"https://{H}{path}", headers=HD, params=pr, timeout=25)
    if r.status_code != 200: print(path, r.status_code, r.text[:150]); return {}
    return r.json()
now = time.time(); out = []; dbg = {}
for h in HANDLES:
    uid = get(f"/v1/user/username/{h}").get("uid")
    if not uid: dbg[h] = "no uid"; continue
    cur = 0; ty = collections.Counter(); keys = None
    for _ in range(2):
        d = get(f"/v1/post/user/{uid}/posts", count=30, offset=cur, max_cursor=cur, region="US")
        for p in d.get("aweme_list") or []:
            t = p.get("aweme_type"); ty[str(t)] += 1
            img = bool(p.get("image_post_info") or p.get("photo_mode_info"))
            if t != 0 and keys is None: keys = sorted(k for k in p if "image" in k or "photo" in k)
            st = p.get("statistics") or {}; v = st.get("play_count") or 0
            out.append({"handle": h, "type": t, "img": img, "views": v, "likes": st.get("digg_count") or 0, "saves": st.get("collect_count") or 0,
                        "shares": st.get("share_count") or 0, "age_days": round((now - (p.get("create_time") or now)) / 86400, 1),
                        "desc": (p.get("desc") or "")[:200], "url": p.get("share_url") or ""})
        cur = d.get("max_cursor") or d.get("cursor") or cur + 30
        if not d.get("has_more"): break
        time.sleep(1)
    dbg[h] = {"uid": uid, "types": ty, "image_keys": keys}
os.makedirs("assets/hooks", exist_ok=True)
json.dump({"debug": dbg, "posts": out}, open("assets/hooks/accounts.json", "w"), indent=1)
print({k: v for k, v in dbg.items()}, len(out))
