#!/usr/bin/env python3
"""make_carousel v2 - UGC-style photos (kie.ai) + TikTok-like text layouts.

Spec JSON: {"style": "...", "slides": [{"layout": "hook|item|app", "prompt": "...", ...}]}
 hook: text, color            item: title, body, sticker(bool)         app: name, desc
Env: KIE_API_KEY. Prints tiny preview thumbnails (base64) to the log for visual checks.
"""
import argparse
import base64
import io
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageFont, ImageFilter

BASE = "https://api.kie.ai"
W, H = 1080, 1920
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf"
FONT_LOCAL = "/usr/share/fonts/truetype/google-fonts/ofl/montserrat/Montserrat[wght].ttf"
ICON_URLS = [
    "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource211/v4/10/73/35/1073351c-3a86-3b75-da56-3a4e0b0e963b/Placeholder.mill/400x400Icon.ApSiOS01-75.webp",
    "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource211/v4/10/73/35/1073351c-3a86-3b75-da56-3a4e0b0e963b/Placeholder.mill/200x200Icon.ApSiOS01-75.jpg",
]
YELLOW, LILAC, WHITE = (246, 234, 162), (244, 194, 244), (255, 255, 255)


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


def font(size, weight):
    path = FONT_LOCAL
    if not os.path.exists(path):
        path = "/tmp/Montserrat.ttf"
        if not os.path.exists(path):
            urllib.request.urlretrieve(FONT_URL, path)
    f = ImageFont.truetype(path, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def wrap(d, text, f, max_w):
    lines, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if d.textlength(t, font=f) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def draw_lines(img, lines, f, y, fill, lh, shadow=70):
    d = ImageDraw.Draw(img)
    for ln in lines:
        x = (W - d.textlength(ln, font=f)) / 2
        if shadow:
            d.text((x + 2, y + 3), ln, font=f, fill=(0, 0, 0, shadow))
        d.text((x, y), ln, font=f, fill=fill + (255,))
        y += lh
    return y


def soft_top_gradient(img, y0, y1, alpha):
    g = Image.new("L", (1, H), 0)
    for y in range(H):
        if y0 <= y <= y1:
            t = 1 - abs((y - (y0 + y1) / 2) / ((y1 - y0) / 2))
            g.putpixel((0, y), int(alpha * min(1, t * 1.6)))
    g = g.resize((W, H))
    black = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    black.putalpha(g)
    return Image.alpha_composite(img, black)


def icon_tile(icon, size, rotate=0, border=0):
    s = size
    ic = icon.convert("RGBA").resize((s, s), Image.LANCZOS)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, s, s), radius=int(s * 0.22), fill=255)
    tile = Image.new("RGBA", (s + 2 * border, s + 2 * border), (0, 0, 0, 0))
    if border:
        bm = Image.new("L", tile.size, 0)
        ImageDraw.Draw(bm).rounded_rectangle((0, 0, tile.width, tile.height), radius=int(s * 0.26), fill=255)
        tile.paste((255, 255, 255, 255), (0, 0), bm)
    tile.paste(ic, (border, border), mask)
    if rotate:
        tile = tile.rotate(rotate, expand=True, resample=Image.BICUBIC)
    return tile


def compose(raw, s, icon):
    img = raw.convert("RGB").resize((W, H), Image.LANCZOS).convert("RGBA")
    lay = s["layout"]
    mx = int(W * 0.10)
    if lay == "hook":
        col = {"yellow": YELLOW, "lilac": LILAC}.get(s.get("color", "yellow"), YELLOW)
        d = ImageDraw.Draw(img)
        size = 116
        while size > int(s.get("min_size", 60)):
            f = font(size, int(s.get("weight", 600)))
            lines = wrap(d, s["text"], f, W - 2 * mx)
            if len(lines) <= int(s.get("max_lines", 4)):
                break
            size -= 4
        lh = int(size * 1.18)
        y = int(H * float(s.get("y", 0.40)) - lh * len(lines) / 2)
        img = soft_top_gradient(img, int(H * 0.2), int(H * 0.6), 55)
        draw_lines(img, lines, f, y, col, lh)
    elif lay == "item":
        d = ImageDraw.Draw(img)
        ft, fb = font(76, 650), font(46, 500)
        tl = wrap(d, s["title"], ft, W - 2 * mx)
        bl = wrap(d, s["body"], fb, W - 2 * mx)
        y0 = int(H * 0.17)
        img = soft_top_gradient(img, y0 - 80, y0 + 760, 70)
        y = draw_lines(img, tl, ft, y0, WHITE, 92)
        y += 28
        bstart = y
        y = draw_lines(img, bl, fb, y, WHITE, 62, shadow=60)
        if s.get("sticker") and icon is not None:
            tile = icon_tile(icon, 150, rotate=6, border=8)
            img.alpha_composite(tile, (W - mx - tile.width, y + 36))
    elif lay == "plaque":
        d = ImageDraw.Draw(img)
        ft, fb = font(66, 700), font(46, 600)
        tl = wrap(d, s["title"], ft, W - 2 * mx - 60)
        y = int(H * float(s.get("y", 0.34)))
        if s.get("icon") and icon is not None:
            isz = int(W * 0.2)
            img.alpha_composite(icon_tile(icon, isz), ((W - isz) // 2, int(H * 0.12)))
        lh, pad = 96, 26
        for ln in tl:
            tw = d.textlength(ln, font=ft)
            x0 = (W - tw) / 2 - pad
            d.rounded_rectangle((x0, y, x0 + tw + 2 * pad, y + lh), radius=22, fill=(255, 255, 255, 255))
            d.text(((W - tw) / 2, y + 8), ln, font=ft, fill=(0, 0, 0, 255))
            y += lh - 8
        y += 60
        for para in s["body"].split("|"):
            y = draw_lines(img, wrap(d, para, fb, W - 2 * mx), fb, y, WHITE, 62, shadow=60)
            y += 10
    elif lay == "app":
        d = ImageDraw.Draw(img)
        size = int(W * 0.18)
        if icon is not None:
            tile = icon_tile(icon, size)
            img.alpha_composite(tile, ((W - size) // 2, int(H * 0.09)))
        fn, fd = font(40, 600), font(44, 500)
        img = soft_top_gradient(img, int(H * 0.05), int(H * 0.25), 40)
        draw_lines(img, [s["name"]], fn, int(H * 0.09) + size + 22, WHITE, 52)
        dl = wrap(ImageDraw.Draw(img), s["desc"], fd, W - 2 * mx)
        img = soft_top_gradient(img, int(H * 0.66), int(H * 0.95), 90)
        draw_lines(img, dl, fd, int(H * 0.76), WHITE, 60, shadow=60)
    return img.convert("RGB")


def load_icon():
    for u in ICON_URLS:
        try:
            return Image.open(io.BytesIO(urllib.request.urlopen(u, timeout=30).read()))
        except Exception:
            continue
    return None


def thumb_log(i, im):
    t = im.resize((270, 480), Image.LANCZOS)
    b = io.BytesIO()
    t.save(b, "JPEG", quality=50)
    s = base64.b64encode(b.getvalue()).decode()
    for k in range(0, len(s), 3000):
        print(f"THUMB{i}:{k // 3000}:{s[k:k + 3000]}")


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
                print(f"slide {i+1} photo ok")
    icon = load_icon() if any(s["layout"] == "app" or s.get("sticker") for s in slides) else None
    print("icon loaded:", icon is not None)
    for i, s in enumerate(slides):
        out = compose(raws[i], s, icon)
        out.save(f"{a.out}/slides/s{i+1}.png")
        thumb_log(i + 1, out)
    print("done", len(slides))


if __name__ == "__main__":
    main()
