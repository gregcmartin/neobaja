"""Assemble indexed sprite animation and scenery in a private build tree."""

import json
import shutil
from math import cos, pi, sin
from pathlib import Path
from random import Random

import numpy as np
from fixfont import GLYPHS
from PIL import Image, ImageDraw
from tour_interface import interface
from tour_scenery import scenery
from tour_trackside import trackside


class SpriteBank:
    """Keep the approved source sheets immutable. Index zero is transparent."""

    def __init__(self, source, dest):
        self.root = dest
        self.manifest = json.loads((source / "manifest.json").read_text())
        self.sprites = {entry["name"]: entry for entry in self.manifest["sprites"]}
        shutil.copytree(source / "source", dest / "source", dirs_exist_ok=True)

    def indexed(self, name):
        s = self.sprites[name]
        data = np.array(Image.open(self.root / s["source"]).convert("RGBA"))
        ids = np.zeros(data.shape[:2], dtype=np.uint8)
        for i, ink in enumerate(s["palette_colors"], 1):
            ids[(data[:, :, :3] == tuple(bytes.fromhex(ink[1:]))).all(axis=-1)] = i
        ids[data[:, :, 3] == 0] = 0
        if np.any((ids == 0) & (data[:, :, 3] != 0)):
            raise ValueError(name + " source palette mismatch")
        return Image.fromarray(ids)

    def replace(self, name, frames, inks=None, slot=None, origin=None):
        if isinstance(frames, Image.Image):
            frames = [frames]
        if name not in self.sprites:
            assert slot is not None and origin is not None
            self.sprites[name] = {"name": name, "source": f"source/{name}.png", "palette": slot}
            self.manifest["sprites"].append(self.sprites[name])
        s = self.sprites[name]
        if inks:
            s["palette_colors"] = ["#" + k.upper() for k in inks.split()]
        if origin is not None:
            s["origin"] = origin
        pal = [(0, 0, 0, 0)] + [(*bytes.fromhex(k[1:]), 255) for k in s["palette_colors"]]
        w, h = frames[0].size
        assert w % 16 == h % 16 == 0 and all(f.size == (w, h) for f in frames)
        s["frame_width"], s["frame_height"] = w, h
        s["clips"] = [
            {
                "name": "all",
                "frames": list(range(len(frames))),
                "durations": [4] * len(frames),
                "loop": True,
            }
        ]
        ids = np.hstack([np.asarray(f) for f in frames])
        assert ids.max() < len(pal) <= 16, name
        Image.fromarray(np.array(pal, dtype=np.uint8)[ids]).save(self.root / s["source"])


# Each row is a coordinate system for one steering/suspension pose.
# Roof endpoints, centre plate and both rear exhausts are independently anchored.
ANCHORS = (
    (39, 7, 89, 7, 64, 26, 59, 69, 59),
    (32, 13, 74, 8, 48, 27, 40, 49, 60),
    (54, 8, 96, 13, 80, 27, 75, 85, 60),
    (39, 7, 89, 7, 64, 23, 59, 68, 46),
    (39, 12, 89, 12, 64, 31, 58, 69, 63),
)


def buggy(bank):
    base = bank.indexed("player")
    for driver in (0, 1):
        frames = []
        for n in range(60):
            pose, phase, action = n % 5, n // 5 % 4, n // 20
            # Rebuild the boost jet from the normal chassis so the nozzles
            # stay round and separate even when the truck is yawing.
            start = (n if action == 1 else n % 20) * 128
            f = base.crop((start, 0, start + 128, 96))
            d = ImageDraw.Draw(f)
            x0, y0, x1, y1, cx, cy, left, right, y = ANCHORS[pose]

            # Glass-roof reflection, machined end caps, segmented chase strip.
            d.line((x0, y0 - 1, x1, y1 - 1), 10)
            d.line((x0 + 1, y0, x1 - 1, y1), 8)
            for x in range(x0 + 2, x1 - 2):
                z = y0 + round((x - x0) * (y1 - y0) / (x1 - x0))
                d.point((x, z + 2), 10)
                if (x - x0) % 5:
                    d.point((x, z + 3), 3 if action == 1 or (x - x0) < 8 or x1 - x < 8 else 11)
                if 0 <= (x - x0 - phase * 10) < 7:
                    d.point((x, z), 6)
                if (x - x0) == phase * 10 + 4:
                    d.point((x, z), 2)
            # Slanted enamel number plate strapped across the spare.
            d.polygon([(cx - 6, cy - 5), (cx + 9, cy - 5), (cx + 6, cy + 5), (cx - 9, cy + 5)], 10)
            for j, row in enumerate(GLYPHS["6" if driver else "8"]):
                for k, bit in enumerate(row):
                    if bit == "#":
                        d.point((cx - 4 + k + (7 - j) // 3, cy - 3 + j), 2)
            for side in (-1, 1):
                x = cx + side * 6
                d.line((x + 1, cy - 4, x - 1, cy + 3), 6 if driver else 3, 2)
                d.point((x + 1, cy - 4), 2)
            # Hot cores remain legible when the night palette is active.
            a = np.array(f)
            yy, xx = np.where(a[25:55] == 3)
            for side in (-1, 1):
                pts = [
                    (int(x), int(z) + 25)
                    for x, z in zip(xx, yy)
                    if 13 < (int(x) - cx) * side < 44 and z + 25 < y - 6
                ]
                if pts:
                    u, v = map(round, np.mean(pts, axis=0))
                    for dx in (-4, 0, 4):
                        k = v - dx * side // 4
                        if action == 1:
                            d.line((u + dx - 1, k - 1, u + dx, k + 1), 2, 2)
                        else:
                            d.line((u + dx - 1, k, u + dx, k), 11)
                    if action == 1:
                        d.line((u - 9, v, u - 5, v), 3)
                        d.line((u + 5, v, u + 9, v), 3)
            for j, x in enumerate((left, right)):
                d.ellipse((x - 3, y - 5, x + 3, y + 1), 10, 4)
                d.arc((x - 3, y - 5, x + 3, y + 1), 195, 300, 2)
                if action != 2:
                    d.line((x - 1, y, x + 1, y), 9)
                    continue
                # An asymmetric, ragged trail centered on each exhaust port.
                rng = Random(2026 + n * 5 + j)
                length = (18, 27, 21, 25)[(phase + j) % 4]
                lean = (0, 7, -7, 0, 0)[pose]
                for i in range(length):
                    w = max(0, round(4.6 * (1 - i / length) + rng.uniform(-1, 1)))
                    u = x + round(lean * i / length) + rng.randrange(-1, 2) * (i > 9)
                    z = y - 2 + i
                    d.line((u - w, z, u + w, z), 8)
                    if w > 0:
                        d.line((u - w + 1, z, u + w - 1, z), 6)
                    if i < length * 0.48:
                        d.line((u - w // 2, z, u + w // 2, z), 2)
                    if rng.random() < 0.4:
                        d.point((u + rng.choice([-1, 1]) * (w + 2), z + 3), 6)
                for i in range(7):
                    u = x + rng.randint(-10, 10) + lean
                    z = y + rng.randint(12, 28)
                    d.line((u, z, u + lean // 5, z + 2), rng.choice([2, 6, 11]))
            frames.append(f)
        if driver:
            bank.replace(
                "cruz_buggy",
                frames,
                "080808 fffded ff2810 a4b5cd 493530 99ffef 0e2353 00aba8 "
                "743e25 08101c f5a346 575559 006079 292027 996446",
                110,
                [64, 94],
            )
        else:
            bank.replace("player", frames)


def roost(n, heavy):
    # A curling leading lip, broken shadow and grit moving outwards and up.
    width, height = (80, 48) if heavy else (64, 64)
    f = Image.new("L", (width, height))
    d = ImageDraw.Draw(f)
    count = 8 if heavy else 3
    for p in range(14 if heavy else 8):
        t = (n / count + p * 0.19) % 1
        rng = Random(827 + p)
        u = round(width * 0.79 - t * width * 0.62) + rng.randrange(-4, 5)
        v = height - 10 - round((16 if heavy else 10) * t) + rng.randrange(-4, 5)
        r = round(4 + t * (10 if heavy else 8))
        for j in range(4):
            x = u + rng.randrange(-r, r)
            y = v + rng.randrange(-r // 2, r // 2 + 1)
            k = rng.randint(r // 2, r)
            d.ellipse((x - k, y - k, x + k, y + k), 3, 2)
            d.ellipse((x - k, y - k, x + k, y + k // 2), rng.choice([4, 5, 6]))
            d.arc((x - k, y - k, x + k, y + k), 180, 310, 7, 2)
            d.arc((x - k, y - k, x + k, y + k), 212, 256, 8)
            d.arc((x - k // 2, y - k // 2, x + k, y + k), 183, 260, 6, 2)
    a = np.array(f)
    y, x = np.indices(a.shape)
    # Neo Geo has no alpha plane. Fade the back of the cloud with a
    # stationary checker instead of flickering the entire cloud on and off.
    holes = ((x + y) % 2 == 1) & ((x * 2 + y * 3) < height * 3 + 18)
    holes |= ((x % 2 == 1) | (y % 2 == 0)) & (x + y < height)
    a[holes] = 0
    f = Image.fromarray(a)
    d = ImageDraw.Draw(f)
    rng = Random(599)
    for i in range(60 if heavy else 20):
        t = (n / count + rng.random()) % 1
        x = round(width * 0.82 - t * rng.randint(26, width))
        y = height - 6 - round(4 * t * (1 - t) * rng.randint(7, 42 if heavy else 26))
        if i % 5 == 0:
            d.line((x, y, x + 3, y + 2), 2, 2)
            d.line((x, y, x + 1, y), 7)
        else:
            d.line((x, y, x + (i % 3), y + 1), rng.choice([1, 2, 6, 7, 8]))
    return f


def air_support(bank):
    # The existing airframe gets new rotors, running lights and glass.
    frames = []
    base = bank.indexed("helicopter")
    for n in range(4):
        f = base.copy()
        d = ImageDraw.Draw(f)
        d.rectangle((8, 7, 47, 14), 0)
        d.line((27, 12, 27, 18), 5, 2)
        w = (19, 12, 4, 14)[n]
        dy = (0, -2, 3, 2)[n]
        d.line((27 - w, 12 + dy, 27 + w, 12 - dy), 5)
        d.line((27 - w, 11 + dy, 27 - w + 4, 11 + dy), 2)
        d.line((27 + w, 11 - dy, 27 + w - 4, 11 - dy), 8)
        d.rectangle((26, 11, 29, 12), 1)
        d.line((14, 19, 20, 20), 13)
        d.line((31, 18, 33, 21), 2)
        d.point((7, 14), 2 if n == 1 else 13)
        d.point((35, 25), 2 if n == 2 else 4)
        frames.append(f)
    bank.replace("helicopter", frames)
    # Four frames of cloth ripple, with an anchored flagstaff.
    for name in ("beacon", "flag"):
        base = bank.indexed(name)
        frames = [base]
        for n in (1, 2, 3):
            a = np.array(base)
            if name == "flag":
                for x in range(10, 32):
                    a[:49, x] = np.roll(
                        a[:49, x], round(3 * sin(x * 0.30 + pi * n * 0.5) * (x - 10) / 22)
                    )
            else:
                a[:25][a[:25] == 4] = (2, 3, 2)[n - 1]
                if n == 2:
                    a[:25][a[:25] == 2] = 1
            frames.append(Image.fromarray(a))
        bank.replace(name, frames)


def effects(bank):
    for name, count in (("spray", 8), ("plume", 3)):
        bank.replace(
            name,
            [roost(i, count == 8) for i in range(count)],
            "391f22 73391e a35731 be733d d68a4b eaa967 f8cd83 fff3bd",
        )
    # Brake and overdrive spill are drawn in the shadow's own columns.
    shadow = bank.indexed("shadow")
    lit = [shadow]
    for color in (4, 7):
        for phase in range(4):
            f = shadow.copy()
            d = ImageDraw.Draw(f)
            rng = Random(170 + phase)
            for side in (-1, 1):
                cx = 56 + side * (32 if color == 4 else 10)
                for i in range(34):
                    x = rng.randint(-14, 14)
                    y = rng.randint(-4, 4)
                    if x * x + 11 * y * y < 172:
                        ink = color if abs(x) + 2 * abs(y) < 8 else color - 1
                        d.line((cx + x, 9 + y, cx + x + 2, 9 + y), ink)
            lit.append(f)
    inks = " ".join(c[1:] for c in bank.sprites["shadow"]["palette_colors"])
    assert len(inks.split()) == 2
    bank.replace("shadow", lit, inks + " 842620 ff4825 003e8d 1072bd 56d9ff")
    frames = []
    for n in range(8):
        f = Image.new("L", (64, 64))
        d = ImageDraw.Draw(f)
        rng = Random(441)
        for i in range(38):
            a = rng.uniform(-1.36, 0.65)
            v = rng.uniform(2, 9)
            x = round(8 + v * (n + 1) * cos(a))
            y = round(33 + v * (n + 1) * sin(a) + 0.45 * n * n)
            if i % 8 < n - 3:
                continue
            d.line(
                (x, y, x - round(v * cos(a)), y - round(v * sin(a) + n * 0.85)), 2 if i % 2 else 3
            )
            d.point((x, y), 1)
        if n < 3:
            for i in range(9):
                a = i * pi * 2 / 9
                d.polygon([(8, 31), (round(8 + 18 * cos(a)), round(33 + 18 * sin(a))), (11, 36)], 2)
            d.ellipse((3, 28, 13, 38), 1)
        frames.append(f)
    bank.replace("impact", frames, "ffffc6 ffbb23 ff5200", 111, [32, 32])


def prepare(source, dest):
    bank = SpriteBank(source, dest)
    scenery(bank)
    buggy(bank)
    effects(bank)
    air_support(bank)
    interface(bank)
    trackside(bank)
    manifest = dest / "manifest.json"
    manifest.write_text(json.dumps(bank.manifest, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    prepare(root / "assets", root / "build/assets/polished")
