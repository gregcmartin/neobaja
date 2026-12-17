"""Original pixel graphics for the start lights, instruments and podium."""

from math import cos, pi, sin
from random import Random

import numpy as np
from fixfont import BIG, FIX_PALETTE, GLYPHS
from PIL import Image, ImageDraw, ImageFilter


def star(d, x, y, r, white, rim):
    d.line((x - r, y, x + r, y), rim)
    d.line((x, y - r, x, y + r), rim)
    if r > 2:
        d.ellipse((x - 1, y - 1, x + 1, y + 1), white)
    d.point((x, y), white)


def chrome(bank):
    logo = bank.indexed("logo")
    ids = np.asarray(logo)
    y, x = np.indices(ids.shape)
    # Only the enamel and upper bevel reflect the sweep. Keep shadows intact.
    reflective = (ids != 0) & (ids != 1) & (ids != 14) & (ids != 9) & (y >= 32) & (y < 104)
    frames = [logo]
    for i in range(22):
        p = x + y // 3 - 49 - 10 * i
        a = ids.copy()
        a[reflective & (abs(p) < 10)] = 12
        a[reflective & ((abs(p) < 5) | (p == -14))] = 4
        f = Image.fromarray(a)
        for k, u, v in ((2, 56, 33), (9, 121, 37), (15, 177, 70), (20, 223, 68)):
            if abs(k - i) < 3:
                star(ImageDraw.Draw(f), u, v, 8 - 3 * abs(k - i), 4, 2)
        frames.append(f)
    bank.replace("logo", frames)


def card(selected, cruz):
    # Die-cut side panels. Each recessed shield has a driver's own number.
    f = Image.new("L", (112, 144))
    d = ImageDraw.Draw(f)
    for y in range(144):
        skip = max(0, 17 - y, y - 129)
        x0, x1 = 3 + skip, 108 - skip
        face = (4, 5, 6) if cruz else (9, 10, 11)
        if not selected:
            face = (2, 3, 4)
        d.line((x0 - 2, y, x1 + 2, y), 1)
        d.line((x0, y, x1, y), 14 if selected else 3)
        d.line((x0 + 2, y, x1 - 2, y), 1)
        if 3 < y < 140:
            d.line((x0 + 4, y, x1 - 4, y), face[0 if y > 85 else 1])
            for x in range(x0 + 4, x1 - 3):
                dist = (x + y * 2) % 55
                if dist < 14 or 16 <= dist <= 17:
                    d.point((x, y), face[1 if y > 85 else 2])
                if y >= 98 and (x // 5 + y // 5) % 2:
                    d.point((x, y), face[0])
        if selected and 15 < y < 23:
            d.point((x0, y), 15)
    # Riveted corners and the inset indicator.
    for x in (11, 100):
        for y in (16, 120):
            d.ellipse((x - 2, y - 2, x + 2, y + 2), 1)
            d.line((x - 1, y, x, y - 1), 15)
    for x in range(18, 95, 10):
        d.line((x, 2, x + 7, 2), 15 if selected else 3)
    if selected:
        for y in (56, 70, 84):
            for x, k in ((7, 1), (104, -1)):
                d.line((x, y - 5, x + 4 * k, y, x, y + 5), 1, 4)
                d.line((x, y - 5, x + 4 * k, y, x, y + 5), 14, 2)
                d.point((x + 4 * k, y), 15)
    return f


def racers(bank):
    for name, skin, shade, edge, eyes, glint in [
        ("driver_max", 2, 8, 13, [(44, 29, 51, 34), (58, 32, 64, 38)], (42, 103)),
        ("driver_cruz", 4, 12, 11, [(26, 38, 32, 44), (39, 33, 48, 41)], (58, 101)),
    ]:
        src = bank.indexed(name)
        blink = src.copy()
        d = ImageDraw.Draw(blink)
        for x, y, u, v in eyes:
            d.rectangle((x, y, u, v), skin)
            d.line((x, y, x + 1, y - 1, u, y - 1), shade)
            d.line((x, y + 2, x + 2, y + 3, u - 1, y + 3, u, y + 2), edge)
        frames = [src, blink]
        for r in (2, 5, 7):
            a = src.copy()
            star(ImageDraw.Draw(a), *glint, r, 4 if skin == 2 else 2, 7 if skin == 2 else 14)
            frames.append(a)
        bank.replace(name, frames)
    bank.replace(
        "panel",
        [card(active, cruz) for cruz in (False, True) for active in (False, True)],
        "0b0b20 151a31 252f4b 1f4478 155cbb 1092e8 60edff 4c1024 "
        "791531 b81c3b f43329 ff7362 994715 ffc52c fffbd7",
        112,
        [56, 0],
    )


def flag(d, flip, phase):
    for x in range(54):
        offset = round(sin(x * 0.15 + phase) * 3) + x // 6
        for y in range(35):
            dark = (x // 7 + (y + int(sin(x * 0.13 + phase) * 2)) // 7) % 2
            light = cos(x * 0.15 + phase) > 0.1
            d.point(
                (54 - x if flip else x, 18 + y + offset),
                (2 if light else 1) if dark else (6 if light else 4),
            )


def metal(d, mask, ramp):
    # Carve a raised edge and a vertical white reflection into a trophy shape.
    for x in range(56):
        v = (x + 2) % 28
        col = ramp[0 if v < 5 else 1 if v < 9 else 3 if v < 13 else 2 if v < 19 else 1]
        for y in range(42, 118):
            if mask.getpixel((x, y)):
                d.point((x, y), col)


def podium(place, right, phase):
    f = Image.new("L", (64, 192))
    d = ImageDraw.Draw(f)
    angle = phase * pi / 4
    face = [(7, 8, 9, 10), (2, 3, 4, 6), (7, 11, 8, 9), (2, 12, 13, 6)][place - 1]
    for y in range(190):
        inset = max(0, 15 - y, (y - 160) // 2)
        a, b = (0, 51 - inset) if right else (4 + inset, 55)
        d.line((a, y, b, y), 1)
        if 1 < y < 188:
            d.line((a + 1, y, b - 1, y), face[1 if y > 83 else 2])
        if 4 < y < 186:
            d.line((a + 3, y, b - 3, y), 2 if y % 5 == 1 else 1)
    flag(d, not right, angle)
    cx = 26 if right else 30
    if not right:
        # Trophy with rolled lip, handles and an enamel plinth.
        for side in (-1, 1):
            u = cx + side * 15
            d.ellipse((u - 9, 55, u + 9, 81), 1, face[1], 3)
            d.arc((u - 8, 56, u + 8, 80), 155, 335, face[3])
        mask = Image.new("1", f.size)
        m = ImageDraw.Draw(mask)
        m.ellipse((cx - 15, 50, cx + 15, 90), 1)
        m.rectangle((cx - 15, 50, cx + 15, 70), 1)
        m.polygon(
            [
                (cx - 3, 86),
                (cx + 3, 86),
                (cx + 4, 97),
                (cx + 12, 102),
                (cx - 12, 102),
                (cx - 4, 97),
            ],
            1,
        )
        metal(d, mask, face)
        for y, w in ((50, 17), (55, 16), (90, 4), (101, 13), (105, 15)):
            d.rectangle((cx - w, y, cx + w, y + 2), face[1])
            d.line((cx - w, y, cx + w, y), face[3])
            d.line((cx - w, y + 3, cx + w, y + 3), face[0])
        d.ellipse((cx - 8, 62, cx + 8, 79), face[0], face[3])
        star(d, cx, 70, 5, face[3], face[2])
        d.rectangle((cx - 15, 108, cx + 15, 116), 2, 1)
        d.rectangle((cx - 10, 109, cx + 10, 114), face[1], face[3])
        for x in range(cx - 8, cx + 9, 4):
            d.line((x, 113, x + 2, 110), face[0])
    else:
        # Stamped medal on a folded ribbon. The number stays unmirrored.
        for side in (-1, 1):
            d.polygon(
                [
                    (cx, 84),
                    (cx + side * 14, 82),
                    (cx + side * 19, 120),
                    (cx + side * 10, 114),
                    (cx + side * 3, 122),
                ],
                14,
            )
            d.line((cx + side * 11, 86, cx + side * 15, 114), 15, 2)
        for r, c in ((23, 1), (22, face[3]), (20, face[0]), (18, face[2]), (16, face[1]), (15, 1)):
            d.ellipse((cx - r, 76 - r, cx + r, 76 + r), c)
        for j in range(18):
            a = pi * j / 9
            d.point((round(cx + 19 * cos(a)), round(76 + 19 * sin(a))), face[3])
        for y, row in enumerate(BIG[str(place)]):
            for x, c in enumerate(row):
                if c == "#":
                    d.line(
                        (cx - 9 + x + (15 - y) // 4, 65 + y, cx - 9 + x + (15 - y) // 4, 69 + y),
                        face[0],
                    )
                    d.point((cx - 9 + x + (15 - y) // 4, 65 + y), face[3 if y < 6 else 2])
    star(d, cx + (15 if right else -14), 60 if right else 50, round(5 + 3 * sin(angle)), 6, face[2])
    # Seeded streamers loop at eight frames, outside the timing board.
    rng = Random(54 if right else 63)
    for i in range(47):
        x = rng.randint(7, 48) + round(3 * sin(angle + i))
        y = 6 + (rng.randrange(160) + phase * 20) % 160
        if y < 47 or y > 121 or x < 10 or x > 45:
            d.line((x, y, x + round(2 * sin(angle + i)), y + 2), rng.choice([6, 9, 13, 15]), 2)
    for j in range(3):
        y = 147 + 8 * j
        d.line((cx - 14, y, cx, y + 5, cx + 14, y), face[1], 4)
        d.line((cx - 14, y, cx, y + 5, cx + 14, y), face[3])
    return f


def results(bank):
    for side, name in enumerate(("cup", "medal")):
        bank.replace(
            name,
            [podium(p, side, n) for p in range(1, 5) for n in range(8)],
            "0b0c1c 202340 5f6994 b3c6d6 ddd0aa ffffe8 713119 c06a16 ffc32a "
            "fffa9e a44723 1966bc 46eaff b51b2f ff5b39",
            113 + side,
            [0, 0],
        )


def countdown(digit):
    # Extruded, slanted race numeral with a graduated metal face.
    mask = Image.new("L", (48, 40))
    d = ImageDraw.Draw(mask)
    for y, row in enumerate(BIG[str(digit)]):
        for x, c in enumerate(row):
            if c == "#":
                u = 6 + 2 * x + (16 - y) // 2
                d.rectangle((u, 3 + 2 * y, u + 1, 4 + 2 * y), 255)
    f = Image.new("L", mask.size)
    d = ImageDraw.Draw(f)
    for y in (11, 17, 23, 29):
        d.line((1, y, 46, y), 6, 4)
        d.line((2, y - 1, 45, y - 1), 2)
        d.line((2, y, 45, y), 4)
    for dx, dy in ((0, 3), (0, 0)):
        f.paste(6, (dx, dy, 48 + dx, 40 + dy), mask.filter(ImageFilter.MaxFilter(7)))
        f.paste(4, (dx, dy, 48 + dx, 40 + dy), mask.filter(ImageFilter.MaxFilter(3)))
    ramp = Image.new("L", mask.size)
    r = ImageDraw.Draw(ramp)
    for y in range(40):
        r.line(
            (0, y, 47, y),
            7 if y < 9 else 15 if y < 14 else 2 if y < 17 else 4 if y < 21 else 2 if y < 30 else 15,
        )
    f.paste(ramp, mask=mask)
    star(d, 37, 6, 4, 7, 15)
    return f


def tab(label, accent):
    w = (len(label) + 2) * 8
    f = Image.new("L", (w, 8))
    d = ImageDraw.Draw(f)
    for y in range(8):
        x = abs(4 - y)
        d.line((x, y, w - 1 - x, y), 9 if y < 4 else 6)
        d.line((x + 1, y, x + 3, y), accent)
        d.line((w - 2 - x, y, w - 4 - x, y), accent)
    for i, ch in enumerate(label):
        for y, row in enumerate(GLYPHS[ch]):
            for x, c in enumerate(row):
                if c == "#":
                    d.point((8 + 8 * i + x, y), 7 if y < 4 else 12)
    return f


def instruments(bank):
    path = bank.root / bank.manifest["fix_source"]
    sheet = Image.open(path).convert("RGBA")
    rgba = np.array([(0, 0, 0, 0)] + [(*c, 255) for c in FIX_PALETTE], dtype=np.uint8)

    def stamp(start, art):
        for v in range(0, art.height, 8):
            for u in range(0, art.width, 8):
                sheet.paste(art.crop((u, v, u + 8, v + 8)), (start % 16 * 8, start // 16 * 8))
                start += 1

    for i, f in enumerate((countdown(1), countdown(2), countdown(3))):
        stamp(0x340 + i * 30, Image.fromarray(rgba[np.asarray(f)]))
    for offset, label, accent in (
        (0x3A0, "POSITION", 2),
        (0x3AA, "TIME", 3),
        (0x3B0, "BEST LEG", 5),
    ):
        stamp(offset, Image.fromarray(rgba[np.asarray(tab(label, accent))]))
    # Break up flat panel borders with a brushed highlight and countersunk screw.
    for n in range(2):
        a = Image.new("L", (8, 8), 6)
        d = ImageDraw.Draw(a)
        for i, ink in enumerate([9, 8, 7, 2 if n == 0 else 3, 4 if n == 0 else 13, 9], 1):
            d.line((0, i, 7, i), ink)
        stamp(0xF00 + n, Image.fromarray(rgba[np.asarray(a)]))
        b = Image.new("L", (8, 8), 6)
        d = ImageDraw.Draw(b)
        for i, ink in enumerate((9, 8, 12, 14, 9)):
            u = 7 - i if n else i
            d.line((u, 0, u, 7), ink)
        stamp(0xF04 + n, Image.fromarray(rgba[np.asarray(b)]))
    for step in range(24):
        base = 0x400 + 49 * step
        f = Image.new("RGBA", (56, 56))
        for j in range(49):
            u, v = (base + j) % 16 * 8, (base + j) // 16 * 8
            f.paste(sheet.crop((u, v, u + 8, v + 8)), (8 * (j % 7), 8 * (j // 7)))
        # A polished ring, needle pivot and a bank of progressive shift lights.
        d = ImageDraw.Draw(f)

        def ink(k):
            return tuple(int(c) for c in rgba[k])

        for i in range(360):
            angle = i * pi / 180
            x, y = round(27.5 + 26 * cos(angle)), round(27.5 + 26 * sin(angle))
            d.point((x, y), ink(7 if i // 30 in (2, 6, 7, 10) else 8 if i // 30 % 2 else 9))
        d.ellipse((24, 24, 31, 31), ink(9), ink(6))
        d.ellipse((25, 25, 30, 30), ink(8), ink(7))
        d.ellipse((26, 26, 29, 29), ink(6))
        d.point((26, 26), ink(7))
        for i in range(7):
            x = 14 + i * 4
            y = 44 + round(2 * sin(i * pi / 6))
            d.rectangle((x, y, x + 3, y + 4), ink(6))
            col = 5 if i < 3 else 2 if i < 5 else 4
            lit = step > i * 3 + 1
            d.rectangle((x + 1, y + 1, x + 2, y + 3), ink(col if lit else 9))
            if lit:
                d.line((x + 1, y + 1, x + 2, y + 1), ink(7))
        stamp(base, f)
    sheet.save(path)


def interface(bank):
    chrome(bank)
    racers(bank)
    results(bank)
    instruments(bank)
