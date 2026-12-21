#!/usr/bin/env python3
"""build_post.py spec.json outdir  -> Slide 1..N.png (1080x1920, TikTok safe zone).
spec: {"bgs":[paths/urls: cover, item1..itemK, app], "hook":"...", "items":[["1. Title","(sub)"],...],
       "app":{"sub":"(...)","bullets":["..",".."],"cta":"Search ..."}}"""
import sys, json, os, io, urllib.request
from PIL import Image, ImageDraw, ImageFont, ImageFilter
W, H = 1080, 1920; Y = (246, 234, 162); WH = (255, 255, 255); CX = 490
FU = "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf"
R = "https://raw.githubusercontent.com/yulia-rov/quiver-creator-agent/main/"
def get(p):
    if p.startswith("http"): return Image.open(io.BytesIO(urllib.request.urlopen(p, timeout=60).read()))
    return Image.open(p)
def font(s, w):
    for p in ("/usr/share/fonts/truetype/google-fonts/ofl/montserrat/Montserrat[wght].ttf", "/tmp/Montserrat.ttf"):
        if os.path.exists(p): break
    else: urllib.request.urlretrieve(FU, "/tmp/Montserrat.ttf"); p = "/tmp/Montserrat.ttf"
    f = ImageFont.truetype(p, s)
    try: f.set_variation_by_axes([w])
    except Exception: pass
    return f
def wrap(d, t, f, mw):
    L, c = [], ""
    for w in t.split():
        x = (c + " " + w).strip()
        if d.textlength(x, font=f) <= mw: c = x
        else: L.append(c); c = w
    return L + [c]
def grad(img, y0, y1, a):
    g = Image.new("L", (1, H), 0)
    for y in range(max(0, y0), min(H, y1)):
        t = 1 - abs((y - (y0 + y1) / 2) / ((y1 - y0) / 2)); g.putpixel((0, y), int(a * min(1, t * 1.6)))
    b = Image.new("RGBA", (W, H), (0, 0, 0, 255)); b.putalpha(g.resize((W, H)))
    return Image.alpha_composite(img, b)
def lines(img, L, f, y, fill, lh, cx=CX):
    d = ImageDraw.Draw(img)
    for ln in L:
        x = cx - d.textlength(ln, font=f) / 2
        d.text((x + 2, y + 3), ln, font=f, fill=(0, 0, 0, 70)); d.text((x, y), ln, font=f, fill=fill + (255,)); y += lh
    return y
def tile(ic, size, rot=-7, bd=9):
    K = 4; S = size * K; ic = ic.convert("RGBA").resize((S, S), Image.LANCZOS); a = ic.getchannel("A")
    if a.getextrema()[0] == 255:
        a = Image.new("L", (S, S), 0); ImageDraw.Draw(a).rounded_rectangle((0, 0, S - 1, S - 1), radius=int(S * .22), fill=255); ic.putalpha(a)
    p = bd * K; c = Image.new("RGBA", (S + 2 * p, S + 2 * p), (0, 0, 0, 0)); bg = Image.new("L", c.size, 0); bg.paste(a, (p, p))
    bg = bg.filter(ImageFilter.GaussianBlur(p * .9)).point(lambda v: 255 if v > 24 else 0).filter(ImageFilter.GaussianBlur(1.5))
    c.paste((255, 255, 255, 255), (0, 0), bg); c.alpha_composite(ic, (p, p)); c = c.rotate(rot, expand=True, resample=Image.BICUBIC)
    return c.resize((c.width // K, c.height // K), Image.LANCZOS)
def base(p): return get(p).convert("RGB").resize((W, H), Image.LANCZOS).convert("RGBA")
def main(spec, out):
    os.makedirs(out, exist_ok=True); B = spec["bgs"]; n = 0
    img = grad(base(B[0]), 500, 1500, 150); d = ImageDraw.Draw(img); f = font(100, 750)
    L = wrap(d, spec["hook"], f, 820); y = 960 - len(L) * 55; lines(img, L, f, y, Y, 112)
    n += 1; img.convert("RGB").save(f"{out}/Slide {n}.png")
    for i, (t, b) in enumerate(spec["items"]):
        img = grad(base(B[i + 1]), 220, 1250, 120); d = ImageDraw.Draw(img); ft, fb = font(88, 600), font(50, 500)
        y = lines(img, wrap(d, t, ft, 820), ft, 380, Y, 98) + 30; lines(img, wrap(d, b, fb, 780), fb, y, WH, 64, CX - 10)
        n += 1; img.convert("RGB").save(f"{out}/Slide {n}.png")
    a = spec["app"]; img = grad(base(B[-1]), 300, 1400, 170); d = ImageDraw.Draw(img)
    try: t = tile(get(R + "assets/icon.png"), 170)
    except Exception: t = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    img.alpha_composite(t, (CX - t.width // 2, 370)); y = 370 + (t.width if t.width > 1 else 0) + 6
    f1 = font(80, 650); y = lines(img, wrap(d, spec.get("app_title", "#5 is why I started"), f1, 820), f1, y, Y, 90) + 8
    fs = font(40, 500); y = lines(img, wrap(d, a["sub"], fs, 800), fs, y, WH, 52, CX - 10) + 26
    y = lines(img, ["Quiver"], font(100, 800), y - 6, Y, 106); y = lines(img, ["Pelvic Floor Exercises app"], font(50, 650), y + 10, Y, 62) + 14
    fb = font(46, 600); bw = max(d.textlength(x, font=fb) for x in a["bullets"]) + 62; x0 = CX - bw / 2
    for x in a["bullets"]:
        dd = ImageDraw.Draw(img); cx, cy = x0 + 18, y + 29
        dd.ellipse((cx - 18, cy - 18, cx + 18, cy + 18), fill=Y + (255,)); dd.line((cx - 8, cy, cx - 3, cy + 6, cx + 9, cy - 7), fill=(40, 30, 10, 255), width=5, joint="curve")
        dd.text((x0 + 62, y), x, font=fb, fill=(255, 255, 255, 255)); y += 60
    d = ImageDraw.Draw(img); fc = font(36, 650); L = wrap(d, a["cta"], fc, 700); y += 24; ph = len(L) * 46 + 40
    d.rounded_rectangle((CX - 380, y, CX + 380, y + ph), radius=42, fill=(255, 255, 255, 255)); yy = y + 20
    for ln in L: d.text((CX - d.textlength(ln, font=fc) / 2, yy), ln, font=fc, fill=(20, 20, 20, 255)); yy += 46
    assert y + ph <= 1380, "app slide too long"; n += 1; img.convert("RGB").save(f"{out}/Slide {n}.png"); print("slides:", n)
if __name__ == "__main__": main(json.load(open(sys.argv[1])), sys.argv[2])
