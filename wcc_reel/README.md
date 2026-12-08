# wcc_reel: World Championship 2026 game reels

Turns a game of the FIDE World Championship 2026 (Gukesh vs Sindarov) into a 9:16
Facebook reel. The board plays every real move at a human pace (about 1.5 to 2.7 s a
move, longer when the player really thought longer), with the real clocks, a live
horizontal Stockfish eval bar, captions on the key moments, synthesized sound effects
and a music bed. The reel ends on a result card, a match score card and a "comment 1 or
2" vote card. It also makes a thumbnail and the Facebook post text.

It can follow a game live and build everything about 4 minutes after the result
(Stockfish runs once on the finished game, then the render).

## Run

```bash
bash setup.sh                                          # Stockfish, FFmpeg, python-chess, cairosvg, scipy

# live: poll the Lichess broadcast round, analyse + build when the game ends
python3 make.py --game 12 --round vRbnvNEi

# offline: a finished PGN (score before the game is read from the broadcast unless --score)
python3 make.py --game 11 --pgn games/game11.pgn --score S=6,G=4
```

Outputs go to `/home/user/wcc_outputs/gameN/` (change with `--out`):
`<White>_vs_<Black>_WCC2026_GameN.mp4`, `..._Thumbnail.jpg`, `..._contact_sheet.jpg`
(one frame per caption, for a quick check) and `post.md` (title options, description,
5 hashtags).

`make.py` exits with code 3 if `--max-minutes` (default 112) runs out before the game
ends; start it again and it carries on from its eval cache.

Lichess round ids for the remaining games: Game 12 `vRbnvNEi`, Game 13 `S4C6oJ1k`,
Game 14 `MDkKXuQD` (tour `qfkdt8mn`).

## Music

The music bed is an original ElevenLabs track (84 BPM). It is not in this public repo:
the pipeline looks for it at `$WCC_MUSIC`, `assets/music/wcc_bed_84bpm.mp3`, or
`../../chessreel-status/wcc_reel_media/wcc_bed_84bpm.mp3` (private repo, branch
`ccr-e6efc1e4-5i3i8g`). `music_build.py` fits it to each video with bar-aligned loops or
cuts, so the urgency, the climax and the ending land on the right moments.

## How it works

| File | Job |
|---|---|
| `make.py` | live follow + Stockfish (depth 18, cached by FEN), then the whole build |
| `story.py` | reads the story off the game: long thinks, time trouble, eval swings, the moment it became winning, queen trade, sacrifice, material won, passed pawn, promotion, result. Picks up to ~10 moments and writes the reel config |
| `reel.py` | renders frames (Pillow) into H.264; `--timeline`, `--preview t1,t2`, `--chunk i n` |
| `music_build.py` | fits the music bed to the timeline |
| `audio.py` | sound effects from the timeline + music with ducking |
| `thumb.py` | thumbnail: winner warm on the right, red clock (time-trouble wins) or match score |
| `post.py` | Facebook title, description and hashtags |
| `match.py` | match facts: players, photos, 14 games, first to 7½ |

`games/game11.json` is the hand-written story of the approved Game 11 reel. It renders
the same frames, music, mix and thumbnail as the version that was posted:

```bash
python3 reel.py games/game11.json --timeline && python3 music_build.py games/game11.json
```

To change a caption, edit `specials` in the game's config JSON and run `make.py` again
with `--pgn work/gameN/gameN.pgn`.

## Credits

Fonts: Anton and Montserrat (SIL Open Font License, see `assets/fonts/`).
Photos: see `assets/photos/CREDITS.md` (CC BY-SA; the credit line is on the end card).
Game data: Lichess broadcast API.
