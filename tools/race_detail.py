"""Original board-resolution effects, environmental details and instrument art."""

import math
import random
import numpy as np
from PIL import Image, ImageDraw

import fixfont


# The outlines use the same fifteen opaque inks as the rest of the FIX layer.
def instrument_art(stamp, tiles):
    inks = np.array(
        [(0, 0, 0, 0)] + [(*rgb, 255) for rgb in fixfont.FIX_PALETTE], np.int32
    )

    def fixed(canvas):
        return inks[np.array(canvas)]

    # Pace notes sit clear of the split and time digits. Yellow sweep,
    # red elbow, or blue takeoff ramp. Each sign occupies three by two tiles.
    for k in range(5):
        a = Image.new("L", (24, 16))
        d = ImageDraw.Draw(a)
        tone = [2, 2, 4, 4, 3][k]
        d.polygon(
            [(3, 0), (21, 0), (23, 2), (23, 13), (20, 15), (2, 15), (0, 13), (0, 3)], 6
        )
        d.rectangle([3, 1, 20, 13], 9)
        d.line([4, 1, 19, 1], 8)
        d.line([2, 14, 20, 14], tone)
        if k < 4:
            if k < 2:
                d.polygon(
                    [
                        (4, 12),
                        (6, 7),
                        (12, 4),
                        (11, 2),
                        (20, 3),
                        (16, 10),
                        (15, 7),
                        (10, 9),
                        (8, 12),
                    ],
                    tone,
                )
                d.line([7, 7, 12, 5], 1)
            else:
                d.rectangle([5, 5, 14, 8], tone)
                d.rectangle([5, 6, 8, 12], tone)
                d.polygon([(13, 2), (20, 6), (13, 11)], tone)
                d.line([6, 5, 13, 5], 1)
            if not k % 2:
                a = a.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        else:
            d.polygon([(3, 12), (12, 6), (13, 12)], tone)
            d.line([4, 11, 12, 6], 1)
            d.line([14, 5, 16, 4, 18, 5], 7)
            d.line([19, 7, 20, 9], 7)
        stamp(fixed(a), 0xF10 + k * 6)
    # Start lamps light in sequence. Their five cells turn green together.
    for i in range(5):
        a = Image.new("L", (8, 8), 6)
        d = ImageDraw.Draw(a)
        d.ellipse((0, 0, 6, 6), fill=9)
        d.ellipse((1, 1, 5, 5), fill=[8, 4, 2, 5, 3][i])
        d.line([2, 1, 4, 1], 1 if i else 8)
        d.point([2, 2], 7 if i else 8)
        d.line([0, 7, 6, 7], 9)
        tiles[0xF30 + i] = fixed(a)
    # Charge rail. Five fill levels for each of five states, with a short
    # reflection running down its upper lip.
    for k, (face, edge, hi) in enumerate(
        [(3, 13, 7), (2, 4, 1), (11, 5, 7), (12, 14, 7), (4, 2, 1)]
    ):
        for n in range(5):
            a = np.full((8, 8), 6, np.int32)
            for y in range(1, 7):
                for x in range(8):
                    col = (x + (y - 1) // 2) % 8
                    if col == 7:
                        continue
                    a[y, x] = (
                        9
                        if col >= 2 * n
                        else (hi if y == 1 else face if y < 5 else edge)
                    )
            tiles[0xF40 + k * 5 + n] = inks[a]
    # Short perspective speed streaks. Centre of the view stays untouched.
    for n in range(4):
        a = Image.new("L", (40, 24))
        d = ImageDraw.Draw(a)
        for i in range(4):
            x = (i * 11 + n * 9) % 45
            y = (i * 7 + n * 4) % 24
            d.line([x, y, x + 12 + i * 2, y - 5 - i], (12, 7, 3, 1)[i])
            if i == 0:
                d.line([x, y + 1, x + 6, y - 2], 13)
        stamp(fixed(a), 0xE80 + n * 15)
        stamp(fixed(a.transpose(Image.Transpose.FLIP_LEFT_RIGHT)), 0xE80 + 60 + n * 15)
    # Checkpoint pennant and a pair of rear-quarter warnings.
    for i in range(2):
        a = Image.new("L", (16, 8))
        d = ImageDraw.Draw(a)
        for dx in [0, 6]:
            d.polygon(
                [(dx, 0), (dx + 6, 0), (dx + 9, 4), (dx + 6, 7), (dx, 7), (dx + 3, 4)],
                6,
            )
            d.line([dx + 3, 1, dx + 6, 4, dx + 3, 6], 4, 2)
            d.point([dx + 5, 3], 2)
        stamp(
            fixed(a if i else a.transpose(Image.Transpose.FLIP_LEFT_RIGHT)),
            0xF60 + i * 2,
        )
    # Tiny black-and-white enamel pennants on the results board.
    for i in range(2):
        a = Image.new("L", (24, 16), 6)
        d = ImageDraw.Draw(a)
        for y in range(4):
            for x in range(6):
                yy = 1 + y * 3 + (1 if 1 < x < 5 else 0)
                d.rectangle([4 + 3 * x, yy, 6 + 3 * x, yy + 2], 1 if (x + y) % 2 else 9)
        d.line([3, 0, 3, 15], 2)
        stamp(
            fixed(a if i else a.transpose(Image.Transpose.FLIP_LEFT_RIGHT)),
            0xF68 + i * 6,
        )

    # Two checkered wings taper away from the tour badge. Each face uses
    # the native alphabet with a slanted baseline and a two-tone bevel.
    for i, word in enumerate(("BAJA TOUR", "PRESS START", "PRESS START")):
        a = Image.new("L", (176, 16))
        d = ImageDraw.Draw(a)
        face = [2, 3, 2][i]
        rim = [4, 13, 4][i]
        for x in range(176):
            side = min(x, 175 - x)
            inset = max(0, 5 - side // 5)
            d.line([x, inset, x, 15 - inset], 6)
            if side < 27:
                for y in range(inset + 1, 15 - inset):
                    if ((x + y // 3) // 4 + y // 4) % 2:
                        d.point((x, y), 1 if y < 9 else 8)
            else:
                d.point((x, 1), face)
                d.point((x, 14), rim)
                d.line([x, 2, x, 7], 9)
        for j, ch in enumerate(word):
            for y, row in enumerate(fixfont.GLYPHS[ch][:7]):
                yy = [3, 4, 6, 7, 9, 10, 11][y]
                h = 2 if y in (1, 3, 6) else 1
                for x, mark in enumerate(row):
                    if mark == "#":
                        xx = 87 - len(word) * 5 + 10 * j + x + (7 - y) // 2
                        d.line(
                            [xx, yy, xx, yy + h - 1],
                            7 if y < 3 else face if y < 6 else rim,
                        )
        stamp(fixed(a), 0xF78 + i * 44)


def race_gate(text):
    # Steel crossbeam, a sunlit top rail, tyre barriers and alternating flags.
    a = Image.new("RGBA", (144, 80))
    d = ImageDraw.Draw(a)
    ink = "#101529"
    trim = "#ffb32c" if text == "START" else "#45e2eb" if text == "SPLIT" else "#fb4030"
    for x in (6, 125):
        d.rectangle([x, 9, x + 11, 77], ink)
        d.rectangle([x + 2, 13, x + 9, 74], "#536385")
        for y in range(18, 65, 9):
            d.line([x + 1, y, x + 10, y + 8], ink, 3)
            d.line([x + 2, y + 8, x + 10, y], trim, 2)
        d.line([x + 1, 15, x + 1, 70], "#ebecca", 2)
        for y in range(64, 78, 5):
            d.rectangle([x - 4, y, x + 15, y + 4], ink)
            d.line([x - 3, y, x + 14, y], "#44506b")
            d.line([x + 1, y + 1, x + 6, y + 1], trim)
    d.polygon([(1, 4), (5, 1), (138, 1), (142, 4), (142, 20), (2, 20)], ink)
    d.line([4, 2, 139, 2], "#fff4ce", 2)
    d.line([4, 19, 139, 19], trim, 2)
    for x in (5, 108):
        for u in range(8):
            for v in range(4):
                x0 = x + u * 4
                y = 4 + v * 3
                d.rectangle(
                    [x0, y, x0 + 3, y + 2], "#effbff" if (u + v) % 2 else "#243752"
                )
    for i, ch in enumerate(text):
        pitch = 13 if len(text) == 5 else 11
        x = 72 - len(text) * pitch // 2 + pitch * i
        for y, row in enumerate(fixfont.GLYPHS[ch][:7]):
            for u, c in enumerate(row):
                if c == "#":
                    d.rectangle(
                        (
                            x + u * (pitch - 2) // 8 + (6 - y) // 3,
                            4 + y * 2,
                            x + (u + 1) * (pitch - 2) // 8 - 1 + (6 - y) // 3,
                            5 + y * 2,
                        ),
                        trim if y > 3 else "#fff4ce",
                    )
    return np.array(a, dtype=np.int32)


def livery(art):
    # Turquoise anodised cage with a chartreuse flank and a bright roof bar.
    a = art.copy()
    r, g, b, alpha = art.transpose(2, 0, 1)
    paint = (r > g * 1.45) & (r > b * 1.7) & (r > 66) & (alpha > 0)
    a[paint, 0] = r[paint] // 10
    a[paint, 1] = (r[paint] * 0.87).astype(int)
    a[paint, 2] = (r[paint] * 0.89).astype(int)
    a[paint & (g > 112), :3] = (184, 249, 69)
    h, w = art.shape[:2]
    a[h // 8 : h // 8 + max(1, h // 35), w * 3 // 8 : w * 11 // 16] = (
        205,
        255,
        112,
        255,
    )
    return a


def thrust(frames):
    result = []
    # Rear pipes stay attached to their mounts through steering and flight.
    mounts = [(59, 69, 59), (40, 49, 60), (75, 85, 60), (59, 69, 49), (58, 69, 63)]
    for n, src in enumerate(frames):
        a = src.copy()
        left, right, y = mounts[n % 5]
        for i, x in enumerate((left, right)):
            length = (11, 16, 9, 14)[(n // 5 + i * 2) % 4]
            lean = (0, 5, -5, 0, 0)[n % 5]
            for z in range(length):
                p = x + int(lean * z / length)
                radius = 1 + (length - z) // 5
                a[y + z, p - radius : p + radius + 1] = (0, 74, 206, 255)
                a[y + z, p - radius + 1 : p + radius] = (43, 197, 255, 255)
                if z < length * 0.69:
                    a[y + z, p - 1 : p + 2] = (255, 246, 195, 255)
        result.append(a)
    return np.concatenate(result, axis=1)


def spray():
    # Eight frames of ballistic clods and progressively softer dust curls.
    # Each side of the axle samples the same cycle with a different offset.
    cells = []
    for frame in range(8):
        rng = random.Random(2890)
        a = Image.new("RGBA", (80, 48))
        d = ImageDraw.Draw(a)
        for i in range(16):
            u = (frame + i * 3) % 8
            x = 67 - 6 * u + rng.randrange(-7, 7)
            y = (
                43
                - int(math.sin(u * 0.36) * rng.randrange(7, 21))
                + rng.randrange(-3, 5)
            )
            size = 3 + u
            if u == 7:
                continue
            d.ellipse([x - size - 1, y - size, x + size + 2, y + size], "#985332")
            d.ellipse(
                [x - size - 1, y - size, x + size + 1, y + size * 2 // 3], "#d5955b"
            )
            d.arc([x - size - 1, y - size, x + size, y + size], 193, 300, "#ffe7ae", 2)
        for i in range(64):
            u = (frame + i * 5) % 8
            x = 70 - int(u * rng.uniform(4, 10))
            y = 44 - int(u * (7 - u) * rng.uniform(0.4, 2.8)) - rng.randrange(8)
            r = rng.randrange(1, 4)
            col = rng.choice(["#562f27", "#cd814a", "#8b4a2a", "#ffe8af"])
            d.line([x, y, x + r, y - r // 2], col, 1 if r < 3 else 2)
            if r == 3:
                d.point([x + 1, y - 2], "#fff2cb")
        cell = np.array(a, dtype=np.int32)
        y, x = np.mgrid[:48, :80]
        cell[(x < 48) & ((x + y) % 3 == 0)] = 0
        cells.append(cell)
    return np.concatenate(cells, axis=1)


def coastal_skyline(strip):
    # Far hillside homes, the harbour breakwater and a little sailing fleet.
    a = Image.fromarray(strip.astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(a)
    rng = random.Random(366)
    for i in range(90):
        x = rng.randrange(327, 509)
        y = rng.randrange(11, 26)
        if x + 2 * y < 373:
            continue
        w, h = rng.randrange(2, 6), rng.randrange(2, 6)
        d.rectangle([x, y - h, x + w, y], rng.choice(["#cead7b", "#848cad", "#846b6b"]))
        d.line([x, y - h, x + w, y - h], "#f2e2bb")
        d.line([x + w, y - h + 1, x + w, y], "#425a8c")
        d.point([x + 1, y - 1], "#424a63")
    for x, y, w in (
        (193, 16, 4),
        (262, 19, 6),
        (281, 11, 3),
        (235, 28, 8),
        (306, 20, 4),
    ):
        d.line([x - w, y, x + w, y], "#003a94", 2)
        d.line([x - w - 2, y + 2, x + w + 4, y + 2], "#9cd6ef")
        d.polygon([(x, y - 2 * w), (x, y - 1), (x + w - 1, y - 1)], "#fff5dc")
        d.line([x - 1, y - 2 * w, x - 1, y - 1], "#425a8c")
    d.line([293, 30, 329, 24], "#424a63", 3)
    d.line([292, 28, 328, 22], "#cead7b")
    d.polygon([(298, 28), (300, 9), (304, 9), (306, 27)], "#fff5dc")
    d.rectangle([299, 16, 304, 19], "#995330")
    d.rectangle([298, 9, 305, 11], "#424a63")
    d.rectangle([300, 6, 303, 8], "#ffe7ae")
    d.polygon([(297, 6), (302, 3), (306, 6)], "#523a10")
    return np.array(a, dtype=np.int32)
