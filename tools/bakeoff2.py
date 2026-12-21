#!/usr/bin/env python3
"""Model bake-off on kie.ai: models x scenes x prompt styles -> assets/bakeoff2/<name>.jpg + report.json + sheet_<style>.jpg"""
import os, sys, json, time, urllib.request, concurrent.futures as cf
BASE = "https://api.kie.ai"; KEY = os.environ["KIE_API_KEY"].strip()
OLD = ("Photorealistic dreamy amateur phone photo, strong soft blur and motion blur, warm golden-hour tones with a touch of rose and lilac, "
       "vertical 9:16, no people, no text, no logos, no watermark, calm empty space in the middle of the frame. Scene: ")
NEW = ("A real photo taken on an iPhone by an ordinary person, not a stylised render. Vertical 9:16. No people, no text, no logos. "
       "Flat natural light as it really is, slightly muted true-to-life colours, crisp phone-camera sharpness, no background blur, no bokeh, "
       "no golden-hour glow, no cinematic grade. The place looks lived-in: a few ordinary slightly messy everyday objects, honest imperfect framing "
       "(slightly tilted, a bit off-centre), calm empty area in the middle of the frame for a caption. CRITICAL: not a stock photo, not an illustration, no airbrushed perfection. Scene: ")
V3 = ("A real photo taken on an iPhone, but a beautiful one that someone would save on Pinterest. Vertical 9:16. No people, no text, no logos. "
      "Warm soft natural sunlight coming through a window or low sun, a cream, beige and blush-pink palette with a hint of lilac, cosy and calm, tidy but lived-in, "
      "gentle film-like softness and slight grain, phone-camera sharpness, NOT heavy blur, NO glow filter, NO oversaturated sunset, NO cinematic grade. "
      "Calm empty area in the middle of the frame for a caption. Scene: ")
SCENES0 = {"bedroom": "bedroom in the morning, window light on an unmade bed with a grey duvet and a charging cable on the bedside table",
          "road": "a quiet tree-lined suburban road at dusk seen from a parked car, a few parked cars, wet asphalt",
          "kitchen": "kitchen counter with a coffee mug, a fruit bowl and a dish towel in daylight from a side window"}
SCENES = {"bedroom": "bright bedroom in the morning, sunlight on white linen bedding, a small plant and a cup of tea on the bedside table",
          "window": "window sill with a ceramic mug of tea, a small green plant and a folded cream blanket, soft sunlight",
          "path": "quiet park path in autumn with low warm sun through the trees, fallen leaves, seen from walking height"}
MODELS_ALL = {"nb1": ("google/nano-banana", {"output_format": "jpeg"}),
          "nbpro": ("nano-banana-pro", {"resolution": "1K", "output_format": "jpg"}),
          "nb2": ("nano-banana-2", {"resolution": "1K", "output_format": "jpg"}),
          "gpt2": ("gpt-image-2-text-to-image", {"resolution": "1K"})}
MODELS = {k: v for k, v in MODELS_ALL.items() if k in os.environ.get("ONLY", "nb1,nb2,nbpro").split(",")}
def call(m, p, body=None):
    r = urllib.request.Request(BASE + p, data=json.dumps(body).encode() if body is not None else None, method=m,
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=60) as x: return json.loads(x.read())
def run(job):
    mk, sk, st = job; model, extra = MODELS[mk]; name = f"{mk}_{st}_{sk}"
    prompt = V3 + SCENES[sk]
    res = {"name": name, "model": model, "ok": False}
    for aspect in ("9:16", "2:3"):
        try:
            inp = {"prompt": prompt, "aspect_ratio": aspect, **extra}
            r = call("POST", "/api/v1/jobs/createTask", {"model": model, "input": inp})
            if r.get("code") != 200:
                res["err"] = f"{r.get('code')} {r.get('msg')}"
                if r.get("code") == 433: time.sleep(120)
                continue
            task = r["data"]["taskId"]; t0 = time.time()
            while time.time() - t0 < 300:
                time.sleep(5); d = call("GET", f"/api/v1/jobs/recordInfo?taskId={task}").get("data") or {}
                if d.get("state") == "success":
                    u = json.loads(d["resultJson"])["resultUrls"][0]
                    urllib.request.urlretrieve(u, f"assets/bakeoff2/{name}.img"); res.update(ok=True, credits=d.get("creditsConsumed"), aspect=aspect, task=task); return res
                if d.get("state") == "fail": res["err"] = str(d.get("failMsg")); break
            else: res["err"] = "timeout"
            if res.get("err") and res["err"] != "timeout": pass
        except Exception as e: res["err"] = str(e)[:200]
    return res
os.makedirs("assets/bakeoff2", exist_ok=True)
jobs = [(m, s, st) for m in MODELS for s in SCENES for st in ("v3",)]
with cf.ThreadPoolExecutor(max_workers=4) as ex: out = list(ex.map(run, jobs))
from PIL import Image, ImageDraw
for r in out:
    f = f"assets/bakeoff2/{r['name']}.img"
    if r["ok"]:
        try: Image.open(f).convert("RGB").save(f"assets/bakeoff2/{r['name']}.jpg", quality=85)
        except Exception as e: r["ok"] = False; r["err"] = "convert " + str(e)
    if os.path.exists(f): os.remove(f)
json.dump(out, open("assets/bakeoff2/report.json", "w"), indent=1)
for st in ("v3",):
    cols = []
    for m in MODELS:
        ims = []
        for s in SCENES:
            p = f"assets/bakeoff2/{m}_{st}_{s}.jpg"
            if os.path.exists(p): im = Image.open(p).convert("RGB"); im = im.resize((270, 480)); ims.append(im)
            else: ims.append(Image.new("RGB", (270, 480), "#444"))
        col = Image.new("RGB", (270 * 3 + 20, 520), "white"); d = ImageDraw.Draw(col); d.text((5, 3), f"{m} / {st}", fill="black")
        for i, im in enumerate(ims): col.paste(im, (i * 275, 30))
        cols.append(col)
    sheet = Image.new("RGB", (cols[0].width * 2 + 10, 520 * 2 + 10), "white")
    for i, c in enumerate(cols): sheet.paste(c, ((i % 2) * (c.width + 10), (i // 2) * 530))
    sheet.save(f"assets/bakeoff2/sheet_{st}.jpg", quality=82)
print(json.dumps([{k: v for k, v in r.items() if k in ("name", "ok", "credits", "err")} for r in out], indent=1))
