#!/usr/bin/env python3
"""Fit the 3:00 music bed to the video, section by section, with bar-aligned loops
(longer game) or bar-aligned cuts (shorter game), so the urgency, the climax and the
ending land on the right moments.

python3 music_build.py CONFIG      -> WORK/render/music_fit.wav

Source track: $WCC_MUSIC, or the first of MUSIC_CANDIDATES that exists.
Section map of the track (84 BPM, 4/4): 0-90 build, 90-148 urgency, 148-172 climax, 172-end outro.
"""
import json
import math
import os
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
MUSIC_CANDIDATES = [
    ROOT / "assets/music/wcc_bed_84bpm.mp3",
    ROOT.parent.parent / "chessreel-status/wcc_reel_media/wcc_bed_84bpm.mp3",
]
SR = 48000
BAR = 4 * 60 / 84
SECTIONS = [(0.0, 90.0), (90.0, 148.0), (148.0, 172.0)]
OUTRO = 172.0


MEDIA_REPO = ROOT.parent.parent / "chessreel-status"
MEDIA_BRANCH = "ccr-e6efc1e4-5i3i8g"
MEDIA_PATH = "wcc_reel_media/wcc_bed_84bpm.mp3"


def music_source():
    if os.environ.get("WCC_MUSIC"):
        return Path(os.environ["WCC_MUSIC"])
    for p in MUSIC_CANDIDATES:
        if p.exists():
            return p
    # the private repo may be checked out on another branch: read the file from the media branch
    dst = MUSIC_CANDIDATES[0]
    if (MEDIA_REPO / ".git").exists():
        subprocess.run(["git", "-C", str(MEDIA_REPO), "fetch", "-q", "origin", MEDIA_BRANCH], check=False)
        r = subprocess.run(["git", "-C", str(MEDIA_REPO), "show", f"origin/{MEDIA_BRANCH}:{MEDIA_PATH}"],
                           capture_output=True)
        if r.returncode == 0 and r.stdout:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(r.stdout)
            print("music bed taken from", MEDIA_REPO.name, MEDIA_BRANCH)
            return dst
    sys.exit("music bed not found: set WCC_MUSIC or put it at " + str(dst))


def decode(path, cache):
    if not cache.exists():
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                             capture_output=True, check=True).stdout
        cache.write_bytes(raw)
    return np.fromfile(cache, dtype=np.float32).reshape(-1, 2).astype(np.float64)


class Track:
    def __init__(self, x):
        self.x = x
        mono = x.mean(1)
        hop, win = 480, 2048
        frames = np.lib.stride_tricks.sliding_window_view(mono, win)[::hop]
        spec = np.abs(np.fft.rfft(frames * np.hanning(win), axis=1))
        self.flux = np.maximum(0, np.diff(np.log1p(spec), axis=0)).sum(1)
        self.bands = np.log1p(spec[:, :400].reshape(len(spec), 40, 10).sum(2))

    def sim(self, t1, t2, w=3.0):
        a, b, n = int(t1 * 100), int(t2 * 100), int(w * 100)
        fa, fb = self.flux[a - n:a + n], self.flux[b - n:b + n]
        fa = (fa - fa.mean()) / (fa.std() + 1e-9)
        fb = (fb - fb.mean()) / (fb.std() + 1e-9)
        c1 = float(np.mean(fa * fb))
        c2 = float(np.corrcoef(self.bands[a - n // 3:a + n // 3].mean(0), self.bands[b - n // 3:b + n // 3].mean(0))[0, 1])
        return c1 + c2

    def best_jump(self, s0, s1, nb):
        """Best (score, ta, L): a point ta and a lag L ~ nb bars such that ta and ta+L sound alike."""
        L0 = nb * BAR
        best = None
        for ta in np.arange(s0 + 3.2, s1 - L0 - 3.2, 0.12):
            for L in np.arange(L0 - 0.12, L0 + 0.12, 0.01):
                sc = self.sim(ta, ta + L)
                if best is None or sc > best[0]:
                    best = (sc, ta, L)
        return best


def plan_single(extra_bars, max_loop):
    """Loop length nb and repeats so nb * reps is the nearest whole number of bars."""
    best = None
    for eb in (int(np.floor(extra_bars)), int(np.ceil(extra_bars))):
        if eb <= 0:
            continue
        for nb in range(max_loop, 1, -1):
            if eb % nb == 0:
                cand = (abs(eb - extra_bars), -nb, nb, eb // nb)
                if best is None or cand < best:
                    best = cand
                break
    if best is None:
        return None
    return best[2], best[3]


def fit_section(tr, s0, s1, target, log):
    """Source intervals that play section [s0, s1] in about `target` seconds."""
    sec = s1 - s0
    extra_bars = (target - sec) / BAR
    max_loop = int((sec - 6.5) / BAR)
    if -0.5 < extra_bars < 1.0:
        return [(s0, s1)], sec
    if extra_bars < 0:  # cut whole bars out of the middle
        nb = min(int(round(-extra_bars)), int((sec - 6.4) / BAR) - 1)
        if nb < 1:
            return [(s0, s1)], sec
        sc, ta, L = tr.best_jump(s0, s1, nb)
        log(f"section {s0:.0f}-{s1:.0f}: cut {nb} bars at {ta:.2f}s (lag {L:.3f}, score {sc:.2f})")
        return [(s0, ta), (ta + L, s1)], sec - L
    if extra_bars <= max_loop + 0.5:
        nb, reps = plan_single(extra_bars, max_loop)
        sc, ta, L = tr.best_jump(s0, s1, nb)
        log(f"section {s0:.0f}-{s1:.0f}: loop {nb} bars x{reps} at {ta:.2f}s lag {L:.3f} (score {sc:.3f})")
        pieces = [(s0, ta + L)] + [(ta, ta + L)] * (reps - 1) + [(ta, s1)]
        return pieces, sec + reps * L
    # two different loops so no phrase repeats many times; repeat the pair for very long games
    eb = int(round(extra_bars))
    reps = max(1, math.ceil(eb / (2 * max_loop)))
    per = max(2, int(round(eb / reps)))
    nb1, nb2 = per // 2, per - per // 2
    j1 = tr.best_jump(s0, s0 + 3.2 + 8 + nb1 * BAR + 3.2, nb1)
    j2 = j1 and tr.best_jump(j1[1] + 6.0 - 3.2, s1, nb2)
    if not j2:  # section too short for two loops: repeat one loop instead
        nb, reps = plan_single(extra_bars, max_loop)
        sc, ta, L = tr.best_jump(s0, s1, nb)
        log(f"section {s0:.0f}-{s1:.0f}: loop {nb} bars x{reps} at {ta:.2f}s lag {L:.3f} (score {sc:.3f})")
        pieces = [(s0, ta + L)] + [(ta, ta + L)] * (reps - 1) + [(ta, s1)]
        return pieces, sec + reps * L
    (sc1, ta1, L1), (sc2, ta2, L2) = j1, j2
    log(f"section {s0:.0f}-{s1:.0f}: loops {nb1} bars at {ta1:.2f} (lag {L1:.3f}, {sc1:.2f}) "
        f"+ {nb2} bars at {ta2:.2f} (lag {L2:.3f}, {sc2:.2f}) x{reps}")
    pieces = ([(s0, ta1 + L1)] + [(ta1, ta1 + L1)] * (reps - 1)
              + [(ta1, ta2 + L2)] + [(ta2, ta2 + L2)] * (reps - 1) + [(ta2, s1)])
    return pieces, sec + reps * (L1 + L2)


def render(x, pieces):
    XF = int(1.2 * SR)
    out = np.zeros((0, 2))
    prev_end = None
    seams = []
    for a, b in pieces:
        ia, ib = int(a * SR), int(b * SR)
        if prev_end is not None and abs(a - prev_end) > 1e-6:
            # jump: equal-power crossfade centred on the seam
            seams.append(len(out) / SR)
            k = np.linspace(0, 1, XF)[:, None]
            tail_prev = x[int(prev_end * SR):int(prev_end * SR) + XF // 2]
            out = np.concatenate([out, tail_prev])
            seg = x[ia - XF // 2: ib]
            mixzone = out[-XF:] * np.cos(k * np.pi / 2) + seg[:XF] * np.sin(k * np.pi / 2)
            out = np.concatenate([out[:-XF], mixzone, seg[XF:]])
        else:
            out = np.concatenate([out, x[ia:ib]])
        prev_end = b
    return out, seams


def main():
    cfg_path = Path(sys.argv[1]).resolve()
    cfg = json.load(open(cfg_path))
    work = cfg_path.parent
    tl = json.load(open(work / "render/timeline.json"))
    plies = dict(tl["plies"])
    mu = cfg.get("music", {})
    T_e = tl["score_end"] + 0.5                      # ending during the call-to-action
    T_u = plies.get(mu.get("urgency_ply"), tl["board_end"] * 0.45)
    T_c = plies.get(mu.get("climax_ply"), tl["board_end"] * 0.85)
    T_u = max(T_u, 12.0)
    T_c = min(max(T_c, T_u + 10.0), T_e - 10.0)
    # the 24 s climax can stretch by one loop at most: in a long ending it starts later
    # and the urgency section takes the extra time
    c0, c1 = SECTIONS[2]
    T_c = max(T_c, T_e - ((c1 - c0) + (int((c1 - c0 - 6.5) / BAR) + 0.5) * BAR))
    T_u = min(T_u, T_c - 10.0)
    src = music_source()
    cache = Path(os.environ.get("WCC_CACHE", ROOT / "work/cache"))
    cache.mkdir(parents=True, exist_ok=True)
    x = decode(src, cache / (src.stem + "_48k.f32"))
    tr = Track(x)
    pieces, cursor = [], 0.0
    for (s0, s1), tgt_abs in zip(SECTIONS, (T_u, T_c, T_e)):
        p, length = fit_section(tr, s0, s1, tgt_abs - cursor, print)  # drift is absorbed by the next section
        pieces += p
        cursor += length
        print(f"   section ends at {cursor:.2f}s (target {tgt_abs:.2f}s)")
    pieces.append((OUTRO, len(x) / SR))
    out, seams = render(x, pieces)
    print("music length", round(len(out) / SR, 2), "video", tl["total"], "seams", [round(s, 2) for s in seams])
    pcm = (np.clip(out, -1, 1) * 32767).astype(np.int16)
    dst = work / "render/music_fit.wav"
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print("wrote", dst)


if __name__ == "__main__":
    main()
