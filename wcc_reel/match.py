"""Facts about the FIDE World Championship 2026 match that every reel shares."""

TOUR_ID = "qfkdt8mn"          # Lichess broadcast: FIDE World Chess Championship 2026
EVENT = "WORLD CHAMPIONSHIP 2026"
GAMES = 14                    # classical games
WIN_SCORE = 7.5               # first to 7½ wins the title
BASE_CLOCK = 7200             # 120 minutes
INCREMENT_FROM_MOVE = 41      # +30 s per move from move 41
INCREMENT = 30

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


def key_for(name):
    n = (name or "").lower()
    for k, p in PLAYERS.items():
        if any(m in n for m in p["match_names"]):
            return k
    raise ValueError(f"unknown player {name!r}")


def other(k):
    return "S" if k == "G" else "G"


def fmt_pts(x):
    """6.5 -> '6½', 6.0 -> '6', 0.5 -> '½'."""
    whole = int(x)
    half = abs(x - whole) > 0.25
    if half:
        return f"{whole}½" if whole else "½"
    return str(whole)


def match_state(game_no, after):
    """after: {'S': pts, 'G': pts} once this game is counted."""
    leader = max(after, key=after.get)
    if after[leader] >= WIN_SCORE:
        return dict(kind="champion", champion=leader)
    left = GAMES - game_no
    if left <= 0:
        return dict(kind="tiebreak")
    tied = after["S"] == after["G"]
    need = WIN_SCORE - after[leader]
    return dict(kind="running", games_left=left, leader=None if tied else leader, need=need)
