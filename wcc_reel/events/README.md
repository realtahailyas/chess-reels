# Event mode: reels for a tournament round

`match.py` describes the World Championship match by default. Pass `--event events/NAME.json`
to `make.py` and the same pipeline makes reels for a tournament (one board per reel).

```
# live: follow one board of a round and build the reel when it ends
python3 make.py --event events/world_rapid_2026.json --game 3 --round ROUND_ID --player carlsen
# offline: a finished PGN, points before the round, and (optional) the table after it
python3 make.py --event events/london_rapid_2026.json --game 10 --pgn games/x.pgn \
       --score NIEMANN=8,CARLSEN=8 --table events/london_rapid_2026_table_r10.json
```

`--game` is the round number. Live, the points and the table come from the Lichess broadcast
(`tour_id`). `--player` picks the board (any part of a player's name).

## Event file

| field | meaning |
|---|---|
| `event` | header text, e.g. `"WORLD RAPID 2026"` |
| `title`, `short`, `place` | post text; `short` is used on cards (`"WHO WINS *LONDON?*"`) |
| `file_tag` | output file name part |
| `tour_id` | Lichess broadcast tour id |
| `rounds` | number of rounds |
| `base_clock`, `increment`, `increment_from_move` | time control in seconds (rapid 15+10: 900, 10, 1) |
| `control_move` | `40` for classical with a move-40 control, `null` otherwise |
| `long_think` | seconds on one move that make a "burns N minutes" caption (180 for rapid) |
| `time_trouble` | clock in seconds that counts as time trouble (120 for rapid) |
| `vote`, `vote_final` | vote card lines, `*word*` = yellow |
| `hashtags` | event hashtags (the two player names are added) |
| `players` | known players: `name`, `code` (federation, for the flag), `match_names`, `photo` (file in `assets/photos`), `commons` (Wikimedia Commons file name), `credit` |

Players not in the file still work: their name comes from the PGN and their card shows initials.
A player without a photo file gets a placeholder (initials on cards, a big king on full-screen cards)
and no photo credit. `fetch_photos.py events/NAME.json` downloads the `commons` photos (needs
access to Wikimedia, e.g. the `chessreel` cloud environment). Only free-licensed photos, credited.

The approved World Championship reels are unchanged when no event file is given.

## Player photos (required)

A reel never runs with a placeholder: `make.py` stops with exit code 4 and the message
`NO PHOTO: <names>` before any work if either player has no photo file.

Photos come from the library `assets/photos/library.json` (filled by `fetch_photos.py`), or from
`photo` in the event file. The library matches players by `match_names` in the PGN name, so
players not in the event file still get their photo.

- Fill or extend the library (needs en.wikipedia.org, commons.wikimedia.org, upload.wikimedia.org;
  the chessreel environment has them): `python3 fetch_photos.py events/players_top.json`, then
  look at the crops on a contact sheet and commit `assets/photos/`.
- Before choosing a board in a scheduled run (offline):
  `python3 fetch_photos.py --check "Carlsen, Magnus" "Nakamura, Hikaru"` (exit 1 if any is missing),
  then pass a board whose two players both have photos with `--player`.

## Famous old games (classics)

For the days with no live game between well-known GMs, a reel can show a famous old game in the
same format: `python3 make.py --classic byrne-fischer-1956` (output in `--out/classic_ID/`).

- The games: `events/classics.json` (35 games, 1851 to 2023: players, event, city, year, a short
  name for the game, the chessgames.com page the moves came from) and the PGNs in `games/classics/`.
- The reel shows the game's name at the top, the year and the event instead of round and points,
  no clocks (old PGNs have no clock times), and the players' world-champion number where they
  have one. The end cards show the city, the year and how many years ago it was played.
  Long games play faster, so every classic reel stays under 3 minutes.
- Photos: the same rule as above (exit 4 without both photos). Fill the classic players once with
  `python3 fetch_photos.py events/players_classic.json` where Wikimedia opens, check the crops and
  commit `assets/photos/`. A few 19th-century players may have no free photo; their games are skipped.
- Picking the day's game: `python3 classics.py --next USED.json` prints the first game that is not
  in USED.json (a JSON list of ids already posted) and whose two players have photos.
  `python3 classics.py --list` shows every game and whether its photos are there.
