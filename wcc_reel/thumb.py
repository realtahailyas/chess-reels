#!/usr/bin/env python3
"""Facebook cover / thumbnail for a game reel (1080x1920, centre-safe for 4:5 and 1:1).

python3 thumb.py CONFIG OUT.jpg

Config "thumb": {"kind": "clock", "clock": "0:42", "clock_label": "GUKESH'S CLOCK", "line1": "...AND HE",
                 "line2": "*STILL WON!*"}  or  {"kind": "score", "line1": ..., "line2": ...}
"""
import sys
from pathlib import Path

CFG_ARG, OUT = sys.argv[1], sys.argv[2]
sys.argv = ["reel.py", CFG_ARG, "--timeline"]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import reel as R  # noqa: E402
import match as M  # noqa: E402
from reel import (W, H, Image, ImageDraw, ImageFilter, ImageEnhance, np, paste, text_img, rich_line, pill,
                  wordmark, GOLD, YELLOW, WHITE)  # noqa: E402

T = R.CFG.get("thumb", {})
PY0, PY1 = 236, 946          # photo band
SPLIT_TOP, SPLIT_BOT = 600, 470

# right = winner (warm, bright), left = loser (cool, muted); a draw keeps the score order
if R.WINNER:
    RIGHT, LEFT = R.WINNER, M.other(R.WINNER)
else:
    LEFT, RIGHT = M.SCORE_ORDER


def panel(key, size, sat, bright, contrast, tint):
    x0, y0, x1 = M.PLAYERS[key]["thumb_box"]
    w = x1 - x0
    img = R.PHOTOS[key]
    c = img.crop((x0, y0, x1, y0 + int(w * size[1] / 640))).resize(size, Image.LANCZOS)
    c = ImageEnhance.Color(c).enhance(sat)
    c = ImageEnhance.Contrast(c).enhance(contrast)
    c = ImageEnhance.Brightness(c).enhance(bright)
    a = np.asarray(c).astype(np.float32) * np.array(tint)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


# background: near-black with a red glow behind the centre box and a warm glow on the right
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
bg = np.zeros((H, W, 3), np.float32) + np.array([8, 8, 11], np.float32)
glow_col = np.array([120, 10, 14], np.float32) if T.get("kind") == "clock" else np.array([110, 72, 6], np.float32)
g = np.exp(-(((xx - W / 2) / 520) ** 2 + ((yy - 1080) / 300) ** 2))
bg += g[..., None] * glow_col
g2 = np.exp(-(((xx - W) / 600) ** 2 + ((yy - 600) / 600) ** 2))
bg += g2[..., None] * np.array([40, 26, 4], np.float32)
fr = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), "RGB")

ph = PY1 - PY0
if R.WINNER:
    left = panel(LEFT, (640, ph), 0.55, 0.78, 1.08, (0.92, 0.98, 1.08))
    right = panel(RIGHT, (640, ph), 1.05, 1.05, 1.15, (1.08, 1.0, 0.86))
else:
    left = panel(LEFT, (640, ph), 0.9, 0.95, 1.1, (1.0, 1.0, 1.0))
    right = panel(RIGHT, (640, ph), 0.9, 0.95, 1.1, (1.0, 1.0, 1.0))
band = Image.new("RGB", (W, ph), (0, 0, 0))
band.paste(right, (W - 640 + 40, 0))
mask = Image.new("L", (W, ph), 0)
ImageDraw.Draw(mask).polygon([(0, 0), (SPLIT_TOP, 0), (SPLIT_BOT, ph), (0, ph)], fill=255)
left_full = Image.new("RGB", (W, ph), (0, 0, 0))
left_full.paste(left, (-60, 0))
band.paste(left_full, (0, 0), mask)
# fade top and bottom of the photo band into the background
fade = R.vertical_gradient(W, ph, [(0, 0), (0.12, 255), (0.70, 255), (1, 0)])
fr.paste(band, (0, PY0), fade)
d = ImageDraw.Draw(fr)
# gold diagonal with glow
glow = Image.new("L", (W, H), 0)
ImageDraw.Draw(glow).line((SPLIT_TOP, PY0 + 40, SPLIT_BOT, PY1 - 60), fill=255, width=26)
glow = glow.filter(ImageFilter.GaussianBlur(14))
fr.paste(GOLD, (0, 0), glow.point(lambda v: int(v * 0.7)))
d.line((SPLIT_TOP, PY0 + 40, SPLIT_BOT, PY1 - 60), fill=GOLD, width=9)

# names on the panels
if R.WINNER:
    paste(fr, text_img(M.PLAYERS[LEFT]["name"], "anton", 74, (215, 220, 228), shadow=8), 250, PY1 - 150)
    paste(fr, text_img(M.PLAYERS[RIGHT]["name"], "anton", 96, YELLOW, shadow=8), 815, PY1 - 160)
else:
    paste(fr, text_img(M.PLAYERS[LEFT]["name"], "anton", 86, WHITE, shadow=8), 250, PY1 - 155)
    paste(fr, text_img(M.PLAYERS[RIGHT]["name"], "anton", 86, WHITE, shadow=8), 815, PY1 - 155)

# VS badge on the split
badge = Image.new("RGBA", (150, 150), (0, 0, 0, 0))
bd = ImageDraw.Draw(badge)
bd.ellipse((0, 0, 149, 149), fill=(10, 10, 14, 255))
bd.ellipse((7, 7, 142, 142), fill=GOLD + (255,))
vs = text_img("VS", "anton", 74, (14, 14, 18))
badge.alpha_composite(vs, ((150 - vs.width) // 2, (150 - vs.height) // 2))
paste(fr, badge, (SPLIT_TOP + SPLIT_BOT) / 2 + 8, PY0 + ph * 0.42)

# top tag
paste(fr, R.fit_text(f"{M.EVENT} · {R.GAME_LABEL}", "m900", 38, GOLD, 1020), W / 2, 182)

# the centre box: a red chess clock, or the match score
CY = 1080
bw, bh = 640, 250
if T.get("kind") == "clock":
    box_fill, box_glow, digits_col, s_, label = (214, 28, 40), (255, 40, 50), (255, 255, 255), T["clock"], T["clock_label"]
elif T.get("box"):  # event mode: e.g. "9/10" with "CARLSEN'S SCORE"
    s_ = T["box"]
    box_fill, box_glow, digits_col, label = GOLD, (255, 200, 60), (16, 16, 18), T.get("label", "")
else:
    a_, b_ = M.SCORE_ORDER
    s_ = f"{M.fmt_pts(R.SCORE_AFTER[a_])}–{M.fmt_pts(R.SCORE_AFTER[b_])}"
    box_fill, box_glow, digits_col, label = GOLD, (255, 200, 60), (16, 16, 18), T.get("label", "MATCH SCORE")
glowc = Image.new("L", (W, H), 0)
ImageDraw.Draw(glowc).rounded_rectangle((W / 2 - bw / 2 - 10, CY - bh / 2 - 10, W / 2 + bw / 2 + 10, CY + bh / 2 + 10),
                                        40, fill=255)
glowc = glowc.filter(ImageFilter.GaussianBlur(36))
fr.paste(box_glow, (0, 0), glowc.point(lambda v: int(v * 0.85)))
d = ImageDraw.Draw(fr)
d.rounded_rectangle((W / 2 - bw / 2, CY - bh / 2, W / 2 + bw / 2, CY + bh / 2), 36, fill=box_fill,
                    outline=(255, 255, 255), width=8)
if T.get("kind") == "clock":
    # fixed-width digits like the in-video clock
    f = R.font("m900", 200)
    widths = [118 if c.isdigit() else 58 for c in s_]
    x = W / 2 - sum(widths) / 2
    for c, cw in zip(s_, widths):
        l, t, r, b = f.getbbox(c)
        d.text((x + (cw - (r - l)) / 2 - l, CY - (b + t) / 2 - 4), c, font=f, fill=digits_col)
        x += cw
else:
    # score like 7½–5½: proportional, shrunk to fit the box
    s_ = s_.replace("–", " – ")
    fsize = 190
    while True:
        f = R.font("anton", fsize)
        l, t, r, b = f.getbbox(s_)
        if r - l <= bw - 70 or fsize < 80:
            break
        fsize -= 6
    d.text((W / 2 - (r - l) / 2 - l, CY - (b + t) / 2 - 2), s_, font=f, fill=digits_col)
paste(fr, pill(label, "m900", 30, (16, 16, 18), (255, 255, 255, 255), padx=22, pady=12), W / 2, CY - bh / 2 - 4)

# headline (each line shrunk until it fits the width)


def fitted(text, size, maxw=1020):
    while True:
        img = rich_line(text, "anton", size, WHITE, YELLOW, shadow=10)
        if img.width <= maxw or size <= 60:
            return img
        size -= 4


paste(fr, fitted(T.get("line1", ""), 112), W / 2, 1262)
paste(fr, fitted(T.get("line2", ""), T.get("line2_size", 168)), W / 2, 1404)

# score + brand
st = R.STATE
if st["kind"] == "event":
    tail = R.EVC.get("pill", "")
elif st["kind"] == "champion":
    tail = "MATCH OVER"
elif st["kind"] == "tiebreak":
    tail = "TIEBREAKS NEXT"
else:
    tail = "1 GAME LEFT" if st["games_left"] == 1 else f"{st['games_left']} GAMES LEFT"
score = R.score_line(R.SCORE_AFTER).replace("  ", " ")
paste(fr, pill(f"{score}  ·  {tail}" if tail else score, "m900", 34, WHITE, (16, 16, 22, 255), padx=30, pady=18, outline=GOLD),
      W / 2, 1566)
paste(fr, wordmark(240, 0.85), W / 2, 1692)

fr.save(OUT, quality=93)
# crop previews (what the feed may show)
prev = Image.new("RGB", (360 + 300 + 300 + 40, 640), (40, 40, 40))
prev.paste(fr.resize((360, 640)), (0, 0))
c45 = fr.crop((0, (H - 1350) // 2, W, (H + 1350) // 2)).resize((300, 375))
c11 = fr.crop((0, (H - 1080) // 2, W, (H + 1080) // 2)).resize((300, 300))
prev.paste(c45, (380, 0))
prev.paste(c11, (700, 0))
prev.save(str(Path(OUT).with_suffix("")) + "_crops.png")
print("saved", OUT)
