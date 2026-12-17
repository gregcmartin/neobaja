"""Pixel scenery for the horizon, with one 15-ink bank per 32-line strip.

All coordinates are cartridge pixels. These are compiled once, never drawn
by the 68000. The 1344 px horizon travels with race progress, independently
of the sky and the faster-moving foreground.
"""

from math import pi, sin
from random import Random

from PIL import Image, ImageDraw
from tour_art import PANORAMA_WIDTH as W


def streaks(d, rng, box, count, width, ramp):
    x0, y0, x1, y1 = box
    for _ in range(count):
        x, y = rng.randrange(x0, x1), rng.randrange(y0, y1)
        d.line((x, y, x + rng.randrange(width), y), rng.choice(ramp))


def gull(d, x, y, color):
    d.line((x - 4, y - 2, x - 2, y - 2, x, y, x + 2, y - 2, x + 4, y - 2), color)


def harbor():
    rng = Random(531)
    inks = (
        "284a88 4770b2 85a6da 37436a 845b64 b06e55 e78b53 f4c992 "
        "fffbdd 0651ac 0082bc 00bdbf 8dfafb e23623 222541"
    )
    coast = Image.new("L", (W, 32), 2)
    d = ImageDraw.Draw(coast)
    # Headlands emerging from blue morning haze, then the Pacific.
    for x in range(W):
        h = round(3 * sin(x * 0.032) + 1.7 * sin(x * 0.087) + rng.random() * 2)
        d.line((x, 1 + h, x, 10), 1)
        d.line((x, 4 + h, x, 10), 2)
        if h < 0:
            d.point((x, h + 3), 3)
    d.rectangle((0, 10, W, 31), 10)
    d.rectangle((0, 20, W, 31), 11)
    d.line((0, 10, W, 10), 3)
    streaks(d, rng, (0, 11, W, 25), 730, 24, [1, 2, 11])
    streaks(d, rng, (0, 21, W, 32), 900, 19, [10, 12, 12, 13])
    for x in (282, 651, 953, 1180):
        for y in range(11, 32):
            r = y // 2
            u = x + rng.randint(-r, r)
            d.line((u, y, u + rng.randint(1, r), y), rng.choice([9, 13, 13]))
    # Terraced hillside neighbourhoods, warm tile roofs and quays.
    for center, radius in ((111, 92), (444, 132), (739, 101), (1064, 115), (1338, 65)):
        for depth in range(5):
            w = radius - 10 * depth
            x = center - w
            while x < center + w:
                size = rng.randrange(4, 10 + depth)
                y = 9 + depth * 3 - int(7 * (1 - abs(x - center) / radius)) + rng.randrange(4)
                roof = rng.choice([5, 6, 7, 14])
                d.rectangle((x, y + 1, x + size, y + 8), 4)
                d.rectangle((x, y, x + size - 3, y + 5), rng.choice([3, 8, 9, 8]))
                d.line((x - 1, y, x + size, y), roof)
                d.line((x + 1, y - 1, x + size - 2, y - 1), 7)
                if size > 8:
                    d.line((x + size - 3, y - 3, x + size - 3, y - 2), 5)
                for j in range(1, size - 2, 3):
                    d.line((x + j, y + 2, x + j, y + 3), 5)
                x += size
        for j in range(42):
            x = rng.randint(center - radius + 8, center + radius - 8)
            y = 21 + rng.randrange(5)
            d.ellipse((x - 5, y - 2, x + 5, y + 4), rng.choice([4, 5, 6]))
            d.line((x - 3, y - 2, x + 2, y - 2), 8)
        d.line((center - radius + 5, 28, center + radius - 6, 28), 13)
        d.line((center - radius + 22, 29, center + radius - 22, 29), 10)
    for x in (317, 765, 1141):
        # Breakwater with a banded harbour light, lantern room and rail.
        d.polygon([(x - 22, 27), (x - 8, 22), (x + 5, 20), (x + 25, 28)], 4)
        for i in range(13):
            u = x + rng.randrange(-12, 14)
            y = rng.randrange(24, 28)
            d.line((u, y, u + 3, y - 1), rng.choice([5, 6, 8]))
        d.polygon([(x - 3, 7), (x + 3, 7), (x + 5, 24), (x - 5, 24)], 4)
        for i in range(17):
            w = 2 + i // 7
            band = i // 4 % 2
            d.line((x - w, i + 7, x + w - 1, i + 7), 14 if band else 9)
            d.line((x + 1, i + 7, x + w - 1, i + 7), 5 if band else 3)
            if i in (2, 10, 15):
                d.point((x - 1, i + 7), 4)
        d.rectangle((x - 3, 3, x + 3, 7), 15)
        d.rectangle((x - 2, 4, x + 1, 5), 8)
        d.point((x - 1, 4), 9)
        d.line((x - 4, 7, x + 4, 7), 15)
        d.polygon([(x - 4, 3), (x, 0), (x + 4, 3)], 14)
        d.line((x - 15, 28, x + 8, 28), 9)
    # Marina with rigging, pennants and pilings.
    for x in (460, 805, 1008, 1217):
        for j in range(0, 72, 6):
            d.line((x + j, 23, x + j, 29), 4)
            h = rng.randrange(6, 22)
            d.line((x + j, 24, x + j, h), 4)
            d.line((x + j + 1, h + 1, x + j + 1, 23), 9)
            d.line((x + j + 1, h, x + j + 3, h), 14)
        d.rectangle((x - 2, 23, x + 73, 26), 15)
        d.line((x, 23, x + 73, 23), 8)
        streaks(d, rng, (x, 27, x + 64, 32), 40, 7, [4, 10, 13])
    for x in (522, 569, 893, 1250):
        d.line((x, 25, x + 5, 4, x + 11, 25), 15, 2)
        d.line((x - 12, 10, x + 30, 1, x + 2, 12, x - 12, 10), 5)
        d.line((x - 12, 9, x + 30, 0), 7)
        d.rectangle((x, 6, x + 7, 11), 14)
        d.rectangle((x + 3, 7, x + 6, 9), 4)
        d.line((x + 24, 3, x + 24, 13), 4)
        d.rectangle((x + 20, 13, x + 28, 16), 6)
    for x in (580, 858):
        d.polygon([(x - 3, 19), (x + 64, 19), (x + 57, 25), (x + 4, 25)], 4)
        d.line((x + 3, 24, x + 58, 24), 14)
        d.rectangle((x + 4, 11, x + 13, 18), 9)
        d.rectangle((x + 6, 7, x + 10, 10), 14)
        d.line((x + 4, 13, x + 12, 13), 4)
        for j in range(4):
            for k in range(2):
                u, v = x + 15 + 10 * j, 15 - 4 * k
                d.rectangle((u, v, u + 8, v + 3), [7, 2, 14, 8][(k + j) % 4])
                d.line((u, v + 3, u + 8, v + 3), 5)
        d.line((x - 14, 26, x + 55, 26), 13)
    for x, y, h in [
        (221, 17, 11),
        (252, 24, 19),
        (290, 20, 9),
        (388, 30, 12),
        (665, 23, 17),
        (691, 18, 9),
        (965, 23, 14),
        (982, 20, 8),
        (1175, 19, 12),
        (1298, 23, 15),
    ]:
        d.line((x, y - h, x, y), 4)
        d.polygon([(x + 1, y - h), (x + 1, y - 2), (x + 1 + h // 2, y - 3)], 9)
        d.polygon([(x - 1, y - h + 4), (x - 1, y - 3), (x - 1 - h // 3, y - 3)], 8)
        d.line((x - 6, y - 1, x + 9, y - 1), 15)
        d.line((x - 4, y, x + 6, y), 14)
        d.line((x - 10, y + 1, x + 8, y + 1), 9)
        d.line((x - 3, y + 3, x + 5, y + 3), 13)
    for x, y in ((237, 5), (272, 8), (283, 4), (624, 5), (944, 7), (1191, 9)):
        gull(d, x, y, 4)
    # The lower water grades into the Pacific foreground strip.
    d.line((0, 30, W, 30), 11)
    d.line((0, 31, W, 31), 10)
    streaks(d, rng, (0, 29, W, 32), 150, 16, [12, 10, 11])
    return coast, inks


def valley(d, rng):
    # A tiled mission roof casts a deep violet shadow over the arcade.
    for x, y, w in [
        (251, 19, 45),
        (283, 21, 19),
        (452, 21, 26),
        (675, 16, 41),
        (712, 19, 30),
        (873, 15, 55),
        (934, 20, 18),
        (1098, 18, 36),
        (1220, 19, 54),
    ]:
        d.rectangle((x - 1, y, x + w, 29), 8)
        d.rectangle((x, y, x + w - 5, 28), 12)
        d.rectangle((x + w - 5, y, x + w - 1, 28), 10)
        d.line((x, y, x + w, y), 9)
        for j in range(x + 2, x + w - 7, 6):
            d.rectangle((j, 24, j + 3, 28), 10)
            d.rectangle((j, 24, j + 2, 28), 8)
            d.line((j + 1, 23, j + 1, 25), 8)
            d.point((j + 1, 27), 15)
            if y < 20:
                d.line((j + 1, y + 2, j + 1, y + 4), 8)
        for k in range(5):
            u = x - 2 + k
            d.line((u, y - 1 - k, x + w + 1 - k, y - 1 - k), 10 if k != 4 else 15)
            for j in range(u + 1, x + w - k, 3):
                d.point((j, y - 1 - k), 11)
        d.line((x - 2, 29, x + w + 2, 29), 9)
    for x in (276, 498, 700, 918, 1117, 1234):
        d.rectangle((x - 5, 10, x + 5, 27), 8)
        d.rectangle((x - 4, 10, x + 3, 27), 12)
        d.rectangle((x + 2, 10, x + 4, 27), 10)
        d.ellipse((x - 4, 5, x + 4, 12), 10)
        d.arc((x - 4, 5, x + 4, 12), 170, 300, 15)
        for y in (11, 20):
            d.line((x - 6, y, x + 6, y), 9)
            d.line((x - 5, y - 1, x + 4, y - 1), 15)
            d.rectangle((x - 2, y + 3, x, y + 7), 8)
            d.point((x - 1, y + 2), 8)
            d.point((x - 1, y + 6), 15)
        d.line((x, 1, x, 5), 8)
        d.line((x - 2, 3, x + 2, 3), 8)
    for x in range(10, W, 6):
        if rng.randrange(6) == 0:
            for u in range(x, x + 13, 5):
                h = rng.randint(7, 18)
                d.ellipse((u - 2, 30 - h, u + 2, 30), 8)
                d.line((u - 1, 32 - h, u - 1, 27), 14)
                d.line((u - 1, 33 - h, u - 1, 35 - h), 13)
        else:
            y = rng.randint(28, 31)
            d.ellipse((x - 4, y - 1, x + 3, y + 2), 14)
            d.line((x - 3, y - 1, x + 1, y - 1), 13)
            d.point((x - 2, y - 1), 15)


def sierra(d, rng):
    # Backlit ridges, a rift of house lights and the high observatory.
    for x in range(W):
        ridge = round(6 + 3 * sin(x * 0.043) + 2 * sin(x * 0.103) + rng.random() * 2)
        d.line((x, ridge, x, 25), 5)
        d.line((x, ridge, x, ridge + 1), 4)
    for x, h in (
        (177, 14),
        (237, 19),
        (263, 23),
        (291, 15),
        (373, 21),
        (462, 18),
        (492, 23),
        (516, 18),
        (604, 16),
        (656, 22),
        (805, 16),
        (846, 22),
        (874, 19),
        (1000, 23),
        (1044, 17),
        (1178, 21),
        (1201, 16),
        (1244, 22),
        (1298, 19),
    ):
        for i in range(-42, 43):
            top = int(23 - h + abs(i) * 0.52 + sin(i * 0.5) * 1.5 + rng.random() * 2)
            if top >= 23:
                continue
            u = i + x
            d.line((u, top, u, 24), 6 if i < 0 else 7)
            if i < 2 or (i // 4) % 3 == 0:
                d.line((u, top, u, top + 3), 4 if i < 0 else 5)
                z = rng.randint(1, 4)
                d.line((u, top, u - z, top + z), 14)
            if top < 14:
                d.point((u, top), 3 if i < 1 else 4)
                if i < 2:
                    d.line((u, top + 1, u - 2, top + 3), 2)
    d.rectangle((0, 23, W, 31), 9)
    for x in range(0, W, 4):
        y = rng.randrange(17, 24)
        d.rectangle((x, y, x + 4, 29), 8)
        d.line((x, y, x + 4, y), 10)
        for i in range(y + 2, 29, 3):
            for j in (x + 1, x + 3):
                d.point((j, i), rng.choice([11, 12, 13, 13, 12, 14, 10]))
    for x in (246, 393, 608, 669, 895, 1052, 1250):
        d.line((x - 3, 23, x, 3, x + 3, 23), 9)
        for y in (11, 15, 19):
            d.line((x - 3, y, x + 3, y), 8)
        d.line((x, 2, x, 20), 8)
        d.line((x - 1, 3, x + 1, 3), 12)
        d.point((x, 3), 13)
    for x in (310, 477, 751, 987, 1160):
        d.ellipse((x - 10, 8, x + 10, 28), 6)
        d.arc((x - 10, 8, x + 10, 28), 185, 288, 3, width=2)
        d.arc((x - 8, 9, x + 8, 28), 185, 270, 14, width=3)
        d.line((x + 1, 9, x - 2, 18), 9, 3)
        d.rectangle((x - 11, 18, x + 11, 28), 8)
        d.line((x - 11, 18, x + 11, 18), 14)
        for u in range(x - 9, x + 10, 3):
            d.line((u, 21, u, 22), 13)
        d.point((x + 9, 15), 12)
    for x in range(0, W, 8):
        y = 30 - rng.randrange(1, 5)
        if rng.random() < 0.18:
            y -= 7
        d.polygon([(x - 5, 31), (x, y), (x + 4, 31)], 9)
        d.line((x, y, x - 2, y + 5), 6)


def camps(d, rng):
    # Power lines across the salt flats, race transporters and bivouacs.
    for x in (201, 436, 695, 1116):
        for i in range(3):
            u = x + i * 44
            d.line((u - 3, 30, u, 8, u + 3, 30), 8)
            for y in (11, 15):
                d.line((u - 4, y, u + 4, y), 8)
                if i < 2:
                    d.line([(u + t, y + round(4 * sin(t * pi / 44))) for t in range(45)], 9)
        d.line((x - 7, 30, x + 92, 30), 9)
    for x in (273, 482, 586, 769, 1075, 1211, 1296):
        d.rectangle((x, 20, x + 29, 28), 8)
        d.rectangle((x + 1, 20, x + 28, 26), 4)
        d.rectangle((x + 3, 22, x + 26, 24), 10)
        for i in range(3):
            d.line((x + 6 + i * 4, 25, x + 9 + i * 4, 21), 4, 2)
        d.rectangle((x + 30, 22, x + 37, 28), 9)
        d.rectangle((x + 32, 23, x + 36, 25), 8)
        d.line((x + 36, 26, x + 38, 26), 4)
        for j in (4, 9, 26, 34):
            d.ellipse((x + j - 2, 26, x + j + 2, 30), 8)
            d.point((x + j, 28), 6)
        for j in (48, 61):
            d.polygon([(x + j - 7, 25), (x + j, 19), (x + j + 7, 25)], 4)
            d.polygon([(x + j + 1, 20), (x + j + 8, 25), (x + j + 3, 25)], 7)
            d.rectangle((x + j - 5, 26, x + j + 5, 29), 8)
            d.line((x + j - 5, 26, x + j - 5, 29), 3)
            d.point((x + j, 28), 12)
        d.line((x + 42, 11, x + 42, 29), 8)
        d.polygon([(x + 43, 11), (x + 52, 13), (x + 43, 15)], 10)
    streaks(d, rng, (0, 30, W, 32), 160, 13, [9, 11, 13])


def shoulders(d, rng, stage):
    # Occluding clumps have a single cast shadow. Keep them small near the
    # vanishing point, with wedge-shaped cuts in the nearer scree.
    for i in range(520):
        x, y = rng.randrange(736), rng.randrange(3, 107)
        r = 1 + y // 14
        if stage == "valle":
            if i % 3:
                continue
            d.line((x, y, x + 2 * r, y), 8)
            d.line((x, y - r - 2, x, y), 3)
            d.line((x, y - r - 2, x, y - r), 7)
            for j in range(4):
                d.point((x + rng.randint(-r, r), y - rng.randint(0, r)), rng.choice([10, 12, 13]))
        elif i % 3 == 0:
            shade, root, rim = (1, 3, 8) if stage == "ojos" else (5, 12, 11)
            d.line((x - 2 * r, y, x + r * 3, y), shade)
            for j in range(7):
                u, v = x + rng.randint(-2 * r, 2 * r), y - rng.randint(1, 2 * r)
                d.line((x, y, u, v), root)
                d.point((u, v), rim)
        else:
            shade, side, lit, rim = (1, 3, 6, 8) if stage == "ojos" else (6, 5, 4, 2)
            d.line((x - r, y, x + 3 * r, y), shade)
            d.polygon([(x - 2 * r, y - 1), (x - r, y - r), (x, y - r - 1), (x + r, y)], side)
            d.line((x - 2 * r, y - 1, x - r, y - r, x, y - r - 1), lit)
            d.line((x - r, y - r, x, y - r - 1), rim)
    if stage == "ojos":
        for x in range(0, 736, 5):
            y = rng.randint(1, 8)
            d.polygon([(x - 4, y + 2), (x + 4, y), (x, 0)], 3)
            d.line((x - 3, y, x, y - 2), 6)


def scenery(bank):
    import numpy as np
    from tour_art import INKS, panorama, rgb

    bank.replace("coast", *harbor())
    for stage, skyline in (("valle", valley), ("ojos", sierra), ("felipe", camps)):
        rng = Random(812 + len(stage))
        for name, img, inks in zip(("sky", "coast", "ground"), panorama(stage), INKS[stage]):
            ids = np.zeros(img.shape[:2], dtype=np.uint8)
            for i, color in enumerate(rgb(inks), 1):
                ids[(img == color).all(axis=-1)] = i
            canvas = Image.fromarray(ids)
            d = ImageDraw.Draw(canvas)
            if name == "sky":
                if stage == "felipe":
                    for x, y in ((280, 34), (293, 30), (305, 32), (466, 36)):
                        gull(d, x, y, 1)
                if stage == "ojos":
                    for x, y in ((311, 32), (387, 17), (474, 27), (266, 37)):
                        d.line((x - 2, y, x + 2, y), 7)
                        d.line((x, y - 2, x, y + 2), 8)
                        d.point((x, y), 15)
            if name == "coast":
                skyline(d, rng)
            if name == "ground":
                shoulders(d, rng, stage)
            bank.replace(stage + "_" + name, canvas, inks)
