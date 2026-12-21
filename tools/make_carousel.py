#!/usr/bin/env python3
"""make_carousel - generate UGC-style photos via kie.ai and composite big centered text.

Spec JSON: {"style": "...", "slides": [{"text": "...", "prompt": "...", "icon": false}]}
Env: KIE_API_KEY (never printed).
"""
import argparse
import io
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageFont

BASE = "https://api.kie.ai"
W, H = 1080, 1920
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-Bold.ttf"
FONT_LOCAL = "/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf"
ICON_URLS = [
    "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource211/v4/10/73/35/1073351c-3a86-3b75-da56-3a4e0b0e963b/Placeholder.mill/400x400Icon.ApSiOS01-75.webp",
    "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource211/v4/10/73/35/1073351c-3a86-3b75-da56-3a4e0b0e963b/Placeholder.mill/200x200Icon.ApSiOS01-75.jpg",
]


def call(method, path, key, body=None):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def generate(key, prompt, timeout=300):
    body = {"model": "google/nano-banana", "input": {"prompt": prompt, "output_format": "png", "aspect_ratio": "9:16"}}
    r = call("POST", "/api/v1/jobs/createTask", key, body)
    if r.get("code") != 200:
        raise RuntimeError(f"createTask failed: {r.get('msg')}")
    task = r["data"]["taskId"]
    t0, wait = time.time(), 4
    while time.time() - t0 < timeout:
        time.sleep(wait)
        wait = min(wait + 1, 8)
        d = (call("GET", f"/api/v1/jobs/recordInfo?taskId={task}", key).get("data") or {})
        if d.get("state") == "success":
            url = json.loads(d["resultJson"])["resultUrls"][0]
            return url, urllib.request.urlopen(url, timeout=60).read()
        if d.get("state") == "fail":
            raise RuntimeError(f"generation failed: {d.get('failMsg')}")
    raise RuntimeError("timeout")


def get_font(size):
    path = FONT_LOCAL
    if not os.path.exists(path):
        path = "/tmp/Poppins-Bold.ttf"
        if not os.path.exists(path):
            urllib.request.urlretrieve(FONT_URL, path)
    return ImageFont.truetype(path, size)


def wrap(draw, text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if draw.textlength(t, font=font) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def composite(img, text, icon=None):
    img = img.convert("RGB").resize((W, H), Image.LANCZOS)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 90))
    img = Image.alpha_composite(img.convert("RGBA"), ov)
    d = ImageDraw.Draw(img)
    mx = int(W * 0.12)
    max_w, max_h = W - 2 * mx, int(H * 0.46)
    size = 120
    while size > 52:
        f = get_font(size)
        lines = wrap(d, text, f, max_w)
        lh = int(size * 1.22)
        if lh * len(lines) <= max_h:
            break
        size -= 4
    total = lh * len(lines)
    y = int(H * 0.5 - total / 2) - (60 if icon else 0)
    for ln in lines:
        w = d.textlength(ln, font=f)
        x = (W - w) / 2
        d.text((x + 3, y + 4), ln, font=f, fill=(0, 0, 0, 150))
        d.text((x, y), ln, font=f, fill=(255, 236, 244, 255))
        y += lh
    if icon is not None:
        s = 260
        ic = icon.convert("RGBA").resize((s, s), Image.LANCZOS)
        mask = Image.new("L", (s, s), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, s, s), radius=60, fill=255)
        img.paste(ic, ((W - s) // 2, y + 50), mask)
    return img.convert("RGB")


def load_icon():
    for u in ICON_URLS:
        try:
            return Image.open(io.BytesIO(urllib.request.urlopen(u, timeout=30).read()))
        except Exception:
            continue
    return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--spec", required=True)
    p.add_argument("--out", default="out")
    p.add_argument("--raw-dir")
    a = p.parse_args()
    spec = json.load(open(a.spec))
    os.makedirs(f"{a.out}/raw", exist_ok=True)
    os.makedirs(f"{a.out}/slides", exist_ok=True)
    slides = spec["slides"]

    raws = {}
    if a.raw_dir:
        for i in range(len(slides)):
            raws[i] = Image.open(f"{a.raw_dir}/s{i+1}.png")
    else:
        key = (os.environ.get("KIE_API_KEY") or "").strip()
        if not key:
            sys.exit("KIE_API_KEY is not set")
        prompts = [f"{spec['style']} {s['prompt']}" for s in slides]
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(generate, key, pr) for pr in prompts]
            for i, f in enumerate(futs):
                url, data = f.result()
                open(f"{a.out}/raw/s{i+1}.png", "wb").write(data)
                raws[i] = Image.open(io.BytesIO(data))
                print(f"slide {i+1} photo: {url}")

    icon = load_icon() if any(s.get("icon") for s in slides) else None
    print("icon loaded:", icon is not None)
    for i, s in enumerate(slides):
        out = composite(raws[i], s["text"], icon if s.get("icon") else None)
        out.save(f"{a.out}/slides/s{i+1}.png")
    print("done", len(slides))


if __name__ == "__main__":
    main()
