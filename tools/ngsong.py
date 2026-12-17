"""Original stereo score. Events use sixteenth-note positions within a bar."""

from __future__ import annotations

import math

import numpy as np
from scipy.signal import oaconvolve
from voices import HZ, drum, filt, gate, master, noise, saw, sine, sweep, voice

# The first four entries also define the order of the course commands.
# One page of each side plays for 512 ADPCM-A clocks, or three Timer B ticks.
SONGS = [
    ("Breakwater", 152, 24),
    ("Vino Tinto", 132, 24),
    ("Black Glass", 128, 24),
    ("Flat Out", 176, 32),
    ("Ignition", 144, 3),
    ("Baja Tour", 144, 8),
    ("Starting Grid", 120, 1),
    ("Gold Dust", 156, 8),
    ("Next Time", 124, 4),
]


def midi(note):
    if isinstance(note, (int, float)):
        return note
    name, octv = note[:-1], int(note[-1])
    return (
        (octv + 1) * 12
        + {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[name[0]]
        + name.count("#")
        - name.count("b")
    )


def harmony(symbol):
    m = symbol.endswith("m")
    root = midi(symbol.rstrip("m") + "2")
    if root >= 42:
        root -= 12
    chord = [root, root + (3 if m else 4), root + 7]
    return root, [p + 12 if p >= 39 else p + 24 for p in chord]


class Session:
    def __init__(self, track):
        _, bpm, self.bars = SONGS[track]
        self.pages = round(self.bars * 240 / bpm * HZ / 512) if track != 6 else 110
        self.step = self.pages * 512 / (self.bars * 16)
        self.x = np.zeros((self.pages * 512, 2))
        self.sends = np.zeros_like(self.x)
        self.bar = 0

    def put(self, beat, samples, volume, pan=0, send=0.08):
        at = round((self.bar * 16 + beat) * self.step)
        if at >= len(self.x):
            return
        left, right = math.sqrt(1 - pan), math.sqrt(1 + pan)
        z = samples[: len(self.x) - at, None] * np.array([volume * left, volume * right])
        self.x[at : at + len(z)] += z
        self.sends[at : at + len(z)] += send * z

    def key(self, kind, at, note, length, vol, pan=0, send=0.12, var=0):
        count = max(50, round(length * self.step))
        self.put(at, voice(kind, midi(note), count, var), vol, pan, send)

    def strum(self, kind, at, notes, length, vol, pan, spread=0.046):
        for i, key in enumerate(notes):
            self.key(kind, at + i * spread, key, length, vol, pan, 0.19, i % 3)

    def melody(self, kind, text, level, pan=0, harmonize=False):
        # Each cell occupies an eighth unless the bar has sixteen cells.
        # A dash sustains the preceding note. A dot is a rest.
        cells = text.split()
        assert len(cells) in (8, 16), text
        dt = 16 / len(cells)
        for j, key in enumerate(cells):
            if key in (".", "-"):
                continue
            n = 1
            while j + n < len(cells) and cells[j + n] == "-":
                n += 1
            self.key(
                kind,
                j * dt,
                key,
                dt * (n - 0.10),
                level * (1 if j % 2 == 0 else 0.91),
                pan,
                0.37,
                j % 3,
            )
            if harmonize and (n > 1 or j % 2 == 0):
                self.key(
                    "horn" if kind == "brass" else "steel",
                    j * dt + 0.08,
                    midi(key) - 12,
                    dt * (n - 0.14),
                    level * 0.49,
                    -0.36,
                    0.28,
                )

    def hit(self, name, at, level, pan=0, send=0.11):
        self.put(at, drum(name, (int(at) + self.bar) % 3), level, pan, send)

    def kit(self, kicks, latin=False, half=False, metal=False, fill=False):
        b = self.bar
        for i in kicks:
            self.hit("kick", i, 0.92 if i % 4 == 0 else 0.72, 0, 0.018)
        for i in [8] if half else [4, 12]:
            self.hit("snare", i + 0.045, 0.72, 0.07, 0.32)
            self.hit("clap", i + 0.12, 0.34 if latin else 0.24, -0.25, 0.25)
        count = 16 if latin else 8
        for i in range(count):
            at = i * 16 / count + 0.066 * (i % 2)
            name = (
                "shaker"
                if latin
                else "ride"
                if metal and i % 2 == 0
                else "open"
                if i % 4 == 3
                else "hat"
            )
            self.hit(name, at, 0.22 if i % 2 else 0.15, -0.38 if i % 2 else 0.32)
        if b % 4 == 0:
            self.hit("crash", 0, 0.42, 0.54, 0.38)
        if b % 2 == 1:
            self.hit("snare", 7, 0.17, -0.23)
        if fill:
            for i, (name, pan) in enumerate(
                [("snare", 0.1), ("tomh", -0.45), ("tomm", 0.06), ("toml", 0.49)]
            ):
                self.hit(name, 12 + i, 0.5, pan, 0.25)
            self.hit("open", 15.5, 0.22, -0.34)

    def finish(self, level=0.235):
        # Dotted-eighth repeats bounce across the speakers. The short,
        # unsynchronised reflections give the kit a small live room.
        ret = filt(self.sends, 3900)
        for beats, amount in [(3, 0.53), (6, 0.26), (9, 0.14)]:
            d = round(self.step * beats)
            self.x[d:] += amount * ret[:-d, :: -1 if beats != 6 else 1]
        for i, delay in enumerate(
            [0.022, 0.037, 0.051, 0.067, 0.082, 0.103, 0.129, 0.163, 0.196, 0.234, 0.302]
        ):
            d = int(delay * HZ)
            self.x[d:, i % 2] += 0.32 * math.exp(-delay * 8) * ret[:-d, 1 - i % 2]
        # Decorrelated diffuse tails keep the stereo image alive between
        # notes. Widen above the bass register only.
        for side in range(2):
            t = np.arange(round(0.88 * HZ)) / HZ
            tail = noise(t, 409 + side) * np.exp(-t * 6.6) * np.minimum(1, t * 50)
            tail[:400] = 0
            tail *= 0.74 / np.linalg.norm(tail)
            self.x[:, side] += oaconvolve(ret[:, side], tail)[: len(self.x)]
        sides = filt(self.x[:, 0] - self.x[:, 1], 210, "high") * 0.38
        self.x[:, 0] += sides
        self.x[:, 1] -= sides
        return master(self.x, level)


def coast(s):
    # A fast picked E-minor riff, a climbing B section, open chorus
    # and a final call and answer between the two guitar parts.
    changes = "Em C G D Em C Am B C D Em Em C Am D B Em G C D Em C B B"
    chords = changes.split()
    riffs = [
        "E5 - B4 D5 E5 G5 F#5 D5",
        "E5 - G4 A4 B4 - G4 .",
        "B4 D5 G5 - F#5 D5 B4 A4",
        "F#4 - A4 D5 - A4 D5 F#5",
        "G5 - F#5 E5 B4 D5 E5 -",
        "E5 D5 C5 - E5 G5 E5 C5",
        "A4 - C5 E5 G5 - A5 G5",
        "F#5 - D#5 - B4 D#5 F#5 .",
        "G4 C5 - D5 E5 - - G5",
        "F#5 A5 - F#5 D5 - B4 A4",
        "G4 B4 E5 - G5 - E5 D5",
        "B4 - E5 D5 B4 - A4 B4",
        "C5 E5 G5 - E5 - G5 A5",
        "A5 - G5 E5 C5 - B4 C5",
        "D5 F#5 A5 - - G5 F#5 E5",
        "D#5 - - F#5 B4 . D#5 F#5",
        "E5 - - G5 F#5 E5 D5 B4",
        "G5 - D5 B4 D5 - B4 A4",
        "G4 C5 E5 G5 - E5 D5 C5",
        "A4 D5 F#5 - A5 - G5 F#5",
        "E5 G5 B5 - A5 G5 F#5 E5",
        "G5 - E5 C5 A4 G4 E4 G4",
        "F#4 B4 D#5 F#5 B5 - A5 F#5",
        "D#5 - B4 . A4 B4 D5 D#5",
    ]
    for b, c in enumerate(chords):
        s.bar = b
        r, tri = harmony(c)
        s.kit([0, 6, 8, 11, 14] if b % 2 else [0, 3, 6, 8, 10], fill=b % 8 == 7)
        for j, k in enumerate([0, 0, 7, 0, 12, 7, 0, 7 if b % 2 else 12]):
            s.key("bass", 2 * j, r + k, 1.84, 0.42 if j % 2 == 0 else 0.35, send=0.01)
        s.strum("steel", 0, tri, 7, 0.17, 0.65)
        s.strum("steel", 8, tri, 6, 0.16, 0.67)
        for j in [0, 6, 10] if b < 8 else [0, 3, 6, 9, 12, 14]:
            s.key("chug", j, r + 12, 2.6 if j % 3 == 0 else 1.35, 0.23, -0.62, 0.13)
        s.melody("surf" if b < 8 or b % 4 == 3 else "lead", riffs[b], 0.43, -0.06, b >= 16)
        if b >= 8:
            s.strum("pad", 0, [k + 12 for k in tri], 15.9, 0.089, -0.27)
    return s.finish()


def valley(s):
    changes = "Am G F E Am Dm F E Dm Am G E Dm F G E Am G F E Dm Am E E"
    chords = changes.split()
    riffs = [
        ". E5 A5 - G5 E5 . C5",
        "D5 - . B4 G4 B4 D5 .",
        "A4 C5 F5 - E5 C5 A4 .",
        "B4 - G#4 B4 E5 - D5 B4",
        "C5 . E5 A5 - E5 G5 .",
        "F5 D5 . A4 C5 D5 F5 E5",
        "C5 - A4 C5 A4 . G4 A4",
        "G#4 B4 . D5 E5 - . E4",
        "F4 A4 D5 - . F5 E5 D5",
        "C5 E5 A5 - E5 - . C5",
        "B4 - D5 G5 . B5 A5 G5",
        "G#5 - E5 . B4 G#4 B4 D5",
        "D5 . F5 A5 - F5 E5 D5",
        "C5 - F5 . C5 A4 G4 F4",
        "G4 B4 D5 - G5 E5 D5 B4",
        "E5 - . D5 B4 G#4 E4 .",
        "A4 C5 E5 - A5 G5 E5 C5",
        "B4 - D5 . G5 - B5 A5",
        "A5 - F5 E5 C5 - A4 .",
        "G#4 B4 E5 - D5 B4 . E5",
        "F5 - A5 F5 D5 . C5 A4",
        "C5 E5 - A5 G5 E5 C5 .",
        "B4 . D5 B4 E5 . G#5 -",
        "B5 - G#5 E5 D5 B4 G#4 .",
    ]
    for b, c in enumerate(chords):
        s.bar = b
        r, tri = harmony(c)
        s.kit([0, 6, 10, 14] if b % 2 == 0 else [0, 3, 8, 11], latin=True, fill=b % 8 == 7)
        for j in [0, 3, 6, 10, 12] if b % 2 == 0 else [2, 4, 7, 10, 14]:
            s.hit("rim" if j % 2 else "conga", j + 0.06, 0.245, 0.52)
        for j in [5, 9, 15]:
            s.hit("bongo", j, 0.15, -0.61)
        for at, pitch, duration in [
            (0, 0, 3),
            (5, 12, 1.2),
            (6, 7, 3.3),
            (10, 0, 1.4),
            (12, 12, 1.8),
            (15, 7, 1),
        ]:
            s.key("rubber", at, r + pitch, duration, 0.415, send=0.01)
        for j in [2, 5, 8, 11, 14]:
            voicing = [k + (12 if k < 54 else 0) for k in tri]
            s.strum("keys" if 8 <= b < 16 else "nylon", j, voicing, 1.95, 0.205, -0.51, 0.08)
            s.key("nylon", j + 0.87, voicing[j % 3] + 12, 1.5, 0.145, 0.51)
        if b % 2 == 1 or b >= 16:
            for at in [3, 9, 14]:
                s.strum("brass", at, [k + 12 for k in tri], 1.34, 0.105, 0.48)
        s.melody(
            "nylon" if 8 <= b < 16 else "brass", riffs[b], 0.49 if 8 <= b < 16 else 0.39, 0.06, b >= 16
        )
    return s.finish()


def night(s):
    changes = "C#m A E B C#m A F#m G# A B C#m E A B F#m G# C#m B A G# F#m A B G#"
    chords = changes.split()
    riffs = [
        "G#4 - C#5 - - . E5 F#5",
        "E5 - - C#5 - - B4 A4",
        "B4 - G#4 . B4 E5 - B4",
        "D#5 - F#5 - - E5 D#5 .",
        "E5 - G#5 - B5 - G#5 E5",
        "C#5 - - B4 C#5 - E5 -",
        "A4 C#5 - E5 F#5 A5 - E5",
        "D#5 - C5 - G#4 - . .",
        "A4 - E5 - - - C#5 B4",
        "F#4 B4 - D#5 F#5 - E5 D#5",
        "E5 - C#5 - B4 G#4 E4 G#4",
        "B4 - - G#4 E5 - F#5 G#5",
        "A5 - - E5 - C#5 B4 A4",
        "B4 D#5 F#5 - - G#5 F#5 .",
        "C#5 - E5 - - F#5 A5 F#5",
        "G#5 - - - D#5 - . .",
        "C#5 E5 G#5 - - E5 D#5 C#5",
        "B4 - F#4 - B4 D#5 F#5 A5",
        "G#5 E5 C#5 - E5 - B4 A4",
        "G#4 - C5 D#5 - - G#5 .",
        "F#5 - C#5 - A4 - C#5 E5",
        "C#5 - A4 C#5 E5 G#5 A5 -",
        "B5 - A5 F#5 D#5 - F#5 B4",
        "C5 - D#5 - G#5 - D#5 C5",
    ]
    for b, c in enumerate(chords):
        s.bar = b
        r, tri = harmony(c)
        half = 8 <= b < 16
        s.kit([0, 6, 11] if half else [0, 4, 8, 12], half=half, fill=b % 8 == 7)
        for j in [0, 3, 6, 8, 10, 13]:
            s.key("sub", j, r + (12 if j in (3, 10) else 0), 2.38, 0.46, send=0.02)
        for pan, detune in [(-0.73, -0.075), (0.73, 0.075)]:
            s.strum("pad", 0, [p + detune for p in tri], 16, 0.136, pan)
        for j in range(16):
            if half and j % 2 == 0:
                continue
            pitch = tri[(j + int(j > 7)) % 3] + (12 if j % 4 != 2 else 24)
            s.key("pulse", j, pitch, 1.48, 0.111 if j % 2 else 0.076, math.sin(j * 1.3) * 0.8, 0.29)
        s.melody("bell" if half else "wide", riffs[b], 0.38, 0.03, b >= 16)
        if half:
            s.strum("keys", 6, tri, 9, 0.186, -0.26)
    return s.finish(0.22)


def desert(s):
    changes = "Dm Bb F C Dm Bb Gm A Bb C Dm F Bb Gm C A Dm C Bb A Gm Bb Dm A Dm Bb F C Gm Bb A A"
    chords = changes.split()
    riffs = [
        "D5 - A4 C5 D5 F5 E5 C5",
        "D5 F5 Bb5 - A5 F5 D5 .",
        "C5 - A4 C5 F5 G5 A5 F5",
        "E5 - G5 E5 C5 - G4 C5",
        "D5 E5 F5 A5 - F5 D5 C5",
        "Bb4 D5 F5 - A5 Bb5 A5 F5",
        "G5 D5 Bb4 D5 G4 Bb4 D5 F5",
        "E5 - C#5 A4 E5 . C#5 E5",
        "F5 - - D5 Bb4 D5 F5 G5",
        "E5 G5 C6 - G5 - F5 E5",
        "D5 - A5 - G5 F5 D5 C5",
        "C5 F5 A5 - F5 C5 A4 C5",
        "D5 Bb4 D5 F5 Bb5 - A5 G5",
        "G5 - D5 G5 F5 D5 Bb4 .",
        "G4 C5 E5 G5 C6 G5 E5 C5",
        "A4 E5 C#5 A4 A5 - G5 E5",
        "D5 . D5 F5 - A5 . F5",
        "E5 . G5 . E5 D5 C5 -",
        "D5 . F5 - A5 Bb5 A5 .",
        "C#5 E5 - C#5 A4 . E5 -",
        "G5 . D5 Bb4 D5 - G5 F5",
        "F5 - D5 . F5 - A5 Bb5",
        "A5 . G5 F5 E5 F5 D5 .",
        "C#5 E5 A5 - - E5 C#5 .",
        "D5 F5 A5 - - G5 F5 E5",
        "D5 - Bb4 D5 F5 G5 A5 Bb5",
        "A5 F5 C5 A4 C5 F5 G5 A5",
        "G5 - E5 - C5 D5 E5 C5",
        "Bb4 D5 G5 Bb5 - A5 G5 F5",
        "D5 Bb4 D5 F5 A5 Bb5 A5 F5",
        "E5 C#5 A4 C#5 E5 G5 A5 C#6",
        "A5 - G5 E5 C#5 E5 A4 C#5",
    ]
    for b, c in enumerate(chords):
        s.bar = b
        r, tri = harmony(c)
        bridge = 16 <= b < 24
        s.kit(
            [0, 5, 7, 10, 14] if bridge else [0, 2, 6, 8, 10, 15],
            half=bridge,
            metal=True,
            fill=b % 4 == 3,
        )
        for j in range(8):
            s.key("bass", j * 2, r + (7 if j in [3, 7] else 0), 1.91, 0.404, send=0.01)
            if bridge and j % 3:
                continue
            for v, pan in enumerate((-0.76, 0.76)):
                s.key(
                    "chug",
                    j * 2 + v * 0.055,
                    r + 12 + v * 0.09,
                    1.2 if j % 4 else 2,
                    0.165,
                    pan,
                    0.08,
                    v,
                )
        if bridge or b >= 24:
            s.strum("wide", 0, tri, 14, 0.12, 0.4)
        s.melody("wide" if bridge else "lead", riffs[b], 0.414, -0.08, b % 8 >= 4)
    return s.finish()


def marquee(s, track):
    if track == 6:
        # A three-second grid bed leaves space for the actual lamp sequence.
        t = np.arange(len(s.x)) / HZ
        for side in range(2):
            w = noise(t, 361 + side)
            air = filt(w, [350, 2600], "band") * gate(t, 0.27, 0.11)
            choir = sum(sine(t * (244 + j * 21) + 0.4 * sine((3 + j / 7) * t)) for j in range(14))
            s.x[:, side] = air * (0.14 + 0.06 * sine(t * 1.6)) + 0.023 * choir
            s.x[:, side] += 0.17 * sine(sweep(t, 48, 72, 1.0)) + 0.043 * saw(102 * t)
        for j in range(12, 16):
            s.hit("tomm", j, 0.22)
        return s.finish(0.105)
    if track == 4:
        # Three hits under the team splash, ending in a drum pickup.
        for b, p in enumerate([("D3", "F4", "A4"), ("Bb2", "D4", "F4"), ("C3", "E4", "G4")]):
            s.bar = b
            s.strum("wide", 0, list(map(midi, p)), 14, 0.32, -0.43)
            s.strum("brass", 0.1, list(map(midi, p)), 8, 0.34, 0.41)
            s.hit("kick", 0, 1)
            s.hit("crash", 0, 0.48, -0.25)
            if b == 2:
                s.kit([0, 6, 10], fill=True)
            s.key("lead", 8, p[2], 6, 0.33, 0, 0.4)
        return s.finish(0.209)
    if track == 5:
        changes = "Dm Bb C A Dm F Gm A"
        theme = [
            "D5 . A4 D5 F5 - E5 D5",
            "F5 - D5 Bb4 A4 - Bb4 D5",
            "C5 E5 - G5 C6 G5 E5 C5",
            "C#5 E5 A5 - - . E5 C#5",
            "D5 - F5 A5 - G5 F5 E5",
            "A4 C5 F5 - A5 F5 E5 C5",
            "Bb4 D5 G5 - A5 G5 F5 D5",
            "C#5 . A4 C#5 E5 - A5 -",
        ]
    elif track == 7:
        changes = "D G A D Bm G A D"
        theme = [
            "D5 A4 D5 F#5 A5 - A5 A5",
            "B5 - G5 D5 G5 - F#5 E5",
            "C#5 E5 A5 - E5 C#5 B4 A4",
            "F#5 - D5 - - . F#5 A5",
            "B5 F#5 D5 - B4 D5 F#5 A5",
            "G5 . G5 D5 B4 D5 G5 B5",
            "A5 E5 C#5 A4 E5 - C#5 E5",
            "D5 - - - . . A4 C#5",
        ]
    else:
        changes = "Bm G Em F#"
        theme = [
            "F#5 - D5 - B4 A4 F#4 .",
            "G4 - B4 D5 - B4 A4 G4",
            "E4 G4 B4 - D5 E5 - B4",
            "A#4 - F#4 - - . . .",
        ]
    for b, c in enumerate(changes.split()):
        s.bar = b
        r, tri = harmony(c)
        s.kit([0, 6, 8, 11], half=track == 8, fill=b % 4 == 3)
        for j in (0, 4, 6, 9, 12, 14):
            s.key("bass", j, r + (12 if j % 3 else 0), 1.85, 0.4)
        s.strum("pad", 0, tri, 15.9, 0.16, 0.4)
        for j in [0, 6, 10, 14]:
            s.strum("brass", j, tri, 1.78, 0.162, -0.53)
        s.melody("keys" if track == 8 else "brass", theme[b], 0.44, 0.12, True)
        if track != 8:
            s.key("chug", 0, r + 12, 5, 0.26, 0.66)
    return s.finish()


def render(track):
    session = Session(track)
    if track < 4:
        return (coast, valley, night, desert)[track](session)
    return marquee(session, track)
