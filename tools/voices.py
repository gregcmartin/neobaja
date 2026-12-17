"""Baja Tour studio. All voices, including the drum kit, are synthesized here."""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from scipy import ndimage, signal

HZ = 8000000 / 432
TAU = 2 * math.pi


def clock(duration):
    return np.arange(round(duration * HZ)) / HZ


def noise(t, seed):
    return np.random.default_rng(seed).standard_normal(len(t))


def filt(x, cutoff, mode="low", order=2):
    sos = signal.butter(order, cutoff, mode, fs=HZ, output="sos")
    return signal.sosfilt(sos, x, axis=0)


def scale(x, peak=1.0):
    return x * (peak / max(1e-8, np.max(np.abs(x))))


def gate(t, attack, release):
    """Cosine edges with zero slope at key-on and key-off."""
    return 0.5 - 0.5 * np.cos(np.pi * np.minimum(1, np.minimum(t / attack, (t[-1] - t) / release)))


def sine(cycles):
    return np.sin(TAU * cycles)


def sweep(t, a, b, decay):
    """Integral of pitch settling exponentially from a to b."""
    return b * t + (a - b) * decay * -np.expm1(-t / decay)


def saw(phase):
    # Two-sample polynomial correction at the edge of each cycle.
    u = phase % 1.0
    dt = np.maximum(np.diff(phase, prepend=phase[0]), 1e-6)
    return 2 * u - 1 + np.maximum(1 - u / dt, 0) ** 2 - np.maximum(1 - (1 - u) / dt, 0) ** 2


def resonator(t, partials, decay):
    return sum((1 / i**0.85) * sine(f * t) * np.exp(-i * t / decay) for i, f in enumerate(partials, 1))


@lru_cache(None)
def drum(name, variation=0):
    t = clock(
        {
            "kick": 0.38,
            "snare": 0.44,
            "clap": 0.34,
            "hat": 0.099,
            "open": 0.36,
            "crash": 1.85,
            "ride": 0.58,
        }.get(name, 0.41)
    )
    n = noise(t, 322 + variation * 59 + len(name))
    if name == "kick":
        p = sweep(t, 165, 48, 0.027)
        x = np.tanh(1.9 * sine(p) + 0.34 * sine(2 * p)) * np.exp(-t * 11)
        x += 0.43 * np.exp(-t * 205) * filt(n, 2200, "high")
    elif name in ("snare", "clap"):
        body = sine(sweep(t, 280, 182, 0.014)) + 0.45 * sine(362 * t)
        rattle = filt(n, [1250, 7300], "band")
        if name == "snare":
            x = 0.77 * body * np.exp(-t * 22) + 0.55 * rattle * np.exp(-t * 14)
            x = np.tanh(1.9 * x)
        else:
            claps = sum(np.where(t > d, np.exp(-(t - d) * 80), 0) for d in [0, 0.009, 0.017, 0.029])
            x = filt(n, [620, 2800], "band") * (0.62 * claps + 0.44 * np.exp(-t * 13))
    elif name in ("hat", "open", "ride", "crash"):
        # Pairs of inharmonic metal bands above a short noisy stick attack.
        wash = filt(n, 4900 if name in ("hat", "open") else 3050, "high")
        ring = sum(
            sine(t * (f + variation * 17) + 0.11 * sine(t * f * 0.78))
            for f in [3199, 4161, 5279, 5534, 6542, 7501, 8053]
        )
        decay = {"hat": 55, "open": 13, "ride": 8, "crash": 3.3}[name]
        x = (wash + ring * (0.17 if name == "ride" else 0.068)) * np.exp(-t * decay)
        x += 0.29 * n * np.exp(-t * 100)
    elif name == "rim":
        x = resonator(t, [517, 1363, 1672, 2150], 0.054) + 0.44 * n * np.exp(-t * 71)
    elif name == "shaker":
        x = filt(n, 4150, "high") * np.exp(-t * 24) * np.minimum(t / 0.016, 1.0)
    else:
        f = {"tomh": 193, "tomm": 152, "toml": 113, "conga": 276, "bongo": 482}[name]
        p = sweep(t, 1.29 * f, f, 0.021)
        x = (sine(p) + 0.33 * sine(1.57 * p) + 0.12 * sine(2.31 * p)) * np.exp(-t * 12)
        x += 0.37 * filt(n, 2400) * np.exp(-t * 110)
    return scale(x * gate(t, 0.0005, 0.015))


def note_hz(key):
    return 440.0 * 2 ** ((key - 69) / 12)


def string(t, phase, f, pick, steel):
    # A plucked string has a comb of missing harmonics at the pick point.
    # Its high harmonics ring a little sharp and die out first.
    x = np.zeros_like(t)
    for k in range(1, min(22, int(7850 / f) + 1)):
        partial = phase * k * (1 + (1.8e-5 if steel else 6e-6) * k * k)
        x += (np.sin(k * pick * np.pi) / k) * sine(partial) * np.exp(-t * (1.1 + 0.38 * k))
    return x


@lru_cache(1024)
def voice(kind, key, samples, variation=0):
    t = np.arange(samples) / HZ
    f = note_hz(key)
    v = variation
    n = noise(t, 3019 + v * 59 + round(key * 8))
    phase = f * (t + 0.00028 * (1 - np.exp(-t * 85)))
    vibrato = 0.00019 * sine((5.65 + v * 0.07) * t) * np.clip((t - 0.064) * 6, 0, 1)
    release, attack = 0.038, 0.003
    if kind in ("bass", "rubber", "sub"):
        p = phase
        if kind == "sub":
            x = 0.85 * sine(p) + 0.27 * sine(2 * p) + 0.16 * saw(p * 2.005)
        elif kind == "rubber":
            x = sine(p + 0.31 * sine(2 * p) * np.exp(-t * 13)) + 0.48 * sine(2 * p)
        else:
            x = 0.65 * sine(p) + 0.34 * sine(2 * p) + 0.45 * saw(p) * np.exp(-t * 5)
            x += 0.13 * sine(3 * p) * np.exp(-t * 12)
        x = filt(np.tanh(x * 1.6), 1150) * (0.64 + 0.36 * np.exp(-t * 6))
        release = 0.018
    elif kind in ("surf", "steel", "nylon", "lead", "chug"):
        steel = kind != "nylon"
        hot = kind in ("chug", "lead")
        p = phase + f * vibrato * (kind in ("lead", "surf"))
        if kind == "lead":
            p += f * sweep(t, -0.109, 0, 0.019)
        x = string(t, p, f, 0.185 + 0.017 * v if steel else 0.32 + 0.023 * v, steel)
        x += 0.16 * filt(n, [1000, 5600], "band") * np.exp(-t * 95)
        if hot:
            # Run both strings through the same soft clipping stage.
            if kind == "chug":
                x += 0.66 * string(t, p * 1.498, 1.498 * f, 0.19, True)
            x = np.tanh(filt(x, 140, "high") * 4.8)
            x = filt(x, 3620, order=4) + 0.41 * filt(x, [840, 1520], "band")
            if kind == "chug":
                x *= 0.4 + 0.6 * np.exp(-t * 20)
                release = 0.019
        else:
            x = np.tanh(x * 1.38)
            x = filt(x, 2900 if not steel else 5300)
            if kind == "surf":
                x += 0.45 * filt(x, [1200, 2400], "band")
        attack = 0.001
    elif kind in ("brass", "horn"):
        p = phase + f * (sweep(t, -0.055, 0, 0.016) + vibrato * 0.5)
        x = saw(p) + 0.65 * saw(p * 1.005) + 0.45 * saw(p * 0.996)
        x = filt(x, 3400) + 0.57 * filt(x, [850, 1780], "band")
        x = np.tanh(1.6 * x) * (0.61 + 0.39 * np.exp(-t * 9))
        attack = 0.018 if kind == "horn" else 0.007
    elif kind in ("pad", "wide", "pulse"):
        p = phase + f * vibrato * 0.32
        x = saw(p * 0.994) + saw(p * 1.006) + saw(p * 1.0015)
        if kind == "pulse":
            x += 1.2 * sine(p)
            x = filt(x, 2050) * np.exp(-t * 9)
        else:
            x = filt(x, 1480 if kind == "pad" else 3600)
            x += 0.33 * sine(2 * p)
            attack = 0.135 if kind == "pad" else 0.013
            release = 0.18 if kind == "pad" else 0.06
    elif kind in ("keys", "bell"):
        ratio = 2.995 if kind == "keys" else 3.52
        x = sine(phase + 0.32 * sine(phase * ratio) * np.exp(-t * 16))
        x += 0.29 * sine(2.005 * phase) * np.exp(-t * 6)
        x *= np.exp(-t * (3.2 if kind == "keys" else 4))
    else:
        raise ValueError(kind)
    return scale(x) * gate(t, attack, release)


def master(frames, level=0.24):
    # Linked stereo look-ahead gain. Keep the kick centred, avoid a gain
    # change on just one side and leave margin for the 12-bit decoder.
    x = filt(filt(frames, 32, "high"), 7420, order=4)
    x *= level / np.sqrt(np.mean(x * x) + 1e-10)
    x = 0.88 * np.tanh(1.34 * x)
    peak = ndimage.maximum_filter1d(np.max(abs(x), axis=1), size=550)
    gain = ndimage.uniform_filter1d(np.minimum(1.0, 0.79 / np.maximum(peak, 1e-8)), size=500)
    x *= gain[:, None]
    return x * gate(np.arange(len(x)) / HZ, 0.003, 0.019)[:, None]
