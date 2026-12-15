"""Famous old games ("classics") for the days with no live top-GM game.

events/classics.json lists the games (PGN in games/classics/) and the players' names and roles.
make.py --classic ID turns one entry into a one-game event file (event mode with "classic": true)
and renders it in the same format as a live reel. Photos come from the library like any event
(fetch_photos.py events/players_classic.json); a game whose players have no photo is not made.

  python3 classics.py --list            # every game, its players and whether both photos exist
  python3 classics.py --next USED.json  # first game not in USED.json (a JSON list of ids) whose photos exist
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "events" / "classics.json"
PHOTOS = ROOT / "assets" / "photos"


def catalog():
    return json.load(open(CATALOG))


def entry(cid):
    for g in catalog()["games"]:
        if g["id"] == cid:
            return g
    raise SystemExit(f"no classic game {cid!r} in {CATALOG}; python3 classics.py --list shows them")


def has_photo(match_names):
    lib = json.load(open(PHOTOS / "library.json")) if (PHOTOS / "library.json").exists() else {}
    for e in lib.values():
        if any(m in n for n in match_names for m in e["match_names"]) and (PHOTOS / e["file"]).exists():
            return True
    return False


def photos_ok(g, cat=None):
    pl = (cat or catalog())["players"]
    return all(has_photo(pl[k]["match_names"]) for k in (g["white"], g["black"]))


def write_event(cid, work):
    """Write work/event.json for one classic; returns (event path, catalog entry)."""
    cat = catalog()
    g = entry(cid)
    pl = cat["players"]
    ev = dict(
        classic=True, id=g["id"], event=g["nickname"], title=g["nickname"].title(), short=g["event"],
        place=g["place"].title(), year=g["year"], source=g["source"], rounds=1, label_prefix="CLASSIC",
        base_clock=7200, increment=0, increment_from_move=1, long_think=10 ** 6, control_move=None, time_trouble=0,
        file_tag="Classic", hashtags="#ChessHistory #ChessLegends #ChessClassics #ChessReels",
        players={k: dict(name=pl[k]["name"], code="", role=pl[k].get("role", ""), match_names=pl[k]["match_names"])
                 for k in (g["white"], g["black"])},
    )
    work.mkdir(parents=True, exist_ok=True)
    path = work / "event.json"
    json.dump(ev, open(path, "w"), indent=1, ensure_ascii=False)
    return path, g


if __name__ == "__main__":
    cat = catalog()
    if sys.argv[1:2] == ["--next"]:
        used = set(json.load(open(sys.argv[2]))) if len(sys.argv) > 2 and Path(sys.argv[2]).exists() else set()
        for g in cat["games"]:
            if g["id"] not in used and photos_ok(g, cat):
                print(g["id"])
                sys.exit(0)
        sys.exit("no unused classic game with both photos")
    for g in cat["games"]:
        ok = "photos ok " if photos_ok(g, cat) else "NO PHOTO  "
        print(f"{ok} {g['id']:32} {cat['players'][g['white']]['name']} vs {cat['players'][g['black']]['name']}, "
              f"{g['event']} ({g['year']})")
