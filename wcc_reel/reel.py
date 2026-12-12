#!/usr/bin/env python3
"""WCC 2026 game reel (Gukesh vs Sindarov). 1080x1920, 30 fps.

The game is described by a config JSON (see story.py, games/game11.json):

python3 reel.py CONFIG [--timeline | --preview t1,t2,... | --chunk i n]
"""
import json
import math
import os
import random
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import chess
import chess.pgn
import chess.svg
import cairosvg
import io
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance, ImageOps

import match as M

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
BRAND = ROOT.parent / "assets/brand"
W, H, FPS = 1080, 1920, 30

_ARGS = [a for a in sys.argv[1:]]
if not _ARGS or _ARGS[0].startswith("--"):
    sys.exit("usage: reel.py CONFIG [--timeline | --preview t1,t2 | --chunk i n]")
CFG_PATH = Path(_ARGS.pop(0)).resolve()
CFG = json.load(open(CFG_PATH))
M.use_pair(CFG["white"], CFG["black"], CFG.get("players"))
WORK = CFG_PATH.parent
OUT_DIR = WORK / "render"

# ---------------------------------------------------------------- fonts
FONTS = {
    "anton": ASSETS / "fonts/Anton.ttf",
    "m900": ASSETS / "fonts/Montserrat-900.ttf",
    "m800": ASSETS / "fonts/Montserrat-800.ttf",
    "m400": ASSETS / "fonts/Montserrat-400.ttf",
}


@lru_cache(maxsize=256)
def font(name, size):
    return ImageFont.truetype(str(FONTS[name]), size)


WHITE = (238, 238, 240)
GREY = (150, 153, 163)
DIM = (95, 98, 108)
GOLD = (247, 194, 56)
YELLOW = (255, 214, 10)
RED = (232, 62, 70)
TEAL = (0, 168, 190)
ORANGE = (255, 140, 30)
BG = (9, 10, 14)


# ---------------------------------------------------------------- easing
def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_back(x, k=1.9):
    x = clamp(x)
    c3 = k + 1
    return 1 + c3 * (x - 1) ** 3 + k * (x - 1) ** 2


def pop_scale(age, dur=0.28, start=1.45):
    """Scale for a 'punch-in' text pop: big -> overshoot -> 1."""
    if age >= dur:
        return 1.0
    x = age / dur
    return start + (1.0 - start) * ease_back(x, 1.4)


# ---------------------------------------------------------------- text
@lru_cache(maxsize=2048)
def text_img(text, fname, size, fill=WHITE, stroke=0, stroke_fill=(0, 0, 0), shadow=0, spacing=0):
    f = font(fname, size)
    if spacing:
        # letter-spaced: draw char by char
        widths = [f.getbbox(c)[2] - f.getbbox(c)[0] if c != " " else size * 0.3 for c in text]
        adv = [f.getlength(c) for c in text]
        tw = int(sum(adv) + spacing * (len(text) - 1)) + 2 * stroke + 4
        asc, desc = f.getmetrics()
        th = asc + desc + 2 * stroke + 4
        img = Image.new("RGBA", (tw + shadow * 2, th + shadow * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        x = stroke + 2
        for c, a in zip(text, adv):
            d.text((x, stroke + 2), c, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
            x += a + spacing
        return img
    l, t, r, b = f.getbbox(text, stroke_width=stroke)
    pad = 6 + shadow * 2
    img = Image.new("RGBA", (r - l + pad * 2, b - t + pad * 2), (0, 0, 0, 0))
    if shadow:
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((pad - l, pad - t + shadow // 2), text, font=f, fill=(0, 0, 0, 200),
                                stroke_width=stroke, stroke_fill=(0, 0, 0, 200))
        sh = sh.filter(ImageFilter.GaussianBlur(shadow))
        img = Image.alpha_composite(img, sh)
    ImageDraw.Draw(img).text((pad - l, pad - t), text, font=f, fill=fill,
                             stroke_width=stroke, stroke_fill=stroke_fill)
    return img


@lru_cache(maxsize=512)
def rich_line(text, fname, size, base=WHITE, accent=YELLOW, stroke=0, shadow=0):
    """'WORD *ACCENT* WORD' -> one RGBA line, accent words in `accent`."""
    parts = text.split("*")
    imgs = []
    for i, p in enumerate(parts):
        if not p:
            continue
        imgs.append(text_img(p, fname, size, accent if i % 2 else base, stroke, (0, 0, 0), shadow))
    f = font(fname, size)
    asc, desc = f.getmetrics()
    pad = 6 + shadow * 2
    h = max(i.height for i in imgs)
    w = sum(i.width - 2 * pad for i in imgs) + 2 * pad
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x = 0
    for i in imgs:
        out.alpha_composite(i, (x, 0))
        x += i.width - 2 * pad
    return out


def paste(frame, img, cx, cy, alpha=1.0, scale=1.0, anchor="c"):
    """Alpha-composite an RGBA img onto RGB frame centered at (cx, cy)."""
    if img is None or alpha <= 0.01:
        return
    if abs(scale - 1.0) > 0.003:
        nw, nh = max(1, int(img.width * scale)), max(1, int(img.height * scale))
        img = img.resize((nw, nh), Image.BILINEAR)
    if alpha < 0.999:
        a = img.getchannel("A").point(lambda v: int(v * alpha))
        img = img.copy()
        img.putalpha(a)
    if anchor == "c":
        x, y = int(cx - img.width / 2), int(cy - img.height / 2)
    elif anchor == "l":
        x, y = int(cx), int(cy - img.height / 2)
    elif anchor == "r":
        x, y = int(cx - img.width), int(cy - img.height / 2)
    else:
        x, y = int(cx), int(cy)
    frame.paste(img, (x, y), img)


def rounded_rect(size, radius, fill, outline=None, width=0):
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius, fill=fill,
                                          outline=outline, width=width)
    return img


@lru_cache(maxsize=64)
def pill(text, fname, size, fg, bg, padx=26, pady=12, outline=None, radius=None):
    t = text_img(text, fname, size, fg)
    w, h = t.width + padx * 2 - 12, t.height + pady * 2 - 12
    p = rounded_rect((w, h), radius if radius is not None else h // 2, bg, outline, 3 if outline else 0)
    p.alpha_composite(t, ((w - t.width) // 2, (h - t.height) // 2))
    return p


def fit_text(text, fname, size, fill, max_w, shadow=0):
    """text_img shrunk until it fits max_w."""
    while True:
        img = text_img(text, fname, size, fill, shadow=shadow)
        if img.width <= max_w or size <= 40:
            return img
        size = int(size * 0.92)


# ---------------------------------------------------------------- photos
def placeholder_photo(k):
    """No free photo yet: a dark studio card. Left half: the player's initials (avatars, thumbnail);
    right half: a big king in the player's colour (full-screen cards). Focus fields point at each half."""
    w_, h_ = 2400, 1500
    hue = [(0, 110, 130), (150, 80, 20)][M.PAIR.index(k) % 2] if k in M.PAIR else (60, 60, 80)
    ys = np.linspace(0, 1, h_)[:, None, None]
    xs = np.linspace(-1, 1, w_ // 2)[None, :, None]
    glow = np.clip(1 - np.sqrt(xs ** 2 * 0.8 + (ys - 0.42) ** 2 * 2.2), 0, 1)
    half = np.array(BG, np.float32) + np.array(hue, np.float32) * glow * 0.9
    arr = np.concatenate([half, half], axis=1)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(img)
    for i in range(16):  # faint chessboard floor
        for j in range(3):
            if (i + j) % 2 == 0:
                d.rectangle((i * 150, 1050 + j * 150, i * 150 + 149, 1050 + j * 150 + 149), fill=(24, 26, 34))
    nm = M.PLAYERS[k]["name"]
    ini = "".join(w[0] for w in nm.replace("-", " ").split()[:2]) if " " in nm else nm[:2]
    t = text_img(ini, "anton", 520, (236, 236, 240), shadow=14)
    img.paste(t, (600 - t.width // 2, 620 - t.height // 2), t)
    white = k == CFG.get("white")
    svg = chess.svg.piece(chess.Piece(chess.KING, white), size=680)
    king = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=680,
                                                  output_height=680))).convert("RGBA")
    sh = Image.new("RGBA", king.size, (0, 0, 0, 0))
    sh.putalpha(king.getchannel("A").filter(ImageFilter.GaussianBlur(30)))
    img.paste((0, 0, 0), (1800 - 340 + 20, 470 - 340 + 30), sh.getchannel("A"))
    img.paste(king, (1800 - 340, 470 - 340), king)
    return img


def load_photo(k):
    pl = M.PLAYERS[k]
    f = ASSETS / "photos" / pl["photo"] if pl.get("photo") else None
    if f is not None and f.exists():
        img = Image.open(f).convert("RGB")
    else:
        pl["photo"] = None  # no photo -> no credit line for it
        img = placeholder_photo(k)
        pl.update(face=(600, 620), avatar=(600, 620, 760), big_focus=(1800, 600), thumb_box=(150, 150, 1050))
    # focus points not given: face in the upper middle
    w_, h_ = img.size
    pl.setdefault("face", (w_ // 2, int(h_ * 0.36)))
    pl.setdefault("avatar", (w_ // 2, int(h_ * 0.36), int(min(w_, h_) * 0.55)))
    pl.setdefault("big_focus", (w_ // 2, int(h_ * 0.42)))
    pl.setdefault("thumb_box", (int(w_ * 0.12), int(h_ * 0.08), int(w_ * 0.88)))
    return img


PHOTOS = {k: load_photo(k) for k in M.PAIR}


def cover(img, w, h, fx, fy):
    """Cover-fit img into w x h keeping the focus point (fx, fy) in frame."""
    s = max(w / img.width, h / img.height)
    big = img.resize((int(img.width * s + 0.5), int(img.height * s + 0.5)), Image.LANCZOS)
    x = clamp(fx * s - w / 2, 0, big.width - w)
    y = clamp(fy * s - h / 2, 0, big.height - h)
    return big.crop((int(x), int(y), int(x) + w, int(y) + h))


def grade(img, contrast=1.12, color=0.85, bright=0.92):
    img = ImageEnhance.Contrast(img).enhance(contrast)
    img = ImageEnhance.Color(img).enhance(color)
    return ImageEnhance.Brightness(img).enhance(bright)


def vertical_gradient(w, h, stops):
    """stops: list of (pos 0..1, alpha 0..255) -> L mask."""
    ys = np.linspace(0, 1, h)
    ps = [s[0] for s in stops]
    vs = [s[1] for s in stops]
    col = np.interp(ys, ps, vs).astype(np.uint8)
    return Image.fromarray(np.repeat(col[:, None], w, axis=1), "L")


def avatar(img, fx, fy, crop, size, ring=(238, 238, 240), ring_w=5):
    half = crop / 2
    c = img.crop((int(fx - half), int(fy - half), int(fx + half), int(fy + half))).resize((size, size), Image.LANCZOS)
    c = grade(c, 1.08, 0.95, 1.0)
    out = Image.new("RGBA", (size + ring_w * 2, size + ring_w * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    d.ellipse((0, 0, out.width - 1, out.height - 1), fill=ring)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    out.paste(c, (ring_w, ring_w), mask)
    return out


AV = {}


def av(who, size, ring=WHITE):
    k = (who, size, ring)
    if k not in AV:
        AV[k] = avatar(PHOTOS[who], *M.PLAYERS[who]["avatar"], size, ring)
    return AV[k]


# ---------------------------------------------------------------- flags
# Nordic crosses: background, outer cross (or None), inner cross
NORDIC = {
    "NOR": ((186, 12, 47), (255, 255, 255), (0, 32, 91)),
    "SWE": ((0, 106, 167), None, (254, 204, 0)),
    "FIN": ((255, 255, 255), None, (0, 47, 108)),
    "DEN": ((200, 16, 46), None, (255, 255, 255)),
    "ISL": ((2, 82, 156), (255, 255, 255), (220, 30, 53)),
}
# simple banded flags: vertical?, colours
BANDS = {
    "FRA": (True, [(0, 85, 164), (255, 255, 255), (239, 65, 53)]),
    "ITA": (True, [(0, 146, 70), (255, 255, 255), (206, 43, 55)]),
    "IRL": (True, [(22, 155, 98), (255, 255, 255), (255, 136, 62)]),
    "BEL": (True, [(0, 0, 0), (253, 218, 36), (239, 51, 64)]),
    "ROU": (True, [(0, 43, 127), (252, 209, 22), (206, 17, 38)]),
    "PER": (True, [(217, 16, 35), (255, 255, 255), (217, 16, 35)]),
    "MEX": (True, [(0, 104, 71), (255, 255, 255), (206, 17, 38)]),
    "NED": (False, [(174, 28, 40), (255, 255, 255), (33, 70, 139)]),
    "GER": (False, [(0, 0, 0), (221, 0, 0), (255, 206, 0)]),
    "RUS": (False, [(255, 255, 255), (0, 57, 166), (213, 43, 30)]),
    "HUN": (False, [(206, 41, 57), (255, 255, 255), (71, 112, 80)]),
    "ARM": (False, [(217, 0, 18), (0, 51, 160), (242, 168, 0)]),
    "AZE": (False, [(0, 181, 226), (239, 51, 64), (80, 158, 47)]),
    "BUL": (False, [(255, 255, 255), (0, 150, 110), (214, 38, 18)]),
    "EST": (False, [(0, 114, 206), (0, 0, 0), (255, 255, 255)]),
    "LTU": (False, [(253, 185, 19), (0, 106, 68), (193, 39, 45)]),
    "ESP": (False, [(170, 21, 27), (241, 191, 0), (241, 191, 0), (170, 21, 27)]),
    "POL": (False, [(255, 255, 255), (220, 20, 60)]),
    "UKR": (False, [(0, 87, 183), (255, 215, 0)]),
    "INA": (False, [(206, 17, 38), (255, 255, 255)]),
    "CHN": (False, [(222, 41, 16)]),
    "VIE": (False, [(218, 37, 29)]),
    "TUR": (False, [(227, 10, 23)]),
}


@lru_cache(maxsize=32)
def flag(code, w=54):
    h = int(w * 2 / 3)
    sc = 4
    img = Image.new("RGBA", (w * sc, h * sc), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    W_, H_ = w * sc, h * sc
    if code == "IND":
        d.rectangle((0, 0, W_, H_ / 3), fill=(255, 153, 51))
        d.rectangle((0, H_ / 3, W_, 2 * H_ / 3), fill=(255, 255, 255))
        d.rectangle((0, 2 * H_ / 3, W_, H_), fill=(19, 136, 8))
        r = H_ / 6 * 0.9
        cx, cy = W_ / 2, H_ / 2
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(0, 0, 128), width=max(2, int(r / 6)))
        for k in range(24):
            a = 2 * math.pi * k / 24
            d.line((cx, cy, cx + r * math.cos(a), cy + r * math.sin(a)), fill=(0, 0, 128), width=2)
    elif code in NORDIC:
        bg_, outer, inner = NORDIC[code]
        d.rectangle((0, 0, W_, H_), fill=bg_)
        cx = W_ * 0.36
        if outer:
            d.rectangle((cx - H_ * 0.2, 0, cx + H_ * 0.2, H_), fill=outer)
            d.rectangle((0, H_ * 0.3, W_, H_ * 0.7), fill=outer)
        d.rectangle((cx - H_ * 0.1, 0, cx + H_ * 0.1, H_), fill=inner)
        d.rectangle((0, H_ * 0.4, W_, H_ * 0.6), fill=inner)
    elif code == "USA":
        for i in range(13):
            d.rectangle((0, H_ * i / 13, W_, H_ * (i + 1) / 13), fill=(178, 34, 52) if i % 2 == 0 else (255, 255, 255))
        d.rectangle((0, 0, W_ * 0.42, H_ * 7 / 13), fill=(60, 59, 110))
        for r_ in range(4):
            for c_ in range(5):
                x, y, s_ = W_ * (0.05 + c_ * 0.08), H_ * (0.07 + r_ * 0.12), W_ * 0.012
                d.ellipse((x - s_, y - s_, x + s_, y + s_), fill=(255, 255, 255))
    elif code == "ENG":
        d.rectangle((0, 0, W_, H_), fill=(255, 255, 255))
        d.rectangle((W_ * 0.44, 0, W_ * 0.56, H_), fill=(206, 17, 36))
        d.rectangle((0, H_ * 0.41, W_, H_ * 0.59), fill=(206, 17, 36))
    elif code in BANDS:
        vertical, cols = BANDS[code]
        n = len(cols)
        for i, c_ in enumerate(cols):
            if vertical:
                d.rectangle((W_ * i / n, 0, W_ * (i + 1) / n, H_), fill=c_)
            else:
                d.rectangle((0, H_ * i / n, W_, H_ * (i + 1) / n), fill=c_)
    elif code != "UZB":
        # unknown flag: grey tile with the federation code
        d.rectangle((0, 0, W_, H_), fill=(58, 61, 72))
        f_ = font("m900", int(H_ * 0.42))
        d.text((W_ / 2, H_ / 2), code or "FID", font=f_, fill=(230, 230, 235), anchor="mm")
    else:  # UZB
        d.rectangle((0, 0, W_, H_ * 0.32), fill=(0, 153, 181))
        d.rectangle((0, H_ * 0.32, W_, H_ * 0.34), fill=(206, 17, 38))
        d.rectangle((0, H_ * 0.34, W_, H_ * 0.66), fill=(255, 255, 255))
        d.rectangle((0, H_ * 0.66, W_, H_ * 0.68), fill=(206, 17, 38))
        d.rectangle((0, H_ * 0.68, W_, H_), fill=(30, 181, 58))
        r = H_ * 0.12
        cx, cy = W_ * 0.13, H_ * 0.16
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255))
        d.ellipse((cx - r + r * 0.45, cy - r * 0.95, cx + r + r * 0.45, cy + r * 0.95), fill=(0, 153, 181))
        for row in range(3):
            for col in range(3 + (1 if row else 0)):
                x = W_ * 0.27 + col * W_ * 0.06 - (W_ * 0.06 if row == 0 else 0) + (W_ * 0.06 if row == 0 else 0)
                y = H_ * 0.06 + row * H_ * 0.08
                s = W_ * 0.012
                d.ellipse((x - s, y - s, x + s, y + s), fill=(255, 255, 255))
    img = img.resize((w, h), Image.LANCZOS)
    out = Image.new("RGBA", (w + 2, h + 2), (255, 255, 255, 60))
    out.paste(img, (1, 1), img)
    return out


# ---------------------------------------------------------------- game data
game = chess.pgn.read_game(open(WORK / CFG["pgn"]))
EVALS = [e["cp"] for e in json.load(open(WORK / CFG["evals"]))]
GAME_NO = int(CFG["game"])
WHITE_KEY, BLACK_KEY = CFG["white"], CFG["black"]
RESULT = CFG["result"]                     # "1-0", "0-1" or "1/2-1/2"
WINNER = WHITE_KEY if RESULT == "1-0" else BLACK_KEY if RESULT == "0-1" else None
SCORE_BEFORE = {k: float(v) for k, v in CFG["score_before"].items()}
SCORE_AFTER = dict(SCORE_BEFORE)
if WINNER:
    SCORE_AFTER[WINNER] += 1
else:
    for k in SCORE_AFTER:
        SCORE_AFTER[k] += 0.5
STATE = M.match_state(GAME_NO, SCORE_AFTER)
GAME_LABEL = CFG.get("label") or f"{M.LABEL_PREFIX} {GAME_NO}"
EVC = CFG.get("event_cards") or {}          # event mode: texts for the end cards (story.py)
CREDIT = M.photo_credit()
OPENING = (CFG.get("opening") or "").upper()
NODES = list(game.mainline())
BOARDS = [game.board()]
MOVES, SANS, CLK = [], [], []
for n in NODES:
    b = BOARDS[-1].copy()
    SANS.append(b.san(n.move))
    b.push(n.move)
    BOARDS.append(b)
    MOVES.append(n.move)
    c = n.clock()
    if c is None:  # no %clk comment: keep the mover's previous clock
        c = CLK[-2] if len(CLK) >= 2 else float(M.BASE_CLOCK)
    CLK.append(c)
NPLY = len(MOVES)
assert len(EVALS) == NPLY + 1, f"{len(EVALS)} evals for {NPLY} plies"
NMOVES = (NPLY + 1) // 2


def move_label(p):
    """1-based ply -> '39... hxg4'."""
    mv = (p + 1) // 2
    return (f"{mv}. " if p % 2 else f"{mv}... ") + SANS[p - 1]


def clock_after(color_white, p):
    """Clock of a side after ply p (0 = start)."""
    for q in range(p, 0, -1):
        if (q % 2 == 1) == color_white:
            return CLK[q - 1] if CLK[q - 1] is not None else float(M.BASE_CLOCK)
    return float(M.BASE_CLOCK)


# ---------------------------------------------------------------- board geometry
SQ = 122
BPX = SQ * 8              # 976
BX, BY = 52, 366          # board top-left
EVY, EVH = BY + 8 * 122 + 16, 36   # horizontal eval bar under the board
FLIP = bool(CFG.get("flip", False))   # True: Black at the bottom
TOP_KEY, BOT_KEY = (WHITE_KEY, BLACK_KEY) if FLIP else (BLACK_KEY, WHITE_KEY)

LIGHT = (223, 227, 206)
DARK = (110, 138, 84)
LIGHT_LM = (236, 214, 140)
DARK_LM = (170, 160, 72)


def sq_xy(sq):
    f, r = chess.square_file(sq), chess.square_rank(sq)
    col, row = (7 - f, r) if FLIP else (f, 7 - r)
    return col * SQ, row * SQ


@lru_cache(maxsize=16)
def piece_sprite(symbol):
    p = chess.Piece.from_symbol(symbol)
    svg = chess.svg.piece(p)
    png = cairosvg.svg2png(bytestring=svg.encode(), output_width=SQ, output_height=SQ)
    spr = Image.open(io.BytesIO(png)).convert("RGBA")
    # soft drop shadow baked in
    sh = Image.new("RGBA", spr.size, (0, 0, 0, 0))
    a = spr.getchannel("A").point(lambda v: int(v * 0.45))
    sh.putalpha(a)
    sh = sh.filter(ImageFilter.GaussianBlur(3))
    out = Image.new("RGBA", spr.size, (0, 0, 0, 0))
    out.alpha_composite(sh, (2, 5))
    out.alpha_composite(spr)
    return out


@lru_cache(maxsize=300)
def board_base(lm_from, lm_to):
    img = Image.new("RGB", (BPX, BPX))
    d = ImageDraw.Draw(img)
    fc = font("m800", 20)
    for sq in chess.SQUARES:
        x, y = sq_xy(sq)
        light = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1
        col = LIGHT if light else DARK
        if sq in (lm_from, lm_to):
            col = LIGHT_LM if light else DARK_LM
        d.rectangle((x, y, x + SQ - 1, y + SQ - 1), fill=col)
    # coordinates (lichess-style, inside the edge squares)
    for i in range(8):
        f = 7 - i if FLIP else i
        r = i if FLIP else 7 - i
        # file letters bottom row
        sq = chess.square(f, 0 if not FLIP else 7)
        light = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1
        d.text((i * SQ + SQ - 18, BPX - 26), "abcdefgh"[f], font=fc, fill=DARK if light else LIGHT)
        sq = chess.square(7 if FLIP else 0, r)
        light = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1
        d.text((6, i * SQ + 4), str(r + 1), font=fc, fill=DARK if light else LIGHT)
    return img


BOARD_MASK = Image.new("L", (BPX, BPX), 0)
ImageDraw.Draw(BOARD_MASK).rounded_rectangle((0, 0, BPX - 1, BPX - 1), 14, fill=255)


@lru_cache(maxsize=8)
def static_board(fen, lmf, lmt):
    board = chess.Board(fen)
    img = board_base(lmf, lmt).copy()
    for sq, pc in board.piece_map().items():
        x, y = sq_xy(sq)
        spr = piece_sprite(pc.symbol())
        img.paste(spr, (x, y), spr)
    return img


def draw_board(frame, board, lastmove, anim=None, highlight=None, hl_age=0.0):
    """anim = (move, progress 0..1, board_before)."""
    lm = (lastmove.from_square, lastmove.to_square) if lastmove else (-1, -1)
    if anim is None and highlight is None:
        frame.paste(static_board(board.fen(), *lm), (BX, BY), BOARD_MASK)
        return
    img = board_base(*lm).copy()
    if anim:
        mv, a, before = anim
        moving = {mv.from_square: mv.to_square}
        if before.is_castling(mv):
            rank = chess.square_rank(mv.from_square)
            if chess.square_file(mv.to_square) == 6:
                moving[chess.square(7, rank)] = chess.square(5, rank)
            else:
                moving[chess.square(0, rank)] = chess.square(3, rank)
        cap_sq = None
        if before.is_capture(mv):
            cap_sq = mv.to_square
            if before.is_en_passant(mv):
                cap_sq = chess.square(chess.square_file(mv.to_square), chess.square_rank(mv.from_square))
        for sq, pc in before.piece_map().items():
            if sq in moving:
                continue
            x, y = sq_xy(sq)
            spr = piece_sprite(pc.symbol())
            if sq == cap_sq:
                fade = 1 - clamp((a - 0.55) / 0.45)
                if fade <= 0:
                    continue
                spr = spr.copy()
                spr.putalpha(spr.getchannel("A").point(lambda v: int(v * fade)))
            img.paste(spr, (x, y), spr)
        e = ease_out(a)
        for fsq, tsq in moving.items():
            pc = before.piece_at(fsq)
            fx, fy = sq_xy(fsq)
            tx, ty = sq_xy(tsq)
            x, y = fx + (tx - fx) * e, fy + (ty - fy) * e
            lift = math.sin(math.pi * clamp(a)) * 10
            spr = piece_sprite(pc.symbol())
            if lift > 0.5:
                spr = spr.resize((int(SQ * (1 + lift / 140)), int(SQ * (1 + lift / 140))), Image.BILINEAR)
                x -= (spr.width - SQ) / 2
                y -= (spr.height - SQ) / 2 + lift
            img.paste(spr, (int(x), int(y)), spr)
    else:
        for sq, pc in board.piece_map().items():
            x, y = sq_xy(sq)
            spr = piece_sprite(pc.symbol())
            img.paste(spr, (x, y), spr)
    if highlight is not None:
        # pulsing ring on a key square
        x, y = sq_xy(highlight)
        ring = Image.new("RGBA", (SQ + 40, SQ + 40), (0, 0, 0, 0))
        dr = ImageDraw.Draw(ring)
        pulse = 0.5 + 0.5 * math.sin(hl_age * 9)
        r = int(SQ / 2 + 6 + pulse * 8)
        c = (SQ + 40) // 2
        dr.ellipse((c - r, c - r, c + r, c + r), outline=(255, 214, 10, 230), width=7)
        img.paste(ring, (x - 20, y - 20), ring)
    frame.paste(img, (BX, BY), BOARD_MASK)


def eval_frac(cp):
    """White share of the bar (lichess winning-chances curve)."""
    wc = 2 / (1 + math.exp(-0.00368208 * cp)) - 1
    return 0.5 + 0.5 * wc


def draw_eval(frame, cp):
    d = ImageDraw.Draw(frame)
    x0, y0, x1, y1 = EVX, BY, EVX + EVW, BY + BPX
    d.rounded_rectangle((x0 - 2, y0 - 2, x1 + 2, y1 + 2), 10, fill=(40, 42, 50))
    wf = eval_frac(cp)
    split = y0 + (y1 - y0) * (wf if FLIP else 1 - wf)
    # FLIP: white on top
    d.rounded_rectangle((x0, y0, x1, y1), 8, fill=(30, 30, 34))
    if FLIP:
        d.rounded_rectangle((x0, y0, x1, max(y0 + 10, split)), 8, fill=(236, 236, 236))
        d.rectangle((x0, max(y0, split - 10), x1, split), fill=(236, 236, 236))
    d.line((x0, y0 + BPX / 2, x1, y0 + BPX / 2), fill=(220, 60, 60), width=2)
    v = cp / 100
    s = "M" if abs(v) >= 30 else f"{abs(v):.1f}"
    if cp > 0:
        t, cy = text_img(s, "m900", 17, (20, 20, 20)), y0 + 22
    else:
        t, cy = text_img(s, "m900", 17, WHITE), y1 - 22
    paste(frame, t, (x0 + x1) / 2, cy)


def draw_eval_h(frame, cp):
    """Horizontal eval bar under the board: White (Sindarov) fills from the left."""
    d = ImageDraw.Draw(frame)
    x0, x1 = BX, BX + BPX
    y0, y1 = EVY, EVY + EVH
    split = x0 + (x1 - x0) * eval_frac(cp)
    d.rounded_rectangle((x0 - 3, y0 - 3, x1 + 3, y1 + 3), 18, fill=(52, 54, 64))
    d.rounded_rectangle((x0, y0, x1, y1), 15, fill=(24, 24, 28))
    if split > x0 + 2:
        d.rounded_rectangle((x0, y0, max(x0 + 30, split), y1), 15, fill=(238, 238, 238))
        if split > x0 + 30:
            d.rectangle((split - 15, y0, split, y1), fill=(238, 238, 238))
    cx = (x0 + x1) / 2
    d.line((cx, y0 - 5, cx, y1 + 5), fill=GOLD, width=3)
    v = cp / 100
    if abs(v) < 0.05:
        txt = "0.0"
    elif abs(v) >= 10:
        txt = f"{v:+.0f}"
    else:
        txt = f"{v:+.1f}"
    lab = pill(txt, "m900", 27, (16, 16, 18), GOLD + (255,), padx=18, pady=9)
    lx = clamp(split, x0 + lab.width / 2 + 4, x1 - lab.width / 2 - 4)
    paste(frame, lab, lx, (y0 + y1) / 2)


# ---------------------------------------------------------------- background
def make_bg():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = W / 2, H * 0.46
    r = np.sqrt(((xx - cx) / W) ** 2 + ((yy - cy) / H * 1.1) ** 2)
    base = np.clip(1 - r * 1.35, 0, 1)
    img = np.zeros((H, W, 3), np.float32)
    top = np.array([24, 26, 40], np.float32)
    edge = np.array([6, 6, 9], np.float32)
    img[:] = edge + (top - edge) * base[..., None]
    # warm glow at top, cool glow at bottom
    g1 = np.exp(-(((xx - W * 0.5) / (W * 0.6)) ** 2 + ((yy - 140) / 360) ** 2))
    img += g1[..., None] * np.array([46, 30, 8], np.float32)
    g2 = np.exp(-(((xx - W * 0.5) / (W * 0.7)) ** 2 + ((yy - 1700) / 420) ** 2))
    img += g2[..., None] * np.array([6, 18, 34], np.float32)
    rng = np.random.default_rng(3)
    img += rng.normal(0, 2.2, img.shape)
    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")
    # board drop shadow
    plain = out.copy()
    sh = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sh).rounded_rectangle((BX - 6, BY + 6, BX + BPX + 6, BY + BPX + 22), 20, fill=200)
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    out.paste((0, 0, 0), (0, 0), sh)
    d = ImageDraw.Draw(out)
    d.rounded_rectangle((BX - 4, BY - 4, BX + BPX + 3, BY + BPX + 3), 18, outline=(201, 162, 39), width=3)
    return out, plain


BG_IMG, BG_PLAIN = make_bg()
WORDMARK = Image.open(BRAND / "wordmark.png").convert("RGBA")


def wordmark(width, alpha=1.0):
    h = int(WORDMARK.height * width / WORDMARK.width)
    wm = WORDMARK.resize((width, h), Image.LANCZOS)
    if alpha < 1:
        wm.putalpha(wm.getchannel("A").point(lambda v: int(v * alpha)))
    return wm


WM_SMALL = wordmark(190, 0.78)


# ---------------------------------------------------------------- clocks / cards
def fmt_clock(sec):
    sec = max(0, int(round(sec)))
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


DIGIT_W = {}


def clock_box(sec, active, low_pulse=0.0):
    w, h = 214, 86
    low = sec < 60
    if active and low:
        bg = tuple(int(RED[i] * (0.75 + 0.25 * low_pulse)) for i in range(3)) + (255,)
        fg = (255, 255, 255)
    elif active:
        bg, fg = (236, 236, 238, 255), (16, 16, 18)
    elif low:
        bg, fg = (70, 22, 26, 255), (255, 120, 120)
    else:
        bg, fg = (30, 32, 40, 255), (120, 123, 133)
    box = rounded_rect((w, h), 16, bg)
    s = fmt_clock(sec)
    f = font("m800", 50)
    cw = 31  # fixed advance per digit -> no jitter
    widths = [cw if c.isdigit() else 14 for c in s]
    tw = sum(widths)
    x = (w - tw) / 2
    d = ImageDraw.Draw(box)
    for c, cwid in zip(s, widths):
        l, t, r, b = f.getbbox(c)
        d.text((x + (cwid - (r - l)) / 2 - l, h / 2 - 31), c, font=f, fill=fg)
        x += cwid
    return box


ELO = {WHITE_KEY: game.headers.get("WhiteElo", ""), BLACK_KEY: game.headers.get("BlackElo", "")}


def player_card(frame, y, who, sec, active, low_pulse, extra_tag=None):
    """who: 'S' or 'G'. The ring is gold for the bottom player, white for the top one."""
    pl = M.PLAYERS[who]
    ring_on = GOLD if who == BOT_KEY else WHITE
    a_img = av(who, 112, ring_on if active else (70, 72, 80))
    code, elo, role = pl["code"], ELO.get(who, ""), pl["role"]
    paste(frame, a_img, BX - 4, y, anchor="l")
    nx = BX + 136
    paste(frame, text_img(pl["name"], "anton", 54, WHITE), nx - 6, y - 22, anchor="l")
    fl = flag(code, 42)
    paste(frame, fl, nx, y + 30, anchor="l")
    info = " · ".join(x for x in (code, elo, role) if x)
    paste(frame, text_img(info, "m800", 24, GREY), nx + 48, y + 31, anchor="l")
    paste(frame, clock_box(sec, active, low_pulse), BX + BPX, y, anchor="r")
    if extra_tag is not None:
        img, a = extra_tag
        paste(frame, img, BX + BPX - 107, y - 62 if who == TOP_KEY else y + 62, alpha=a)


# ---------------------------------------------------------------- timeline
HOOK_END = 0.0
VS_END = 0.0
INTRO_STATIC = 1.2


def spent_on(p):
    """Real seconds the mover spent on ply p (clock diff + 30 s increment from move 41)."""
    white = p % 2 == 1
    prev = clock_after(white, p - 1)
    inc = M.INCREMENT if (p + 1) // 2 >= M.INCREMENT_FROM_MOVE else 0
    s_ = prev - CLK[p - 1] + inc
    return s_ if s_ > 0 and s_ < 4000 else 5


def human_dur(p):
    """1.05 s for an instant move up to ~2.1 s for a long think (log scale)."""
    return clamp(1.45 + 0.50 * math.log10(max(spent_on(p), 5) / 5), 1.45, 2.7)


# special plies: think = clock-burn before the move, rest = hold after it.
# Config form: {"38": {"think": 2.6, "rest": 1.3, "think_cap": [main, sub], "cap": [main, sub] | null,
#               "tag": str, "sq": "g8", "tension": bool, "big": bool, "final": bool}}
SPECIAL = {}
for _k, _v in CFG.get("specials", {}).items():
    _v = dict(_v)
    for _f in ("think_cap", "cap"):
        if _v.get(_f) is not None:
            _v[_f] = tuple(_v[_f])
    SPECIAL[int(_k)] = _v

PLIES = []  # list of dicts with start, think, anim, rest
t = VS_END + INTRO_STATIC
for p in range(1, NPLY + 1):
    sp = SPECIAL.get(p, {})
    d = human_dur(p)
    anim = 0.34
    think = sp.get("think", 0.48 * d)
    rest = sp.get("rest", max(0.3, d - 0.48 * d - anim))
    PLIES.append(dict(p=p, start=t, think=think, anim=anim, rest=rest, sp=sp))
    t += think + anim + rest
BOARD_END = t
RESULT_END = BOARD_END + 4.0
SCORE_END = RESULT_END + 4.3
END = SCORE_END + 6.5
TOTAL = END

SFX_EVENTS = []  # (time, kind, gain)


def ply_at(t):
    lo, hi = 0, len(PLIES) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if PLIES[mid]["start"] <= t:
            lo = mid
        else:
            hi = mid - 1
    return PLIES[lo]


# ---------------------------------------------------------------- caption band
@lru_cache(maxsize=64)
def caption_img(main, sub):
    lines = main.split("\n")
    limgs = [rich_line(l, "anton", 104, WHITE, YELLOW, stroke=0, shadow=6) for l in lines]
    simg = text_img(sub, "m800", 34, (220, 222, 228)) if sub else None
    lh = 118
    h = lh * len(lines) + (64 if simg else 0) + 70
    band = Image.new("RGBA", (W, h), (0, 0, 0, 0))
    dark = rounded_rect((W, h), 0, (8, 8, 12, 212))
    band.alpha_composite(dark)
    d = ImageDraw.Draw(band)
    d.rectangle((0, 0, W, 5), fill=GOLD + (255,))
    d.rectangle((0, h - 6, W, h), fill=GOLD + (255,))
    y = 36
    for li in limgs:
        band.alpha_composite(li, ((W - li.width) // 2, y - 6))
        y += lh
    if simg:
        band.alpha_composite(simg, ((W - simg.width) // 2, y + 4))
    return band


def caption_y_for(sq_name):
    sq = chess.parse_square(sq_name)
    _, y = sq_xy(sq)
    # put the band on the half of the board away from the key square
    return BY + BPX * (0.73 if y < BPX / 2 else 0.27)


@lru_cache(maxsize=16)
def tag_img(text):
    return pill(text, "m900", 34, (16, 16, 18), YELLOW, padx=30, pady=16)


# ---------------------------------------------------------------- confetti
random.seed(7)
CONF = [dict(x=random.uniform(0, W), y=random.uniform(-900, -20), vy=random.uniform(380, 720),
             vx=random.uniform(-60, 60), w=random.uniform(10, 20), h=random.uniform(18, 34),
             rot=random.uniform(0, 6.28), vr=random.uniform(-6, 6),
             c=random.choice([GOLD, YELLOW, WHITE, ORANGE, (255, 236, 160)])) for _ in range(150)]


def draw_confetti(frame, age):
    d = ImageDraw.Draw(frame)
    for c in CONF:
        y = c["y"] + c["vy"] * age
        if y < -40 or y > H + 40:
            continue
        x = c["x"] + c["vx"] * age + 30 * math.sin(age * 3 + c["rot"])
        r = c["rot"] + c["vr"] * age
        hw, hh = c["w"] / 2, c["h"] / 2 * abs(math.cos(r * 1.3))
        pts = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
        cs, sn = math.cos(r), math.sin(r)
        pts = [(x + px * cs - py * sn, y + px * sn + py * cs) for px, py in pts]
        d.polygon(pts, fill=c["c"])


# ---------------------------------------------------------------- precomputed full-bleed photos
def warm_big(key):
    """Full-bleed photo (1.14x for the push-in) with a warm gold grade."""
    fx, fy = M.PLAYERS[key]["big_focus"]
    img = grade(cover(PHOTOS[key], int(W * 1.14), int(H * 1.14), fx, fy), 1.12, 1.0, 0.95)
    a = np.asarray(img).astype(np.float32) * np.array([1.08, 0.98, 0.80]) + np.array([12, 6, 0])
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


# the result card shows the winner (or the champion); a draw shows both players
HERO = STATE.get("champion") or WINNER
WIN_BIG = warm_big(HERO) if HERO else None
GRAD_BOTTOM = vertical_gradient(W, H, [(0, 150), (0.12, 40), (0.45, 0), (0.62, 150), (1, 250)])
GRAD_VS_TOP = vertical_gradient(W, 960, [(0, 120), (0.15, 0), (0.6, 0), (1, 225)])
GRAD_VS_BOT = vertical_gradient(W, 960, [(0, 225), (0.32, 60), (0.6, 0), (1, 120)])
if WINNER is None:
    _tf, _bf = M.PLAYERS[TOP_KEY]["big_focus"], M.PLAYERS[BOT_KEY]["big_focus"]
    VS_TOP = grade(cover(PHOTOS[TOP_KEY], W, 960, _tf[0], _tf[1]), 1.12, 0.9, 0.88)
    VS_BOT = grade(cover(PHOTOS[BOT_KEY], W, 960, _bf[0], _bf[1] + 60), 1.12, 0.9, 0.88)
    VS_TOP.paste((0, 0, 0), (0, 0), GRAD_VS_TOP)
    VS_BOT.paste((0, 0, 0), (0, 0), GRAD_VS_BOT)


def ken_burns(big, z):
    """z in [0,1]: 0 shows the whole (1.14x) image, 1 crops to 1:1 -> slow push-in."""
    s = 1.0 + 0.14 * clamp(z)
    vw, vh = big.width / s, big.height / s
    x0, y0 = (big.width - vw) / 2, (big.height - vh) / 2
    return big.crop((int(x0), int(y0), int(x0 + vw), int(y0 + vh))).resize((W, H), Image.BILINEAR)


# ---------------------------------------------------------------- segment renderers
def score_line(score):
    a, b = M.SCORE_ORDER
    if M.MODE == "event":
        return f"{M.PLAYERS[a]['name']} {M.fmt_pts(score[a])}  ·  {M.PLAYERS[b]['name']} {M.fmt_pts(score[b])}"
    return f"{M.PLAYERS[a]['name']}  {M.fmt_pts(score[a])} – {M.fmt_pts(score[b])}  {M.PLAYERS[b]['name']}"


def score_pill(final=False, flash=0.0):
    s = score_line(SCORE_AFTER if final else SCORE_BEFORE)
    return pill(s, "m900", 30, WHITE if not final else (16, 16, 18),
                (14, 15, 20, 255) if not final else GOLD + (255,), padx=30, pady=14, outline=GOLD)


HEADER_IMG = fit_text(M.EVENT, "anton", 60, WHITE, 1000, shadow=4)


def render_board_phase(t, frame=None):
    fr = BG_IMG.copy()
    # header
    paste(fr, HEADER_IMG, W / 2, 114)
    paste(fr, pill(GAME_LABEL, "m900", 26, (16, 16, 18), GOLD + (255,), padx=20, pady=10), 300, 184)
    last = PLIES[-1]
    final_score = t >= last["start"] + last["think"] + last["anim"] + 0.9
    paste(fr, score_pill(final_score), 640, 184,
          scale=pop_scale(t - (last["start"] + last["anim"] + 0.9), 0.3, 1.35) if final_score else 1.0)

    bt = t - VS_END
    entry = 1.0
    if t < PLIES[0]["start"]:
        board, lastmove, anim = BOARDS[0], None, None
        cp = EVALS[0]
        wclk, bclk = M.BASE_CLOCK, M.BASE_CLOCK
        side_white = True
        pl = None
    else:
        pl = ply_at(t)
        p = pl["p"]
        lt = t - pl["start"]
        before, after = BOARDS[p - 1], BOARDS[p]
        mover_white = p % 2 == 1
        prev_lm = MOVES[p - 2] if p >= 2 else None
        wprev, bprev = clock_after(True, p - 1), clock_after(False, p - 1)
        if lt < pl["think"]:
            k = ease_in_out(lt / pl["think"])
            board, lastmove, anim = before, prev_lm, None
            cp = EVALS[p - 1]
            if mover_white:
                tgt = CLK[p - 1] if CLK[p - 1] < wprev else wprev
                wclk, bclk = wprev + (tgt - wprev) * k, bprev
            else:
                tgt = CLK[p - 1] if CLK[p - 1] < bprev else bprev
                wclk, bclk = wprev, bprev + (tgt - bprev) * k
            side_white = mover_white
        else:
            la = lt - pl["think"]
            if la < pl["anim"]:
                anim = (MOVES[p - 1], la / pl["anim"], before)
                board = before
            else:
                anim = None
                board = after
            lastmove = MOVES[p - 1]
            ea = ease_out(la / 0.6)
            cp = EVALS[p - 1] + (EVALS[p] - EVALS[p - 1]) * ea
            wclk = CLK[p - 1] if mover_white else wprev
            bclk = bprev if mover_white else CLK[p - 1]
            side_white = not mover_white
        if p == NPLY and lt >= pl["think"] + pl["anim"]:
            side_white = None
    low_pulse = 0.5 + 0.5 * math.sin(t * 12)
    # player cards: top player above the board, bottom player below
    top_white = TOP_KEY == WHITE_KEY
    player_card(fr, 290, TOP_KEY, wclk if top_white else bclk, side_white is top_white, low_pulse)
    draw_eval_h(fr, cp)
    player_card(fr, 1474, BOT_KEY, bclk if top_white else wclk, side_white is (not top_white), low_pulse)

    hl, hl_age = None, 0.0
    caption = None
    tag = None
    if pl is not None and pl["sp"]:
        sp = pl["sp"]
        lt = t - pl["start"]
        after_move = lt - pl["think"] - pl["anim"]
        if after_move >= 0 and sp.get("sq"):
            hl, hl_age = chess.parse_square(sp["sq"]), after_move
        if sp.get("think_cap") and (lt < pl["think"] + 0.05 or not sp.get("cap")):
            end = pl["think"] + 0.05 if sp.get("cap") else pl["think"] + pl["anim"] + pl["rest"]
            caption = (sp["think_cap"], lt, sp["sq"], end - lt)
        elif sp.get("cap") and after_move >= 0.18:
            caption = (sp["cap"], after_move - 0.18, sp["sq"], pl["rest"] - after_move)
        if sp.get("tag") and after_move >= 0:
            tag = (sp["tag"], after_move, pl["rest"] - after_move)
    draw_board(fr, board, lastmove, anim, hl, hl_age)

    # move ticker under the bottom card
    if pl is not None and (t >= pl["start"] + pl["think"] or pl["p"] > 1):
        p = pl["p"] if t >= pl["start"] + pl["think"] else pl["p"] - 1
        mv = (p + 1) // 2
        num = f"{mv}." if p % 2 else f"{mv}..."
        lab = text_img(f"MOVE {mv}", "m800", 26, GREY, spacing=4)
        san = rich_line(f"{num} *{SANS[p - 1]}*", "anton", 78, (200, 202, 210), WHITE)
        age = t - pl["start"] - pl["think"] if p == pl["p"] else 1.0
        paste(fr, lab, W / 2, 1574)
        paste(fr, san, W / 2, 1644, scale=1 + 0.10 * (1 - ease_out(age / 0.18)))
    elif t >= PLIES[0]["start"] - 0.25:
        if OPENING:
            paste(fr, text_img(OPENING, "m800", 30, GREY, spacing=3), W / 2, 1610)
    paste(fr, WM_SMALL, W / 2, 1735)

    if tag is not None:
        txt, age, left = tag
        a = clamp(age / 0.1) * clamp(left / 0.12)
        paste(fr, tag_img(txt), W / 2, BY + BPX / 2, alpha=a, scale=pop_scale(age, 0.22, 1.3))

    if caption is not None:
        (main, sub), age, sqn, left = caption
        band = caption_img(main, sub)
        a = clamp(age / 0.08) * clamp(left / 0.12)
        cy = caption_y_for(sqn)
        sc = pop_scale(age, 0.26, 1.18)
        paste(fr, band, W / 2, cy, alpha=a, scale=sc)

    # entry: slide the whole board UI up + fade from black on the first frames
    if entry < 1:
        fade = Image.new("RGB", (W, H), (0, 0, 0))
        fr = Image.blend(fade, fr, entry)
    return fr


RESULT_DASH = {"1-0": "1–0", "0-1": "0–1"}.get(RESULT, "½–½")
DRAW_REASON = (CFG.get("draw_reason") or "").upper()


def result_pill_text():
    if WINNER:
        colour = "WHITE" if WINNER == WHITE_KEY else "BLACK"
        return f"{RESULT_DASH}  ·  {NMOVES} MOVES  ·  WITH {colour}"
    parts = [RESULT_DASH, f"{NMOVES} MOVES"] + ([DRAW_REASON] if DRAW_REASON else [])
    return "  ·  ".join(parts)


def flash_in(fr, lt, dur):
    if lt < dur:
        fr = Image.blend(fr, Image.new("RGB", (W, H), (255, 255, 255)), 1 - lt / dur)
    return fr


def render_result(t):
    lt = t - BOARD_END
    header = f"{M.EVENT} · {GAME_LABEL}"
    if M.MODE == "event":
        header = fit_text(header, "m900", 34, GOLD, 1000)
    else:
        header = text_img(header, "m900", 34, GOLD)
    if WINNER:
        z = clamp(lt / (RESULT_END - BOARD_END))
        fr = ken_burns(warm_big(WINNER) if WINNER != HERO else WIN_BIG, 0.25 + 0.75 * z)
        fr.paste((0, 0, 0), (0, 0), GRAD_BOTTOM)
        draw_confetti(fr, lt)
        paste(fr, header, W / 2, 238)
        if lt >= 0.05:
            nm = fit_text(M.PLAYERS[WINNER]["name"], "anton", 210, GOLD, 1000, shadow=10)
            paste(fr, nm, W / 2, 1175, scale=pop_scale(lt - 0.05, 0.3, 1.6))
        if lt >= 0.35:
            paste(fr, text_img("WINS!", "anton", 240, WHITE, shadow=10), W / 2, 1405, scale=pop_scale(lt - 0.35, 0.3, 1.6))
    else:
        a = ease_out(lt / 0.32)
        fr = Image.new("RGB", (W, H), BG)
        fr.paste(VS_TOP, (int(-W * (1 - a)), 0))
        fr.paste(VS_BOT, (int(W * (1 - a)), 960))
        ImageDraw.Draw(fr).rectangle((0, 954, W, 966), fill=GOLD)
        paste(fr, header, W / 2, 238)
        la = ease_out((lt - 0.2) / 0.3)
        if la > 0:
            paste(fr, text_img(M.PLAYERS[TOP_KEY]["name"], "anton", 110, WHITE, shadow=8), 60 - (1 - la) * 120, 770,
                  anchor="l", alpha=la)
            paste(fr, text_img(M.PLAYERS[BOT_KEY]["name"], "anton", 110, WHITE, shadow=8), 60 + (1 - la) * 120, 1160,
                  anchor="l", alpha=la)
        if lt >= 0.35:
            badge = pill("DRAW", "anton", 190, (14, 14, 18), GOLD + (255,), padx=60, pady=10, radius=40)
            paste(fr, badge, W / 2, 960, scale=pop_scale(lt - 0.35, 0.3, 1.6))
    if lt >= 0.8:
        p = pill(result_pill_text(), "m900", 38, (16, 16, 18), GOLD + (255,), padx=34, pady=20)
        paste(fr, p, W / 2, 1585, alpha=clamp((lt - 0.8) / 0.12), scale=pop_scale(lt - 0.8, 0.25, 1.25))
    return flash_in(fr, lt, 0.12)


def score_card_lines():
    """(pill text, line under it, optional second line)."""
    st = STATE
    if st["kind"] == "event":
        return EVC.get("pill", ""), EVC.get("line1", ""), EVC.get("line2")
    if st["kind"] == "champion":
        ch = M.PLAYERS[st["champion"]]["name"]
        return "MATCH OVER", f"{ch} REACHES 7½ POINTS", None
    if st["kind"] == "tiebreak":
        return "TIEBREAKS NEXT!", "LEVEL AFTER 14 GAMES", None
    left = st["games_left"]
    pill_t = "1 GAME LEFT" if left == 1 else f"{left} GAMES LEFT"
    second = None
    if CFG.get("score_needs_line", True) and st["leader"]:
        need = st["need"]
        unit = "POINT" if need <= 1 else "POINTS"
        second = f"{M.PLAYERS[st['leader']]['name']} NEEDS {M.fmt_pts(need)} MORE {unit}"
    return pill_t, "FIRST TO 7½ POINTS WINS THE TITLE", second


def render_score(t):
    lt = t - RESULT_END
    fr = BG_PLAIN.copy()
    dim = Image.new("RGB", (W, H), (0, 0, 0))
    fr = Image.blend(fr, dim, 0.35)
    a = ease_out(lt / 0.3)
    L, R = M.SCORE_ORDER
    paste(fr, text_img(EVC.get("score_title", "MATCH SCORE"), "m900", 44, GOLD, spacing=8), W / 2, 330, alpha=a)
    paste(fr, av(L, 250, GOLD if L == WINNER else WHITE), W / 2 - 250 - (1 - a) * 300, 640, alpha=a)
    paste(fr, av(R, 250, GOLD if R == WINNER else WHITE), W / 2 + 250 + (1 - a) * 300, 640, alpha=a)
    nm_col = {k: YELLOW if k == WINNER else WHITE for k in (L, R)}
    paste(fr, text_img(M.PLAYERS[L]["name"], "anton", 70, nm_col[L]), W / 2 - 250, 830, alpha=a)
    paste(fr, text_img(M.PLAYERS[R]["name"], "anton", 70, nm_col[R]), W / 2 + 250, 830, alpha=a)
    half = any(abs(v - int(v)) > 0.25 for v in list(SCORE_BEFORE.values()) + list(SCORE_AFTER.values()))
    fs = 270 if half else 330
    dash = text_img("–", "anton", 250, GREY)
    if M.MODE != "event":
        paste(fr, dash, W / 2, 1100, alpha=a)
    else:
        for x in (W / 2 - 250, W / 2 + 250):
            paste(fr, text_img("POINTS", "m900", 30, GREY, spacing=6), x, 1300, alpha=a)
    roll = ease_back((lt - 0.7) / 0.4, 1.2)
    for k, x in ((L, W / 2 - 250), (R, W / 2 + 250)):
        old_s, new_s = M.fmt_pts(SCORE_BEFORE[k]), M.fmt_pts(SCORE_AFTER[k])
        if old_s == new_s:
            paste(fr, text_img(new_s, "anton", fs, WHITE, shadow=8), x, 1110, alpha=a)
            continue
        box = Image.new("RGBA", (440, 420), (0, 0, 0, 0))
        o = text_img(old_s, "anton", fs, WHITE, shadow=8)
        n = text_img(new_s, "anton", fs, YELLOW, shadow=8)
        box.alpha_composite(o, ((440 - o.width) // 2, int(210 - o.height / 2 - roll * 420)))
        box.alpha_composite(n, ((440 - n.width) // 2, int(210 - n.height / 2 + (1 - roll) * 420)))
        paste(fr, box, x, 1110, alpha=a)
    pill_t, line1, line2 = score_card_lines()
    yo = 50 if M.MODE == "event" else 0
    if lt > 1.0 and pill_t:
        p = pill(pill_t, "m900", 46, (16, 16, 18), YELLOW + (255,), padx=40, pady=22)
        paste(fr, p, W / 2, 1390 + yo, scale=pop_scale(lt - 1.0, 0.25, 1.3))
    if lt > 1.4 and line1:
        paste(fr, fit_text(line1, "m800", 34, (220, 222, 228), 1000), W / 2, 1490 + yo, alpha=clamp((lt - 1.4) / 0.2))
    if line2 and lt > 1.8:
        paste(fr, fit_text(line2, "m900", 36, GOLD, 1000), W / 2, 1560 + yo, alpha=clamp((lt - 1.8) / 0.2),
              scale=pop_scale(lt - 1.8, 0.25, 1.2))
    return flash_in(fr, lt, 0.10)


WM_BIG = wordmark(430, 1.0)


def next_label():
    if STATE["kind"] == "tiebreak":
        return "FOLLOW FOR THE TIEBREAKS"
    if CFG.get("next_label"):
        return CFG["next_label"]
    if EVC.get("next_label"):
        return EVC["next_label"]
    return f"FOLLOW FOR {M.LABEL_PREFIX} {GAME_NO + 1}"


def render_cta(t):
    lt = t - SCORE_END
    if STATE["kind"] == "champion" or EVC.get("champion"):
        return render_champion(t)
    fr = BG_PLAIN.copy()
    fr = Image.blend(fr, Image.new("RGB", (W, H), (0, 0, 0)), 0.35)
    v1, v2 = EVC.get("vote") or ("WHO WILL BE", "*WORLD CHAMPION?*")
    paste(fr, fit_text(v1, "anton", 120, WHITE, 1000, shadow=6), W / 2, 330, scale=pop_scale(lt, 0.28, 1.4))
    if lt > 0.2:
        paste(fr, rich_line(v2, "anton", 120, WHITE, YELLOW, shadow=6), W / 2, 470,
              scale=pop_scale(lt - 0.2, 0.28, 1.4))
    L, R = M.SCORE_ORDER
    for i, (who, col, x) in enumerate(((L, TEAL, W / 2 - 245), (R, ORANGE, W / 2 + 245))):
        ca = ease_out((lt - 0.45 - i * 0.12) / 0.3)
        if ca <= 0:
            continue
        card = rounded_rect((430, 520), 34, (18, 19, 26, 255), outline=col + (255,), width=6)
        a_img = av(who, 250, col)
        card.alpha_composite(a_img, ((430 - a_img.width) // 2, 50))
        nm = text_img(M.PLAYERS[who]["name"], "anton", 80, WHITE)
        card.alpha_composite(nm, ((430 - nm.width) // 2, 330))
        sub = text_img(f"TYPE  {i + 1}", "m900", 34, col)
        card.alpha_composite(sub, ((430 - sub.width) // 2, 440))
        pulse = 1 + 0.025 * math.sin(lt * 6 + i * 3) if lt > 1.2 else 1
        paste(fr, card, x, 890 + (1 - ca) * 200, alpha=ca, scale=pulse)
    if lt > 1.0:
        p = pill("COMMENT 1 OR 2 BELOW", "m900", 46, (16, 16, 18), YELLOW + (255,), padx=40, pady=24)
        paste(fr, p, W / 2, 1260, scale=pop_scale(lt - 1.0, 0.25, 1.3))
        # bouncing arrow
        d = ImageDraw.Draw(fr)
        by = 1345 + 14 * abs(math.sin(lt * 5))
        d.polygon([(W / 2 - 30, by), (W / 2 + 30, by), (W / 2, by + 36)], fill=YELLOW)
    if lt > 1.5:
        paste(fr, text_img(next_label(), "m900", 44, WHITE, spacing=4), W / 2, 1470,
              alpha=clamp((lt - 1.5) / 0.2))
    if lt > 1.9:
        paste(fr, WM_BIG, W / 2, 1600, alpha=clamp((lt - 1.9) / 0.3))
    paste(fr, text_img(CREDIT, "m400", 19, (110, 112, 120)), W / 2, 1868)
    fr = flash_in(fr, lt, 0.10)
    if t > END - 0.5:
        fr = Image.blend(fr, Image.new("RGB", (W, H), (0, 0, 0)), clamp((t - (END - 0.5)) / 0.5) * 0.85)
    return fr


def render_champion(t):
    """Match decided: the champion's photo with a title card instead of the vote."""
    lt = t - SCORE_END
    ch = STATE.get("champion") or EVC["champion"]["key"]
    fr = ken_burns(WIN_BIG if ch == HERO else warm_big(ch), clamp(lt / (END - SCORE_END)))
    fr.paste((0, 0, 0), (0, 0), GRAD_BOTTOM)
    draw_confetti(fr, lt + 0.3)
    paste(fr, fit_text(M.EVENT, "m900", 38, GOLD, 1000) if M.MODE == "event"
          else text_img(M.EVENT, "m900", 38, GOLD, spacing=4), W / 2, 238)
    if EVC.get("champion"):
        l1, l2 = EVC["champion"]["l1"], EVC["champion"]["l2"]
    elif ch == "G":
        l1, l2 = "DEFENDS HIS", "*WORLD TITLE!*"
    else:
        l1, l2 = "THE NEW", "*WORLD CHAMPION!*"
    nm = fit_text(M.PLAYERS[ch]["name"], "anton", 200, GOLD, 1000, shadow=10)
    paste(fr, nm, W / 2, 1060, scale=pop_scale(lt, 0.3, 1.6))
    if lt > 0.3:
        paste(fr, text_img(l1, "anton", 110, WHITE, shadow=8), W / 2, 1235, scale=pop_scale(lt - 0.3, 0.28, 1.4))
    if lt > 0.55:
        paste(fr, rich_line(l2, "anton", 120, WHITE, YELLOW, shadow=8), W / 2, 1365, scale=pop_scale(lt - 0.55, 0.28, 1.4))
    if lt > 1.2:
        p = pill(EVC["champion"].get("cta", "TYPE  GG  BELOW") if EVC.get("champion") else "TYPE  GG  FOR THE CHAMPION", "m900", 42, (16, 16, 18), YELLOW + (255,), padx=40, pady=22)
        paste(fr, p, W / 2, 1520, scale=pop_scale(lt - 1.2, 0.25, 1.3))
    if lt > 1.7:
        paste(fr, text_img("FOLLOW FOR MORE TOP CHESS", "m900", 38, WHITE, spacing=3), W / 2, 1620,
              alpha=clamp((lt - 1.7) / 0.2))
    if lt > 2.0:
        paste(fr, wordmark(340, 1.0), W / 2, 1735, alpha=clamp((lt - 2.0) / 0.3))
    paste(fr, text_img(CREDIT, "m400", 19, (150, 152, 160)), W / 2, 1868)
    fr = flash_in(fr, lt, 0.10)
    if t > END - 0.5:
        fr = Image.blend(fr, Image.new("RGB", (W, H), (0, 0, 0)), clamp((t - (END - 0.5)) / 0.5) * 0.85)
    return fr


# ---------------------------------------------------------------- camera fx
PUNCHES = []  # times for zoom punches (key moments)
SHAKES = []


def camera(fr, t):
    z = 1.0
    for t0, amp in PUNCHES:
        age = t - t0
        if 0 <= age < 0.5:
            z = max(z, 1 + amp * (1 - ease_out(age / 0.5)))
    dx = dy = 0
    for t0, amp in SHAKES:
        age = t - t0
        if 0 <= age < 0.35:
            k = amp * (1 - age / 0.35)
            dx += k * math.sin(age * 90)
            dy += k * math.cos(age * 77)
    if z > 1.001 or abs(dx) > 0.5 or abs(dy) > 0.5:
        cw, ch = W / z, H / z
        x0 = (W - cw) / 2 + dx
        y0 = (H - ch) / 2 + dy
        fr = fr.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.BILINEAR)
    return fr


def build_events():
    """Sound + camera cues derived from the timeline."""
    ev = []
    for pl in PLIES:
        p, sp = pl["p"], pl["sp"]
        tm = pl["start"] + pl["think"]
        cap = BOARDS[p - 1].is_capture(MOVES[p - 1])
        chk = BOARDS[p].is_check()
        ev.append((tm + pl["anim"] * 0.85, "capture" if cap else "move", 1.0 if (cap or sp) else 0.8))
        if chk:
            ev.append((tm + pl["anim"] * 0.85, "check", 0.5))
        if sp:
            if sp.get("tension"):
                # clock ticking while the clock burns
                n = int(pl["think"] / 0.25)
                for k in range(n):
                    tt = pl["start"] + pl["think"] * (k / n) ** 0.85
                    ev.append((tt, "tick", 0.7))
                ev.append((pl["start"], "heartbeat", 0.9))
            if sp.get("think_cap"):
                ev.append((pl["start"], "hit", 0.85))
                PUNCHES.append((pl["start"], 0.04))
            if sp.get("cap"):
                t0 = tm + pl["anim"] + 0.18
                ev.append((t0 - 0.35, "riser_short", 0.5))
                big = sp.get("big") or sp.get("final")
                ev.append((t0, "impact" if big else "hit", 1.0))
                PUNCHES.append((t0, 0.05 if big else 0.035))
                if big:
                    SHAKES.append((t0, 9))
            if sp.get("tag"):
                ev.append((tm + pl["anim"], "whoosh", 0.5))
    ev.append((BOARD_END - 1.0, "riser", 0.9))
    ev.append((BOARD_END, "impact", 1.2))
    ev.append((BOARD_END + 0.35, "hit", 1.0))
    PUNCHES.extend([(BOARD_END, 0.08), (BOARD_END + 0.35, 0.05)])
    SHAKES.extend([(BOARD_END, 12)])
    ev.append((RESULT_END, "whoosh", 0.9))
    ev.append((RESULT_END + 0.75, "hit", 0.9))
    ev.append((RESULT_END + 1.0, "impact", 0.7))
    ev.append((SCORE_END, "whoosh", 0.9))
    ev.append((SCORE_END, "hit", 0.8))
    ev.append((SCORE_END + 1.0, "hit", 0.7))
    SFX_EVENTS.extend(sorted(ev))


build_events()


def render(t):
    if t < BOARD_END:
        fr = render_board_phase(t)
    elif t < RESULT_END:
        fr = render_result(t)
    elif t < SCORE_END:
        fr = render_score(t)
    else:
        fr = render_cta(t)
    return camera(fr, t)


def main():
    args = _ARGS
    out_dir = OUT_DIR
    out_dir.mkdir(exist_ok=True)
    json.dump({"total": TOTAL, "board_end": BOARD_END, "result_end": RESULT_END, "score_end": SCORE_END,
               "events": SFX_EVENTS,
               "plies": [(pl["p"], round(pl["start"], 3)) for pl in PLIES]},
              open(out_dir / "timeline.json", "w"))
    print(f"total {TOTAL:.2f}s  board_end {BOARD_END:.2f}  result_end {RESULT_END:.2f}  score_end {SCORE_END:.2f}")
    for pl in PLIES:
        if pl["sp"]:
            print(f"  ply {pl['p']:3d} {move_label(pl['p']):12s} at {pl['start']:6.2f}s")
    if args and args[0] == "--preview":
        for ts in args[1].split(","):
            tt = float(ts)
            render(tt).save(out_dir / f"preview_{tt:06.2f}.png")
        return
    if args and args[0] == "--timeline":
        return
    nframes = int(round(TOTAL * FPS))
    lo, hi = 0, nframes
    video = out_dir / "video_noaudio.mp4"
    if args and args[0] == "--chunk":
        i, n = int(args[1]), int(args[2])
        lo, hi = nframes * i // n, nframes * (i + 1) // n
        video = out_dir / f"chunk_{i}.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", os.environ.get("WCC_X264_PRESET", "medium"), "-crf", "17",
           "-pix_fmt", "yuv420p", "-profile:v", "high", "-movflags", "+faststart", str(video)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(lo, hi):
        fr = render(f / FPS)
        proc.stdin.write(fr.tobytes())
        if f % 150 == 0:
            print(f"frame {f}/{nframes}", flush=True)
    proc.stdin.close()
    proc.wait()
    print("video done", video)


if __name__ == "__main__":
    main()
