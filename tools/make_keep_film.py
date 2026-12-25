#!/usr/bin/env python3
"""Gloamkeep: a run through the seven rooms of a castle, a benchmark for the scene mode
of TREX/ps1 (OPTIMIZATION.md 1.6): 256 x 200 and every pixel from a polygon.

  make_keep_film.py [--lit] OUT_DIR PICTURES_PER_SECOND [PNG]

The pictures are first tried at that rate, then each gets the time it takes.

Texels are colour numbers, and every triangle has a colour table for its light, which
fits 4 MB.  With --lit, for 14 MB, they are screen words, and every piece of wall has its
own, with the light and the shadows painted in.
With PNG it only draws a sheet of pictures, rightly sorted and with true perspective.

Rooms, textures and route are made here, no game data.  World: metres, x east, y north,
z up.  The rooms lie in a ring, with a passage through the wall between each two; the
route is a closed curve.  While the camera is in a room (or in the passage after it) the
DSP has the triangles of all rooms that can be seen from there, and no others.

The DSP draws no triangle with a corner nearer than its near plane or far beside the
picture, and it does not correct textures for perspective.  So for each room's stretch
of the route the walls get as many tiles as that needs: they start 4 m wide, and what
would be missing or bent is halved.
"""
import math
import os
import sys
from multiprocessing import Pool
from pathlib import Path

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):       # or numpy takes 4 GB in every process
    os.environ.setdefault(name, "1")
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_scene_demo import Scene, dither565, in_view, rgb565, timetable  # noqa: E402

LIT = "--lit" in sys.argv
WIDTH, HEIGHT, FX, FY = 256, 200, 205, 240      # a pixel is 1.17 rows wide on RGB/TV, by the Videl's timing
UNITS = 1000 / 1.25                             # per metre: the near plane is at 0.63 m
NEAR, RIGHT, LEFT, ROWS = .638, 279, 535, 1010  # what the DSP takes: metres, pixels from the middle
SPEED, EYE = 5.0, 1.75
PERIOD, MARGIN = 120, 4                         # texels of a texture, and around it
STEPS = np.geomspace(.20, 1.18, 8)              # brightness
# What a picture costs, ms: a span and a triangle that show, the picture; and spare blanks
PER_SPAN, PER_TRIANGLE, PER_PICTURE, SPARE = (.0012, .0266, 89.3, .30) if LIT else (.0019, .0235, 125.3, .30)
TINTS = np.array([[1.14, .94, .66], [1.02, .97, .90], [.80, .94, 1.16]])


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


# ---- Textures ------------------------------------------------------------------
def waves(seed, low, high, power, n=PERIOD):
    """Noise that repeats"""
    rng = np.random.default_rng(seed)
    x, y = np.meshgrid(np.arange(n) / n, np.arange(n) / n)
    out = np.zeros((n, n))
    for _ in range(80):
        a, b = rng.integers(-high, high + 1, 2)
        r = math.hypot(a, b)
        if low <= r <= high:
            out += np.cos(2 * math.pi * (a * x + b * y) + rng.uniform(0, 6.28)) / r ** power
    return out / out.std()


def blocks(seed, course, long, colour, rough, joint=.42, shift=.5):
    """Courses of stones, each a little different"""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[:PERIOD, :PERIOD]
    row = y // course
    along = (x + (row * shift * long).astype(int)) % PERIOD
    tone = rng.normal(0, 1, (PERIOD // course, PERIOD // long))[row, along // long]
    hue = rng.normal(0, 1, (PERIOD // course, PERIOD // long))[row, along // long]
    a, b = along % long, y % course
    out = np.array(colour, float) * (1 + .11 * tone + rough * .6 * waves(seed, 2, 12, .7) + rough * .5 * waves(seed + 1, 12, 40, .3))[..., None]
    out += hue[..., None] * np.array([5, 1, -5]) * np.mean(colour) / 130
    out[(a == 1) | (b == 1)] *= 1.22
    out[(a == long - 1) | (b == course - 1)] *= .74
    out[(a == 0) | (b == 0)] *= joint
    return out


def planks(seed, wide, colour, across=False):
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[:PERIOD, :PERIOD]
    n = x // wide
    grain = np.sin(x * 1.9 + 2.2 * waves(seed, 1, 4, 1.) + n * 9) * .07 + .05 * waves(seed + 1, 5, 40, .2)
    out = np.array(colour, float) * (1 + .13 * rng.normal(0, 1, PERIOD // wide)[n] + grain)[..., None]
    out[x % wide == 0] *= .42
    out[x % wide == 1] *= 1.18
    return out.transpose(1, 0, 2) if across else out


def textures():
    """Name: picture of PERIOD x PERIOD texels, metres it covers"""
    y, x = np.mgrid[:PERIOD, :PERIOD].astype(float)
    u, v = (x + .5) / PERIOD, (y + .5) / PERIOD
    out = {}
    out["stone"] = blocks(1, 30, 60, (150, 142, 128), .13), (2, 2)
    moss = np.clip(waves(21, 1, 5, .8) - .5, 0, 1)[..., None]
    rough = blocks(4, 20, 40, (112, 110, 106), .2)
    out["rough"] = rough * (1 - .5 * moss) + np.array([70, 88, 48.]) * moss * .5, (2, 2)
    out["flags"] = blocks(7, 60, 60, (128, 120, 110), .16, .5, .5), (2, 2)
    check = ((x // 30 + y // 30) % 2)[..., None]
    out["check"] = blocks(9, 30, 30, (1, 1, 1), .10, .6, 0) * np.where(check, [186, 176, 158.], [92, 60, 56.]), (2, 2)
    out["planks"] = planks(11, 24, (128, 88, 52)), (2, 2)
    out["beam"] = planks(13, 40, (92, 60, 36)), (2, 2)
    out["brick"] = blocks(15, 12, 30, (158, 112, 82), .14, .6), (2, 2)
    # a runner: gold borders and lozenges on blue
    edge = np.minimum(x, PERIOD - 1 - x)
    lozenge = np.abs((v * 3) % 1 - .5) * 2 + np.abs(u - .5) * 3
    cloth = np.where((np.abs(lozenge - .75) < .09)[..., None], [212, 172, 74.], [38, 54, 118.])
    cloth = np.where((lozenge < .3)[..., None], [160, 48, 44.], cloth)
    cloth = np.where(((edge > 6) & (edge < 13))[..., None], [212, 172, 74.], cloth)
    out["runner"] = cloth * (1 + .06 * waves(17, 10, 50, .1))[..., None], (2, 2)
    # a banner: three chevrons below a ring
    flag = np.where((edge < 7)[..., None], [220, 186, 92.], [26, 104, 104.])
    chevron = (v * 3 - np.abs(u - .5) * .9)
    flag = np.where(((chevron % .36 < .15) & (chevron > 1.25) & (chevron < 2.3) & (edge > 14))[..., None], [226, 196, 104.], flag)
    r = np.hypot(u - .5, (v - .22) * 3)
    flag = np.where((np.abs(r - .24) < .06)[..., None], [240, 226, 190.], flag)
    out["banner"] = flag * (1 + .10 * np.sin(u * 19) + .04 * waves(19, 10, 40, .1))[..., None], (1, 3)
    # a window: a pointed arch of coloured glass, its frame the wall's stone
    wide, high = (u - .5) * 2, (1 - v) * 5
    arch = np.where(high < 3.2, np.abs(wide), np.hypot(np.abs(wide) + .75, (high - 3.2) * .95) - .75) / .8
    rng = np.random.default_rng(23)
    glass = np.array([[196, 52, 46], [44, 92, 190], [232, 186, 70], [52, 142, 96], [118, 70, 160], [150, 200, 226]], float)
    rose = np.hypot(wide, high - 3.3)
    sector = ((np.arctan2(high - 3.3, wide) + math.pi) / (2 * math.pi) * 12).astype(int) % 12
    pane = rng.integers(0, 6, (12, 6))[(high / .5).astype(int) % 12, ((wide + 1) / .4).astype(int) % 6]
    colour = np.where((rose < .55)[..., None], glass[(sector + (rose / .28).astype(int) * 2) % 6], glass[pane])
    lead = (np.abs(high % .5 - .03) < .035) | (np.abs((wide + 1) % .4 - .02) < .026)
    lead = np.where(rose < .55, (np.abs(rose % .28 - .02) < .03), lead) | (np.abs(rose - .55) < .04)
    colour = colour * (1.08 - .25 * rose[..., None] / 3)
    colour[lead] = [30, 28, 30]
    frame = np.asarray(Image.fromarray(np.uint8(np.clip(out["stone"][0], 0, 255))).resize((PERIOD, 48)).resize((PERIOD, PERIOD)), float) * .62
    window = np.where((arch < 1)[..., None], colour, np.where((arch < 1.13)[..., None], [196, 186, 166.], frame))
    out["window"] = window, (2, 5)
    # books
    shelf = np.zeros((PERIOD, PERIOD, 3)) + [58, 38, 24.]
    rng = np.random.default_rng(29)
    for k in range(5):
        at = 2
        while at < PERIOD - 5:
            w, h = rng.integers(3, 8), rng.integers(13, 20)
            c = np.array([[120, 40, 34], [44, 70, 58], [52, 58, 98], [146, 112, 62], [92, 70, 92], [176, 160, 128]][rng.integers(0, 6)], float)
            box = slice(k * 24 + 21 - h, k * 24 + 21), slice(at, min(at + w - 1, PERIOD - 2))
            shelf[box] = c * rng.uniform(.75, 1.15)
            shelf[k * 24 + 21 - h + 3, box[1]] = c * 1.6
            at += w
        shelf[k * 24 + 21:k * 24 + 24] = [130, 90, 54]
    out["books"] = shelf, (2, 2.4)
    gate = planks(31, 20, (108, 72, 42))
    for k in (12, 56, 100):
        gate[k:k + 9] = np.array([74, 76, 82.]) * (1 + .1 * waves(33, 10, 40, .1)[k:k + 9])[..., None]
        gate[k + 3:k + 6, 5::12] = [150, 150, 156]
    out["gate"] = gate, (4, 4.5)
    shield = out["stone"][0] * .8
    s = np.maximum(np.abs(u - .5) / .36, np.where(v < .45, (.45 - v) / .33, np.hypot((u - .5) / .36, (v - .45) / .45)))
    face = np.where(((u > .5) ^ (v > .45))[..., None], [166, 46, 40.], [222, 214, 196.])
    shield = np.where((s < 1)[..., None], np.where((s > .87)[..., None], [186, 176, 150.], face), shield)
    shield = np.where((np.hypot(u - .5, (v - .45) * 1.2) < .09)[..., None], [230, 200, 110.], shield)
    out["shield"] = shield, (1, 1.2)
    staves = planks(37, 15, (138, 94, 54))
    for k in (10, 34, 80, 104):
        staves[k:k + 7] = [70, 72, 78]
    out["barrel"] = staves, (1.6, 1.1)
    crate = planks(39, 24, (150, 112, 68), True)
    crate[:, :12] = crate[:, -12:] = crate[:12] = crate[-12:] = np.array([112, 78, 44.])
    crate[np.abs(x - y) < 7] = [118, 84, 48]
    out["crate"] = crate, (1.1, 1.1)
    heat = np.clip(v + .10 * waves(41, 1, 6, .6), 0, 1)[..., None]
    fire = np.array([255, 120, 24.]) * (1 - heat) + np.array([255, 236, 140.]) * heat
    out["fire"] = fire, (1, 1)
    out["iron"] = np.array([66, 66, 72.]) * (1 + .1 * waves(43, 4, 40, .2))[..., None], (1, 1)
    out["soot"] = blocks(45, 30, 60, (46, 40, 36), .2), (2, 2)
    return out


BRIGHT = {"window": 1.12, "fire": 1.18}         # what shines by itself


# ---- Rooms ---------------------------------------------------------------------
class Face:
    """A rectangle or, with corners of its own, any quad: a corner, the ways right and up
    as seen from its front, the texture and where on it (in metres) its upper left is."""
    def __init__(self, at, right, up, tex, start=(0, 0), quad=None, size=None):
        self.tex, self.start = tex, start
        self.quad = np.array(quad if quad is not None else (at, np.add(at, right), np.add(np.add(at, right), up), np.add(at, up)), float)
        self.size = size or (float(np.linalg.norm(self.quad[1] - self.quad[0])), float(np.linalg.norm(self.quad[3] - self.quad[0])))
        self.normal = unit(np.cross(self.quad[1] - self.quad[0] + self.quad[2] - self.quad[3], self.quad[3] - self.quad[0] + self.quad[2] - self.quad[1]))

    def place(self, s, t):
        """s to the right, t down from the upper edge, 0..1"""
        q, t = self.quad, 1 - t
        return (q[0] * (1 - s) + q[1] * s) * (1 - t) + (q[3] * (1 - s) + q[2] * s) * t


UP = np.array([0, 0, 1.])
SIDES = {"n": ((1, 0, 0), 1), "s": ((-1, 0, 0), 1), "e": ((0, -1, 0), 0), "w": ((0, 1, 0), 0)}


class Area:
    """A room or a passage: its shell, what lies flat on that, what stands in it, flames
    in two shapes, and lights (place, strength, 1 warm .. -1 cold)."""
    def __init__(self, x0, x1, y0, y1, high, ambient):
        self.box, self.high, self.ambient = (x0, x1, y0, y1), high, ambient
        self.parts, self.lights = {k: [] for k in ("shell", "flat", "stand", "flame0", "flame1")}, []
        self.solid = []                         # boxes that cast shadows

    def floor(self, tex):
        x0, x1, y0, y1 = self.box
        self.parts["shell"].append(Face((x0, y0, 0), (x1 - x0, 0, 0), (0, y1 - y0, 0), tex))
        return self

    def ceiling(self, tex):
        x0, x1, y0, y1 = self.box
        self.parts["shell"].append(Face((x0, y0, self.high), (0, y1 - y0, 0), (x1 - x0, 0, 0), tex))
        return self

    def edge(self, side):
        x0, x1, y0, y1 = self.box
        way = np.array(SIDES[side][0], float)
        at = {"n": (x0, y1), "s": (x1, y0), "e": (x1, y1), "w": (x0, y0)}[side]
        return np.array([*at, 0.]), way, (x1 - x0) if side in "ns" else (y1 - y0)

    def wall(self, side, tex, door=None, high=None):
        """door: its middle's x or y, width, height"""
        at, way, long = self.edge(side)
        high = high or self.high

        def piece(a, b, low, top):
            if b - a > .01 and top - low > .01:
                self.parts["shell"].append(Face(at + way * a + UP * low, way * (b - a), UP * (top - low), tex, (a, high - top)))
        if door:
            middle = abs(door[0] - at[SIDES[side][1] ^ 1])
            a, b = middle - door[1] / 2, middle + door[1] / 2
            piece(0, a, 0, high)
            piece(a, b, door[2], high)
            piece(b, long, 0, high)
        else:
            piece(0, long, 0, high)
        return self

    def on_wall(self, side, middle, low, wide, high, tex, off=.03, part="flat"):
        at, way, _ = self.edge(side)
        s = abs(middle - at[SIDES[side][1] ^ 1]) - wide / 2
        inward = np.cross(way, UP)
        self.parts[part].append(Face(at + way * s + UP * low + inward * off, way * wide, UP * high, tex))
        return at + way * (s + wide / 2) + inward * off, inward

    def block(self, x0, x1, y0, y1, low, top, tex, lid=None, faces="nsew"):
        """A box, seen from outside"""
        self.solid.append((x0, x1, y0, y1, low, top))
        box = {"s": ((x0, y0), (x1 - x0, 0)), "n": ((x1, y1), (x0 - x1, 0)), "e": ((x1, y0), (0, y1 - y0)), "w": ((x0, y1), (0, y0 - y1))}
        for f in faces:
            (x, y), (a, b) = box[f]
            self.parts["stand"].append(Face((x, y, low), (a, b, 0), (0, 0, top - low), tex))
        if lid:
            self.parts["stand"].append(Face((x0, y0, top), (x1 - x0, 0, 0), (0, y1 - y0, 0), lid))
        return self

    def column(self, x, y, radius, low, top, tex, sides=8, part="stand", lid=None):
        self.solid.append((x - radius * .9, x + radius * .9, y - radius * .9, y + radius * .9, low, top))
        a = (np.arange(sides + 1) + .5) * 2 * math.pi / sides
        ring = np.stack([x + np.cos(a) * radius, y + np.sin(a) * radius, 0 * a], -1)
        wide = 2 * radius * math.sin(math.pi / sides)
        for k in range(sides):
            self.parts[part].append(Face(ring[k] + UP * low, ring[k + 1] - ring[k], UP * (top - low), tex, (k * wide, 0)))
        if lid:
            for k in range(0, sides - 2, 2):
                q = [ring[0], ring[k + 1], ring[k + 2], ring[(k + 3) % sides]]
                self.parts[part].append(Face(0, 0, 0, lid, quad=[p + UP * top for p in q], size=(radius * 2, radius * 2)))
        return self

    def flame(self, at, size=1.):
        for n, lean in enumerate((-.06, .07)):
            low, top = at - UP * .05 * size, at + np.array([lean, lean * .6, .46 + .08 * n]) * size
            a = np.arange(5) * math.pi / 2 + .5 * n
            ring = at + np.stack([np.cos(a), np.sin(a), 0 * a], -1) * .12 * size + UP * .14 * size
            for k in range(4):
                self.parts["flame%d" % n].append(Face(0, 0, 0, "fire", quad=[ring[k], ring[k + 1], top, top], size=(1, .7)))
                self.parts["flame%d" % n].append(Face(0, 0, 0, "fire", (0, .7), quad=[low, low, ring[k + 1], ring[k]], size=(1, .3)))

    def torch(self, side, middle, high=2.3, power=2.4):
        at, way, _ = self.edge(side)
        inward = np.cross(way, UP)
        p = at + way * abs(middle - at[SIDES[side][1] ^ 1]) + UP * high
        self.torch_at(p, inward, power)
        return self

    def torch_at(self, p, inward, power=2.4):
        side = np.cross(UP, inward) * .05
        tip, foot = p + inward * .28, p - UP * .35
        for a, b in ((side, -side), (-side, side)):
            self.parts["stand"].append(Face(0, 0, 0, "iron", quad=[foot + b * .6, foot + a * .6, tip + a, tip + b], size=(.1, .5)))
        self.flame(tip)
        self.lights.append((p + inward * .5, power, 1))
        return self

    def window(self, side, middle, low=1.6, power=3.2):
        p, inward = self.on_wall(side, middle, low, 2, 5, "window")
        self.lights.append((p + UP * (low + 2) + inward * .8, power, -1))
        return self


def passage(x0, x1, y0, y1, high=3.2):
    """Through a wall: open where it is thin"""
    a = Area(x0, x1, y0, y1, high, .30).floor("flags").ceiling("rough")
    for side in ("ew" if x1 - x0 > y1 - y0 else "ns"):
        a.wall(side, "rough")
    return a


def castle():
    """Rooms and passages in the order of the route"""
    W, H = 2.6, 3.2                             # a door
    hall = Area(-6, 6, 0, 24, 6, .34)           # its carpet is a part of the floor, not on it
    for x0, x1, y0, y1, tex in ((-6, -2, 0, 24, "flags"), (0, 6, 0, 24, "flags"), (-2, 0, 0, 2, "flags"), (-2, 0, 2, 18, "runner"), (-2, 0, 18, 24, "flags")):
        hall.parts["shell"].append(Face((x0, y0, 0), (x1 - x0, 0, 0), (0, y1 - y0, 0), tex))
    hall.wall("s", "stone", (2, W, H), 9.4).wall("n", "stone", None, 9.4).wall("w", "stone", (19, W, H)).wall("e", "stone")
    ridge, long = 9.3, 24                       # an open roof
    slope = math.hypot(6, ridge - 6)
    hall.parts["shell"].append(Face((-6, 0, 6), (0, long, 0), (6, 0, ridge - 6), "planks", size=(long, slope)))
    hall.parts["shell"].append(Face((6, long, 6), (0, -long, 0), (-6, 0, ridge - 6), "planks", size=(long, slope)))
    for y in (4, 10, 16, 22):
        for x in (-4.5, 4.5):
            hall.column(x, y, .5, 0, 6, "stone")
        hall.parts["stand"].append(Face((-6, y - .2, 5.7), (12, 0, 0), (0, 0, .5), "beam"))
        hall.parts["stand"].append(Face((-6, y + .2, 5.7), (0, 0, .5), (12, 0, 0), "beam"))
        hall.parts["stand"].append(Face((-6, y - .2, 5.7), (0, .4, 0), (12, 0, 0), "beam"))
    hall.block(1.7, 3, 7, 17, .72, .86, "beam", "planks").block(1.9, 2.8, 7.6, 8, 0, .72, "beam").block(1.9, 2.8, 16, 16.4, 0, .72, "beam")
    hall.on_wall("n", 0, 0, 3.2, 2.4, "soot")
    hall.block(-1.9, -1.6, 23.3, 24, 0, 2.4, "stone").block(1.6, 1.9, 23.3, 24, 0, 2.4, "stone")
    hall.parts["stand"].append(Face((-1.9, 23.3, 2.4), (3.8, 0, 0), (0, 0, .5), "stone"))
    for x in (-.5, .1, .6):
        hall.flame(np.array([x, 23.5, .15]), 2.2)
    hall.lights.append((np.array([0, 22.4, 1.2]), 5., 1))
    for y in (7, 13):
        hall.on_wall("e", y, 2.4, 1, 3, "banner")
        hall.on_wall("w", y, 2.4, 1, 3, "banner")
        hall.torch("e", y + 3).torch("w", y - 3)
    hall.on_wall("n", -3, 3.6, 1, 3, "banner")
    hall.on_wall("n", 3, 3.6, 1, 3, "banner")
    library = Area(-22, -7, 12, 25, 5, .36).floor("planks").ceiling("beam")
    library.wall("e", "stone", (19, W, H)).wall("w", "stone", (15.5, W, H)).wall("n", "stone").wall("s", "stone")
    library.block(-20.5, -8.5, 24.5, 25, 0, 2.4, "books", "beam", "sew").block(-20.5, -8.5, 12, 12.5, 0, 2.4, "books", "beam", "new")
    library.block(-16.5, -13, 20.6, 22, .7, .84, "beam", "planks").block(-16.2, -13.3, 21.1, 21.5, 0, .7, "beam")
    library.torch("n", -18, 3.2).torch("n", -11, 3.2).torch("s", -14.5, 3.2)
    chapel = Area(-36, -23, 11, 25, 9, .34).floor("check").ceiling("planks")
    chapel.wall("e", "stone", (15.5, W, H)).wall("s", "stone", (-30, W, H)).wall("n", "stone").wall("w", "stone")
    for y in (14, 18, 22):
        chapel.window("w", y)
    chapel.window("n", -32.5).window("n", -26.5)
    chapel.block(-31, -28, 23, 24.2, 0, 1, "stone", "runner").torch("e", 20)
    for y in (18.6, 20.2):
        chapel.block(-27.6, -24.4, y, y + .4, 0, .5, "beam", "planks")
    cloister = Area(-33, -27, -8, 10, 5.5, .28).floor("flags")
    cloister.wall("n", "stone", (-30, W, H)).wall("s", "stone", (-30, W, H)).wall("e", "stone", None, 2.6).wall("w", "stone", None, 2.6)
    a = np.linspace(0, math.pi, 7)              # a vault, 3 m around the middle
    arc = np.stack([-30 - 3 * np.cos(a), 0 * a, 2.6 + 2.9 * np.sin(a)], -1)
    for k in range(6):
        p, q = arc[k], arc[k + 1]
        cloister.parts["shell"].append(Face(p + [0, -8, 0], (0, 18, 0), q - p, "brick", (0, 1.55 * (6 - k))))
    cloister.torch("e", 6, 2.1).torch("w", 0, 2.1).torch("e", -5, 2.1)
    armoury = Area(-37, -24, -22, -9, 5, .32).floor("flags").ceiling("beam")
    armoury.wall("n", "rough", (-30, W, H)).wall("e", "rough", (-17, W, H)).wall("s", "rough").wall("w", "rough")
    for y in (-19.5, -17, -14.5, -12):
        armoury.on_wall("w", y, 1.6, 1.2, 1.44, "shield")
    for x in (-35, -32, -29):
        armoury.on_wall("s", x, 1.6, 1.2, 1.44, "shield")
    armoury.block(-26.4, -25.3, -11.4, -10.3, 0, 1.1, "crate", "crate").block(-26.2, -25.1, -12.8, -11.7, 0, 1.1, "crate", "crate")
    armoury.column(-35.6, -10.4, .5, 0, 1.1, "barrel", 8, "stand", "beam").column(-34.3, -10.3, .5, 0, 1.1, "barrel", 8, "stand", "beam")
    armoury.torch("s", -26.5, 2.5).torch("w", -15.7, 3.3).torch("s", -33.5, 3.3)
    cellar = Area(-23, -8, -23, -10, 4.2, .24).floor("flags").ceiling("brick")
    cellar.wall("w", "rough", (-17, W, H)).wall("e", "rough", (-13.5, W, H)).wall("n", "rough").wall("s", "rough")
    for x, y in ((-19, -20), (-12.5, -20), (-19, -12.6)):
        cellar.block(x - .6, x + .6, y - .6, y + .6, 0, 4.2, "brick")
    cellar.torch_at(np.array([-12.5, -19.4, 2.2]), np.array([0, 1., 0])).torch("n", -14.5, 2.4).torch("s", -16, 2.4)
    for x in (-10.8, -9.4):
        cellar.column(x, -22, .55, 0, 1.1, "barrel", 8, "stand", "beam")
    cellar.column(-16, -22, .55, 0, 1.1, "barrel", 8, "stand", "beam")
    gatehouse = Area(-7, 7, -24, -1, 6, .30).floor("flags").ceiling("planks")
    gatehouse.wall("w", "rough", (-13.5, W, H)).wall("n", "rough", (2, W, H)).wall("s", "rough").wall("e", "rough")
    gatehouse.on_wall("s", 0, 0, 4, 4.5, "gate")
    for y in (-18, -6):
        gatehouse.on_wall("e", y, 2.2, 1, 3, "banner")
    gatehouse.on_wall("n", -3.5, 2.2, 1, 3, "banner")
    gatehouse.torch("e", -12).torch("n", -1).torch("n", 5).torch("w", -7).torch("s", 3.5)
    gatehouse.block(4.6, 5.9, -4.4, -3.1, 0, 1.1, "crate", "crate").column(5.4, -8, .5, 0, 1.1, "barrel", 8, "stand", "beam")
    return [gatehouse, passage(.7, 3.3, -1, 0), hall, passage(-7, -6, 17.7, 20.3), library, passage(-23, -22, 14.2, 16.8), chapel, passage(-31.3, -28.7, 10, 11),
            cloister, passage(-31.3, -28.7, -9, -8), armoury, passage(-24, -23, -18.3, -15.7), cellar, passage(-8, -7, -14.8, -12.2)]


ROUTE = [(-7.5, -13.5), (-5, -13.4), (-1.5, -12), (1, -9), (2, -5), (2, -1.5), (2, .5), (1, 4), (-1.1, 8), (-1.2, 12), (-1.4, 15.5), (-3, 18.2), (-5.6, 19), (-7.5, 19),
         (-10, 18.8), (-14.5, 17.2), (-19, 15.7), (-21.7, 15.5), (-23.5, 15.5), (-26, 15.9), (-28.6, 16.4), (-29.9, 14.6), (-30, 12), (-30, 9.5), (-30, 5), (-30, 0), (-30, -5), (-30, -8.3),
         (-30, -10.5), (-29.8, -13.5), (-28.2, -16.2), (-25.4, -17), (-23.4, -17), (-21, -16.9), (-16.5, -16), (-12, -14.2), (-9, -13.5)]


class Route:
    """A closed cubic B-spline through nearly these places, by the metre"""
    def __init__(self):
        p, u = np.array(ROUTE, float), np.arange(60)[:, None] / 60
        w = [(1 - u) ** 3 / 6, (3 * u ** 3 - 6 * u ** 2 + 4) / 6, (-3 * u ** 3 + 3 * u ** 2 + 3 * u + 1) / 6, u ** 3 / 6]
        self.line = np.concatenate([sum(w[k] * p[(i + k - 1) % len(p)] for k in range(4)) for i in range(len(p))])
        step = np.linalg.norm(np.roll(self.line, -1, 0) - self.line, axis=1)
        self.far = np.concatenate(([0], np.cumsum(step)))
        self.long = self.far[-1]

    def at(self, s):
        s, closed = np.asarray(s) % self.long, np.concatenate((self.line, self.line[:1]))
        return np.stack([np.interp(s, self.far, closed[:, k]) for k in (0, 1)], -1)

    def camera(self, s):
        """Place and rows right, down, ahead"""
        here = self.at(s)
        way = lambda a: unit(self.at(s + a + .3) - self.at(s + a - .3))
        ahead = unit(sum(self.at(s + d) - here for d in (2., 3., 4.)))
        turn = np.cross(np.append(way(-1.2), 0), np.append(way(1.2), 0))[2]
        stride = 2 * math.pi * s / (self.long / round(self.long / 3.4))
        eye = np.array([*here, EYE + .035 * math.sin(stride)])
        look = unit([*ahead, -.035 + .008 * math.sin(stride + 1)])
        right = unit(np.cross(look, UP) - UP * (.05 * turn + .006 * math.sin(stride / 2)))
        right = unit(right - look * (right @ look))
        return eye, np.stack([right, np.cross(look, right), look])


# ---- Tiles ---------------------------------------------------------------------
class Tile:
    """A part of a face, in periods of its texture"""
    def __init__(self, face, area, part, box):
        self.face, self.area, self.part, self.box = face, area, part, box
        s0, s1, t0, t1 = box
        size = METRES[face.tex]
        f = lambda s, t: face.place((s * size[0] - face.start[0]) / face.size[0], (t * size[1] - face.start[1]) / face.size[1])
        self.corners = np.array([f(s0, t1), f(s1, t1), f(s1, t0), f(s0, t0)])
        self.uv = np.array([(s0, t1), (s1, t1), (s1, t0), (s0, t0)])
        self.wide, self.high = (s1 - s0) * size[0], (t1 - t0) * size[1]

    def halves(self, across):
        a, b = (0, 1) if across else (2, 3)
        lo, hi = self.box[a], self.box[b]
        cut = (lo + hi) / 2
        if hi - lo > 1 + 1e-6 and abs(cut - round(cut)) > 1e-6:
            whole = round(cut)
            cut = whole if lo + .05 < whole < hi - .05 else cut
        one, two = list(self.box), list(self.box)
        one[b] = two[a] = cut
        return [Tile(self.face, self.area, self.part, tuple(k)) for k in (one, two)]


def cut_up(face, area, part):
    """Its first tiles: at most two periods, which is a page of half the detail"""
    size = METRES[face.tex]
    lines = []
    for k in (0, 1):
        lo, hi = face.start[k] / size[k], (face.start[k] + face.size[k]) / size[k]
        most = max(1, min(2, int(4 / size[k] + .01)))
        inner = [c for c in range(math.floor(lo) + 1, math.ceil(hi)) if lo + .02 < c < hi - .02 and (c - math.floor(lo)) % most == 0]
        lines.append([lo, *inner, hi])
    return [Tile(face, area, part, (a, b, c, d)) for a, b in zip(lines[0], lines[0][1:]) for c, d in zip(lines[1], lines[1][1:])]


FACTOR = {"shell": 1., "flat": .93, "stand": .85, "flame0": .82, "flame1": .82}


def factor(part, area, home, count):
    """Everything is drawn from the eye's place, so an object may be brought nearer or moved
    off and made smaller or larger to match: it looks the same but is sorted there.  Rooms
    behind a passage go behind this one, what stands in a room in front of its walls."""
    d = abs(area - home) % count
    return FACTOR[part] * (1 + .02 * min(d, count - d))


def seen_by(tiles, eye, turn, home, count):
    """Corners from the camera, metres"""
    f = np.array([factor(t.part, t.area, home, count) for t in tiles])[:, None, None]
    return (np.array([t.corners for t in tiles]) - eye) @ turn.T * f


def taken(q):
    """Does the DSP take these corners?"""
    z = np.maximum(q[..., 2], 1e-3)
    x, y = q[..., 0] / z * FX, q[..., 1] / z * FY
    return (q[..., 2] > NEAR) & (x < RIGHT) & (x > -LEFT) & (np.abs(y) < ROWS)


TRIANGLES = ((0, 1, 2), (0, 2, 3))


def draw(q, order=None, near=.05):
    """Which tile and which weights each pixel shows: the nearest, or, in the DSP's order
    of buckets, the first one with corners it takes."""
    own, depth = -np.ones((HEIGHT, WIDTH), int), np.zeros((HEIGHT, WIDTH))
    first = []
    good = taken(q)
    for n, quad in enumerate(q):
        for k, t in enumerate(TRIANGLES):
            p, w = quad[list(t)], np.eye(3)
            if order:
                if good[n][list(t)].all():
                    first.append((math.floor(p[:, 2].sum() * UNITS / 48), n, k, p, w))
                continue
            if (p[:, 2] <= near).any():         # cut it at a plane before the eye
                if (p[:, 2] <= near).all():
                    continue
                poly = []
                for a, b, wa, wb in zip(p, np.roll(p, -1, 0), w, np.roll(w, -1, 0)):
                    if a[2] > near:
                        poly.append((a, wa))
                    if (a[2] > near) != (b[2] > near):
                        f = (near - a[2]) / (b[2] - a[2])
                        poly.append((a + (b - a) * f, wa + (wb - wa) * f))
                for i in range(1, len(poly) - 1):
                    first.append((0, n, k, np.array([poly[0][0], poly[i][0], poly[i + 1][0]]), np.array([poly[0][1], poly[i][1], poly[i + 1][1]])))
            else:
                first.append((0, n, k, p, w))
    if order:
        first.sort(key=lambda e: e[0])
    weights = np.zeros((HEIGHT, WIDTH, 3))
    for _, n, k, p, w in first:
        x, y, i = p[:, 0] / p[:, 2] * FX + WIDTH / 2, p[:, 1] / p[:, 2] * FY + HEIGHT / 2, 1 / p[:, 2]
        d = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
        if d >= -1e-9:
            continue
        a, b = max(0, math.ceil(max(x.min(), -9) - .5)), min(WIDTH - 1, math.floor(min(x.max(), 999) - .5))
        c, e = max(0, math.ceil(max(y.min(), -9) - .5)), min(HEIGHT - 1, math.floor(min(y.max(), 999) - .5))
        if a > b or c > e:
            continue
        gx, gy = np.arange(a, b + 1) + .5 - x[0], (np.arange(c, e + 1) + .5 - y[0])[:, None]
        u, v = (gx * (y[2] - y[0]) - (x[2] - x[0]) * gy) / d, ((x[1] - x[0]) * gy - gx * (y[1] - y[0])) / d
        z, part = i[0] + u * (i[1] - i[0]) + v * (i[2] - i[0]), (slice(c, e + 1), slice(a, b + 1))
        ok = (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (own[part] < 0 if order else z > depth[part])
        if ok.any():
            own[part][ok], depth[part][ok] = n * 2 + k, z[ok]
            m = np.stack([(1 - u - v) * i[0], u * i[1], v * i[2]], -1) / z[..., None]
            weights[part][ok] = (m @ w)[ok]
    return own, weights


def light(area, place, normal):
    """Brightness and warmth"""
    total, warm = area.ambient, 0.
    for at, power, kind in area.lights:
        d = at - place
        far = np.linalg.norm(d)
        e = power * (.35 + .65 * max(0, normal @ d / max(far, 1e-6))) / (2.2 + far * far * .42)
        total, warm = total + e, warm + e * kind
    return total, warm / total


def lit(tile, areas):
    """Number of its brightness and of its tint"""
    if tile.face.tex in BRIGHT:
        return 100, 0
    a, warm = light(areas[tile.area], tile.corners.mean(0), tile.face.normal)
    return int(np.abs(np.log(STEPS) - math.log(a)).argmin()), 0 if warm > .30 else 2 if warm < -.25 else 1


def misplaced(tiles, cameras, home, count):
    """The DSP sorts by the mean depth of a triangle, so a long one can come before something
    nearer.  Those tiles, and whether to cut them across: the deeper one of each two."""
    out = {}
    for eye, turn in cameras:
        q = seen_by(tiles, eye, turn, home, count)
        right, own = draw(q)[0], draw(q, True)[0]
        off = (own >= 0) & (right >= 0) & (own // 2 != right // 2)
        pairs, pixels = np.unique(np.stack([own[off] // 2, right[off] // 2]), axis=1, return_counts=True)
        for (a, b), n in zip(pairs.T, pixels):
            if n >= MISPLACED and tiles[a].face is not tiles[b].face:
                k = max(a, b, key=lambda k: np.ptp(q[k, :, 2]))
                z = q[k, :, 2]
                out[k] = abs(z[0] - z[1]) + abs(z[3] - z[2]) > abs(z[0] - z[3]) + abs(z[1] - z[2])
    return out


def section(job):
    """The tiles for the pictures from one room"""
    home, places = job
    areas, route = castle(), Route()
    count = len(areas)
    cameras = [route.camera(s) for s in places]
    faces = [(f, n, part) for n, a in enumerate(areas) for part, those in a.parts.items() for f in those]
    tiles = [t for f, n, part in faces for t in cut_up(f, n, part)]
    seen = set()                                # what can be seen from here at all?
    some = cameras[::3] + cameras[-1:]
    for eye, turn in some:
        own = draw(seen_by(tiles, eye, turn, home, count))[0]
        seen |= {tiles[k // 2].area for k in np.unique(own[own >= 0])}
    tiles = [t for t in tiles if t.area in seen]
    shown = np.zeros(len(tiles))
    sorts = 0
    for turn_number in range(9 + SORTS):
        split, shown, closest = {}, np.zeros(len(tiles)), np.full(len(tiles), 1e9)
        for eye, turn in cameras:
            q = seen_by(tiles, eye, turn, home, count)
            own = draw(q)[0]
            pixels = np.bincount(own[own >= 0] // 2, minlength=len(tiles))
            shown = np.maximum(shown, pixels)
            good = taken(q)
            for k in np.flatnonzero(pixels):
                t, z = tiles[k], np.maximum(q[k, :, 2], .3)
                closest[k] = min(closest[k], np.median(z))
                lost = not good[k].all()
                # how far off the middle of an edge is without perspective, in pixels
                bent = 0
                for i, across in ((0, True), (2, True), (1, False), (3, False)):
                    j = (i + 1) % 4
                    r = math.sqrt(z[i] / z[j])
                    long = math.hypot(q[k, i, 0] / z[i] * FX - q[k, j, 0] / z[j] * FX, q[k, i, 1] / z[i] * FY - q[k, j, 1] / z[j] * FY)
                    e = abs(r - 1) / (r + 1) * min(long, 260)
                    if e > bent:
                        bent, which = e, across
                if lost and pixels[k] > 1:
                    split[k] = t.wide >= t.high
                elif bent > BEND and pixels[k] > 60 and k not in split:
                    split[k] = which
        if turn_number > 1 and not LIT:         # light that changes a lot within a big tile
            for k in np.flatnonzero(shown > 700):
                t = tiles[k]
                if k not in split and max(t.wide, t.high) > 1.5 and t.face.tex not in BRIGHT:
                    for across in (True, False):
                        if (t.wide if across else t.high) > 1.5:
                            a, b = (lit(h, areas)[0] for h in t.halves(across))
                            if abs(a - b) > 1:
                                split[k] = across
        if not split and sorts < SORTS:         # those that hide what is before them
            sorts += 1
            split = misplaced(tiles, cameras, home, count)
        split = {k: a for k, a in split.items() if (tiles[k].wide if a else tiles[k].high) > .5 or max(tiles[k].wide, tiles[k].high) > .5}
        if not split:
            break
        tiles = [h for k, t in enumerate(tiles) for h in (
            t.halves(split[k] if (t.wide if split[k] else t.high) > .5 else not split[k]) if k in split else [t])]
    gaps, wrong, cost = 0, 0, []
    for eye, turn in cameras:
        q = seen_by(tiles, eye, turn, home, count)
        right, own = draw(q)[0], draw(q, True)[0]
        spans, triangles = in_view(own)
        cost.append(PER_SPAN * spans + PER_TRIANGLE * triangles + PER_PICTURE)
        gaps = max(gaps, int(((own < 0) & (right >= 0)).sum()))
        wrong = max(wrong, int(((own >= 0) & (own // 2 != right // 2) & (np.abs(depth_of(q, own) - depth_of(q, right)) > .03 * depth_of(q, right))).sum()))
    return home, tiles, closest, gaps, wrong, cost


def depth_of(q, own):
    return np.where(own >= 0, q[own // 2, :, 2].mean(-1), 0)


BEND = 5.
MISPLACED, SORTS = 20, 3     # pixels at which a tile in the wrong order is cut, and how often
SHARP = (3.2, 8.) if LIT else (6.5, 2e9)    # metres up to which a texture has all its detail, and half
TEXTURES = textures()
METRES = {k: m for k, (_, m) in TEXTURES.items()}


class Texels:
    """The textures as the scene has them, with a colour table per light"""
    def __init__(self, scene, areas):
        self.scene, self.detail, self.tables, self.areas = scene, {k: pages(k) for k in TEXTURES}, {}, areas
        self.at, sheets = {}, []                # four to a page, 256 colours each
        for k, name in enumerate((n, less) for n in TEXTURES for less in (0, 1)):
            if k % 4 == 0:
                sheets.append(np.zeros((256, 256), np.uint8))
            q = Image.fromarray(np.uint8(np.clip(self.detail[name[0]][name[1]], 0, 255))).quantize(
                256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
            colours, used = np.zeros((256, 3)), np.array(q.getpalette(), float).reshape(-1, 3)
            colours[:len(used)] = used
            u, v = k % 2 * 128, k // 2 % 2 * 128
            sheets[-1][v:v + 128, u:u + 128] = np.asarray(q)
            self.at[name] = k // 4, (u, v), colours
        self.first = [scene.add_page(sheet) for sheet in sheets][0]

    def get(self, tile, base, less):
        """Colour table, page and where on it the texture is"""
        tex, (level, tint) = tile.face.tex, lit(tile, self.areas)
        key = tex, less, level, tint
        light = BRIGHT[tex] if level == 100 else STEPS[level] * TINTS[tint]
        if key not in self.tables:
            self.tables[key] = self.scene.add_clut(rgb565(self.at[tex, less][2] * light))
        page, place, _ = self.at[tex, less]
        return self.tables[key], self.first + page, place


class Painted:
    """A texture for every piece of wall, with its light in it.  The rooms' sets share them."""
    def __init__(self, scene, areas):
        self.scene, self.detail, self.tables, self.areas = scene, {k: pages(k) for k in TEXTURES}, {}, areas

    def get(self, tile, base, less):
        key = *self.names_of(tile), less, *(int(b) for b in base)
        if key not in self.tables:
            rgb = self.detail[tile.face.tex][less]
            self.tables[key] = self.scene.add_lit(dither565(np.clip(rgb * self.light(tile, base, less), 0, 255)))
        return None, self.tables[key], (0, 0)

    def names_of(self, tile):
        """The tiles come from other processes, with faces of their own"""
        if not hasattr(tile.face, "name"):
            these = self.areas[tile.area].parts[tile.part]
            tile.face.name = tile.area, tile.part, next(k for k, f in enumerate(these) if np.array_equal(f.quad, tile.face.quad) and f.start == tile.face.start)
        return tile.face.name

    def light(self, tile, base, less, n=17):
        """Red, green, blue for each texel, from every 8th one"""
        face, area = tile.face, self.areas[tile.area]
        if face.tex in BRIGHT:
            return BRIGHT[face.tex]
        texels = PERIOD >> less
        at = (np.arange(n) * 8 - MARGIN) / texels
        size = METRES[face.tex]
        s = np.clip(((base[0] + at) * size[0] - face.start[0]) / face.size[0], .002, .998)
        t = np.clip(((base[1] + at) * size[1] - face.start[1]) / face.size[1], .002, .998)
        s, t = np.meshgrid(s, t)
        places = face.place(s[..., None], t[..., None]).reshape(-1, 3) + face.normal * .03
        total, warm = np.full(len(places), float(area.ambient)), np.zeros(len(places))
        for lamp, power, kind in area.lights:
            d = lamp - places
            far = np.linalg.norm(d, axis=1)
            e = power / (2.2 + far * far * .42)
            free = np.mean([self.reaches(places, lamp + np.array(o), area.solid) for o in ((.3, .1, .1), (-.1, .3, -.15), (-.25, -.2, .2), (.1, -.3, 0))], 0)
            e = e * (.22 + (.13 + .65 * np.maximum(0, d @ face.normal / np.maximum(far, 1e-6))) * free)
            total, warm = total + e, warm + e * kind
        warm = np.clip(warm / total, -1, 1)[:, None]
        tint = np.where(warm > 0, TINTS[1] + (TINTS[0] - TINTS[1]) * np.minimum(warm * 1.6, 1), TINTS[1] + (TINTS[2] - TINTS[1]) * np.minimum(-warm * 1.6, 1))
        rgb = (np.minimum(total, 1.25)[:, None] * tint).reshape(n, n, 3)
        k = np.arange(128) / 8
        i, f = k.astype(int), k % 1
        rgb = rgb[i] * (1 - f)[:, None, None] + rgb[i + 1] * f[:, None, None]
        return rgb[:, i] * (1 - f)[None, :, None] + rgb[:, i + 1] * f[None, :, None]

    @staticmethod
    def reaches(places, lamp, solid):
        """1 where nothing stands between"""
        d, free = lamp - places, np.ones(len(places))
        d = np.where(np.abs(d) < 1e-9, 1e-9, d)
        for x0, x1, y0, y1, low, top in solid:
            a, b = (np.array([x0, y0, low]) + .04 - places) / d, (np.array([x1, y1, top]) - .04 - places) / d
            first, last = np.minimum(a, b).max(1), np.maximum(a, b).min(1)
            free[(first < last) & (last > .01) & (first < .97)] = 0
        return free


def pages(name):
    """With its margins: one period in full detail, two of them in half, four in a quarter"""
    t = TEXTURES[name][0]
    small = lambda k: np.tile(t.reshape(PERIOD // k, k, PERIOD // k, k, 3).mean((1, 3)), (k, k, 1))
    return [np.pad(small(k), ((MARGIN, MARGIN), (MARGIN, MARGIN), (0, 0)), mode="wrap") for k in (1, 2, 4)]


def film(places):
    """The pictures' places along the route, 0 to 1 -> metres, and the room each belongs to:
    a passage to the one behind it, the triangles change at its threshold"""
    route, areas = Route(), castle()
    places = places * route.long
    home = []
    for x, y in route.at(places):
        inside = [k for k, a in enumerate(areas) if a.box[0] <= x <= a.box[1] and a.box[2] <= y <= a.box[3]]
        home.append(inside[0])
    home = np.array(home)
    return route, areas, places, np.where(home % 2 == 1, (home + 1) % len(areas), home)


def main(out, rate=7.142857, sheet=None):
    seconds = Route().long / SPEED
    n = round(seconds * rate)
    places = np.arange(n) / n
    with Pool(len(castle()) // 2) as pool:
        for final in False, True:
            route, areas, metres, owner = film(places)
            jobs = [np.flatnonzero(owner == k) for k in range(0, len(areas), 2)]
            ready = pool.map(section, [(2 * k, metres[those]) for k, those in enumerate(jobs)])
            if not final:
                cost = np.concatenate([part[-1] for part in ready])[np.argsort(np.concatenate(jobs))]
                places, steps = timetable(places, cost, seconds, SPARE)
    scene = Scene(WIDTH, HEIGHT, 50 / steps.mean())
    scene.steps = steps
    texels = (Painted if LIT else Texels)(scene, areas)
    objects = {}
    for number, (room, tiles, closest, gaps, wrong, _) in enumerate(ready):
        if number:
            scene.new_set()
        objects[room] = []
        for area in sorted({t.area for t in tiles}):
            for part in FACTOR:
                those = [(t, c) for t, c in zip(tiles, closest) if t.area == area and t.part == part]
                if not those:
                    continue
                x0, x1, y0, y1 = areas[area].box
                centre = np.array([(x0 + x1) / 2, (y0 + y1) / 2, 0])
                words = np.rint((np.array([t.corners for t, _ in those]) - centre) * UNITS).astype(int)
                points, index = np.unique(words.reshape(-1, 3), axis=0, return_inverse=True)
                first, index = scene.add_object(points), index.reshape(-1, 4)
                objects[room].append((area, part, centre))
                for (t, near), corners in zip(those, index):
                    base = np.floor(t.uv.min(0) + 1e-6)
                    less = 0 if (t.uv.max(0) - base <= 1.001).all() and near < SHARP[0] else 1 if near < SHARP[1] else 2
                    if LIT and near > 1e8:      # never seen from here: a corner of one is enough
                        base, corners_uv = base * 0, np.zeros((4, 2))
                    else:
                        corners_uv = t.uv - base
                    table, page, place = texels.get(t, base, less)
                    uv = np.rint(corners_uv * (PERIOD >> less) + MARGIN - .5).astype(int) + place
                    for f in TRIANGLES:
                        f = list(f)
                        if len(set(corners[f].tolist())) == 3:
                            scene.add_triangle(first + corners[f][::-1], uv[f][::-1], table, page)
        print("%-10s %2d pictures, sees %2d areas: %4d triangles, %4d vertices; at most %d pixels missing, %d in the wrong order" % (
            ("gatehouse", "hall", "library", "chapel", "cloister", "armoury", "cellar")[room // 2], (owner == room).sum(),
            len({t.area for t in tiles}), len(scene.tri), scene.vertex_count, gaps, wrong))
    print("%.0f m, %d pictures, %d lit textures" % (route.long, len(metres), len(texels.tables)))
    dark = np.full((HEIGHT, WIDTH), int(rgb565([44, 40, 36])))
    names, triangles = list(objects), max(len(s["tri"]) for s in scene.sets)
    for n, (s, room) in enumerate(zip(metres, owner)):
        scene.use(names.index(room))
        eye, turn = route.camera(s)
        matrices = []
        for area, part, centre in objects[room]:
            f = factor(part, area, room, len(areas))
            if part == "flame%d" % (n & 1):
                matrices.append([-30000] + [0] * 11)
            else:
                matrices.append(scene.matrix(turn * f, turn @ (centre - eye) * f * UNITS, FX, FY))
        scene.add_frame(matrices, None, ("dark", dark), level=None if LIT else np.zeros(triangles, np.uint8))
    scene.write(out)


def look(rate, path):
    """What it should look like: every 9th picture"""
    n = round(Route().long / SPEED * rate)
    _, _, places, owner = film(np.arange(n) / n)
    picks = list(range(0, n, max(1, n // 24)))[:24]
    with Pool(8) as pool:
        tiles = pool.starmap(preview, [(places[n], int(owner[n])) for n in picks])
    rows = [np.concatenate(tiles[k:k + 6], 1) for k in range(0, len(tiles), 6)]
    Image.fromarray(np.concatenate(rows)).save(path)


def preview(s, home):
    areas, (eye, turn) = castle(), Route().camera(s)
    tiles = [t for n, a in enumerate(areas) for part, those in a.parts.items() if part != "flame1" for f in those for t in cut_up(f, n, part)]
    own, w = draw(seen_by(tiles, eye, turn, home, len(areas)))
    out = np.zeros((HEIGHT, WIDTH, 3))
    for k in np.unique(own[own >= 0]):
        t, on = tiles[k // 2], own == k
        uv = w[on] @ t.uv[list(TRIANGLES[k & 1])]
        level, tint = lit(t, areas)
        colour = BRIGHT[t.face.tex] if level == 100 else STEPS[level] * TINTS[tint]
        x, y = ((uv[:, i] % 1 * PERIOD).astype(int) % PERIOD for i in (0, 1))
        out[on] = TEXTURES[t.face.tex][0][y, x] * colour
    return np.uint8(np.clip(out, 0, 255))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--lit"]
    if len(args) == 3:
        look(float(args[1]), args[2])
    elif len(args) == 2:
        main(args[0], float(args[1]))
    else:
        raise SystemExit(__doc__)
