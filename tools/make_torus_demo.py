#!/usr/bin/env python3
"""Tables of the torus demo (TREX/torus) and a model of its DSP program.

  make_torus_demo.py data DIR [NU NT [lava|blocks|ship|xwing [native|pairs [256|640]]]]   DIR/torus_data.bin, torus_data.i,
                                           torus.inc; 640 columns are for the ships
  make_torus_demo.py dsp LOD DIR           DIR/torus_dsp.bin, torus_dsp.i
  make_torus_demo.py test DIR STEP HATARI [OPTION...]    run DIR/check and DIR/bench,
                                           compare every STEP-th picture with the model
  make_torus_demo.py png DIR STEP OUT.png  the model's picture of a step

The DSP keeps four textures of 96x96 texels, 4 bits each, six to a word, and
sends the 68030 the code that draws them (OPTIMIZATION.md 3.23).  Nothing
here needs more than Python itself.
"""

import math
import multiprocessing
import os
import random
import struct
import subprocess
import sys
import time
import zlib

if __package__:
    from . import nebula, spaceship, xwing
else:
    import nebula
    import spaceship
    import xwing

NU, NT = 36, 20                 # faces along the ring and around the tube
PATCH_U, PATCH_T = 4, 2         # textures along and around
RING_R, TUBE_R = .162, .088     # their sum is .25, the reach of the DSP's numbers
TEX, COLOURS, LEVELS = 96, 14, 32
TEXTURES = 4
PHASES = 32                     # palettes of the lava, one after the other
SETS = ("lava", "blocks", "ship", "xwing")
SHIPS = {"ship": spaceship, "xwing": xwing}     # one mesh each, on a flight
STREAMS = ("native", "pairs")
# Byte offsets in draw_pairs. The common ends of the loops are 128 bytes
# apart modulo the 68030's 256-byte instruction cache.
PAIR_ODD, PAIR_PAL, PAIR_BASE = 384, 768, 772
W, H = 256, 240
NEAR, ZOFF = .4, .7             # full size is at ZOFF; the ship comes nearer, see display()
TORUS_ZOFF = ZOFF
KY = .357                       # rows: X/Z*NEAR*KY*2^23 in 1/4096 of a pixel
KX = KY * .8                    # 256 columns on a 4:3 screen, sent in 1/512
LIGHT = (-.42, -.58, -.70)      # to the light: left, up, to the viewer
LEVEL_SPAN, LEVEL_MIN = 23, 8
UV, UV0 = 160, 64               # u and v are in 1/65536 of 160 texels, from 64 on
INSET = 102                     # a quarter of a texel, keeps rounding inside a texture
MAX_COUNT = 78                  # pixels of a span
FAR = 61                        # rows, as in torus_dsp.asm
INV_BITS, X_SHIFT = 4, 1        # 1/16 of a pixel in the table of widths; TD_FLIGHT's x in 1/512 >> 1
REACH = 0                       # hi-res: rows that a 16-bit pixel index covers
XHEAD, XTEX, XSV = 0x200, 0x1800, 0x3000        # X addresses, as in torus_dsp.asm
YBASE = 0x0C00
RECORD = 12                     # words of a face; a ship's have no palette, but the tile's size, see display()
BALLS = 32                      # on the ring, for the outline that torus.s makes
STEP_ANGLES = (7, 5, 3)         # of 1024, a step of the benchmark
M24 = (1 << 24) - 1


def display(width, name):
    """640 columns for the ships: 2.5 to one of the usual 256, the same rows."""
    global W, NEAR, ZOFF, KX, KY, MAX_COUNT, PAIR_ODD, PAIR_PAL, PAIR_BASE, INV_BITS, X_SHIFT, REACH, RECORD
    if name in SHIPS and ZOFF == TORUS_ZOFF:
        # Their radius is .25, and all of it lies beyond NEAR. The same lens as for the torus.
        KX, KY = (k * NEAR / .15 for k in (KX, KY))
        NEAR, ZOFF = .15, .4
        RECORD = 15 if name == "xwing" else 13      # and an offset to the depth, U of the last corner
    if width == 640 != W:
        W, KX, INV_BITS, X_SHIFT = 640, KX * 2.5, 3, 3
        MAX_COUNT, PAIR_ODD, PAIR_PAL = (168, 640, 1168) if name == "xwing" else (144, 640, 1104)
        PAIR_BASE = PAIR_PAL + 4
        REACH = 65536 // W
    elif width != W:
        raise SystemExit("256 or 640 columns")


def first_bucket():
    """The DSP sorts by depth in 1/1024. Its HEADS = 544 buckets hold a radius of .25."""
    return int(ZOFF * 1024) - 268


def spin_scale():
    """The timed spin stays where the torus turns, whatever full size is."""
    return round(1024 * ZOFF / TORUS_ZOFF)


def base_row(middle):
    """Where the DSP puts the first of the REACH rows, for a face or a ship around that row."""
    return max(0, min(H - REACH, middle - REACH // 2))


def s24(v):
    v &= M24
    return v - (1 << 24) if v >> 23 else v


def frac(v):
    return max(-(1 << 23), min((1 << 23) - 1, round(v * (1 << 23))))


# ---- textures ---------------------------------------------------------------
def noise(seed, sx, sy):
    """Smooth noise of 96x96, wrapped, in cells of sx by sy texels."""
    r = random.Random(seed)
    gx, gy = TEX // sx, TEX // sy
    g = [[r.random() for _ in range(gx)] for _ in range(gy)]
    out = []
    for y in range(TEX):
        fy = y / sy
        y0, ty = int(fy) % gy, fy % 1
        ty = ty * ty * (3 - 2 * ty)
        row = []
        for x in range(TEX):
            fx = x / sx
            x0, tx = int(fx) % gx, fx % 1
            tx = tx * tx * (3 - 2 * tx)
            a = g[y0][x0] * (1 - tx) + g[y0][(x0 + 1) % gx] * tx
            b = g[(y0 + 1) % gy][x0] * (1 - tx) + g[(y0 + 1) % gy][(x0 + 1) % gx] * tx
            row.append(a * (1 - ty) + b * ty - .5)
        out.append(row)
    return out


FONT = {"0": "01110100011001110101110011000101110", "3": "11110000010000101110000010000111110",
        "D": "11110100011000110001100011000111110", "S": "01111100001000001110000010000111110",
        "P": "11110100011000111110100001000010000", "1": "00100011000010000100001000010001110",
        "2": "01110100010000100010001000100011111", "4": "00010001100101010010111110001000010",
        "5": "11111100001111000001000011000101110", "6": "01110100001000011110100011000101110",
        "7": "11111000010001000100010000100001000", "8": "01110100011000101110100011000101110",
        "9": "01110100011000101111000010000101110", ".": "00000000000000000000000000110001100",
        " ": "0" * 35}


def lettering(text, scale, x, y):
    n = len(text) * 6 - 1
    x, y = x - (TEX - n * scale) // 2, y - (TEX - 7 * scale) // 2
    if x < 0 or y < 0:
        return False
    x, y = x // scale, y // scale
    return y < 7 and x < n and x % 6 < 5 and FONT[text[x // 6]][y * 5 + x % 6] == "1"


def blocks():
    """Bricks, planks, a steel plate and tiles, each with colours of its own."""
    fine, mid, grain = noise(1, 2, 2), noise(2, 12, 12), noise(3, 24, 2)
    tone = random.Random(4)
    tones = [[tone.uniform(-1, 1) for _ in range(16)] for _ in range(16)]
    out = []
    for kind in range(TEXTURES):
        t = []
        for y in range(TEX):
            for x in range(TEX):
                f, m = fine[y][x], mid[y][x]
                if kind == 0:                       # bricks
                    r = y // 12
                    bx = (x + r % 2 * 12) % TEX
                    lx, ly = bx % 24, y % 12
                    if lx < 2 or ly < 2:
                        c = [150 + 30 * f] * 3
                    else:
                        e = 26 if lx == 2 or ly == 2 else -34 if lx == 23 or ly == 11 else 0
                        k = 26 * tones[r][bx // 24] + 34 * f + 24 * m + e
                        c = [186 + k, 84 + .7 * k, 58 + .5 * k]
                elif kind == 1:                     # planks
                    p, ly = y // 16, y % 16
                    g = grain[y][(x + 31 * p) % TEX]
                    k = 60 * g + 18 * tones[p][9] + 12 * m
                    if ly == 0 or (x + 40 * p) % TEX == 0:
                        k = -95
                    elif ly == 1:
                        k += 30
                    if (x + 40 * p) % TEX in (4, 5, 91, 92) and ly in (4, 5, 11, 12):
                        k = -80
                    c = [184 + k, 128 + .8 * k, 70 + .5 * k]
                elif kind == 2:                     # steel plate, "DSP"
                    k = 16 * f + 34 * m
                    d = min(x, y, TEX - 1 - x, TEX - 1 - y)
                    if d < 2:
                        k += 60 if x + y < TEX else -70
                    for cx in (9, 47, 86):
                        for cy in (9, 86):
                            q = (x - cx) ** 2 + (y - cy) ** 2
                            if q < 12:
                                k += 60 - 14 * (x - cx + y - cy)
                    c = [118 + k, 134 + k, 152 + k]
                    if lettering("DSP", 4, x, y):
                        c = [236 + .3 * k, 188 + .3 * k, 40]
                else:                               # tiles, "030"
                    lx, ly = x % 24, y % 24
                    k = 22 * m + 14 * f + (34 if lx == 1 or ly == 1 else -40 if lx == 23 or ly == 23 else 0)
                    if lx == 0 or ly == 0:
                        c = [30, 40, 44]
                    elif (x // 24 + y // 24) % 2:
                        c = [44 + k, 130 + k, 124 + k]
                    else:
                        c = [206 + k, 212 + k, 190 + k]
                    if lettering("030", 4, x, y):
                        c = [180 + k, 36 + .4 * k, 44 + .4 * k]
                t.append(tuple(max(0, min(255, v)) for v in c))
        out.append(quantize(t))
    return out


# ---- lava ---------------------------------------------------------------------
# One picture of 384x96 texels for all four textures, without a seam: around the ring
# it repeats after 384 texels, and the other half of the tube has it moved by 192.
STRIP = TEX * TEXTURES
ROCK, GLOW, CORE = 5, 3, 6      # colours: rock by its slope, hot rims, lava by its phase


def field(seed, cell):
    """Smooth noise from -1 to 1 with that symmetry."""
    r = random.Random(seed)
    gx, gy = STRIP // cell, 2 * TEX // cell
    g = [[r.uniform(-1, 1) for _ in range(gx)] for _ in range(gy // 2)]
    g += [[row[(x + gx // 2) % gx] for x in range(gx)] for row in g]

    def at(x, y):
        x, y = x / cell, y / cell
        x0, y0 = math.floor(x), math.floor(y)
        tx, ty = x - x0, y - y0
        tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
        p, q = g[y0 % gy], g[(y0 + 1) % gy]
        a, b = x0 % gx, (x0 + 1) % gx
        return (p[a] * (1 - tx) + p[b] * tx) * (1 - ty) + (q[a] * (1 - tx) + q[b] * tx) * ty
    return at


def lava():
    """Plates of rock, and in the cracks between them lava that flows."""
    r = random.Random(11)
    size = 24
    seeds = [((x + r.uniform(.12, .88)) * size, (y + r.uniform(.12, .88)) * size)
             for y in range(TEX // size) for x in range(STRIP // size)]
    grid = {}
    for n, (x, y) in enumerate(seeds):
        for k in (-1, 0, 1):
            for m in (-1, 0, 1):
                px, py = x + 192 * k + 384 * m, y + 96 * k
                grid.setdefault((int(px // size), int(py // size)), []).append((px, py, n))
    bend_x, bend_y, wide, rough, fine = field(1, 12), field(2, 12), field(3, 48), field(4, 4), field(5, 2)
    swirl, tilt = field(6, 16), [(r.uniform(-1, 1), r.uniform(-1, 1)) for _ in seeds]

    def rim(x, y):
        """Distance to the nearest crack's middle, and the plate."""
        x, y = x + 3.5 * bend_x(x, y), y + 3.5 * bend_y(x, y)
        cx, cy = int(x // size), int(y // size)
        near = sorted(((px - x) ** 2 + (py - y) ** 2, px, py, n) for i in range(-2, 3) for j in range(-2, 3)
                      for px, py, n in grid.get((cx + i, cy + j), ()))
        _, ax, ay, plate = near[0]
        d = min(((bx - ax) * ((ax + bx) / 2 - x) + (by - ay) * ((ay + by) / 2 - y)) / math.hypot(bx - ax, by - ay)
                for _, bx, by, n in near[1:8])
        return d, plate, x - ax, y - ay

    out = [[0] * (TEX * TEX) for _ in range(TEXTURES)]
    for y in range(TEX):
        for x in range(STRIP):
            d, plate, dx, dy = rim(x, y)
            w = 1.8 + 1.3 * wide(x, y)
            edge = d - w + .5 * rough(x, y)
            if edge < 0:                        # eight waves around the ring
                c = ROCK + GLOW + int(CORE * (x / 48 + .55 * swirl(x, y) + .12 * edge)) % CORE
            elif edge < 1.1:
                c = ROCK + 2
            elif edge < 2.3:
                c = ROCK + 1
            elif edge < 3.4 + rough(x, y):
                c = ROCK
            else:                               # a plate falls off to its rims, light from above
                slope = -(dx * .7 + dy) / size * 2.2 + .55 * tilt[plate][0] + .5 * rough(x, y) + .45 * fine(x, y)
                if edge < 4.8:
                    slope += -1.1 if dx * .7 + dy > 0 else 1.1
                c = max(0, min(ROCK - 1, int(2.5 + 1.25 * slope)))
            out[x // TEX][y * TEX + x % TEX] = c
    return out


def heat(t):
    """Colour of glowing lava, t from 0 to 1."""
    stops = ((0, (70, 4, 0)), (.3, (176, 22, 0)), (.55, (240, 84, 4)), (.78, (255, 172, 28)), (1, (255, 246, 176)))
    for (a, p), (b, q) in zip(stops, stops[1:]):
        if t <= b:
            return [u + (v - u) * max(0, t - a) / (b - a) for u, v in zip(p, q)]
    return stops[-1][1]


def lava_colours(phase, level):
    """The rock is dark and polished; what glows does so without light."""
    lit = max(0, level - LEVEL_MIN) / LEVEL_SPAN
    beat = .5 + .5 * math.cos(2 * math.pi * phase / PHASES)
    out = []
    for i in range(ROCK):
        shine = lit ** 9 * (.35 + .65 * i / (ROCK - 1))
        base = [(16, 17, 26), (30, 32, 45), (48, 51, 68), (72, 77, 98), (108, 116, 142)][i]
        out.append([v * (.25 + 1.05 * lit) + s * shine for v, s in zip(base, (120, 150, 190))])
    out += [[v * (.75 + .25 * beat) + 14 * lit for v in c] for c in ((58, 10, 8), (122, 20, 4), (206, 58, 4))]
    for i in range(CORE):
        wave = .5 + .5 * math.cos(2 * math.pi * (i / CORE - phase / PHASES))
        out.append(heat(.42 + .58 * wave ** 1.6))
    return out


# ---- space --------------------------------------------------------------------
def space():
    """The torus's background, RGB565: a nebula across the screen, with filaments that glow like
    the lava, some cold gas beside it, and stars."""
    r = random.Random(30)

    def noise2(seed):
        g = [[random.Random(seed * 7919 + y * 257 + x).random() for x in range(64)] for y in range(64)]

        def at(x, y):
            x0, y0 = math.floor(x), math.floor(y)
            tx, ty = x - x0, y - y0
            tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
            p, q = g[y0 & 63], g[y0 + 1 & 63]
            a, b = x0 & 63, x0 + 1 & 63
            return (p[a] * (1 - tx) + p[b] * tx) * (1 - ty) + (q[a] * (1 - tx) + q[b] * tx) * ty
        return at

    layers = [noise2(k) for k in range(9)]

    def cloud(first, x, y, octaves):
        v, size, total = 0, 1, 0
        for k in range(octaves):
            v += size * layers[(first + k) % 9](x, y)
            total += size
            x, y, size = 2 * x + 5.3, 2 * y + 1.7, size * .55
        return v / total

    def filament(first, x, y):
        v, size, total = 0, 1, 0
        for k in range(4):
            v += size * (1 - abs(2 * layers[(first + k) % 9](x, y) - 1)) ** 3
            total += size
            x, y, size = 2 * x + 3.1, 2 * y + 7.9, size * .6
        return v / total

    light = []
    for y in range(H):
        for x in range(W):
            px, py = x * 1.25 / 62, y / 62          # 256 columns are 320 rows wide
            wx, wy = cloud(0, px + 9, py, 3) - .5, cloud(3, px, py + 9, 3) - .5
            qx, qy = px + 1.3 * wx, py + 1.3 * wy
            across = (px - 2.58) * .55 + (py - 1.94) * .835 + .9 * wx
            band = math.exp(-(across / .95) ** 2)
            gas = max(0, cloud(1, qx, qy, 5) - .30) * 1.7
            dust = max(0, cloud(5, qx * 1.6 + 20, qy * 1.6, 4) - .47) * 3.2
            thread = filament(2, qx * .9 + 4, qy * .9 + 4) ** 2.2
            warm = band * gas * max(0, 1 - dust)
            hot = band * thread * (.25 + gas) * max(0, 1 - .8 * dust)
            cold = math.exp(-((across + 1.25) / .8) ** 2) * max(0, cloud(6, qx + 30, qy + 12, 5) - .36) * 1.7
            light.append([4 + 118 * warm + 330 * hot + 10 * cold,
                          3 + 20 * warm + 118 * hot + 34 * cold,
                          9 + 26 * warm + 22 * hot + 92 * cold])

    def glow(x, y, c, v):
        if 0 <= x < W and 0 <= y < H:
            light[y * W + x] = [a + b * v for a, b in zip(light[y * W + x], c)]

    kinds = ((255, 236, 214), (214, 226, 255), (255, 206, 150), (255, 255, 255), (255, 170, 110))
    for n in range(430):
        x, y, c = r.randrange(W), r.randrange(H), r.choice(kinds)
        glow(x, y, c, .12 + .75 * r.random() ** 4)
        if n < 26:                              # bright ones, with rays
            v = .55 + .45 * r.random()
            glow(x, y, c, v)
            for d, k in ((1, .42), (2, .13)) if n < 9 else ((1, .2),):
                for i, j in ((d, 0), (-d, 0), (0, d), (0, -d)):
                    glow(x + i, y + j, c, v * k)
    out = []
    for i, c in enumerate(light):               # noise hides the steps of 5 and 6 bits
        n = r.random() + r.random() - 1
        q = [max(0, min(top, int(v / 255 * top + .5 + .5 * n))) for v, top in zip(c, (31, 63, 31))]
        out.append(q[0] << 11 | q[1] << 5 | q[2])
    return out


def quantize(pixels):
    """(colour numbers, 14 colours): k-means over the texture's own colours."""
    count = {}
    for p in pixels:
        q = tuple(int(v) >> 2 << 2 for v in p)
        count[q] = count.get(q, 0) + 1
    pts = list(count.items())
    dist = lambda a, b: sum((i - j) ** 2 for i, j in zip(a, b))
    c = [max(pts, key=lambda t: t[1])[0]]
    while len(c) < COLOURS:
        c.append(max(pts, key=lambda t: t[1] ** .5 * min(dist(t[0], q) for q in c))[0])
    for _ in range(12):
        s = [[0, 0, 0, 0] for _ in c]
        near = {}
        for p, n in pts:
            j = min(range(COLOURS), key=lambda i: dist(p, c[i]))
            near[p] = j
            for i in range(3):
                s[j][i] += p[i] * n
            s[j][3] += n
        c = [tuple(v / t[3] for v in t[:3]) if t[3] else q for t, q in zip(s, c)]
    order = sorted(range(COLOURS), key=lambda i: sum(c[i]))
    place = {j: i for i, j in enumerate(order)}
    return [place[near[tuple(int(v) >> 2 << 2 for v in p)]] for p in pixels], [c[i] for i in order]


# ---- tables -----------------------------------------------------------------
class Tables:
    def __init__(self, nu=NU, nt=NT, name=SETS[0], stream=STREAMS[0]):
        if stream not in STREAMS:
            raise SystemExit("TORUS_STREAM must be native or pairs")
        self.pairs = stream == "pairs"
        if nu % PATCH_U or nt % PATCH_T:
            raise SystemExit("faces along the ring: a multiple of %d, around the tube: of %d" % (PATCH_U, PATCH_T))
        self.nu, self.nt = nu, nt
        self.nv = self.nf = nu * nt
        most = min((0x3EA9 - XSV - 6 * H) // 3, (0x4000 - YBASE) // (3 + RECORD))
        if nu < 12 or nt < 8 or self.nf > most:
            raise SystemExit("at least 12 x 8 faces (a span is %d pixels at most), %d at most (the DSP's memory)" % (MAX_COUNT, most))
        self.set = SETS.index(name)
        self.offset = None
        self.ship = name in SHIPS
        if REACH and not self.ship:
            raise SystemExit("640 columns are for the ships")
        if self.ship:
            if not self.pairs or (nu, nt) != (NU, NT):
                raise SystemExit("use make spaceship or make xwing for the fixed pair meshes")
            self.model = SHIPS[name]
            vertices, panels = self.model.mesh()
            self.flight = spaceship.flight(vertices, ZOFF, NEAR * KY * 2048, NEAR * KX * 2048, W, H, 512 >> X_SHIFT)
            self.textures, panels = self.model.pack(panels, TEX, TEXTURES)
            self.phases, self.palette_of = 8, [0] * TEXTURES
        elif name == "lava":                      # one palette for all four
            self.textures, self.phases, self.palette_of = lava(), PHASES, [0] * TEXTURES
        else:
            self.textures, self.block_colours = zip(*blocks())
            self.phases, self.palette_of = 1, range(TEXTURES)
        self.pals = self.palettes()
        self.back = nebula.picture(W, H) if self.ship else space()
        if not self.ship:
            self.ball_tables = self.balls()
        self.sin = [round(math.sin(i * math.pi / 512) * 16384) for i in range(1024 + 256)]
        # texel column -> word of the row * 96 and the factor that brings the
        # texel down to bits 0..3; 2^23 is -1.0, so those texels lie negated
        self.colx = [c // 6 * TEX for c in range(TEX)]
        self.coly = [1 << 23 >> 4 * (c % 6) for c in range(TEX)]
        self.inv = [min(M24 >> 1, int((1 << 23) / max(1, (i + 1) / (1 << INV_BITS)))) for i in range(2048)]
        side, start = TEX * 65536 // UV - 2 * INSET, UV0 * 65536 // UV + 1 + INSET
        if self.ship:
            self.nv, self.nf = len(vertices), len(panels)
            assert XSV + 3*self.nv + 6*H <= 0x3EA9 and YBASE + 3*self.nv + RECORD*self.nf <= 0x4000

            def along(texel, texels):
                """Where a tile starts and its size. Inset each: the next tile may be unrelated."""
                first, size = start + texel * 65536 // UV, texels * 65536 // UV - 2 * INSET
                # Check both extremes of the same error range as picture().
                lo = ((first - INSET + 1) * UV >> 16) - UV0
                hi = ((first + size + INSET - 1) * UV >> 16) - UV0
                assert (lo, hi) == (texel, texel + texels - 1)
                return first, size

            self.base = [[frac(c / 1000) for c in v] for v in vertices]
            self.faces = []
            for v, n, t, i, j, wide, high, turn_u, turn_v, triangle in panels:
                (u0, du), (v0, dv) = along(i, wide), along(j, high)
                if turn_u:
                    u0, du = u0 + du, -du
                if turn_v:
                    v0, dv = v0 + dv, -dv
                # A triangle's last corner is its first one again, U as well.
                self.faces.append((v, [frac(c) for c in n], t, u0, v0, du, dv, u0 if triangle else u0 + du))
            if RECORD == 15:
                # A face's middle turns on a sphere of its own: how far may the depth move?
                reach = lambda v: 1024 * math.dist(self.base[v[0]], [-c for c in self.base[v[2]]]) / (1 << 24)
                self.offset = self.model.offsets([f[0] for f in self.faces],
                                                 [self.corners(*self.view(t, flight=True)[1:]) for t in range(0, spaceship.TICKS, 60)],
                                                 W, lambda v: min(60, int(266 - reach(v))))
            return
        self.base = []
        for i in range(nu):
            for j in range(nt):
                a, b = 2 * math.pi * i / nu, 2 * math.pi * j / nt
                q = RING_R + TUBE_R * math.cos(b)
                self.base.append((frac(q * math.cos(a)), frac(q * math.sin(a)), frac(TUBE_R * math.sin(b))))
        fu, ft = nu // PATCH_U, nt // PATCH_T
        self.du, self.dv = side // fu, side // ft
        self.faces = []
        for i in range(nu):
            for j in range(nt):
                v = lambda k, l: k % nu * nt + l % nt
                a, b = 2 * math.pi * (i + .5) / nu, 2 * math.pi * (j + .5) / nt
                n = (math.cos(b) * math.cos(a), math.cos(b) * math.sin(a), math.sin(b))
                t = (i // fu + 2 * (j // ft)) % TEXTURES
                # clockwise from outside, on a screen whose rows go down
                self.faces.append(([v(i, j), v(i, j + 1), v(i + 1, j + 1), v(i + 1, j)],
                                   [frac(c) for c in n], t,
                                   start + i % fu * self.du, start + (ft - 1 - j % ft) * self.dv, self.du, self.dv,
                                   start + (i % fu + 1) * self.du))

    def span_limit(self):
        """Maximum projected width of a face, in whole pixels: a bound for all views at the
        torus's distance, and for the ship what its flight shows, too."""
        # For a radius .25 mesh the largest horizontal scale is at the
        # nearest point (519.92 pixels/unit at 256 columns). Allow for fixed-point rounding.
        diameter = max(math.dist(self.base[a], self.base[b])
                       for v, *_ in self.faces for a in v for b in v) / (1 << 23)
        scale = NEAR * KX * 2048 / (TORUS_ZOFF - .25)
        width = math.ceil(scale * 1.02 * diameter) + 1
        for tick in range(0, spaceship.TICKS, 10) if self.ship else ():
            sv = self.corners(*self.view(tick, flight=True)[1:])
            for v, *_ in self.faces:
                a, b, c, d = (sv[i] for i in v)
                if (c[0] - a[0]) * (d[1] - b[1]) - (c[1] - a[1]) * (d[0] - b[0]) > 0:
                    xs = a[0], b[0], c[0], d[0]
                    width = max(width, math.ceil((max(xs) - min(xs)) / 512 * 1.02) + 1)
        if width > MAX_COUNT:
            raise ValueError("mesh exceeds the resident span loops")
        return width

    def texture_words(self, t):
        """Column of words after column of words, 96 rows each."""
        px = self.textures[t]
        out = []
        for word in range(TEX // 6):
            for y in range(TEX):
                w = 0
                for k in range(6):
                    c = px[y * TEX + word * 6 + k]
                    w |= (-c & 15 if k == 0 else c) << 4 * k
                out.append(w)
        return out

    def palettes(self):
        """For each phase, palette and light level 16 longs, each a colour twice."""
        out = []
        for phase in range(self.phases):
            for p in range(max(self.palette_of) + 1):
                for level in range(LEVELS):
                    if self.ship:
                        colours = self.model.colours(phase, level)
                    elif self.set:
                        colours = [[v * level / 25 for v in c] for c in self.block_colours[p]]
                    else:
                        colours = lava_colours(phase, level)
                    row = []
                    for c in colours:
                        r, g, b = (min(255, v) for v in c)
                        v = int(r / 255 * 31 + .5) << 11 | int(g / 255 * 63 + .5) << 5 | int(b / 255 * 31 + .5)
                        row.append(v << 16 | v)
                    out += row + [0] * (16 - len(row))
        return out

    def write(self, where):
        blob, names = bytearray(), []

        def add(name, fmt, values):
            while len(blob) & 3:
                blob.append(0)
            names.append((name, len(blob)))
            blob.extend(struct.pack(">%d%s" % (len(values), fmt), *values))

        word = lambda vs: [v & M24 for v in vs]
        add("TD_COLX", "L", self.colx)
        add("TD_COLY", "L", self.coly)
        add("TD_INV", "L", self.inv)
        if self.pairs:
            # SSI takes bits 23..8. First colour in the low nibble, second above it.
            add("TD_OPX", "L", [n << 12 for n in range(16)])
            add("TD_OPY", "L", [n << 8 for n in range(16)])
            # A six-byte move.w / move.l sequence for each full pair.
            add("TD_DISP", "L", [((MAX_COUNT // 2 - n // 2) * 6 + (n & 1) * PAIR_ODD) << 8
                                 for n in range(MAX_COUNT + 1)])
        else:
            add("TD_OPX", "L", [(0x2CC0 + n) << 8 for n in range(16)])  # move.l Rn,(a6)+
            add("TD_OPY", "L", [(0x3CC0 + n) << 8 for n in range(16)])  # move.w Rn,(a6)+
        add("TD_BASE", "L", word(c for v in self.base for c in v))
        rec = []
        for i, (v, n, t, u0, v0, du, dv, last_u) in enumerate(self.faces):
            rec += [0] + [XSV + c for c in v] + ([XHEAD + self.offset[i]] if self.offset else [])
            rec += n + [XTEX + t * TEX * TEX // 6 - UV0]
            rec += [u0, v0, du, dv, last_u][:4 + (self.offset is not None)] if self.ship else [self.palette_of[t] * LEVELS * 64, u0, v0]
        add("TD_FACES", "L", word(rec))
        add("TD_TEX", "L", [w for t in range(TEXTURES) for w in self.texture_words(t)])
        if self.pairs:
            # The first pixel is the high word on the 68030, including odd tails.
            add("TD_PAL", "L", [(self.pals[i + a] & 0xffff0000) | (self.pals[i + b] & 0xffff)
                                for i in range(0, len(self.pals), 16) for b in range(16) for a in range(16)])
        else:
            add("TD_PAL", "L", self.pals)
        add("TD_BACK", "H", self.back)
        add("TD_SIN", "h", self.sin)
        if self.ship:
            add("TD_FLIGHT", "H", [v & 65535 for record in self.flight for v in record])
        else:
            add("TD_BALL", "H", [v for pair in self.ball_tables[0] for v in pair])
            add("TD_WIDTH_AT", "H", self.ball_tables[1])
            add("TD_WIDTH", "H", self.ball_tables[2])
        add("TD_FONT", "B", [int(FONT[c][y * 5:y * 5 + 5], 2) << 3 for c in "0123456789. " for y in range(7)])
        while len(blob) & 3:
            blob.append(0)
        open(where + "/torus_data.bin", "wb").write(blob)
        numbers = [("NVERT", self.nv), ("NFACE", self.nf), ("RECORD", RECORD)]
        if not self.ship:
            numbers += [("TILE_U", self.du), ("TILE_V", self.dv)]
        numbers += [("PAIR_STREAM", int(self.pairs)), ("PAIR_ODD", PAIR_ODD), ("PAIR_PAL", PAIR_PAL),
                    ("PAIR_BASE", PAIR_BASE), ("WIDTH", W), ("HIRES", int(REACH > 0)), ("REACH", REACH), ("X_SHIFT", X_SHIFT),
                    ("HEAD0", first_bucket()), ("MOST", MAX_COUNT), ("SHIP", int(self.ship)), ("SPAN_LIMIT", self.span_limit())]
        assert frac(KX / 8) < 1 << 22 and KY < 1    # torus.s multiplies K_X by up to 1024
        q = lambda n, v: "%-15s equ\t%d\n" % (n, v)
        open(where + "/torus.inc", "w").write("; Written by tools/make_torus_demo.py\n" + "".join(
            q(*n) for n in numbers + [("FACES_U", self.nu), ("FACES_T", self.nt), ("K_Z", frac(ZOFF)), ("K_NEAR", frac(NEAR)), ("LEVEL_SPAN", LEVEL_SPAN),
                                      ("LEVEL_MIN", LEVEL_MIN),
                                      ("TEXTURE_SET", self.set)]))
        open(where + "/torus_data.i", "w").write(
            "; Written by tools/make_torus_demo.py\n" + "".join(q(*n) for n in names + numbers)
            + "".join(q(n, v & M24) for n, v in (("K_X", frac(KX / 8)), ("K_Y", frac(KY))))
            + "".join(q("LIGHT_" + a, round(v * 16384)) for a, v in zip("XYZ", self.light()))
            + "".join(q("STEP_%d" % i, v) for i, v in enumerate(STEP_ANGLES))
            + (q("SPIN_SCALE", spin_scale()) + q("FLIGHT_TICKS", spaceship.TICKS) + q("CHECK_TICKS", spaceship.CHECK_TICKS)
               if self.ship else q("BALLS", BALLS) + "".join(map(q, ("SHRINK", "GROW"), self.margins())))
            + q("PHASES", self.phases) + q("PHASE_BYTES", (max(self.palette_of) + 1) * LEVELS * (1024 if self.pairs else 64)))
        print("%d faces, %d bytes of tables; a texture is %d words" % (self.nf, len(blob), TEX * TEX // 6))

    @staticmethod
    def light():
        n = math.sqrt(sum(c * c for c in LIGHT))
        return [c / n for c in LIGHT]

    # ---- the two programs' arithmetic, bit for bit ----------------------------
    def matrix(self, angles):
        s = lambda a: self.sin[a & 1023]
        c = lambda a: self.sin[(a & 1023) + 256]
        mul = lambda p, q: [[sum(p[i][k] * q[k][j] for k in range(3)) >> 14 for j in range(3)] for i in range(3)]
        rz = lambda a: [[c(a), -s(a), 0], [s(a), c(a), 0], [0, 0, 16384]]
        rx = lambda a: [[16384, 0, 0], [0, c(a), -s(a)], [0, s(a), c(a)]]
        return mul(rz(angles[2]), mul(rx(angles[1]), rz(angles[0])))

    # ---- what torus.s restores of the background, with its arithmetic ----------
    def balls(self):
        """By depth: the ring's radius and a ball's on the screen, in 1/256 of a row; and
        half the width of a circle in 1/16 of a pixel, by radius and row in half rows."""
        ring, tube = RING_R * (1 + math.cos(math.pi / self.nu)) / 2, TUBE_R * (1 + math.cos(math.pi / self.nt)) / 2
        f, table = NEAR * KY * 2048, []
        for i in range(257):
            e = (i * 128 + 64 - 16384) / 16384
            z, far = ZOFF + ring * e, ring ** 2 + ZOFF ** 2 + 2 * ZOFF * ring * e
            q = f / (z * z - tube * tube) * 256
            table.append((int(q * ring * z), int(q * tube * math.sqrt(far - tube * tube))))
        at, width = [], []
        for r in range((max(b for a, b in table) >> 7) + 1):
            for odd in (0, 1):
                at.append(2 * len(width))
                width += [int(math.sqrt(r * r - d * d) / 2 * .8 * 16) for d in range(odd, r, 2)]
        return table, at, width

    def margins(self):
        """How far the faces are from a round torus, in rows -> SHRINK in 1/256, GROW."""
        ring, tube = (r * (1 - math.cos(math.pi / n)) * NEAR * KY * 2048 / ZOFF for r, n in ((RING_R, self.nu), (TUBE_R, self.nt)))
        return round((1.05 + ring + .65 * tube) * 256), math.ceil(2 + 1.3 * (ring + tube))

    def record(self, step, zoom):
        """For each row: left end, hole from, hole to, right end."""
        m = self.matrix([step * a for a in STEP_ANGLES])
        (table, at, width), (shrink, _), balls = self.ball_tables, self.margins(), []
        for i in range(0, 1024, 1024 // BALLS):
            x, y, z = ((r[0] * self.sin[i + 256] + r[1] * self.sin[i]) >> 14 for r in m)
            ring, ball = (v * zoom >> 8 for v in table[max(0, min(256, z + 16384 >> 7))])
            balls.append((((x * ring >> 14) * 13107 >> 14 >> 4) + W // 2 * 16, (y * ring >> 14) - 64 >> 7, ball - shrink >> 7))
        top, bottom = (f(range(BALLS), key=lambda i: balls[i][1]) for f in (min, max))
        rows = [[30000, -30000, 30000, -30000] for _ in range(H)]
        for side, i, last in ((0, top, bottom), (2, bottom, top)):
            while True:
                x, y, r = balls[i]
                odd = y & 1
                for k in range(r - odd + 1 >> 1):
                    w = width[at[2 * r + odd] // 2 + k]
                    for row in (rows[H // 2 + (y - odd) // 2 - k], rows[H // 2 + (y + odd) // 2 + k]):
                        row[side], row[side + 1] = min(row[side], x - w), max(row[side + 1], x + w)
                if i == last:
                    break
                i = (i + 1) % BALLS
        out = []
        for a, b, c, d in rows:
            start, stop, left, right = min(b, d), max(a, c), min(a, c) + 7 >> 4, max(b, d) + 8 >> 4
            hole = (start + 8 >> 4, stop + 7 >> 4) if stop < 30000 and start < stop else (1875, -1875)
            out.append((left, *hole, right))
        return out

    def restored(self, old, new):
        """The pieces of rows that get the background again."""
        grow, none, out = self.margins()[1], (1875, 1875, -1875, -1875), []
        for y, (left, start, stop, right) in enumerate(new):
            near = [old[k] if 0 <= k < H else none for k in ((y - grow, y + grow) + ((y,) if grow > 5 else ()))]
            first, end = min(a[0] for a in near) - grow, max(a[3] for a in near) + grow
            if first >= end:
                continue
            if left >= right:
                out.append((y, first, end))
                continue
            here = [(first, min(left, end)), (max(right, first), end)]
            if start < stop:
                p, q = max(a[1] for a in near) + grow, min(a[2] for a in near) - grow
                here += [(start, min(p, stop)), (max(q, start), stop)] if p < q else [(start, stop)]
            out += [(y, p, q) for p, q in here if p < q]
        return out

    def view(self, step, zoom=256, flight=False):
        """The step of the palettes, then what the DSP gets: matrix, scale, centre; the light."""
        if flight:
            *m, scale, cx, cy = self.flight[step % spaceship.TICKS]
            m = [m[i:i + 3] for i in (0, 3, 6)]
            step >>= 3
        else:
            scale, cx, cy = spin_scale() if self.ship else 1024, W * 256 >> X_SHIFT, H * 128
            m = self.matrix([step * a for a in STEP_ANGLES])
        q23 = lambda v: min(v << 9, M24 >> 1)
        light = [q23(sum(m[i][j] * round(l * 16384) for i, l in enumerate(self.light())) >> 14) for j in range(3)]
        # Depth shrinks with the distance as well: true perspective, not a zoomed picture.
        m = [[q23(v) for v in r] for r in m[:2]] + [[min(v * scale >> 1, M24 >> 1) for v in m[2]]]
        return step, m, max(64, zoom * scale >> 8), cx, cy, light

    def corners(self, m, zoom, cx, cy, _light):
        """x in 1/512, y in 1/4096 of a pixel, and the depth of each vertex."""
        kx, ky = frac(KX / 8) * zoom >> 10, frac(KY) * zoom >> 10
        sv = []
        for v in self.base:
            dot = lambda r, start: start * (1 << 24) + sum(2 * a * b for a, b in zip(r, v)) >> 24
            z = dot(m[2], frac(ZOFF))
            assert frac(NEAR) < z
            inv = div(frac(NEAR), z)
            at = lambda r, k, middle: middle * (1 << 24) + 2 * (2 * dot(r, 0) * inv >> 24) * k >> 24
            sv.append((at(m[0], kx, cx << X_SHIFT), at(m[1], ky, cy * 16), z))
        return sv

    def picture(self, step, zoom=256, cover=False, flight=False):
        step, *seen = self.view(step, zoom, flight)
        cy, light = seen[3:]
        sv = self.corners(*seen)
        heads = {}
        for n, (v, *_rest) in enumerate(self.faces):
            p = [sv[i] for i in v]
            if (p[2][0] - p[0][0]) * (p[3][1] - p[1][1]) - (p[2][1] - p[0][1]) * (p[3][0] - p[1][0]) <= 0:
                continue
            heads.setdefault(((p[0][2] + p[2][2] >> 1) >> 13) + (self.offset[n] if self.offset else 0), []).append(n)
        assert all(0 <= key - first_bucket() < 544 for key in heads)
        page = self.back[:]
        st = {"faces": 0, "spans": 0, "pixels": 0, "units": 2, "palettes": 0, "pairs": 0, "far": 0}
        if self.pairs:
            st["units"] += 1  # two-word end command
            st["tails"] = 0
            if self.ship:
                st["units"] += H * 2
        last, where = None, base_row(cy >> 8) if REACH else -9999
        if REACH:
            st["units"] += 2
            st["bases"] = 0
        pals = self.pals
        now = step % self.phases * (max(self.palette_of) + 1) * LEVELS * 16
        for key in sorted(heads, reverse=True):
            for n in reversed(heads[key]):
                st["faces"] += 1
                v, normal, t, u0, v0, size_u, size_v, last_u = self.faces[n]
                lit = min(M24 >> 1, max(0, sum(2 * a * b for a, b in zip(light, normal)) >> 24))
                level = (2 * lit * LEVEL_SPAN >> 24) + LEVEL_MIN
                px, t = self.textures[t], self.palette_of[t]
                u1, v1 = u0 + size_u, v0 + size_v
                low, high = min(v0, v1) - INSET, max(v0, v1) + INSET
                c = [(sv[i][0], sv[i][1], a, b) for i, a, b in zip(v, (u0, u0, u1, last_u), (v1, v0, v0, v1))]
                f = [p[1] + 2047 >> 12 for p in c]
                side = {0: {}, 1: {}}
                for k in range(4):
                    a, b = k, (k + 1) % 4
                    if f[a] == f[b]:
                        continue
                    right = f[b] > f[a]
                    if not right:
                        a, b = b, a
                    dy = c[b][1] - c[a][1]
                    rows = f[b] - f[a]
                    tt = (f[a] << 12) + 2048 - c[a][1]
                    if rows > 1:
                        dt = div(4096, dy)
                        tt = tt * dt >> 12
                    else:
                        tt, dt = div(tt, dy), 0
                    for r in range(f[a], f[b]):
                        side[right][r] = [(2 * tt * (c[b][i] - c[a][i]) >> 24) + c[a][i] for i in (0, 2, 3)]
                        tt += dt
                top, rows = min(f), max(f) - min(f)
                if (t, level) != last:
                    st["units"] += 2 if self.pairs else 4
                    st["palettes"] += 1
                    last = t, level
                if rows == 0:
                    continue
                if not self.pairs and (top + rows - where if top >= where else where - top) > FAR:
                    st["units"] += 3
                    st["far"] += 1
                    where = top
                if REACH and not 0 <= top - where <= REACH - rows:
                    st["units"] += 2
                    st["bases"] += 1
                    where = base_row(top + rows // 2)
                    assert 0 <= top - where <= REACH - rows
                for r in range(top, top + rows):
                    (xl, ul, vl), (xr, ur, vr) = side[0][r], side[1][r]
                    first, end = xl + 255 >> 9, xr + 255 >> 9
                    count = end - first
                    if count <= 0:
                        continue
                    assert count <= MAX_COUNT and 0 <= first and end <= W and 0 <= r < H
                    part = (first << 9) + 256 - xl << 14
                    inv = self.inv[xr - xl >> 9 - INV_BITS]
                    du, dv = 2 * (ur - ul) * inv >> 24, 2 * (vr - vl) * inv >> 24
                    u, w = (2 * part * du >> 24) + ul, (2 * part * dv >> 24) + vl
                    st["units"] += 2
                    here = r * W + first
                    if not self.pairs:
                        where = r
                    if self.pairs:
                        st["pairs"] += count // 2
                        st["tails"] += count & 1
                        st["units"] += (count + 1) // 2
                    if cover:                   # only where it is
                        page[here:here + count] = [None] * count
                        continue
                    held = None
                    for x in range(count):
                        assert min(u0, u1) - INSET < u < max(u0, u1) + INSET and low < w < high
                        col = px[((w * UV >> 16) - UV0) * TEX + (u * UV >> 16) - UV0]
                        page[here + x] = pals[now + (t * LEVELS + level) * 16 + col] & 65535
                        if not self.pairs and col == held:
                            st["pairs"] += 1
                            held = None
                        elif not self.pairs:
                            st["units"] += 1
                            held = col
                        u += du
                        w += dv
                    st["spans"] += 1
                    st["pixels"] += count
        return page, st


def div(a, d):
    """REP #24 / DIV of the DSP56001, for positive numbers a < d."""
    acc, carry = a << 24, 0
    for _ in range(24):
        minus = acc >= 0
        acc = (acc << 1) + carry + (-d << 24 if minus else d << 24)
        carry = int(acc >= 0)
    return s24(acc & M24)


def png(path, pixels, scale=3):
    rows = bytearray()
    for y in range(H * scale):
        rows.append(0)
        for x in range(320 * scale):
            p = pixels[y // scale * W + x * W // (320 * scale)]
            rows += bytes(((p >> 11) * 255 // 31, (p >> 5 & 63) * 255 // 63, (p & 31) * 255 // 31))
    chunk = lambda n, d: struct.pack(">I", len(d)) + n + d + struct.pack(">I", zlib.crc32(n + d))
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 320 * scale, H * scale, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))


def dsp(lod, where):
    """Dsp_ExecBoot's 512 words, the rest as Y memory (the same RAM)."""
    mem, space = {}, None
    for line in open(lod):
        if line.startswith("_"):
            f = line.split()
            space = f[0] == "_DATA" and f[1]
            a = space and int(f[2], 16)
            if space and space != "P":
                raise SystemExit("%s: only P memory can be loaded" % lod)
        elif space:
            for w in line.split():
                mem[a] = int(w, 16)
                a += 1
    top = max(mem)
    assert 0x200 <= top < YBASE
    inside = max(a for a in mem if a < 0x200)
    boot = b"".join(mem.get(i, 0).to_bytes(3, "big") for i in range(0x200))
    rest = [mem.get(i, 0) for i in range(0x200, top + 1)]
    open(where + "/torus_dsp.bin", "wb").write(boot + struct.pack(">%dL" % len(rest), *rest))
    open(where + "/torus_dsp.i", "w").write("; Written by tools/make_torus_demo.py\nDSP_REST\tequ\t%d\n" % len(rest))
    print("DSP program: P:$%x of $1ff on the chip, P:$%x of $%x" % (inside, top, YBASE - 1))


def sizes(where):
    found = dict(line.split("equ") for line in open(where + "/torus.inc") if "equ" in line)
    found = {k.strip(): int(v) for k, v in found.items()}
    name = SETS[found["TEXTURE_SET"]]
    display(found["WIDTH"], name)
    return found["FACES_U"], found["FACES_T"], name, STREAMS[found["PAIR_STREAM"]]


def trails(job):
    """One torus after another on the same page: pixels that would stay, copied, needed."""
    t, a, b = job
    old, new = ([p is None for p in t.picture(*s, cover=True)[0]] for s in (a, b))
    done, pieces = bytearray(W * H), t.restored(t.record(*a), t.record(*b))
    for y, p, q in pieces:
        assert 0 <= p < q <= W
        p, q = p & ~1, q + 1 & ~1
        done[y * W + p:y * W + q] = b"\1" * (q - p)
    need = [i for i, v in enumerate(old) if v and not new[i]]
    return sum(1 for i in need if not done[i]), sum(done), len(need), len(pieces)


def outline(t, count):
    """Do SHRINK and GROW hold?  Half the pairs at full size, the rest zoom, too."""
    r, jobs = random.Random(1), []
    for i in range(count):
        s, z = r.randrange(1024), 256 if 2 * i < count else r.randrange(64, 257)
        jobs.append((t, (s, z), (s + 3, z if 4 * i < 3 * count else r.randrange(64, 257))))
    with multiprocessing.Pool(min(6, os.cpu_count() or 1)) as pool:
        got = pool.map(trails, jobs, chunksize=4)
    full = got[:count // 2]
    print("outline: %d pairs of pictures, %d with a trail; at full size %d pixels copied in %d pieces, %d needed"
          % (count, sum(g[0] > 0 for g in got), *(sum(g[k] for g in full) // len(full) for k in (1, 3, 2))))
    return sum(g[0] for g in got)


def test(t, where, step, hatari):
    """The check and the bench build side by side, without a window."""
    runs = {}
    for name in ("check", "bench"):
        folder = os.path.join(where, name)
        for f in os.listdir(folder):
            if f.endswith((".RES", ".BIN")):
                os.remove(os.path.join(folder, f))
        log = open(os.path.join(folder, "hatari.log"), "w")
        runs[name] = subprocess.Popen(
            hatari + ["--sound", "off", "--frameskips", "4", "--benchmark", "--log-level", "fatal",
                      "--alert-level", "fatal", "--harddrive", ".", "--auto", "C:\\TORUS.TOS", "--run-vbls", "3000"],
            cwd=folder, stdout=log, stderr=log, env={**os.environ, "SDL_VIDEODRIVER": "dummy"})
    results = {}
    end = time.time() + 100
    while runs and time.time() < end:
        time.sleep(.2)
        for name, p in list(runs.items()):
            f = os.path.join(where, name, "TORUS.RES")
            if os.path.exists(f) and os.path.getsize(f) == 40 or p.poll() is not None:
                if os.path.exists(f):
                    results[name] = struct.unpack(">7L3l", open(f, "rb").read())
                p.terminate()
                p.wait()
                del runs[name]
    for p in runs.values():
        p.terminate()
        p.wait()
    bad = 0 if t.ship else outline(t, 80)
    for name in ("check", "bench"):
        if name not in results:
            print("%s: no result, see %s/%s/hatari.log" % (name, where, name))
            bad += 1
            continue
        n, ticks, errors, units, back, code, wait, bad_at, bad_units, bad_flush = results[name]
        print("%s: %d pictures, %d with lost units" % (name, n, errors)
              + ("; picture %d: %d sent, then %d" % (bad_at, bad_units, bad_flush) if errors else ""))
        bad += errors
        if n != (128 if name == "bench" else 120):
            print("  incomplete run")
            bad += 1
            continue
        if name == "bench":
            ms = lambda v: v * 5 / n
            # run calls take before the BENCH stop test, including the final
            # lookahead stream. Keep elapsed time per displayed picture.
            print("  %.1f pictures/s: %.1f ms each; %.0f units/stream; background %.1f, running the code %.1f, waiting for the DSP %.1f ms"
                  % (1000 / ms(ticks), ms(ticks), units / (n + 1), ms(back), ms(code), ms(wait)))
            if t.pairs:
                # The compact length depends only on spans and palette changes.
                expected = sum(t.picture(i, cover=True)[1]["units"] for i in range(n + 1))
                print("  %d units received over %d streams, model expects %d" % (units, n + 1, expected))
                bad += units != expected
    shots = sorted(f for f in os.listdir(where + "/check") if f.startswith("SHOT"))
    total = {}
    for i, f in enumerate(shots):
        shot = struct.unpack(">%dH" % (W * H), open(where + "/check/" + f, "rb").read())
        tick = i * step * (spaceship.CHECK_TICKS if t.ship else 1)
        page, st = t.picture(tick, flight=t.ship)
        wrong = sum(1 for a, b in zip(page, shot) if a != b)
        bad += wrong
        for k, v in st.items():
            total[k] = total.get(k, 0) + v
        print("  step %3d: %d of %d pixels differ" % (i * step, wrong, W * H))
        if t.ship:
            # Compare the exact SSI bounds even where the following picture
            # would hide a missed restore. Empty rows carry (512, 0).
            covered = t.picture(tick, cover=True, flight=True)[0]
            filename = os.path.join(where, "check", f.replace("SHOT", "ROWS"))
            with open(filename, "rb") as rows:
                bounds = list(struct.iter_unpack(">HH", rows.read()))
            expected = []
            for y in range(H):
                xs = [x for x in range(W) if covered[y * W + x] is None]
                expected.append((2 * xs[0], 2 * (xs[-1] + 1)) if xs else (2 * W, 0))
            if bounds != expected:
                print("  incorrect background bounds")
                bad += 1
        if wrong:
            png("%s/check/shot%02d.png" % (where, i), shot)
            png("%s/check/model%02d.png" % (where, i), page)
    if len(shots) != len(range(0, 120, step)):
        print("  missing or extra screenshots")
        bad += 1
    else:
        print("  the model's mean of these: " + ", ".join("%d %s" % (v / len(shots), k) for k, v in total.items()))
    print("all as it should be" if not bad else "NOT RIGHT")
    raise SystemExit(bad != 0)


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("data", "dsp", "test", "png"):
        raise SystemExit(__doc__)
    where = sys.argv[2]
    if sys.argv[1] == "data":
        display(int(sys.argv[7]) if len(sys.argv) > 7 else W, *sys.argv[5:6] or SETS[:1])
        Tables(*map(int, sys.argv[3:5]), *sys.argv[5:7]).write(where)
        return
    if sys.argv[1] == "dsp":
        dsp(sys.argv[2], sys.argv[3])
        return
    t = Tables(*sizes(where))
    if sys.argv[1] == "png":
        page, st = t.picture(int(sys.argv[3]))
        png(sys.argv[4], page)
        print(st)
        return
    test(t, where, int(sys.argv[3]), sys.argv[4:])

if __name__ == "__main__":
    main()
