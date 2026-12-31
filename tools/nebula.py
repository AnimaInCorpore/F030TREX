"""The nebula behind the interceptor (make spaceship, spaceship_hires).

A young star cluster has blown a hollow into its cloud. Its light makes the thin gas in there
glow teal, the wall behind it rose and magenta, and the edges of the dust that are turned to it
gold. Farther out the gas only reflects: blue and violet.

Painted at 640 columns; 256 are its average, so both pages show the same picture. Stars are set
afterwards, for a star has to fill whole pixels. Lengths are in heights of the page, which is
4/3 wide. Nothing here needs more than Python itself."""

import math
import multiprocessing
import os
import random

FINE = 640
CLUSTER = .47, .43
BLUE_STAR = 1.13, .21


def gradients(seed):
    r = random.Random(seed)
    order = list(range(256))
    r.shuffle(order)
    angles = [math.tau * (i + r.random()) / 256 for i in range(256)]
    return order + order, [math.cos(a) for a in angles], [math.sin(a) for a in angles]


ORDER, GX, GY = gradients(77)


def noise(x, y):
    """Gradient noise, about -.7 to .7."""
    i, j = math.floor(x), math.floor(y)
    x -= i
    y -= j
    i &= 255
    a, b = ORDER[i] + (j & 255), ORDER[i + 1] + (j & 255)
    a, c, b, d = ORDER[a & 255], ORDER[a + 1 & 255], ORDER[b & 255], ORDER[b + 1 & 255]
    u, v = x * x * x * (x * (6 * x - 15) + 10), y * y * y * (y * (6 * y - 15) + 10)
    p = GX[a] * x + GY[a] * y
    p += u * (GX[b] * (x - 1) + GY[b] * y - p)
    q = GX[c] * x + GY[c] * (y - 1)
    q += u * (GX[d] * (x - 1) + GY[d] * (y - 1) - q)
    return p + v * (q - p)


def cloud(x, y, octaves, keep=.52):
    """Soft gas, about -1 to 1."""
    total, size = 0, 1
    for _ in range(octaves):
        total += size * noise(x, y)
        x, y, size = 1.6 * x + 1.2 * y + 3.7, 1.6 * y - 1.2 * x + 91.3, size * keep
    return 1.35 * total


def threads(x, y, octaves):
    """Thin bright filaments, 0 to 1."""
    total, size, last, whole = 0, 1, 1, 0
    for _ in range(octaves):
        ridge = 1 - abs(2.1 * noise(x, y))
        ridge = ridge * ridge if ridge > 0 else 0
        total += size * ridge * last
        whole += size
        last = min(1, 1.3 * ridge)
        x, y, size = 1.6 * x + 1.2 * y + 5.1, 1.6 * y - 1.2 * x + 88.7, size * .58
    return total / whole


def step(a, b, x):
    t = max(0, min(1, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def dust(x, y, octaves=5):
    """How much dark dust lies before the gas."""
    return step(-.05, .8, cloud(2.7 * x + 40, 2.7 * y + 40, octaves, .5) + .6 * step(.6, 1.05, y) - .16)


def gas(x, y):
    """The light at a place, 1 is bright."""
    wx, wy = cloud(1.9 * x + 10, 1.9 * y + 10, 4, .45), cloud(1.9 * x + 60, 1.9 * y + 25, 4, .45)
    px, py = x + .15 * wx, y + .15 * wy
    dx, dy = px - CLUSTER[0], py - CLUSTER[1]
    r = math.hypot(dx * .86, dy * 1.12)
    real = math.hypot(x - CLUSTER[0], y - CLUSTER[1])
    fine = threads(5 * px + 7, 5 * py + 7, 5)
    soft = .5 + .5 * cloud(3 * px + 20, 3 * py + 70, 5)
    veil = .5 + .5 * cloud(2.1 * px + 80, 2.1 * py + 30, 5)
    knots = .35 + 1.3 * step(.2, .85, soft)     # nothing glows evenly

    hollow = math.exp(-(r / .20) ** 2)
    wall = math.exp(-((r - .32) / .115) ** 2)
    halo = math.exp(-(r / .62) ** 2)
    teal = hollow * (.20 + .42 * knots + .45 * fine) + .45 * wall * fine * step(.35, .8, veil)
    rose = wall * (.10 + .34 * knots + 1.25 * fine ** 1.3) + .10 * halo * knots
    violet = halo * (1 - hollow) * veil ** 2 * (.45 + .6 * fine)
    crimson = math.exp(-((x - 1.10) / .30) ** 2 - ((y - .80) / .20) ** 2) * (.12 * knots + 1.1 * fine) * step(.2, .75, veil)
    far = math.hypot(px - BLUE_STAR[0], py - BLUE_STAR[1])
    blue = (.8 * math.exp(-(far / .11) ** 2) + .42 * math.exp(-(far / .27) ** 2)) * (.12 + .55 * knots + .7 * fine) + .10 * veil * step(1.3, .1, x + y)

    # Dust takes the light away, most of the blue; its edges towards the cluster glow.
    d = dust(px, py)
    near = .035 / max(.05, real)
    lit = dust(px, py, 3) - dust(px - near * (px - CLUSTER[0]), py - near * (py - CLUSTER[1]), 3)
    gold = max(0, lit) * 2.6 * math.exp(-(real / .48) ** 2) * (.35 + 1.2 * fine) * (1 - .7 * d)
    out = []
    for c in range(3):
        v = (teal * (.03, .66, .66)[c] + rose * (1.0, .13, .42)[c] + violet * (.38, .14, .95)[c]
             + crimson * (.95, .13, .16)[c] + blue * (.08, .34, 1.05)[c])
        v *= math.exp(-d * (2.0, 2.6, 2.7)[c])
        out.append(v + gold * (1.0, .56, .18)[c] + (.006, .007, .022)[c])
    core = .55 * math.exp(-(real / .035) ** 2) + .22 * math.exp(-(real / .10) ** 2)
    return [v + core * c for v, c in zip(out, (.70, .95, 1.0))]


def row(job):
    y, height = job
    return [gas((x + .5) * 4 / 3 / FINE, (y + .5) / height) for x in range(FINE)]


def picture(width, height):
    """RGB565 of the whole page, row by row."""
    with multiprocessing.Pool(min(6, os.cpu_count() or 1)) as pool:
        light = pool.map(row, [(y, height) for y in range(height)], chunksize=8)
    if width != FINE:
        light = [average(line, width) for line in light]
    light = [[[255 * (1 - math.exp(-1.05 * v)) for v in p] for p in line] for line in light]
    stars(light, width, height)
    return dither(light, width)


def average(line, width):
    out, ratio = [], len(line) / width
    for i in range(width):
        a, b, total = i * ratio, (i + 1) * ratio, [0, 0, 0]
        for k in range(int(a), math.ceil(b)):
            share = min(b, k + 1) - max(a, k)
            total = [t + share * v for t, v in zip(total, line[k])]
        out.append([t / ratio for t in total])
    return out


def stars(light, width, height):
    """A star is as wide as a pixel of 256 columns; the bright ones have rays and a glow."""
    r = random.Random(5)
    wide = width // 256

    def add(x, y, colour, v, ray=False):    # x of 256; rays have no gaps between their steps
        i = int(x * width / 256)
        end = int((x + 1) * width / 256) if ray else i + wide
        if 0 <= y < height and 0 <= i and end <= width:
            for k in range(i, end):
                light[y][k] = [min(255, a + b * v) for a, b in zip(light[y][k], colour)]

    kinds = ((255, 240, 224), (205, 222, 255), (255, 214, 170), (255, 255, 255), (170, 200, 255), (255, 186, 196))
    for _ in range(520):
        add(r.uniform(0, 256), r.randrange(height), r.choice(kinds), .10 + .8 * r.random() ** 4)
    for _ in range(46):                     # the cluster
        a, d = r.uniform(0, math.tau), .10 * r.random() ** .8
        add((CLUSTER[0] + d * math.cos(a)) * 192, int((CLUSTER[1] + d * math.sin(a)) * height), kinds[r.choice((1, 3, 4))], .35 + .65 * r.random())
    big = [(BLUE_STAR[0] * 192, int(BLUE_STAR[1] * height), (190, 214, 255), 7), (CLUSTER[0] * 192, int(CLUSTER[1] * height), (235, 248, 255), 6)]
    big += [(r.uniform(4, 252), r.randrange(5, height - 5), r.choice(kinds), r.choice((2, 2, 3, 4))) for _ in range(18)]
    for x, y, colour, size in big:
        glow = 2.2 * size
        for j in range(-3 * size, 3 * size + 1):
            for i in range(int((x - 3 * size) * width / 256), int((x + 3 * size) * width / 256) + 1):
                if 0 <= y + j < height and 0 <= i < width:
                    d = math.hypot((i + .5) * 320 / width - (int(x) + .5) * 1.25, j)
                    v = (.30 if size > 4 else .16) * math.exp(-(d / glow) ** 2 * 2.5)
                    light[y + j][i] = [min(255, a + b * v) for a, b in zip(light[y + j][i], colour)]
        add(int(x), y, colour, 1, True)
        for k in range(1, size + 1):
            v = .9 * (1 - k / (size + 1)) ** 1.5
            for i, j in ((k, 0), (-k, 0), (0, k), (0, -k)):
                add(int(x) + i, y + j, colour, v, True)


def dither(light, width):
    """Error diffusion hides the steps of five and six bits; a little noise its patterns."""
    r = random.Random(9)
    out, below = [], [[0, 0, 0] for _ in range(width + 2)]
    for line in light:
        here, below, right = below, [[0, 0, 0] for _ in range(width + 2)], [0, 0, 0]
        for x, p in enumerate(line):
            word = 0
            for c, top in ((0, 31), (1, 63), (2, 31)):
                v = p[c] * top / 255 + here[x + 1][c] + right[c]
                n = max(0, min(top, int(v + .5 + .35 * (r.random() - .5))))
                e = max(-1, min(1, v - n))
                right[c] = e * 7 / 16
                below[x][c] += e * 3 / 16
                below[x + 1][c] += e * 5 / 16
                below[x + 2][c] += e / 16
                word = word << (6 if c == 1 else 5) | n
            out.append(word)
    return out
