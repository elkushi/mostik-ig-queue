#!/usr/bin/env python3
"""Make a 6-second Story card video (1080x1920, Mostik Gzhel look) from a small JSON spec.
usage: story_card.py spec.json out.mp4
spec: {"kind": "quiz"|"word"|"teaser"|"poll", "level": "A2", "title": "...", "big": "...", "small": "...",
       "options": ["...", "..."], "footer": "Reply with A or B 👉"}
Russian with stress marks; no transliteration (VIDEO-RULES rule 3)."""
import sys, json, math, os, subprocess, shutil
from PIL import Image, ImageDraw, ImageFont
spec = json.load(open(sys.argv[1])); out = sys.argv[2]; FPS = 30; N = 6 * FPS
B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"; R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
f = lambda p, z: ImageFont.truetype(p, z)
BLUE, INK, PAPER, TINT = (31, 69, 192), (17, 26, 51), (245, 247, 252), (235, 240, 253)
def wrap(d, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= width: cur = t
        else: lines.append(cur); cur = w
    return lines + ([cur] if cur else [])
def ease(t): t = max(0, min(1, t)); return 1 - (1 - t) ** 3
tmp = out + ".d"; os.makedirs(tmp, exist_ok=True)
for i in range(N):
    t = i / FPS; im = Image.new("RGB", (1080, 1920), PAPER); d = ImageDraw.Draw(im)
    # living background: two slow brand circles
    for k, (cx, cy, r) in enumerate([(880, 420, 380), (180, 1560, 460)]):
        dx = 18 * math.sin(t * .8 + k); d.ellipse((cx - r + dx, cy - r, cx + r + dx, cy + r), fill=TINT)
    # level pill + title (enter 0.0–0.4 s)
    a = ease(t / .4); y0 = int(250 - 40 * (1 - a))
    d.rounded_rectangle((90, y0, 230, y0 + 76), 38, fill=BLUE); d.text((160, y0 + 38), spec.get("level", ""), font=f(B, 40), fill="white", anchor="mm")
    d.text((256, y0 + 38), spec.get("title", ""), font=f(B, 44), fill=INK, anchor="lm")
    # main card (pop 0.2–0.6 s)
    p = ease((t - .2) / .4); cw, ch = 900, 760; sc = .85 + .15 * p
    card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0)); cd = ImageDraw.Draw(card)
    cd.rounded_rectangle((0, 0, cw - 1, ch - 1), 56, fill=(255, 255, 255, 255), outline=BLUE + (255,), width=8)
    lines = wrap(cd, spec.get("big", ""), f(B, 92), cw - 120)
    yy = 120 if spec.get("options") else 200
    for ln in lines: cd.text((cw // 2, yy), ln, font=f(B, 92), fill=INK, anchor="mm"); yy += 112
    for ln in wrap(cd, spec.get("small", ""), f(R, 46), cw - 140): cd.text((cw // 2, yy + 10), ln, font=f(R, 46), fill=BLUE, anchor="mm"); yy += 60
    for j, opt in enumerate(spec.get("options", [])):  # options slide in one by one
        q = ease((t - .7 - .25 * j) / .35); oy = yy + 70 + j * 150
        if q > 0:
            cd.rounded_rectangle((70, oy, cw - 70, oy + 120), 30, fill=(235, 240, 253, int(255 * q)), outline=BLUE + (int(255 * q),), width=4)
            cd.text((130, oy + 60), f"{'ABCD'[j]}", font=f(B, 52), fill=BLUE + (int(255 * q),), anchor="mm")
            cd.text((190, oy + 60), opt, font=f(B, 50), fill=INK + (int(255 * q),), anchor="lm")
    card = card.resize((int(cw * sc), int(ch * sc))); im.paste(card, ((1080 - card.width) // 2, 560 + (ch - card.height) // 2), card)
    # footer prompt (in at 1.4 s, gentle pulse)
    if t > 1.4:
        pu = 1 + .03 * math.sin((t - 1.4) * 5)
        fz = int(46 * pu); ft = "".join(ch for ch in spec.get("footer", "") if ord(ch) < 0x2190 or 0x0400 <= ord(ch) <= 0x04FF or ch in "→·…")  # no emoji glyphs in the font
        for k, ln in enumerate(wrap(d, ft, f(B, 46), 900)): d.text((540, 1440 + k * 62), ln, font=f(B, fz), fill=BLUE, anchor="mm")
    d.text((540, 1720), "@mostik", font=f(B, 36), fill=(93, 105, 133), anchor="mm")
    im.save(f"{tmp}/{i:04d}.png")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", f"{tmp}/%04d.png", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", out], check=True)
shutil.rmtree(tmp); print("ok", out)
