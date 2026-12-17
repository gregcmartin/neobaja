"""Original, deterministic pixel scenery for the three inland tour stages.

The three backdrop strips are authored together on a common pixel grid. Each
has a 15-ink budget. Moving objects use separate hard-masked sprite sheets.
"""
from __future__ import annotations

import math
import random

import numpy as np

# A, B and C are independent sky, skyline, and terrain ramps. The colours
# at both sides of each join overlap deliberately.
INKS = {
    "valle": (
        "3d306e 653b87 934582 c84a77 f36a66 fa8c62 ffb85b ffe27f fff7b0 a43965 ff9a6a ffce69 78406b e77960 ffe070",
        "ffb85b ffe27f fff7b0 d86760 aa4862 7a4163 532f53 42223e 622934 aa4331 ea7840 ffe084 808138 484829 ffa557",
        "301c33 472131 6a352f 96472c ad6331 d0823b f8b550 313629 48552b 718131 b1a638 e2c84d ffdf83 853b41 592638"),
    "ojos": (
        "090c2d 101345 141e5e 222b76 2e4999 3564ac 5096cb 80d9ee d7fcff 8797d7 1c2155 2c367c 4765ab 6bbbe1 ffffff",
        "3564ac 5096cb 80d9ee 3b5894 2e3978 172652 0c1439 131534 0d1025 2d2562 56356c fe9050 ffe097 375788 d7fcff",
        "080921 0f1127 111735 17214c 1d2c62 253d76 305187 437099 688fbd 152943 1b4462 295777 916489 fbb350 fff1a3"),
    "felipe": (
        "05449e 005fc4 0077d5 168fe5 31abef 5bc9f5 9ce9ff ddfdff fffbd5 459cdb 8aceed b4e8f0 ffffff 72d3fa 268cd1",
        "5bc9f5 9ce9ff ddfdff fffbd5 eaccaa d29b80 b76d5e 713d4c 9c4a3b c55631 f07e36 ffa54e ffd779 a06161 846089",
        "ffc260 ffd77c fff1a0 eca14a c46c32 9d4934 723536 562737 632e24 c48534 8d7136 62582a 303824 e08b39 ffab4e"),
}
NAMES = tuple(INKS)


def rgb(inks):
    return np.array([tuple(bytes.fromhex(code)) + (255,) for code in inks.split()], np.int32)


class Canvas:
    """Integer indexed surface with clipped horizontal spans."""
    def __init__(self, width, height):
        self.p = np.zeros((height, width), dtype=np.uint8)
        self.w, self.h = width, height

    def rect(self, x, y, w, h, ink):
        if x < self.w and y < self.h and x + w > 0 and y + h > 0:
            self.p[max(0,y):y+h, max(0,x):x+w] = ink

    def line(self, x0, y0, x1, y1, ink, width=1):
        n = max(1, abs(x1-x0), abs(y1-y0))
        for t in range(n+1):
            self.rect(x0 + (x1-x0)*t//n, y0 + (y1-y0)*t//n, width, 1, ink)

    def oval(self, x, y, rx, ry, ink):
        for j in range(-ry, ry+1):
            r = round(rx * math.sqrt(max(0, 1 - (j/(ry+.3))**2)))
            self.rect(x-r, y+j, r*2+1, 1, ink)


PANORAMA_WIDTH = 1344


def panorama(name, width=PANORAMA_WIDTH):
    ident = NAMES.index(name)
    rng = random.Random(910 + ident)
    noise = np.random.default_rng(411 + ident)
    c = Canvas(width, 224)
    valley, night, desert = (name == n for n in NAMES)
    # Sky, sparse stipple along colour changes, long banks of rim-lit clouds.
    for y in range(48):
        k = min(6, y // 7)
        c.p[y] = k
        if y % 7 == 6:
            c.p[y, y%2::2] = min(6, k+1)
    if night:
        for _ in range(330):
            x, y = rng.randrange(width), rng.randrange(44)
            c.rect(x,y,1,1,rng.choice([5,6,8,9]))
            if rng.random() < .06:
                c.rect(x-1,y,3,1,7)
                c.rect(x,y-1,1,3,8)
    if not desert:
        sx, sy, radius = (435,32,13) if valley else (430,33,12)
        for j in range(-radius-6,radius+7):
            for i in range(-radius-6,radius+7):
                r = math.hypot(i,j)
                if r < radius+6 and (i+j)%2 == 0:
                    c.rect(sx+i,sy+j,1,1,6)
                if r <= radius+2:
                    c.rect(sx+i,sy+j,1,1,7)
                if r <= radius:
                    c.rect(sx+i,sy+j,1,1,8 if night or j < 2 else 7)
        if night:
            for x,y,r in [(7,-5,4),(4,-2,2),(-7,6,3),(-4,10,2),(-6,-8,1)]:
                c.oval(sx+x, sy+y, r, r-1,7)
    for _ in range(36 if desert else 28):
        x = rng.randrange(width)
        y = rng.randrange(11,47)
        if not desert and 375 < x < 481 and y < 37:
            continue
        w = rng.randrange(13,56)
        shadow, body, rim = (9,13,10) if valley else (10,11,12) if night else (10,11,12)
        c.rect(x-w, y, 2*w, 1, body)
        for j in range(6):
            u = x+rng.randrange(-w//2,w//2+1)
            r = rng.randrange(4, w//2+2)
            h = rng.randrange(2,9) if desert else rng.randrange(1,4)
            c.oval(u,y-h//2,r,h,rim if desert else shadow)
            c.oval(u+3,y,r,h//2,body)
        c.rect(x-w//2,y+1,w,1,rim)
        c.rect(x+w//2+5,y+2,w//3,1,rim)

    # Serrated rock contours. Stepped highlight facets run diagonally below
    # the ridge. Two scales of relief keep the skyline readable at 320px.
    c.p[48:80,:] = 1 if not valley else 0
    if valley:
        c.oval(435,32,13,13,8)
    xs = np.arange(width)
    def relief(scale):
        knots = np.arange(0,width+scale,scale)
        return np.interp(xs,knots,noise.uniform(-1,1,len(knots)))
    for z in range(3):
        y0 = (56,63,72)[z]
        ridge = y0 + (6+z*1.3)*relief(37) + 3.4*relief(11) + 1.7*relief(3) + relief(1)
        if not desert:
            ridge -= 5*np.cos((xs-245)/37)
        else:
            ridge += 2
        ridge = np.maximum(48, ridge.astype(int))
        for x,y in enumerate(ridge):
            y = int(y)
            dark, lit = ((4+z,3+z) if not desert else (13-z*2,5+z*2))
            if desert:
                dark, lit = [(5,4),(13,6),(8,10)][z]
            c.rect(x,y,1,80-y,dark)
            d = int(ridge[max(0,x-6)] - y)
            if d > 0:
                c.rect(x,y,1, min(80-y,d+rng.randrange(3)),lit)
                if d > 2:
                    c.rect(x,y+d+2,1,2,lit)
    if desert:
        # Sliced orange buttes, partly eroded spires and tilted strata.
        # Carved, asymmetrical cap rocks. The top ledge stays within the
        # skyline strip, independent of the much more distant clouds.
        for x,w,h in [(171,33,24),(222,53,27),(259,25,21),(284,36,17),
                      (430,25,13),(489,58,26),(522,19,28),(668,15,20),
                      (778,55,28),(837,21,19),(990,53,16),(1019,32,27),
                      (1056,21,16),(1098,28,23),(1153,61,21),(1276,83,23)]:
            for u in range(-w,w+1):
                f = (u+w)/(2*w)
                lip = .24 + .055*math.cos(x)
                strength = min(1, (1-f)*2, f*2.7)
                if f > lip and f < .70:
                    strength = max(strength, 1-.12*math.sin(f*11))
                if .54 < f < .58: strength *= .84
                top = max(48, 78-int(h*strength) + rng.choice([-1,0,0,0,1]))
                for y in range(top,80):
                    g = u + (y-top)//3
                    col = (10 if f<lip else 9 if f<.39 else 8 if f<.62 else 7)
                    if y>71: col = 10 if f<.63 else 9
                    if y==top: col = 12
                    elif y<top+3: col = 11
                    elif (g//2 + x)%8<2 and y<71: col = min(11,col+2)
                    elif (y+x)%9==0 and rng.random()<.78: col=max(7,col-1)
                    elif rng.random()<.11: col=min(11,col+1)
                    c.rect(x+u,y,1,1,col)
        # A glint of the gulf and small islands on the final approach.
        for y,(left,right) in enumerate([(879,1042),(853,1058),(842,1072),(858,1063),
                                         (833,1089),(820,1108),(836,1085),(855,1070)],71):
            c.rect(left,y,right-left,1,0)
            for _ in range(17):
                c.rect(rng.randrange(left,right-15),y,rng.randrange(2,16),1,rng.choice([1,2]))
        for x,w,h in [(880,12,2),(982,16,4),(993,7,3),(1058,11,2)]:
            for u in range(-w,w+1):
                top = 73 - round(h*(1-abs(u)/w))
                c.rect(x+u,top,1,74-top,6 if u>0 else 5)
            c.rect(x-w,74,w*2,1,2)
        for x in (900,925,953,1030):
            c.rect(x,67,1,8,7)
            c.rect(x-3,75,8,1,7)
            for i in range(7):
                c.rect(x+1,67+i,1+i//2,1,3)
        c.rect(0,78,width,2,11)
        for _ in range(230):
            c.rect(rng.randrange(width),rng.randrange(77,80),rng.randrange(3,24),1,rng.choice([10,12]))
    elif valley:
        # Terracotta villa, bell tower and a double row of cypresses.
        c.rect(0,76,width,4,12)
        for _ in range(280):
            c.rect(rng.randrange(width),rng.randrange(70,80),rng.randrange(3,26),1,rng.choice([12,13,9]))
        for x in [183,222,237,246,307,314,328,419,432,482,495,524,620,630,640,650,660,702,745,783,852,950,973,990,1078,1090,1110,1158]:
            h = rng.randrange(9,22)
            c.oval(x,77-h//2,2,h//2,7)
            c.rect(x-2,77-h//2,1,h//2,13)
        for x,y,w,h in [(251,67,44,10),(272,58,9,18),(283,69,18,8),(452,69,25,8),(675,64,39,12),
                        (712,67,29,10),(873,63,54,14),(914,56,9,21),(934,68,17,9),(1098,66,35,10)]:
            c.rect(x-1,y-1,w+2,h+2,7)
            c.rect(x,y,w,h,11)
            c.rect(x+w*3//4,y,w//4,h,10)
            for u in range(3,w-1,6):
                c.rect(x+u,y+3,2,4,7)
            for j in range(5):
                c.rect(x-2+j,y-j,w+4-2*j,1,9 if j<4 else 10)
        # Wind pumps and farm silos behind the second sector.
        for x in (592,799,1051):
            c.line(x,60,x-4,78,7)
            c.line(x,60,x+4,78,7)
            c.rect(x-2,68,5,1,7)
            for i in range(8):
                t = i*math.pi/4
                c.line(x,59,x+round(8*math.sin(t)),59+round(8*math.cos(t)),7,2)
            c.rect(x-1,58,3,3,11)
    else:
        # Pools of amber window light across the valley floor.
        c.rect(0,74,width,6,7)
        for _ in range(430):
            x,y = rng.randrange(width),rng.randrange(70,80)
            c.rect(x,y,5,3,8)
            c.rect(x+1,y+1,2,1,rng.choice([11,12,13]))
        for x in range(0,width,7):
            h = rng.randrange(3,13)
            for i in range(h):
                c.rect(x-i//4,79-h+i,i//4*2+1,1,8)
        for x in (654,698,742,786,830,874):
            c.rect(x,61,2,16,8)
            c.rect(x,59,2,2,12)
            for j in range(44):
                c.rect(x+j,62+int(math.sin(j/44*math.pi)*5),1,1,8)
        for x in (531,596,935,967,1058,1072,1123):
            c.rect(x,65,19,12,8)
            c.rect(x-1,63,21,3,6)
            for k in range(4):
                c.rect(x+3+k*4,69,2,3,12 if k%2 else 11)
        for x in [268,288,459,526,608,950,957,1003,1109]:
            c.rect(x,58,1,19,8)
            c.rect(x-3,62,7,1,8)
            c.rect(x,57,1,2,11)

    # Only the shoulders show through this layer. Crop rows, scree and dune
    # edges are in perspective. No road or racer is painted into a backdrop.
    yy,xx = np.mgrid[:144,:width]
    dx = xx - 370
    r = noise.normal(0,1,dx.shape)
    if valley:
        field = (dx/(yy+12)*1.7 + .03*yy + .03*r) % 1
        ink = np.where(field < .23,5, np.where(field < .32,6,
                       np.where(field < .52,7,np.where(field < .79,8,9))))
        ink += ((r>1) & (field>.4)).astype(int)*2
    elif night:
        ink = 4.1 + r*.9 + np.sin(xx*.14+yy*.07)*.72 + np.cos(xx*.036-yy*.32)
        ink = ink.clip(0,7)
    else:
        ink = np.where((yy + 7*np.sin(xx*.026+yy*.14))%21<7, 3, 0)
        ink = np.where(r>1.28,1,ink)
        ink = np.where(r< -1.48,4,ink)
    c.p[80:] = ink.astype(int)
    if not valley:
        for _ in range(430):
            x,y = rng.randrange(width), rng.randrange(82,218)
            n = 1+(y-80)//23
            col = rng.choice([1,2,3]) if night else rng.choice([5,6,10,11])
            c.oval(x,y,n*2,n,col)
            c.rect(x-n,y-n,n+1,1,7 if night else 1)
            c.rect(x-2*n,y+n,5*n,1,0 if night else 4)
    return [rgb(pal)[c.p[a:b, :w]] for (a,b,w),pal in
            zip([(0,48,736),(48,80,width),(80,224,736)],INKS[name])]


PROPS = [
    ("vines", (80,48), 4.5), ("cypress", (32,96), 2.4),
    ("pine", (64,96), 5.2), ("beacon", (32,64), 1.9),
    ("yucca", (64,80), 3.7)
]
SIGNS = [("valle_sign", ("VALLE DE","GUADALUPE")), ("ojos_sign", ("OJOS","NEGROS")),
         ("felipe_sign", ("SAN","FELIPE"))]


def prop(name, size):
    w,h = size
    c = Canvas(w,h)
    rng = random.Random(222)
    if name == "vines":
        for x in [7,39,72]:
            c.rect(x-1,8,6,40,1)
            c.rect(x,9,3,38,2)
            c.rect(x,9,1,35,5)
        for y in [17,32]:
            c.rect(1,y,78,2,1)
            c.rect(1,y,78,1,4)
        for x in range(3,77,3):
            y = rng.randint(12,21)
            c.oval(x,y,4,9,7)
            c.oval(x,y-4,4,7,8)
            c.oval(x-1,y-8,3,3,9)
            c.rect(x-2,y-10,2,1,11)
        for x in [9,20,36,49,56,71]:
            y = rng.randint(18,25)
            c.oval(x,y,3,4,14)
            c.rect(x-2,y-2,2,2,13)
    elif name == "cypress":
        c.rect(12,62,7,34,1)
        c.rect(13,63,2,32,4)
        for y in range(4,83):
            r = int(2+10*math.sin(y*.032)**1.4)+rng.randrange(3)
            c.rect(16-r,y,r*2,1,7)
            c.rect(17-r,y,r,1,8)
            c.rect(18-r,y,rng.randint(1,5),1,rng.choice([9,10]))
    elif name == "pine":
        c.rect(29,53,7,43,1)
        c.rect(30,69,2,26,6)
        # Staggered boughs with moonlit needles and dark undersides.
        for k in range(15,-1,-1):
            y = 4 + k*4
            for side in [-1,1]:
                reach = int((.95+rng.random()*.21)*(3+1.59*k))
                for j in range(reach):
                    x = 31 + side*j
                    v = y+int(math.sqrt(j)*2.3) + rng.randrange(-2,3)
                    c.rect(x,v,2,rng.randrange(4,11),1)
                    c.rect(x,v-3,2,rng.randrange(4,8),3)
                    c.rect(x,v-4,1,3,5 if side<0 else 4)
                    if rng.random()<.53: c.rect(x,v-5,1,2,8 if side<0 else 6)
        c.rect(31,1,2,5,6)
    elif name == "beacon":
        c.rect(12,11,8,52,1)
        c.rect(13,11,2,51,8)
        c.rect(18,11,1,51,5)
        for y in [27,39,51]:
            c.rect(13,y,6,5,13)
        for radius,ink in [(12,12),(9,13),(6,14)]:
            c.oval(16,13,radius,radius,ink)
        c.rect(5,19,22,4,1)
        c.rect(7,6,18,2,1)
        c.rect(4,11,24,2,1)
    else:
        c.rect(24,36,13,44,7)
        for y in range(38,78,3):
            c.rect(24,y,rng.randrange(4,11),2,5)
            c.rect(25,y,rng.randrange(2,7),1,9)
            c.rect(23+rng.randrange(3),y,2,1,4)
        for i in range(92):
            a = rng.uniform(-2.15,2.15)
            b = rng.randrange(16,35)
            x,y = int(31+math.sin(a)*b),int(36-math.cos(a)*b)
            c.line(30,43,x,y,12,3)
            c.line(31,40,x,y,10,2)
            c.line(32,37,x,y,1 if i%5==0 else 9)
    art = rgb(INKS["valle" if name in ("vines","cypress") else "felipe" if name=="yucca" else "ojos"][2])[c.p]
    art[c.p == 0] = 0
    return art
