import os, json, time, re, requests
H = "tokapi-mobile-version.p.rapidapi.com"
HD = {"x-rapidapi-key": os.environ["RAPIDAPI_KEY"], "x-rapidapi-host": H}
SEEDS = ["sofia.garcia.st", "reel.magic.mama", "menopause.survival", "daniamurray"]
OURS = ["quiver.claire", "quiver.mia", "quiver.linda"]
NICHES = {
 "claire": ["perimenopause", "perimenopause symptoms", "perimenopause signs", "perimenopause anxiety", "perimenopause sleep", "signs your wife is going through perimenopause", "women in their 40s"],
 "mia": ["postpartum", "postpartum recovery", "postpartum body", "postpartum mom", "new mom tips", "mom after baby", "postpartum anxiety"],
 "linda": ["menopause", "menopause symptoms", "menopause tips", "post menopause", "women over 50", "hot flashes", "menopause weight"],
 "adjacent": ["body signs women", "signs your body is telling you", "things nobody warned me about", "women over 40 health", "hormones women", "gut health women", "sleep tips women", "mom burnout"],
 "general": ["pelvic floor", "things nobody tells you women", "women health tips", "self care women", "signs you"]}
PER_NICHE = 14
OUT = "assets/hooks"; os.makedirs(OUT + "/img", exist_ok=True)
NOW = time.time(); calls = 0

def get(path, **pr):
    global calls; calls += 1
    try:
        r = requests.get(f"https://{H}{path}", headers=HD, params=pr, timeout=25)
        return r.json() if r.status_code == 200 else {}
    except Exception as e:
        print("err", path, e); return {}

def find(o, key):
    if isinstance(o, dict):
        if key in o: return o[key]
        for v in o.values():
            r = find(v, key)
            if r: return r
    elif isinstance(o, list):
        for v in o:
            r = find(v, key)
            if r: return r

def discover():
    out = {}
    for n, qs in NICHES.items():
        got = {}
        for q in qs:
            d = get("/v1/search/user", keyword=q, count=20, offset=0)
            for it in d.get("user_list") or []:
                u = it.get("user_info") or it
                h, uid = u.get("unique_id"), u.get("uid")
                if h and uid and h not in OURS: got.setdefault(h, {"uid": uid, "bio": (u.get("signature") or "")[:150], "followers": u.get("follower_count"), "niche": n})
            time.sleep(0.4)
        for h, v in list(got.items())[:PER_NICHE]: out.setdefault(h, v)
    return out

def feed(uid):
    posts, cur = [], 0
    for _ in range(2):
        d = get(f"/v1/post/user/{uid}/posts", count=30, offset=cur, max_cursor=cur, region="US")
        posts += d.get("aweme_list") or []
        cur = d.get("max_cursor") or cur + 30
        if not d.get("has_more"): break
        time.sleep(0.5)
    return posts

def row(h, p):
    st = p.get("statistics") or {}; v = max(st.get("play_count") or 0, 1)
    img = p.get("image_post_info") or {}
    imgs = img.get("images") or []
    url = find(imgs[0], "url_list") if imgs else None
    return {"h": h, "id": p.get("aweme_id"), "photo": bool(imgs), "slides": len(imgs), "views": v,
            "like": round(100 * (st.get("digg_count") or 0) / v, 1), "save": round(100 * (st.get("collect_count") or 0) / v, 1),
            "age": round((NOW - (p.get("create_time") or NOW)) / 86400, 1), "desc": (p.get("desc") or "")[:160],
            "link": f"https://www.tiktok.com/@{h}/photo/{p.get('aweme_id')}", "img": url[0] if url else None}

cands = {h: {"uid": None, "niche": "seed"} for h in SEEDS}
found = discover()
for h, v in found.items():
    if h not in cands and h not in OURS: cands[h] = v
for h in OURS: cands.pop(h, None)
rows, accts = [], {}
for h, v in list(cands.items())[:70]:
    uid = v.get("uid") or get(f"/v1/user/username/{h}").get("uid")
    if not uid: continue
    rs = [row(h, p) for p in feed(uid)]
    ph = [r for r in rs if r["photo"] and r["age"] <= 60 and r["views"] > 1]
    if not ph: continue
    vs = sorted(r["views"] for r in ph)
    accts[h] = {"niche": v.get("niche"), "bio": v.get("bio", ""), "followers": v.get("followers"), "photos": len(ph), "median": vs[len(vs)//2],
                "best": vs[-1], "save_med": sorted(r["save"] for r in ph)[len(ph)//2], "like_med": sorted(r["like"] for r in ph)[len(ph)//2]}
    for r in ph:
        r["niche"] = v.get("niche")
        r["boost"] = r["views"] >= 50000 and r["like"] < 1
        rows.append(r)
ours = {}
for h in OURS:
    uid = get(f"/v1/user/username/{h}").get("uid")
    if uid: ours[h] = [row(h, p) for p in feed(uid)]
HIST = OUT + "/history.json"
today = time.strftime("%Y-%m-%d")
hist = json.load(open(HIST)) if os.path.exists(HIST) else {}
for r in rows + [x for rs in ours.values() for x in rs]:
    h = hist.setdefault(str(r["id"]), [])
    prev = [x for x in h if x[0] != today]
    r["d24"] = (r["views"] - prev[-1][1]) if prev else None
    h[:] = prev[-14:] + [[today, r["views"], r["save"], r["like"]]]
cut = time.strftime("%Y-%m-%d", time.gmtime(NOW - 14 * 86400))
hist = {k: v for k, v in hist.items() if v and v[-1][0] >= cut}
json.dump(hist, open(HIST, "w"))
def score(r): return (r["save"] * 2 + r["like"] * 0.3) * min(r["views"], 200000) ** 0.5
good = sorted([r for r in rows if not r["boost"] and r["views"] >= 1000], key=lambda r: -score(r))
tops = {}
for n in ["claire", "mia", "linda", "adjacent"]:
    tops[n] = [r for r in good if r["niche"] == n][:5]
tops["formats"] = good[:6]
tops["rising"] = sorted([r for r in good if r.get("d24") and r["d24"] >= 300], key=lambda r: -r["d24"])[:6]
chosen = {}
for lst in tops.values():
    for r in lst: chosen[r["id"]] = r
for r in chosen.values():
    if r["img"]:
        try:
            b = requests.get(r["img"], timeout=25).content
            if len(b) > 2000:
                fn = f"{OUT}/img/{r['id']}.jpg"
                try:
                    import io
                    from PIL import Image
                    try:
                        import pillow_heif; pillow_heif.register_heif_opener()
                    except Exception: pass
                    im = Image.open(io.BytesIO(b)).convert("RGB"); im.thumbnail((720, 1280)); im.save(fn, "JPEG", quality=82)
                except Exception as e2:
                    print("convert", e2); open(fn, "wb").write(b)
                r["file"] = fn
        except Exception as e: print("img", e)
for f in os.listdir(OUT + "/img"):
    if f.split(".")[0] not in chosen: os.remove(f"{OUT}/img/{f}")
json.dump({"date": time.strftime("%Y-%m-%d"), "accounts": accts, "top": tops, "ours": ours, "calls": calls}, open(OUT + "/radar.json", "w"), indent=1)
md = [f"# Hook radar {time.strftime('%Y-%m-%d')} (api calls {calls}, photo posts {len(rows)}, accounts {len(accts)})", "",
      "Ranking: save% and like% weighted, boosted posts excluded (views>=50k and like<1%). Sections: one per our account niche + best formats from any niche.", ""]
titles = {"claire": "Claire (perimenopause)", "mia": "Mia (postpartum)", "linda": "Linda (menopause 50+)", "adjacent": "Adjacent niches (women health, body signs: borrow FORMAT and hook structure only)", "formats": "Best formats overall (any niche, use format only)", "rising": "Rising now (most views gained since the previous nightly snapshot; empty on the first day)"}
for n, lst in tops.items():
    md += [f"## {titles[n]}", "", "| # | @ | views | +24h | like% | save% | age d | slides | link | caption | slide1 file |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(lst, 1):
        md.append(f"| {i} | {r['h']} | {r['views']} | {r.get('d24') if r.get('d24') is not None else 'n/a'} | {r['like']} | {r['save']} | {r['age']} | {r['slides']} | {r['link']} | {re.sub(chr(10), ' ', r['desc'])[:60]} | {r.get('file','')} |")
    if not lst: md.append("| - | no qualifying carousels found today | | | | | | | | | |")
    md.append("")
md += ["", "## Accounts", "", "| @ | niche | followers | photo posts | median views | best | save% med | like% med | bio |", "|---|---|---|---|---|---|---|---|---|"]
for h, a in sorted(accts.items(), key=lambda x: -x[1]["median"]):
    md.append(f"| {h} | {a['niche']} | {a['followers']} | {a['photos']} | {a['median']} | {a['best']} | {a['save_med']} | {a['like_med']} | {re.sub(chr(10), ' ', a['bio'])} |")
md += ["", "## Our accounts", ""]
for h, rs in ours.items():
    md.append(f"- @{h}: " + (", ".join(f"{r['views']} views / save {r['save']}% / {r['link']}" for r in rs[:5]) or "no posts found"))
open(OUT + "/radar.md", "w").write("\n".join(md) + "\n")
print("done", calls, len(rows), len(accts), len(chosen))

def verdict(r):
    if r["age"] < 1: return "wait (<1 day old)"
    if r["views"] >= 5000: return "format winner: make 5-8 variants"
    if r["views"] >= 1000: return "iterate: keep the message, vary photo and wording"
    if r["age"] >= 2 and r["views"] < 50: return "no reach"
    return "wait"
ex = [f"# Our posts (auto, {today}). Verdict rules: >=5000 views = 5-8 variants; >=1000 = iterate; 3 posts in a row <50 views after 1+ day = check reach/shadowban.", ""]
for h, rs in ours.items():
    old = sorted([r for r in rs if r["age"] >= 1], key=lambda r: r["age"])[:3]
    flag = " **CHECK REACH / SHADOWBAN: last 3 posts <50 views**" if len(old) == 3 and all(r["views"] < 50 for r in old) else ""
    ex += [f"## @{h}{flag}", "", "| post | age d | views | +24h | like% | save% | verdict |", "|---|---|---|---|---|---|---|"]
    for r in rs[:10]:
        ex.append(f"| {r['link']} | {r['age']} | {r['views']} | {r.get('d24') if r.get('d24') is not None else 'n/a'} | {r['like']} | {r['save']} | {verdict(r)} |")
    if not rs: ex.append("| no posts found | | | | | | |")
    ex.append("")
open(OUT + "/experiments.md", "w").write("\n".join(ex) + "\n")
