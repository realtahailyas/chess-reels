#!/usr/bin/env python3
"""Follow a WCC 2026 game live on Lichess and build its reel the moment it ends.

python3 make.py --game 12 --round vRbnvNEi            # live: poll, analyse, render at the end
python3 make.py --game 11 --pgn games/game11.pgn       # offline: a finished PGN

While the game runs it polls the Lichess broadcast every --poll seconds. When the
result comes in it analyses the game with Stockfish (depth 18, about a minute; with
--live-eval it analyses each move as it is played instead). Then: story -> timeline -> music -> 4 parallel render chunks
(+ audio mix) -> loudness -> mux -> thumbnail -> contact sheet -> post text.

Tournaments (event mode): add --event events/NAME.json and pick the board with --player:
python3 make.py --event events/world_rapid_2026.json --game 3 --round ROUNDID --player carlsen
python3 make.py --event events/london_rapid_2026.json --game 10 --pgn games/x.pgn \
       --score NIEMANN=8,CARLSEN=8 --table events/london_rapid_2026_table_r10.json
--game is then the round number. Without --score/--table the points come from the broadcast.

Famous old games (days with no live top-GM game): python3 make.py --classic byrne-fischer-1956
The ids are in events/classics.json (python3 classics.py --list); output goes to --out/classic_ID/.

Exit codes: 0 done, 3 still running when --max-minutes ran out (start it again), 4 no photo, 1 error.
Outputs: --out/gameN/ (mp4, thumbnail, post.md, contact sheet).
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import chess
import chess.engine
import chess.pgn

CLASSIC = None  # (event file, catalog entry) with --classic
if "--classic" in sys.argv[:-1]:  # a famous old game: a one-game event file, written before match.py is imported
    import classics
    _w = next((sys.argv[i + 1] for i, x in enumerate(sys.argv[:-1]) if x == "--work"), str(Path(__file__).resolve().parent / "work"))
    _cid = sys.argv[sys.argv.index("--classic") + 1]
    CLASSIC = classics.write_event(_cid, Path(_w) / f"classic_{_cid}")
    os.environ["REEL_EVENT"] = str(CLASSIC[0].resolve())
elif "--event" in sys.argv[:-1]:  # must be set before match.py is imported (render subprocesses inherit it)
    os.environ["REEL_EVENT"] = str(Path(sys.argv[sys.argv.index("--event") + 1]).resolve())
import match as M
import story
import post

ROOT = Path(__file__).resolve().parent
UA = "wcc-reel-generator/1.0 (chess-reels)"
STOCKFISH = shutil.which("stockfish") or "/usr/games/stockfish"
DEPTH = 18


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def http(url, tries=4):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8")
        except Exception as e:  # network blips: retry with backoff
            if k == tries - 1:
                raise
            log(f"fetch failed ({e}); retrying")
            time.sleep(5 * (k + 1))


def round_pgn(round_id):
    return http(f"https://lichess.org/api/broadcast/round/{round_id}.pgn")


def pick_game(txt, player=None):
    """The game of `player` from a round PGN with many boards (first game when no player is given)."""
    f = io.StringIO(txt)
    while True:
        g = chess.pgn.read_game(f)
        if g is None:
            return None
        if not player or player.lower() in (g.headers.get("White", "") + " " + g.headers.get("Black", "")).lower():
            return g


def round_no(h):
    try:
        return int(str(h.get("Round", "0")).split(".")[0])
    except ValueError:
        return 0


def event_points(game_no):
    """Event mode: {name: points} for the whole field before this round and after it (finished games only)."""
    txt = http(f"https://lichess.org/api/broadcast/{M.TOUR_ID}.pgn")
    before, after = {}, {}
    f = io.StringIO(txt)
    while True:
        h = chess.pgn.read_headers(f)
        if h is None:
            break
        r, res = round_no(h), h.get("Result", "*")
        for nm in (h.get("White"), h.get("Black")):
            before.setdefault(nm, 0.0)
            after.setdefault(nm, 0.0)
        if r > game_no or res not in ("1-0", "0-1", "1/2-1/2"):
            continue
        pw = {"1-0": 1.0, "0-1": 0.0}.get(res, 0.5)
        for tab in ((before, after) if r < game_no else (after,)):
            tab[h["White"]] += pw
            tab[h["Black"]] += 1 - pw
    return before, after


def score_before(game_no):
    """Sum every finished classical game before this one from the broadcast."""
    txt = http(f"https://lichess.org/api/broadcast/{M.TOUR_ID}.pgn")
    pts = {"S": 0.0, "G": 0.0}
    f = io.StringIO(txt)
    seen = set()
    while True:
        g = chess.pgn.read_headers(f)
        if g is None:
            break
        try:
            rnd = int(str(g.get("Round", "0")).split(".")[0])
        except ValueError:
            continue
        res = g.get("Result", "*")
        if rnd >= game_no or res == "*" or rnd in seen:
            continue
        seen.add(rnd)
        w, b = M.key_for(g["White"]), M.key_for(g["Black"])
        if res == "1-0":
            pts[w] += 1
        elif res == "0-1":
            pts[b] += 1
        elif res == "1/2-1/2":
            pts[w] += 0.5
            pts[b] += 0.5
    missing = [r for r in range(1, game_no) if r not in seen]
    if missing:
        log(f"warning: no result found for games {missing}")
    return pts


class Analyser:
    """Stockfish evals cached by FEN, so a live game is analysed move by move."""

    def __init__(self, cache_path):
        self.cache_path = cache_path
        self.cache = json.load(open(cache_path)) if cache_path.exists() else {}
        self.eng = None

    def _engine(self):
        if self.eng is None:
            self.eng = chess.engine.SimpleEngine.popen_uci(STOCKFISH)
            self.eng.configure({"Threads": 4, "Hash": 256})
        return self.eng

    def eval(self, board):
        key = board.fen()
        if key not in self.cache:
            if board.is_checkmate():
                self.cache[key] = {"mate": 0, "cp": -10000 if board.turn == chess.WHITE else 10000}
            elif board.is_game_over():
                self.cache[key] = {"cp": 0}
            else:
                info = self._engine().analyse(board, chess.engine.Limit(depth=DEPTH))
                s = info["score"].white()
                self.cache[key] = ({"mate": s.mate(), "cp": 10000 if s.mate() > 0 else -10000} if s.is_mate()
                                   else {"cp": s.score()})
            json.dump(self.cache, open(self.cache_path, "w"))
        return self.cache[key]

    def game(self, game):
        b = game.board()
        out = [self.eval(b)]
        for n in game.mainline():
            b.push(n.move)
            out.append(self.eval(b))
        return out

    def close(self):
        if self.eng is not None:
            self.eng.quit()
            self.eng = None


def follow(round_id, work, an, poll, max_minutes, live_eval=False):
    """Poll until the game has a result. Returns the PGN text, or None on timeout.

    With live_eval the new positions are analysed while the game runs; by default the
    whole game is analysed once, after the result (about a minute for 70 moves)."""
    t_end = time.time() + max_minutes * 60
    last_plies = -1
    while True:
        try:
            txt = round_pgn(round_id)
        except Exception as e:
            log(f"lichess unreachable: {e}")
            txt = ""
        g = pick_game(txt, PLAYER) if txt.strip() else None
        if g is not None:
            res = g.headers.get("Result", "*")
            nply = len(list(g.mainline_moves()))
            if nply != last_plies:
                if live_eval:
                    an.game(g)  # analyse what is new
                last = list(g.mainline())
                clocks = ""
                if last:
                    b = g.board()
                    for mv in g.mainline_moves():
                        san = b.san(mv)
                        b.push(mv)
                    clocks = f"last {(nply + 1) // 2}{'.' if nply % 2 else '...'}{san}"
                log(f"{nply} plies, result {res} {clocks}")
                last_plies = nply
                (work / "live.pgn").write_text(txt)
            if res in ("1-0", "0-1", "1/2-1/2"):
                log(f"GAME OVER: {res} after {(nply + 1) // 2} moves")
                return txt
        if time.time() > t_end:
            return None
        time.sleep(poll)


PLAYER = None


def run(cmd, logf=None):
    log("$", " ".join(str(c) for c in cmd))
    if logf:
        with open(logf, "w") as f:
            subprocess.run(cmd, check=True, stdout=f, stderr=subprocess.STDOUT, cwd=ROOT)
    else:
        subprocess.run(cmd, check=True, cwd=ROOT)


def loudness(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True)
    lines = r.stderr.splitlines()
    i_line = [l for l in lines if l.strip().startswith("I:")][-1]
    p_line = [l for l in lines if l.strip().startswith("Peak:")][-1]
    return float(i_line.split()[1]), float(p_line.split()[1])


def build(cfg_path, out_dir, base_name, chunks=4):
    work = cfg_path.parent
    rd = work / "render"
    rd.mkdir(exist_ok=True)
    t0 = time.time()
    run([sys.executable, "reel.py", cfg_path, "--timeline"])
    run([sys.executable, "music_build.py", cfg_path])
    procs = [subprocess.Popen([sys.executable, "reel.py", str(cfg_path), "--chunk", str(i), str(chunks)],
                              stdout=open(rd / f"chunk_{i}.log", "w"), stderr=subprocess.STDOUT, cwd=ROOT)
             for i in range(chunks)]
    log(f"rendering {chunks} chunks in parallel")
    run([sys.executable, "audio.py", cfg_path])
    # master to about -14 LUFS without pumping: plain gain, then a peak limiter with auto-level off
    i_raw, _ = loudness(rd / "mix_raw.wav")
    gain = -14.0 - i_raw + 0.4
    af = f"volume={gain:.2f}dB,alimiter=limit=0.72:attack=1:release=80:level=false"
    run(["ffmpeg", "-v", "error", "-y", "-i", rd / "mix_raw.wav", "-af", af, "-ar", "48000", rd / "mix.wav"])
    i_mix, p_mix = loudness(rd / "mix.wav")
    log(f"audio: {i_raw:.1f} LUFS raw -> {i_mix:.1f} LUFS, peak {p_mix:.1f} dBFS (gain {gain:+.1f} dB)")
    for i, p in enumerate(procs):
        if p.wait() != 0:
            raise SystemExit(f"chunk {i} failed: see {rd / f'chunk_{i}.log'}")
    log(f"render done in {time.time() - t0:.0f}s")
    (rd / "concat.txt").write_text("".join(f"file '{rd / f'chunk_{i}.mp4'}'\n" for i in range(chunks)))
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", rd / "concat.txt", "-c", "copy",
         rd / "video_noaudio.mp4"])
    out_dir.mkdir(parents=True, exist_ok=True)
    mp4 = out_dir / f"{base_name}.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-i", rd / "video_noaudio.mp4", "-i", rd / "mix.wav", "-map", "0:v", "-map",
         "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart",
         mp4])
    thumb = out_dir / f"{base_name}_Thumbnail.jpg"
    run([sys.executable, "thumb.py", cfg_path, thumb])
    sheet = contact_sheet(mp4, cfg_path, out_dir / f"{base_name}_contact_sheet.jpg")
    log(f"built in {time.time() - t0:.0f}s: {mp4}")
    return mp4, thumb, sheet


def contact_sheet(mp4, cfg_path, dst):
    """12 frames (each caption moment + the end cards) for a quick visual check."""
    tl = json.load(open(cfg_path.parent / "render/timeline.json"))
    cfg = json.load(open(cfg_path))
    plies = dict((int(p), s) for p, s in tl["plies"])
    times = [2.0]
    for k in sorted(int(x) for x in cfg["specials"]):
        sp = cfg["specials"][str(k)]
        # the caption is fully in after its pop: think phase + move animation + ~1 s
        times.append(plies[k] + sp.get("think", 0.75) + 0.34 + 1.0)
    times += [tl["board_end"] + 2.0, tl["result_end"] + 2.5, tl["score_end"] + 3.0]
    times = times[:16]
    from PIL import Image
    tiles = []
    for t in times:
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1", "-f", "image2pipe",
                            "-vcodec", "png", "-"], capture_output=True)
        if r.stdout:
            tiles.append(Image.open(io.BytesIO(r.stdout)).convert("RGB").resize((270, 480)))
    cols = 6
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 270, rows * 480), (30, 30, 30))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * 270, (i // cols) * 480))
    sheet.save(dst, quality=88)
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", type=int, help="game (WCC) or round (event) number; not with --classic")
    ap.add_argument("--classic", help="a famous old game by its id in events/classics.json")
    ap.add_argument("--round", help="Lichess broadcast round id (live mode)")
    ap.add_argument("--pgn", help="finished PGN file (offline mode)")
    ap.add_argument("--score", help="score before this game, e.g. S=6,G=5 (default: from the broadcast)")
    ap.add_argument("--label", default=None, help="header label, default 'GAME N' ('ROUND N' for an event)")
    ap.add_argument("--event", help="event file (tournament mode), e.g. events/world_rapid_2026.json")
    ap.add_argument("--player", help="event mode: the board to follow, by a player's name (e.g. carlsen)")
    ap.add_argument("--table", help="event mode, offline: JSON {name: points} for the field after this round")
    ap.add_argument("--poll", type=int, default=20)
    ap.add_argument("--live-eval", action="store_true", help="analyse moves while the game runs")
    ap.add_argument("--max-minutes", type=float, default=112)
    ap.add_argument("--out", default="/home/user/wcc_outputs")
    ap.add_argument("--work", default=str(ROOT / "work"))
    a = ap.parse_args()

    global PLAYER
    PLAYER = a.player
    if CLASSIC:
        g_ = CLASSIC[1]
        a.game, a.pgn, a.label = 1, str(ROOT / g_["pgn"]), str(g_["year"])
        a.score = f"{g_['white']}=0,{g_['black']}=0"
    elif a.game is None:
        ap.error("--game is required (or --classic ID)")
    n = a.game
    slot = f"classic_{CLASSIC[1]['id']}" if CLASSIC else f"game{n}"
    work = Path(a.work) / slot
    work.mkdir(parents=True, exist_ok=True)
    an = Analyser(work / "eval_cache.json")
    if a.pgn:
        txt = Path(a.pgn).read_text()
    else:
        txt = follow(a.round, work, an, a.poll, a.max_minutes, a.live_eval)
        if txt is None:
            an.close()
            log(f"STILL RUNNING: game {n} not finished after {a.max_minutes:.0f} min; start make.py again")
            sys.exit(3)
    t_end = time.time()
    g = pick_game(txt, a.player)
    if M.MODE == "event":  # both photos must exist before any work is done
        ks = [M.key_for(g.headers.get(c, "?"), g.headers.get(c + "Fed")) for c in ("White", "Black")]
        miss = M.missing_photos(ks)
        if miss:
            an.close()
            log("NO PHOTO: " + ", ".join(miss) + ". Add the photo with fetch_photos.py where Wikimedia opens, "
                "commit assets/photos and run again (or pick a board whose players have photos: "
                "fetch_photos.py --check).")
            sys.exit(4)
    pgn_path = work / f"game{n}.pgn"
    pgn_path.write_text(str(g) + "\n")
    evals = an.game(g)
    an.close()
    json.dump(evals, open(work / f"game{n}_evals.json", "w"))
    log(f"evals ready ({len(evals)} positions) {time.time() - t_end:.0f}s after the result")

    table = json.load(open(a.table)) if a.table else None
    if a.score:
        sb = {kv.split("=")[0]: float(kv.split("=")[1]) for kv in a.score.split(",")}
    elif M.MODE == "event":
        tb, table_live = event_points(n)
        sb = {g.headers["White"]: tb.get(g.headers["White"], 0.0), g.headers["Black"]: tb.get(g.headers["Black"], 0.0)}
        table = table or table_live
    else:
        sb = score_before(n)
    log("score before the game:", sb)
    cfg = story.build(n, pgn_path, work / f"game{n}_evals.json", sb, a.label, table)
    cfg_path = work / f"game{n}.json"
    json.dump(cfg, open(cfg_path, "w"), indent=1, ensure_ascii=False)
    for e in cfg["events"]:
        log(f"  story: ply {e['p']} {e['move']} {e['kind']}")

    w, b = M.PLAYERS[cfg["white"]]["name"].title(), M.PLAYERS[cfg["black"]]["name"].title()
    tag = M.EV.get("file_tag", "Event") if M.MODE == "event" else "WCC2026"
    word = M.LABEL_PREFIX.title()
    base = f"{w}_vs_{b}_{tag}_{word}{n}" if not a.label else f"{w}_vs_{b}_{tag}_{a.label.title().replace(' ', '')}"
    if CLASSIC:
        base = base.replace(" ", "").replace(".", "")
    out_dir = Path(a.out) / slot
    mp4, thumb, sheet = build(cfg_path, out_dir, base)
    post_md = out_dir / "post.md"
    post_md.write_text(post.write(cfg))
    i_out, p_out = loudness(mp4)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                               capture_output=True, text=True).stdout.strip())
    log(f"DONE in {time.time() - t_end:.0f}s after the result: {mp4} ({dur:.0f}s, {mp4.stat().st_size / 1e6:.1f} MB, "
        f"{i_out:.1f} LUFS, peak {p_out:.1f})")
    print(json.dumps(dict(video=str(mp4), thumbnail=str(thumb), contact_sheet=str(sheet), post=str(post_md),
                          seconds_after_result=round(time.time() - t_end))))


if __name__ == "__main__":
    main()
