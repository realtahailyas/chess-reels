"""Facts every reel shares.

By default: the FIDE World Championship 2026 match (two players, keys "G" and "S").
With REEL_EVENT=path/to/event.json set: a tournament ("event mode"), see events/README.md.
"""
import json
import os
import re
from pathlib import Path

MODE = "match"

TOUR_ID = "qfkdt8mn"          # Lichess broadcast: FIDE World Chess Championship 2026
EVENT = "WORLD CHAMPIONSHIP 2026"
GAMES = 14                    # classical games
WIN_SCORE = 7.5               # first to 7½ wins the title
BASE_CLOCK = 7200             # 120 minutes
INCREMENT_FROM_MOVE = 41      # +30 s per move from move 41
INCREMENT = 30
LONG_THINK = 1200             # seconds on one move that make a "burns N minutes" caption
CONTROL_MOVE = 40             # time control at move 40 (None: no control, e.g. rapid)
TT_LOW = 60                   # clock (s) that counts as time trouble after the control (or always, without one)
LABEL_PREFIX = "GAME"

# Keys: "G" = Gukesh, "S" = Sindarov. Photo focus points are in source pixels.
PLAYERS = {
    "G": dict(
        name="GUKESH", full="Gukesh D", first="GUKESH", code="IND", role="WORLD CHAMPION",
        photo="gukesh.jpg",            # 1280x1588
        face=(680, 600),               # face centre
        avatar=(672, 590, 640),        # avatar crop centre x, y and crop size
        big_focus=(690, 700),          # full-screen photo focus
        thumb_box=(300, 250, 1060),    # thumbnail crop x0, y0, x1
        credit="Frans Peeters (CC BY-SA 2.0)",
        match_names=("gukesh",),
    ),
    "S": dict(
        name="SINDAROV", full="Javokhir Sindarov", first="JAVOKHIR", code="UZB", role="CHALLENGER",
        photo="sindarov.jpg",          # 960x1325
        face=(478, 320),
        avatar=(478, 330, 470),
        big_focus=(478, 520),
        thumb_box=(178, 40, 778),
        credit="MiroJP (CC BY-SA 4.0)",
        match_names=("sindarov",),
    ),
}
# Order used on every score line: "SINDAROV 6 – 5 GUKESH"
SCORE_ORDER = ("S", "G")
PHOTO_CREDIT = "Photos: Frans Peeters (CC BY-SA 2.0), MiroJP (CC BY-SA 4.0) via Wikimedia Commons"


PAIR = ("G", "S")             # the two players of the reel being made
HASHTAGS = "#Chess #Gukesh #Sindarov #WorldChessChampionship #ChessReels"
EV = {}                       # event mode: the event file
CLASSIC = False               # event mode with "classic": true: a famous old game (make.py --classic)


def _slug(name):
    """'Carlsen, Magnus' -> 'CARLSEN'."""
    last = (name or "?").split(",")[0].strip() if "," in (name or "") else (name or "?").split()[-1]
    return re.sub(r"[^A-Z]", "", last.upper()) or "PLAYER"


PHOTO_LIB = Path(__file__).resolve().parent / "assets" / "photos" / "library.json"
_LIB = None


def library():
    """Photo library: one entry per player (file, credit, match_names), filled by fetch_photos.py."""
    global _LIB
    if _LIB is None:
        _LIB = json.load(open(PHOTO_LIB)) if PHOTO_LIB.exists() else {}
    return _LIB


def lib_entry(*names):
    """The library entry whose match_names occur in any of names (lower case), or None."""
    ns = [n.lower() for n in names if n]
    for e in library().values():
        if any(m in n for n in ns for m in e["match_names"]):
            return e
    return None


def missing_photos(keys):
    """Names of the given players that have no photo file. A reel never runs without both photos."""
    photos = Path(__file__).resolve().parent / "assets" / "photos"
    return [PLAYERS[k]["name"] for k in keys
            if not PLAYERS[k].get("photo") or not (photos / PLAYERS[k]["photo"]).exists()]


def key_for(name, fed=None):
    n = (name or "").lower()
    for k, p in PLAYERS.items():
        if any(m in n for m in p["match_names"]):
            return k
    if MODE != "event":
        raise ValueError(f"unknown player {name!r}")
    # event mode: anyone not in the event file is registered from the PGN, photo from the library
    k = _slug(name)
    nm = name.split(",")[0].strip().upper() if "," in name else k
    e = lib_entry(n) or {}
    PLAYERS[k] = dict(name=nm, code=(fed or "").upper()[:3], role="", match_names=(n,),
                      photo=e.get("file"), credit=e.get("credit"),
                      **{f: tuple(e[f]) for f in ("face", "avatar", "big_focus", "thumb_box") if f in e})
    return k


def other(k):
    return PAIR[1] if k == PAIR[0] else PAIR[0]


def use_pair(white, black, players=None):
    """Called once the reel's two players are known (players: their entries saved in the reel config)."""
    global PAIR, SCORE_ORDER
    if players:
        for k, p in players.items():
            PLAYERS.setdefault(k, dict(p, match_names=tuple(p.get("match_names", ()))))
    PAIR = (white, black)
    if MODE == "event":
        SCORE_ORDER = (white, black)


def photo_credit(keys=None):
    if MODE != "event":
        return PHOTO_CREDIT
    photos = Path(__file__).resolve().parent / "assets" / "photos"
    cr = [PLAYERS[k]["credit"] for k in (keys or PAIR)
          if PLAYERS[k].get("credit") and PLAYERS[k].get("photo") and (photos / PLAYERS[k]["photo"]).exists()]
    return ("Photos: " + ", ".join(dict.fromkeys(cr)) + " via Wikimedia Commons") if cr else ""


def fmt_pts(x):
    """6.5 -> '6½', 6.0 -> '6', 0.5 -> '½'."""
    whole = int(x)
    half = abs(x - whole) > 0.25
    if half:
        return f"{whole}½" if whole else "½"
    return str(whole)


def ordinal(n):
    return f"{n}{'TH' if 10 <= n % 100 <= 20 else {1: 'ST', 2: 'ND', 3: 'RD'}.get(n % 10, 'TH')}"


def place(table, k):
    """table: {key: points} after the round -> ('1ST', shared?)."""
    me = table[k]
    return ordinal(1 + sum(1 for v in table.values() if v > me)), sum(1 for v in table.values() if v == me) > 1


def match_state(game_no, after, table=None):
    """after: {'S': pts, 'G': pts} once this game is counted."""
    if MODE == "event":
        return dict(kind="event", rounds_left=max(0, GAMES - game_no),
                    leader=None if after[PAIR[0]] == after[PAIR[1]] else max(after, key=after.get))
    leader = max(after, key=after.get)
    if after[leader] >= WIN_SCORE:
        return dict(kind="champion", champion=leader)
    left = GAMES - game_no
    if left <= 0:
        return dict(kind="tiebreak")
    tied = after["S"] == after["G"]
    need = WIN_SCORE - after[leader]
    return dict(kind="running", games_left=left, leader=None if tied else leader, need=need)


def _load_event(path):
    """Event mode: overwrite the match facts above with the event file."""
    global MODE, EV, TOUR_ID, EVENT, GAMES, BASE_CLOCK, INCREMENT, INCREMENT_FROM_MOVE, LONG_THINK
    global CONTROL_MOVE, TT_LOW, LABEL_PREFIX, PLAYERS, SCORE_ORDER, PHOTO_CREDIT, HASHTAGS, PAIR, WIN_SCORE, CLASSIC
    EV = json.load(open(path))
    MODE = "event"
    CLASSIC = bool(EV.get("classic"))
    TOUR_ID = EV.get("tour_id", "")
    EVENT = EV["event"].upper()
    GAMES = int(EV["rounds"])
    WIN_SCORE = 10 ** 6
    BASE_CLOCK = float(EV.get("base_clock", 5400))
    INCREMENT = float(EV.get("increment", 30))
    INCREMENT_FROM_MOVE = int(EV.get("increment_from_move", 1))
    LONG_THINK = float(EV.get("long_think", 1200 if BASE_CLOCK >= 3600 else 180))
    CONTROL_MOVE = EV.get("control_move")
    TT_LOW = float(EV.get("time_trouble", 60))
    LABEL_PREFIX = EV.get("label_prefix", "ROUND").upper()
    HASHTAGS = EV.get("hashtags", "#Chess #ChessReels")
    PLAYERS = {}
    for k, p in EV.get("players", {}).items():
        PLAYERS[k] = dict(name=p.get("name", k).upper(), code=p.get("code", ""), role=p.get("role", ""),
                          photo=p.get("photo"), credit=p.get("credit"),
                          match_names=tuple(m.lower() for m in p.get("match_names", [k.lower()])),
                          **{f: tuple(p[f]) for f in ("face", "avatar", "big_focus", "thumb_box") if f in p})
        if not PLAYERS[k]["photo"]:  # no photo in the event file: take it from the library
            e = lib_entry(*PLAYERS[k]["match_names"], PLAYERS[k]["name"])
            if e:
                PLAYERS[k].update(photo=e["file"], credit=e.get("credit"),
                                  **{f: tuple(e[f]) for f in ("face", "avatar", "big_focus", "thumb_box") if f in e})
    PAIR = tuple(list(PLAYERS)[:2]) if len(PLAYERS) >= 2 else ("A", "B")
    SCORE_ORDER = PAIR
    PHOTO_CREDIT = ""


if os.environ.get("REEL_EVENT"):
    _load_event(Path(os.environ["REEL_EVENT"]))
