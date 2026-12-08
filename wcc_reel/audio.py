#!/usr/bin/env python3
#!/usr/bin/env python3
"""Sound design + music mix for a game reel.

python3 audio.py CONFIG   -> WORK/render/mix_raw.wav (48 kHz stereo, before loudness mastering)
"""
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt, fftconvolve

WORK = Path(sys.argv[1]).resolve().parent
SR = 48000
rng = np.random.default_rng(11)

tl = json.load(open(WORK / "render/timeline.json"))
TOTAL = tl["total"]
N = int(TOTAL * SR) + SR


def env_exp(n, tau):
    return np.exp(-np.arange(n) / (tau * SR))


def bp(x, lo, hi, order=2):
    sos = butter(order, [lo, hi], btype="band", fs=SR, output="sos")
    return sosfilt(sos, x)


def lp(x, f, order=2):
    return sosfilt(butter(order, f, btype="low", fs=SR, output="sos"), x)


def hp(x, f, order=2):
    return sosfilt(butter(order, f, btype="high", fs=SR, output="sos"), x)


def norm(x, peak):
    m = np.max(np.abs(x)) + 1e-9
    return x / m * peak


def sine(f, n, phase=0.0):
    return np.sin(2 * np.pi * np.cumsum(np.broadcast_to(f, (n,))) / SR + phase)


IR = None


def reverb(x, wet=0.25, seconds=1.1):
    global IR
    if IR is None:
        n = int(seconds * SR)
        IR = rng.normal(0, 1, n) * env_exp(n, seconds / 5)
        IR = lp(IR, 5000)
        IR /= np.sqrt(np.sum(IR ** 2))
    tail = fftconvolve(x, IR)[: len(x) + len(IR) - 1]
    out = np.zeros(len(tail))
    out[: len(x)] += x
    return out * (1 - wet) + tail * wet


# ---------------------------------------------------------------- sfx
def sfx_move(var=0):
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    f0 = 1.0 + 0.04 * (var % 3 - 1)
    body = (0.9 * np.sin(2 * np.pi * 820 * f0 * t) * env_exp(n, 0.018)
            + 0.55 * np.sin(2 * np.pi * 1540 * f0 * t) * env_exp(n, 0.011)
            + 0.25 * np.sin(2 * np.pi * 2900 * f0 * t) * env_exp(n, 0.006))
    thump = 0.7 * np.sin(2 * np.pi * 150 * t) * env_exp(n, 0.022)
    click = hp(rng.normal(0, 1, n), 2500) * env_exp(n, 0.0025) * 0.8
    x = body + thump + click
    x[:48] *= np.linspace(0, 1, 48)
    return norm(x, 0.42)


def sfx_capture():
    a = sfx_move(0)
    b = sfx_move(2) * 1.1
    n = len(a) + int(0.04 * SR)
    x = np.zeros(n)
    x[: len(a)] += a * 0.8
    x[int(0.04 * SR):] += b
    return norm(x, 0.55)


def sfx_check():
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    x = (np.sin(2 * np.pi * 1760 * t) + 0.4 * np.sin(2 * np.pi * 2640 * t)) * env_exp(n, 0.07)
    return norm(x, 0.12)


TICK_FLIP = [0]


def sfx_tick():
    n = int(0.05 * SR)
    t = np.arange(n) / SR
    TICK_FLIP[0] ^= 1
    f = 3100 if TICK_FLIP[0] else 2500
    x = np.sin(2 * np.pi * f * t) * env_exp(n, 0.006) + bp(rng.normal(0, 1, n), 3000, 7000) * env_exp(n, 0.002)
    return norm(x, 0.30)


def sfx_heartbeat(seconds=2.2, period=0.72):
    n = int(seconds * SR)
    x = np.zeros(n)
    beat_n = int(0.18 * SR)
    t = np.arange(beat_n) / SR
    beat = np.sin(2 * np.pi * (58 - 18 * t / 0.18) * t) * env_exp(beat_n, 0.05)
    beat = lp(beat, 200)
    k = 0.0
    while k < seconds - 0.4:
        i = int(k * SR)
        x[i:i + beat_n] += beat
        j = i + int(0.17 * SR)
        x[j:j + beat_n] += beat * 0.7
        k += period
    return norm(x, 0.55)


def sfx_whoosh(seconds=0.45):
    n = int(seconds * SR)
    noise = rng.normal(0, 1, n)
    # sweep bandpass by crossfading a few bands
    out = np.zeros(n)
    bands = [(250, 700), (600, 1500), (1300, 3200), (2800, 6500)]
    pos = np.linspace(0, len(bands) - 1, n)
    for k, (lo, hi) in enumerate(bands):
        w = np.clip(1 - np.abs(pos - k), 0, 1)
        out += bp(noise, lo, hi) * w
    e = np.sin(np.pi * np.linspace(0, 1, n)) ** 2
    return norm(out * e, 0.35)


def sfx_hit():
    n = int(1.4 * SR)
    t = np.arange(n) / SR
    sub = np.sin(2 * np.pi * (70 - 25 * np.minimum(t, 0.4) / 0.4) * t) * env_exp(n, 0.32)
    knock = lp(rng.normal(0, 1, n), 1800) * env_exp(n, 0.05)
    metal = (np.sin(2 * np.pi * 196 * t) + 0.5 * np.sin(2 * np.pi * 293 * t + 1)) * env_exp(n, 0.25) * 0.25
    x = np.tanh(1.6 * (sub + 0.6 * knock + metal))
    x = reverb(x, 0.3)[:n]
    return norm(x, 0.75)


def sfx_impact():
    n = int(2.6 * SR)
    t = np.arange(n) / SR
    f = 90 * np.exp(-t * 2.2) + 28
    sub = sine(f, n) * env_exp(n, 0.7)
    crash = lp(rng.normal(0, 1, n), 4500) * env_exp(n, 0.16)
    braam = sum(np.sign(np.sin(2 * np.pi * fr * t)) for fr in (73.4, 110, 146.8)) / 3
    braam = lp(braam, 900) * env_exp(n, 0.55) * 0.5
    x = np.tanh(1.8 * (sub + 0.5 * crash + braam))
    x = reverb(x, 0.35)[:n]
    return norm(x, 0.95)


def sfx_riser(seconds):
    n = int(seconds * SR)
    t = np.arange(n) / SR
    k = t / seconds
    noise = hp(rng.normal(0, 1, n), 800) * k ** 2
    tone = sine(200 * 2 ** (2.5 * k), n) * k ** 3 * 0.4
    x = noise * 0.6 + tone
    x[-int(0.01 * SR):] *= np.linspace(1, 0, int(0.01 * SR))
    return norm(x, 0.45)


# ---------------------------------------------------------------- place events
sfx = np.zeros((N, 2))
duck = np.zeros(N)  # 0..1 how much to duck the music


def place(x, t0, gain=1.0, pan=0.0, duck_amt=0.0):
    i = int(t0 * SR)
    if i < 0:
        x = x[-i:]
        i = 0
    n = min(len(x), N - i)
    if n <= 0:
        return
    l = np.sqrt(0.5 * (1 - pan))
    r = np.sqrt(0.5 * (1 + pan))
    sfx[i:i + n, 0] += x[:n] * gain * l * 1.414
    sfx[i:i + n, 1] += x[:n] * gain * r * 1.414
    if duck_amt:
        d = np.minimum(1, env_exp(n, 0.35) * 1.0)
        duck[i:i + n] = np.maximum(duck[i:i + n], d * duck_amt)


HIT = sfx_hit()
IMPACT = sfx_impact()
CAPTURE = sfx_capture()
CHECK = sfx_check()
k = 0
for t0, kind, gain in tl["events"]:
    k += 1
    if kind == "move":
        place(sfx_move(k), t0, gain, pan=0.15 * ((k % 2) * 2 - 1))
    elif kind == "capture":
        place(CAPTURE, t0, gain)
    elif kind == "check":
        place(CHECK, t0, gain)
    elif kind == "tick":
        place(sfx_tick(), t0, gain)
    elif kind == "heartbeat":
        place(sfx_heartbeat(2.3), t0, gain, duck_amt=0.35)
    elif kind == "whoosh":
        place(sfx_whoosh(), t0 - 0.2, gain, pan=0.0)
    elif kind == "hit":
        place(HIT, t0, gain, duck_amt=0.45)
    elif kind == "impact":
        place(IMPACT, t0, gain, duck_amt=0.6)
    elif kind == "riser":
        place(sfx_riser(1.0), t0, gain)
    elif kind == "riser_short":
        place(sfx_riser(0.35), t0, gain)

# ---------------------------------------------------------------- music
raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(WORK / "render/music_fit.wav"), "-f", "f32le", "-ac", "2",
                      "-ar", str(SR), "-"], capture_output=True, check=True).stdout
music = np.frombuffer(raw, np.float32).reshape(-1, 2).astype(np.float64)
mus = np.zeros((N, 2))
n = min(len(music), N)
mus[:n] = music[:n]
# fade out at the end of the video
fo0, fo1 = int((TOTAL - 2.2) * SR), int(TOTAL * SR)
fade = np.ones(N)
fade[fo0:fo1] = np.linspace(1, 0, fo1 - fo0) ** 1.5
fade[fo1:] = 0
# smooth the duck envelope (attack 15 ms) and apply up to -6 dB
duck = np.convolve(duck, np.ones(int(0.015 * SR)) / int(0.015 * SR), mode="same")
gain = 10 ** (-6 * duck / 20)
mus *= (fade * gain)[:, None] * 0.50

mix = mus + sfx * 0.9
mix = mix[: int(TOTAL * SR)]
mix = np.tanh(mix * 1.1) / 1.1  # gentle safety clip
out = WORK / "render/mix_raw.wav"
pcm = (np.clip(mix, -1, 1) * 32767).astype(np.int16)
with wave.open(str(out), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print("wrote", out, len(mix) / SR, "s  peak", np.max(np.abs(mix)))
