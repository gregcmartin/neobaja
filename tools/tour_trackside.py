"""Trackside animations and perspective-matched verge details."""

from math import cos, pi, sin
from random import Random

import numpy as np
from fixfont import GLYPHS
from PIL import Image, ImageDraw
from road_strips import FUNNEL_K, strip_geometry


def verges(bank):
    # Illuminate the quartz markers set into the lip of the Ojos road.
    # Sample the same world distance and 16 m wrap as the underlying gravel.
    # At the horizon the markers merge into an unbroken pinstripe.
    for g in strip_geometry():
        w, h = g["width"], g["height"]
        dy = g["dy0"] + (g["dy1"] - g["dy0"]) * (np.arange(h) + 0.5) / h
        edge = abs(np.arange(w) - (w - 1) / 2)[None, :] / (FUNNEL_K * dy[:, None])
        z = 480 / dy[None, :, None] + np.arange(32)[:, None, None] / 2
        dist = (z + 1.05) % 4
        far = 480 / dy[None, :, None] > 30
        name = f"road_ojos{g['band']:02}"
        s = bank.sprites[name]
        raw = np.array(Image.open(bank.root / s["source"]).convert("RGBA"))
        road = raw.reshape(h, 32, w, 4).transpose(1, 0, 2, 3)
        pal = np.array([(*bytes.fromhex(v[1:]), 255) for v in s["palette_colors"]], np.uint8)
        casing = (edge > 0.948) & (edge < 1.012)
        road[casing & (dist < 1.3) & ~far] = pal[2]
        road[(edge > 0.953) & (edge < 1.003) & (dist < 1.05) & ~far] = pal[11]
        road[(edge > 0.953) & (edge < 1.003) & ((dist < 0.57) | far)] = pal[14]
        Image.fromarray(raw).save(bank.root / s["source"])


def flyover(bank):
    # The desert hawk glides between short, banked wing strokes.
    birds = []
    for i in range(8):
        f = Image.new("L", (48, 32))
        d = ImageDraw.Draw(f)
        h = (1, 3, 10, 13, 5, -3, -8, -5)[i]
        for x, y, size in ((10, 23, 0.47), (36, 12, 0.53), (23, 17, 1)):
            for side in (1, -1):

                def p(u, v, x=x, y=y, size=size, side=side):
                    return x + round(side * u * size), y + round(v * size)

                d.polygon([p(0, 1), p(6, -4 - h * 0.55), p(15, -h), p(9, 3 - h * 0.5), p(2, 3)], 1)
                d.line([p(1, 0), p(6, -3 - h * 0.55), p(12, -h)], 2)
                d.line([p(2, 1), p(7, -1 - h * 0.55), p(10, 1 - h * 0.8)], 3)
                for k in range(3):
                    d.line([p(9, 1 - h * 0.6), p(15 - k, 2 * k - h)], 1)
            d.ellipse((x - 1, y - 1, x + 2, y + 3), 1)
            d.point((x + 2, y), 4)
            d.point((x + 3, y), 5)
        birds.append(f)
    bank.replace("hawks", birds, "321e34 72362b be6426 fff9b4 ffad22", 116, [24, 16])

    search = []
    base = bank.indexed("helicopter")
    for i in range(8):
        f = Image.new("L", (48, 48))
        f.paste(base.crop((i % 4 * 48, 0, i % 4 * 48 + 48, 32)))
        d = ImageDraw.Draw(f)
        for j in range(20):
            x = 34 + round(j * sin(i * pi / 4) * 0.4)
            r = 1 + j // 3
            for u in range(x - r, x + r + 1):
                if (j + u) % 2 == 0 and (j < 9 or u % 3 != 0):
                    d.point((u, j + 27), 8 if j < 4 else 3 if j < 12 else 1)
        d.ellipse((32, 25, 36, 28), 2)
        d.line((29, 27, 39, 27), 8)
        d.point((34, 27), 2)
        search.append(f)
    inks = " ".join(c[1:] for c in bank.sprites["helicopter"]["palette_colors"])
    bank.replace("searchlight", search, inks, 117, [24, 16])


def gates(bank):
    # The large gantries have native lettering and struts, rather than
    # stretching the smaller sign. The palette is shared with its distant LOD.
    for name, text in (
        ("gantry_start", "START"),
        ("split_gate", "SPLIT"),
        ("gantry_finish", "FINISH"),
    ):
        for near in (False, True):
            key = name + ("_close" if near else "")
            f = bank.indexed(key)
            w = f.width
            d = ImageDraw.Draw(f)
            width = 20 if near else 12
            for left in (True, False):
                u = (11 if near else 6) if left else (w - width - 12 if near else w - width - 7)
                gap = 16 if near else 9
                for j in range(5):
                    y = (37 if near else 21) + gap * j
                    d.line((u, y, u + width - 1, y), 4, 2)
                    d.line((u + 2, y, u + width - 2, y), 6)
                    d.line((u + 2, y, u + width - 3, y + gap - 2), 8, 2)
                    d.line((u + 2, y + gap - 2, u + width - 3, y), 2, 2)
                    d.point((u + 3, y), 5)
                    d.point((u + width - 3, y), 5)
                d.line((u, y - gap * 4, u, y + gap), 5)
                d.line((u + width - 2, y - gap * 4, u + width - 2, y + gap), 6)
                if near:
                    for y in (118, 127, 136):
                        for j in range(0, 28, 6):
                            d.line((u + j - 5, y, u + j - 8, y + 4), 6, 2)
                        d.line((u - 6, y + 6, u + 24, y + 6), 4)
            scale = 3 if near else 2
            pitch = (21 if len(text) == 6 else 23) if near else (11 if len(text) == 6 else 13)
            start = (w - pitch * len(text)) // 2
            top = 8 if near else 4
            d.rectangle((start - 1, top - 1, w - start, top + scale * 7), 1)
            for i, c in enumerate(text):
                for y, row in enumerate(GLYPHS[c][:7]):
                    for x, ch in enumerate(row):
                        if ch != "#":
                            continue
                        u = start + i * pitch + (6 - y) * scale // 4
                        k = pitch - 2
                        d.rectangle(
                            (
                                u + x * k // 7,
                                top + y * scale,
                                u + (x + 1) * k // 7 - 1,
                                top + (y + 1) * scale - 1,
                            ),
                            5 if y < 2 else 3 if y < 4 else 2,
                        )
            rail = 34 if near else 19
            for u in range(6, w - 6, 12 if near else 7):
                d.line((u, rail, u + 3, rail), 3)
                d.point((u, rail - 1), 6)
            bank.replace(key, f)


def fans(bank):
    base = bank.indexed("crowd_big")
    frames = []
    for n in range(4):
        f = base.copy()
        d = ImageDraw.Draw(f)
        x = 9 + (0, 3, 0, -2)[n]
        d.line((14, 36, x, 13), 4, 2)
        d.polygon([(x, 13), (x + 12, 16), (x + 9, 22), (x + 1, 19)], 13)
        d.line((x + 1, 14, x + 11, 17), 3)
        d.line((x + 2, 17, x + 10, 20), 5, 2)
        for u, v, k in ((18, 47, 2), (40, 43, 10), (51, 44, 7)):
            h = (0, 4, 8, 4)[(n + k) % 4]
            d.line((u, v, u - 5, v - 5), 4, 4)
            d.line((u, v, u - 5, v - 5), k, 2)
            d.line((u - 5, v - 5, u - 7, v - 6 - h), 8, 4)
            d.line((u - 5, v - 5, u - 7, v - 6 - h), 12, 2)
            d.rectangle((u - 8, v - 8 - h, u - 6, v - 6 - h), 6)
            d.line((u - 8, v - 8 - h, u - 6, v - 8 - h), 12)
        # Red and white safety tape in front of the spectators.
        for x in (4, 59):
            d.line((x, 49, x, 62), 4, 3)
            d.line((x - 1, 49, x - 1, 59), 3)
        d.line((2, 51, 60, 51), 4, 5)
        d.line((2, 51, 60, 51), 3, 3)
        for x in range(4, 60, 7):
            d.line((x + 1, 50, x - 1, 52), 10, 3)
        frames.append(f)
    bank.replace("crowd_big", frames)


def roadside(bank):
    rng = Random(279)
    for name in ("vines", "cypress", "pine", "yucca"):
        f = bank.indexed(name)
        d = ImageDraw.Draw(f)
        if name == "vines":
            for x in range(4, 80, 7):
                y = 10 + rng.randrange(6)
                for j in range(12):
                    u, v = x + rng.randrange(-5, 6), y + rng.randrange(-9, 6)
                    d.line((u, v, u + 2, v + 1), rng.choice([2, 3, 9]))
                for u, v in ((0, 0), (-2, 2), (2, 2), (0, 4), (-1, 6)):
                    d.ellipse((x + u - 1, y + v - 1, x + u + 2, y + v + 2), 5)
                    d.line((x + u, y + v, x + u + 1, y + v), 10)
                    d.point((x + u, y + v), 8)
            for y in (32, 34):
                d.line((1, y, 78, y), 5)
        elif name == "pine":
            d.line((31, 58, 31, 93), 3, 2)
            for i in range(3, 17):
                y = 4 * i
                for side in (-1, 1):
                    x = 32 + side * round(1.7 * i + rng.random() * 2)
                    d.polygon([(32, y - 5), (x, y + 14), (32, y + 9)], 2 if side < 0 else 1)
                    for j in range(1, i + 1):
                        u = 32 + (x - 32) * j // i
                        v = y - 5 + 17 * j // i + rng.randrange(-2, 2)
                        d.line((u, v, u + side * 3, v + 6), 4 if side < 0 else 2, 2)
                        d.line(
                            (u, v, u + side * 2, v + 2),
                            rng.choice([3, 3, 6] if side < 0 else [2, 4]),
                        )
        elif name == "cypress":
            for y in range(12, 79):
                u = 16 - round(3 + 8 * sin(pi * (y - 10) / 81)) + rng.randrange(-2, 3)
                d.line((u, y, u + 2, y - 3), rng.choice([2, 3, 4]))
                d.line((u + 6, y, u + 7, y - 2), rng.choice([1, 2, 3]))
        else:
            for x in (10, 15, 45):
                y = rng.randrange(47, 62)
                d.line((34, 77, x, y), 1, 3)
                for j in range(8):
                    u = round(x + 11 * cos(j * pi / 4))
                    v = round(y + 9 * sin(j * pi / 4))
                    d.line((x, y, u, v), 2, 2)
                    d.line((x, y - 1, u, v - 1), 5)
                d.ellipse((x - 2, y - 5, x + 2, y - 1), 6)
        bank.replace(name, f)


def trackside(bank):
    verges(bank)
    flyover(bank)
    gates(bank)
    fans(bank)
    roadside(bank)
