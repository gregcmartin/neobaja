"""Mechanical, environmental and interface cues for the three transient ADPCM voices and the looping exhaust."""

from pathlib import Path

import numpy as np
from scipy import ndimage, signal
from scipy.io import wavfile
from voices import HZ, clock, filt, gate, noise, scale, sine, sweep

# Order matches the 68000's bit queue. First bank $10..$1f, second $70..$7f.
# Tuple fields: name, physical channel, level, left/right bits.
CUES = [
    ("contact", 2, 27, 3),
    ("crash", 2, 27, 3),
    ("slide", 2, 24, 3),
    ("landing", 2, 26, 3),
    ("red", 5, 23, 3),
    ("lets_go", 2, 31, 3),
    ("overdrive", 3, 26, 3),
    ("pass_right", 5, 25, 1),
    ("first", 5, 31, 3),
    ("second", 5, 31, 3),
    ("cruz", 2, 31, 3),
    ("ready", 3, 21, 3),
    ("max", 2, 31, 3),
    ("brush", 2, 26, 3),
    ("gate", 3, 19, 3),
    ("drift", 3, 27, 3),
    ("pass_left", 5, 25, 2),
    ("shift", 3, 23, 3),
    ("jump", 2, 26, 3),
    ("gravel", 2, 24, 3),
    ("brake", 2, 21, 3),
    ("launch", 3, 28, 3),
    ("pause", 5, 24, 3),
    ("resume", 5, 24, 3),
    ("draft", 5, 20, 3),
    ("stage", 5, 23, 3),
    ("clutch", 3, 23, 3),
    ("sand", 2, 24, 3),
    ("third", 5, 31, 3),
    ("fourth", 5, 31, 3),
    # Alternate takes selected on the sound CPU for successive impacts.
    ("contact_alt", 2, 27, 3),
    ("crash_alt", 2, 27, 3),
]


def pulse(x, start, wave, amp=1):
    off = round(start * HZ)
    n = min(len(x) - off, len(wave))
    if n > 0:
        x[off : off + n] += amp * wave[:n]


def motor(t, p):
    return np.tanh(
        1.1 * sine(p)
        + 0.57 * sine(2 * p + 0.17 * sine(p))
        + 0.32 * sine(4.025 * p)
        + 0.17 * sine(7 * p + 0.06 * sine(11 * t))
    )


def roost(t, rng):
    # Distinct stones hitting the undertray, with slightly different rings.
    x = t * 0
    for _ in range(int(t[-1] * 178)):
        m = clock(rng.uniform(0.004, 0.023))
        grit = rng.standard_normal(len(m))
        pulse(x, rng.uniform(0.01, t[-1]), grit * np.exp(-m * 323), rng.random() ** 2 * 0.63)
    return x


def thump(t, seed, cutoff, decay):
    # A short pressure burst through the chassis. No tuned oscillator.
    n = noise(t, seed)
    body = scale(filt(n, [48, cutoff], "band"))
    attack = scale(filt(n, [500, 4100], "band"))
    return (body + 0.47 * attack * np.exp(-t * 110)) * np.exp(-decay * t)


def hit(name):
    variant = name.endswith("_alt")
    name = name.removesuffix("_alt")
    duration = {"crash": 0.85, "contact": 0.34, "landing": 0.44, "shift": 0.15, "clutch": 0.19}[name]
    t = clock(duration * (0.83 if variant else 1))
    rng = np.random.default_rng(307 + len(t))
    n = noise(t, 331)
    if name in ("crash", "contact"):
        hard = name == "crash"
        # Front edge buckles, then a short succession of dry fractures.
        x = thump(t, 126 if variant else 484, 235 if hard else 340, 20 if hard else 34) * 2.7
        for i in range(33 if hard else 12):
            d = rng.uniform(0.001, 0.27 if hard else 0.095)
            u = clock(rng.uniform(0.008, 0.057))
            burst = filt(noise(u, 611 + i), [310, rng.uniform(1600, 5400)], "band")
            pulse(x, d, burst * np.exp(-u * rng.uniform(88, 287)), 0.6 * np.exp(-d * 6))
        # Two body panels dragging across each other, then breaking free.
        drag = filt(n, [160, 1930], "band") * gate(t, 0.029, 0.27 if hard else 0.166)
        x += drag * (0.49 + 0.29 * scale(filt(noise(t, 142), 65)))
        if hard:
            pulse(x, 0.056, thump(t, 186, 171, 18), 1.66)
            x += 0.46 * roost(t, rng) * np.exp(-t * 2)
            x += 0.62 * filt(n, [90, 840], "band") * np.exp(-t * 3.8)
    elif name == "landing":
        x = 2.1 * thump(t, 525, 154, 21) + 0.7 * filt(n, 740) * np.exp(-t * 6) + 0.31 * roost(t, rng)
        pulse(x, 0.054, thump(t, 405, 232, 29), 1.2)
    else:
        x = 1.6 * thump(t, 308, 335, 49)
        pulse(x, 0.032 if name == "shift" else 0.053, thump(t, 764, 540, 63), 1.21)
        x += 0.18 * filt(n, [300, 2600], "band") * np.exp(-t * 18)
    return np.tanh(x * 1.65) * gate(t, 0.0004, 0.031)


# A cross-plane V8 fires every quarter turn. The two banks have different
# pipe lengths and irregular gaps between pulses in each collector.
EXHAUST_PAGES = 22


def motor_hz(step):
    return 39 + step * 1.62 + 0.005 * step * step


def exhaust(band):
    t = np.arange(EXHAUST_PAGES * 512) / HZ
    rng = np.random.default_rng(417 + band)
    firing = motor_hz(band * 4 + 1.5) * 2
    load = band / 15
    banks = [np.zeros_like(t), np.zeros_like(t)]
    order = [0, 1, 0, 0, 1, 0, 1, 1]
    # Cylinder variation and cyclic crank-speed ripple keep a steady
    # throttle from turning into a held musical note.
    at = 0
    i = 0
    while at < t[-1]:
        bank = order[i % 8]
        u = clock(0.02)
        pop = np.exp(-u * 620) - np.exp(-u * 3550)
        pop += 0.14 * noise(u, 256 * band + i) * np.exp(-u * 865)
        pulse(banks[bank], at, pop, rng.uniform(0.8, 1.28))
        at += (1 + 0.016 * sine(at * 7.7) + rng.normal(0, 0.019 if band else 0.055)) / firing
        i += 1
    pipes = t * 0
    for bank, pipe in enumerate(banks):
        d = round((0.0034 + bank * 0.00086) * HZ)
        pipes += pipe + np.roll(pipe, d) * 0.62 - np.roll(pipe, d * 2) * 0.31
    hot = scale(filt(pipes, [61, 940 + load * 1350], "band"))
    chest = scale(filt(pipes, [68, 433], "band"))
    bark = scale(filt(np.tanh(3.4 * hot), [395, 2550], "band"))
    air = filt(noise(t, 642 + band), [110, 1730 + load * 960], "band")
    rolling = scale(filt(noise(t, 376 + band), [70, 390], "band"))
    x = 0.53 * chest + 0.47 * hot + 0.25 * bark + (0.15 + 0.28 * load) * air * (1 + abs(hot))
    x += rolling * (0.12 + 0.21 * load)
    x = filt(np.tanh(2.2 * x), 41, "high")
    return scale(x, 0.78) * gate(t, 0.003, 0.012)


def terrain(name):
    t = clock(
        {"slide": 0.66, "jump": 0.61, "gravel": 0.77, "brake": 0.32, "brush": 0.46, "sand": 0.79}[name]
    )
    u = t / t[-1]
    n = noise(t, 751)
    if name == "jump":
        x = filt(n, [105, 1240], "band") * 0.77 + 0.21 * filt(n, 3150, "high")
        return x * gate(t, 0.11, 0.32)
    x = filt(n, [210, 4730], "band") * 0.22 + filt(n, 620) * 1.05
    x *= 0.83 + 0.12 * sine(t * 27) + 0.09 * sine(t * 71)
    if name != "sand":
        x += roost(t, np.random.default_rng(840)) * 0.57
    if name in ("brake", "slide"):
        p = sweep(t, 839, 420, 0.32) + 0.54 * sine(12 * t) + 0.104 * sine(t * 43)
        x += 0.12 * sine(p) + 0.051 * sine(1.472 * p) + 0.026 * sine(p * 3)
        x *= 1 - u * 0.63
    if name == "brush":
        x += 0.68 * filt(n, [1650, 6070], "band") * np.sin(14 * t) ** 2
    if name == "sand":
        x = filt(x, 1350) + 0.15 * n
    return np.tanh(x) * gate(t, 0.019, 0.15)


def intake(name):
    t = clock({"overdrive": 1.57, "drift": 0.64, "draft": 0.77, "launch": 0.77}[name])
    u = t / t[-1]
    n = noise(t, 832)
    if name == "draft":
        return gate(t, 0.32, 0.39) * (0.77 * filt(n, 850) + 0.17 * sine(sweep(t, 76, 118, 0.4)))
    p = sweep(t, 76, 306, 0.32)
    x = (0.39 * motor(t, p) + filt(n, [95, 920], "band") + 0.12 * n) * (0.36 + 0.64 * (1 - u) ** 0.65)
    x += 0.15 * filt(n, [1450, 4300], "band") * np.exp(-t * 3)
    if name == "launch":
        x += 0.40 * roost(t, np.random.default_rng(75)) + 0.53 * sine(3 * p) * np.exp(-t * 8)
    if name == "drift":
        x += 0.25 * roost(t, np.random.default_rng(641))
    pulse(x, 0.011, thump(t, 491, 200, 25), 0.68)
    return np.tanh(x) * gate(t, 0.007, 0.26)


def flyby():
    t = clock(0.744)
    u = t - 0.305
    # Smooth Doppler shift through the point of closest approach.
    phase = 194 * t - 63 * np.sqrt(u * u + 0.008)
    x = motor(t, phase) + 0.49 * filt(noise(t, 43), 2240)
    return gate(t, 0.048, 0.16) * x / (1 + (u / 0.159) ** 2)


def fans(name, duration):
    t = clock(duration)
    x = 0.51 * filt(noise(t, 424), [343, 2060], "band")
    rng = np.random.default_rng(101)
    for _ in range(48):
        f = rng.uniform(310, 600)
        p = f * t + rng.uniform(2, 5) * sine(t * rng.uniform(0.65, 2.35))
        x += 0.035 * np.tanh(1.78 * sine(p) + 0.45 * sine(2 * p))
    for _ in range(79):
        off = rng.random() * t[-1]
        tap = clock(0.061)
        pulse(x, off, noise(tap, round(off * 3491)) * np.exp(-tap * 128), 0.22)
    if name == "first":
        for f, d in [(1562, 0.15), (1724, 0.65)]:
            v = clock(0.55)
            pulse(x, d, sine(v * f + 1.4 * sine(8 * v)) * gate(v, 0.04, 0.17), 0.18)
    return np.tanh(1.7 * x) * gate(t, 0.09, 0.49)


def cue(name):
    if name == "red":
        t = clock(0.145)
        return sine(880 * t) * gate(t, 0.003, 0.038)
    if name == "gate":
        t = clock(0.39)
        return filt(noise(t, 642), [185, 1670], "band") * gate(t, 0.15, 0.23)
    # The switch has two contacts. Give the menu a short physical click
    # and keep the dashboard relay out of the melody's register.
    seed, delay = {
        "ready": (55, 0.072),
        "stage": (57, 0.039),
        "pause": (42, 0.058),
        "resume": (52, 0.043),
    }[name]
    t = clock(delay + 0.09)
    x = thump(t, seed, 560, 92)
    pulse(x, delay, thump(t, seed + 4, 1170, 123), 0.85)
    return x * gate(t, 0.00045, 0.047)


def announcer(name):
    source = Path(__file__).resolve().parents[1] / "assets/voice" / (name + ".wav")
    rate, pcm = wavfile.read(source)
    if rate != 24000 or pcm.ndim != 1 or pcm.dtype != np.int16:
        raise ValueError(f"Expected 24 kHz mono PCM16 for {source}")
    # Slightly lower the announcer's register and cut engine rumble.
    x = signal.resample(pcm.astype(float) / 32768, round(len(pcm) * HZ / rate * 1.06))
    x = filt(x, 107, "high")
    x += 0.42 * filt(x, [1180, 3870], "band")
    env = ndimage.uniform_filter1d(x * x, round(0.042 * HZ))
    x = np.tanh(x * np.clip(0.49 / np.sqrt(np.maximum(env, 0.0001)), 1.7, 6.4))
    # A short, dark reflection leaves consonants and the following cue clear.
    x = np.pad(x, (0, round(HZ * 0.062)))
    x += 0.135 * np.roll(filt(x, 3630), round(0.052 * HZ))
    return scale(filt(x, 7360, order=4), 0.83) * gate(np.arange(len(x)) / HZ, 0.003, 0.021)


def render(name):
    if name in ("max", "cruz", "lets_go"):
        return announcer(name)
    if name.removesuffix("_alt") in ("contact", "crash", "landing", "shift", "clutch"):
        x = hit(name)
    elif name in ("slide", "sand", "gravel", "jump", "brake", "brush"):
        x = terrain(name)
    elif name in ("drift", "draft", "overdrive", "launch"):
        x = intake(name)
    elif name.startswith("pass_"):
        x = flyby()
    elif name in ("first", "second", "third", "fourth"):
        call = announcer(name)
        crowd = fans(name, len(call) / HZ)
        return scale(call + scale(crowd, .15 if name == "first" else .088), .86)
    else:
        x = cue(name)
    return scale(filt(x, 35, "high"), 0.78)
