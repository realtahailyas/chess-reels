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
