#!/usr/bin/env python3
"""
Synthesizes the Unglue sounds. Nothing is read from disk, so two runs give identical files.

    src/sounds/standup.snd   a bright, bouncy three-note call: time to stand up (or stretch)
    src/sounds/go.snd        a short rising pair: a move (or the break) starts
    src/sounds/tick.snd      a tick: the last three seconds of getting ready
    src/sounds/switch.snd    a soft double tap: switch sides, or stand up for the next moves
    src/sounds/done.snd      a happy little arpeggio: break or routine done
    tools/sounds/*.wav       the same sounds as WAV files, to listen to on a computer (not committed)

A .snd file is what the BUSY Bar plays: raw 16-bit little-endian mono PCM at 44.1 kHz, no header (the firmware's
scripts/audio.py makes the same from an mp3).

    python3 tools/make_sounds.py    (from the app folder; no packages needed)
"""

import math
import random
import struct
import wave
from pathlib import Path

RATE = 44100
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "sounds"
PREVIEW = ROOT / "tools" / "sounds"


def silence(seconds):
    return [0.0] * int(seconds * RATE)


def add(buf, at, part, gain=1.0):
    """Mixes part into buf from `at` seconds on, growing buf if needed."""
    start = int(at * RATE)
    if len(buf) < start + len(part):
        buf.extend([0.0] * (start + len(part) - len(buf)))
    for i, v in enumerate(part):
        buf[start + i] += v * gain
    return buf


def ring(partials, seconds, tremolo=None):
    """Decaying sine partials: (frequency Hz, amplitude, decay time constant s). tremolo: (start Hz, end Hz, depth)."""
    n = int(seconds * RATE)
    out = []
    phase_t = 0.0
    for i in range(n):
        t = i / RATE
        v = sum(a * math.exp(-t / tau) * math.sin(2 * math.pi * f * t) for f, a, tau in partials)
        if tremolo:
            f0, f1, depth = tremolo
            phase_t += 2 * math.pi * (f0 + (f1 - f0) * t / seconds) / RATE
            v *= 1 - depth * (0.5 + 0.5 * math.sin(phase_t))
        # A 2 ms fade-in keeps the start from clicking.
        out.append(v * min(1.0, t / 0.002))
    return out


def click(rng, seconds=0.004, tone=None, tau=0.0015):
    """A short noise burst, optionally tinted by a resonance (Hz)."""
    n = int(seconds * RATE)
    out = []
    for i in range(n):
        t = i / RATE
        v = rng.uniform(-1, 1)
        if tone:
            v = 0.5 * v + math.sin(2 * math.pi * tone * t)
        out.append(v * math.exp(-t / tau))
    return out


def lowpass(buf, amount):
    """One-pole low-pass: amount 0..1, higher keeps more highs."""
    out, y = [], 0.0
    for v in buf:
        y += amount * (v - y)
        out.append(y)
    return out


def finish(buf, peak=0.92, tail=0.01):
    """Normalizes to `peak` of full scale and fades the last `tail` seconds."""
    top = max(abs(v) for v in buf) or 1.0
    n = len(buf)
    fade = int(tail * RATE)
    return [v / top * peak * (min(1.0, (n - 1 - i) / fade) if fade else 1.0) for i, v in enumerate(buf)]


# ------------------------------------------------------------------------------------------------- the sounds

def mallet(freq, seconds, tau=0.18):
    """A marimba-like note: the fundamental, a bright 4th partial that dies fast."""
    return ring([(freq, 0.8, tau), (freq * 4, 0.25, tau * 0.15), (freq * 10, 0.05, tau * 0.05)], seconds)


def standup():
    buf = silence(0.9)
    for i, f in enumerate((523.3, 659.3, 1046.5)):
        add(buf, i * 0.12, mallet(f, 0.5), 0.8 + i * 0.1)
    return finish(buf, peak=0.85, tail=0.05)


def go():
    buf = silence(0.45)
    add(buf, 0.0, mallet(659.3, 0.3, 0.12), 0.8)
    add(buf, 0.09, mallet(880.0, 0.35, 0.14), 1.0)
    return finish(buf, peak=0.7, tail=0.03)


def tick():
    buf = silence(0.06)
    add(buf, 0.0, ring([(1700, 0.6, 0.007), (3400, 0.2, 0.003)], 0.06))
    return finish(buf, peak=0.5)


def switch():
    buf = silence(0.3)
    for at in (0.0, 0.11):
        add(buf, at, mallet(784.0, 0.18, 0.05), 0.9)
    return finish(buf, peak=0.6, tail=0.02)


def done():
    buf = silence(1.0)
    for i, f in enumerate((523.3, 659.3, 784.0, 1046.5)):
        add(buf, i * 0.09, mallet(f, 0.6, 0.22), 0.7 + i * 0.1)
    return finish(buf, peak=0.8, tail=0.06)


SOUNDS = {"standup": standup, "go": go, "tick": tick, "switch": switch, "done": done}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    for name, make in SOUNDS.items():
        samples = make()
        pcm = b"".join(struct.pack("<h", max(-32767, min(32767, int(v * 32767)))) for v in samples)
        (OUT / f"{name}.snd").write_bytes(pcm)
        with wave.open(str(PREVIEW / f"{name}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm)
        print(f"{name}.snd  {len(samples) / RATE:.2f} s  {len(pcm) // 1024} KiB")


if __name__ == "__main__":
    main()
