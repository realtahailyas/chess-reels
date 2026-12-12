#!/usr/bin/env python3
"""Download the free-licensed player photos an event file lists (field "commons").

python3 fetch_photos.py events/london_rapid_2026.json

Each photo is saved as assets/photos/<photo> from Wikimedia Commons (Special:FilePath, 1600 px wide).
Check the licence on the file page and keep "credit" in the event file in step with it.
Focus points (face, avatar, big_focus, thumb_box) default to the upper middle of the photo;
set them in the event file if a crop looks wrong on the contact sheet.
"""
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UA = "chess-reels-photo-fetch/1.0"


def main():
    ev = json.load(open(sys.argv[1]))
    for k, p in ev.get("players", {}).items():
        if not p.get("commons") or not p.get("photo"):
            continue
        dst = ROOT / "assets" / "photos" / p["photo"]
        if dst.exists():
            print(f"{k}: have {dst.name}")
            continue
        url = ("https://commons.wikimedia.org/wiki/Special:FilePath/"
               + urllib.parse.quote(p["commons"].replace(" ", "_")) + "?width=1600")
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            dst.write_bytes(r.read())
        print(f"{k}: saved {dst.name} ({dst.stat().st_size // 1024} KB), credit: {p.get('credit')}")


if __name__ == "__main__":
    main()
