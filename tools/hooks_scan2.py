import os, json, time, datetime, requests
H = os.environ.get("TOKAPI_HOST", "tokapi-mobile-version.p.rapidapi.com")
HD = {"x-rapidapi-key": os.environ["RAPIDAPI_KEY"], "x-rapidapi-host": H}
KW = ["perimenopause symptoms", "nobody warned me perimenopause", "perimenopause husband", "postpartum nobody warned me",
      "postpartum body", "menopause over 50", "pelvic floor", "signs of perimenopause"]
import collections
TY = collections.Counter(); SAMPLE = []
now = time.time(); rows = {}; seen = tot = 0
for kw in KW:
    for off in (0, 30):
        try:
            r = requests.get(f"https://{H}/v1/search/post", headers=HD, params={"keyword": kw, "count": 30, "offset": off, "region": "US"}, timeout=25)
            d = r.json() if r.status_code == 200 else {}
            if r.status_code != 200: print(kw, off, r.status_code, r.text[:150])
        except Exception as e:
            print(kw, off, "err", e); continue
        for it in d.get("aweme_list") or d.get("search_item_list") or d.get("data") or []:
            p = it.get("aweme_info") or it; tot += 1
            TY[str(p.get("aweme_type"))] += 1
            if len(SAMPLE) < 6: SAMPLE.append(sorted(p.keys()))
            photo = bool(p.get("image_post_info") or p.get("images") or p.get("image_infos") or p.get("photo_mode_info") or p.get("aweme_type") in (2, 68, 150))
            if not photo: continue
            seen += 1; st = p.get("statistics") or {}
            ct = p.get("create_time") or 0; age = (now - ct) / 86400 if ct else 999
            v = st.get("play_count") or 0
            row = {"id": p.get("aweme_id"), "desc": (p.get("desc") or "")[:200], "views": v, "likes": st.get("digg_count") or 0,
                   "saves": st.get("collect_count") or 0, "shares": st.get("share_count") or 0, "comments": st.get("comment_count") or 0,
                   "author": (p.get("author") or {}).get("unique_id"), "age_days": round(age, 1), "kw": kw,
                   "url": p.get("share_url") or ""}
            row["save_rate"] = round(row["saves"] / v * 100, 2) if v else 0
            rows[row["id"]] = row
        time.sleep(1)
L = sorted([r for r in rows.values() if r["age_days"] <= 45], key=lambda r: -r["views"])[:40]
os.makedirs("assets/hooks", exist_ok=True)
json.dump({"date": datetime.date.today().isoformat(), "items": L}, open("assets/hooks/latest.json", "w"), indent=1)
with open("assets/hooks/latest.md", "w") as f:
    f.write(f"# Carousel hooks {datetime.date.today()} (photo posts, <=45 days, by views)\nposts scanned {tot}, photo posts {seen}\n\n")
    for r in L: f.write(f"- {r['views']} views | {r['likes']} likes | {r['saves']} saves ({r['save_rate']}%) | {r['shares']} shares | {r['age_days']}d | @{r['author']} | {r['desc']!r} | {r['url']}\n")
json.dump({"types": TY, "sample_keys": SAMPLE}, open("assets/hooks/debug.json", "w"))
print("posts", tot, "photo", seen, "kept", len(L))
