#!/usr/bin/env python3
"""The games of PlayStation's Demo One, of its Version 7 and of the Tomb Raider Trilogy demo disc as shows for TREX/ps1 (OPTIMIZATION.md
section 1.5d).

    make_show_demo.py [--height ROWS] NAME RUN_DIRECTORY OUTPUT_DIRECTORY

NAME is one of SHOWS below.  RUN_DIRECTORY is what tools/ps1ref/psx.cpp leaves of that program with
its option `corners`: see docs/demo-one.md.  Nothing of it may go into this repository.

The original decides where everything is, which surfaces it draws and in what order; that is taken
from its draw calls, with the corners as its geometry unit got them and the matrices
(tools/ps1ref/show.cpp).  The Falcon transforms, projects and draws what shows.  Compared with
make_ridge_demo.py this knows pictures of any width, light that changes across a surface, sprites
and lines, and surfaces that mix with what lies behind them.

Written to OUTPUT_DIRECTORY:
  scene.bin, scene.i   tables and sizes for ps1_demo.s
  model.inc            sizes and addresses for ps1_dsp.asm
  <NAME>.SND           the sound, if the run directory has it (sound.bin)
"""

import argparse
import heapq
import os
import re
import struct
import subprocess
from pathlib import Path
from types import SimpleNamespace as Show

import numpy as np

from make_manta_demo import RATE, resampled, screen
from make_ps1_demo import Blob, coverage
from make_ridge_demo import Memory, slots
from make_scene_demo import gapless

CLOCK = 33868800                        # the original's cycles a second
SOLID, HOLES, HALF, ADD, SUBTRACT, QUARTER, HALF_BLACK, QUARTER_BLACK = range(8)        # as in show.cpp
CODES = {HOLES: 0, HALF: 1, ADD: 2, SUBTRACT: 3, QUARTER: 2}    # and what the 68030 does, show.s
FLAT_HALF = 4                           # all of one colour
IDENTITY = 320, 0, 0, 0, 0, 0, 32768, 0, 0, 0, 32768, 0         # the screen's own corners: show.cpp
TIMES = {"picture": 84.7, "run": .0071, "triangle": .0525, "mixed run": .0160, "dot": .0032,         # ms
         "holes": .0022, "half": .0048, "light": .0041, "dark": .0049}
NEAR = 100                              # milliseconds, as far as another picture may stand in for one
COPY = 0x8000                           # a texture as large as on the screen, see ridge_dsp.asm
RAW = 0x808080
OPAQUE_BLACK = 0x0020                   # 0 is see-through
Y_ROOM = 0x4000 - 0x1280                # words of the DSP for matrices and quads
X_ROOM = 0x3EA9 - 0x80A
STEP_SHIFT = 3
RECORD = np.dtype([
    ("frame", "<u4"), ("op", "u1"), ("n", "u1"), ("kind", "u1"), ("mixed", "u1"), ("colour", "<u4", 4), ("u", "u1", 4), ("v", "u1", 4),
    ("clut", "<u2"), ("page", "<u2"), ("x", "<i2", 4), ("y", "<i2", 4), ("z", "<i2", 4), ("sx", "<i2", 4), ("sy", "<i2", 4),
    ("lens", "<u4"), ("pixels", "<i4", 2), ("spans", "<i4", 2), ("window", "<u4"), ("clip", "<i4", 4), ("state", "<u4"), ("through", "<u4")])

# columns, lines: the original's picture.  parts: its pictures from the first to the last.
# soft: bytes for textures with the light of each corner in them; flat: for those with one light; step: how
# fine both are, of 128.  matrices: most in a picture.  late: milliseconds that its pictures take longer
# than cost() says.
SHOWS = {
    "nba": Show(columns=512, lines=256, parts=[(52, 1498)], soft=1500000, flat=4000000, step=(8, 5), matrices=96, late=13),
    "derby": Show(columns=320, lines=256, parts=[(24, 2099)], soft=1500000, flat=4000000, step=(8, 5), matrices=128, late=-9),
    "loaded": Show(columns=320, lines=256, parts=[(3186, 4690)], soft=5000000, flat=3500000, step=(8, 5), matrices=32, late=5),
    "toshinden": Show(columns=640, lines=240, parts=[(1196, 1290), (1426, 2518)], soft=3000000, flat=4000000, step=(12, 12), matrices=80, late=-9),
    "wipeout": Show(columns=320, lines=256, parts=[(100, 1500)], soft=2500000, flat=4500000, step=(8, 4), matrices=32, late=3),
    "light": Show(columns=320, lines=256, parts=[(60, 1500)], soft=3000000, flat=4000000, step=(16, 16), matrices=64, late=-13),
    "tr1": Show(columns=368, lines=256, parts=[(40, 1054)], soft=3000000, flat=4000000, step=(8, 5), matrices=64, late=1),
    "tr2": Show(columns=368, lines=256, parts=[(384, 1255)], soft=3000000, flat=4000000, step=(8, 5), matrices=64, late=2),
    "tr3": Show(columns=512, lines=256, parts=[(244, 1438)], soft=3000000, flat=4000000, step=(8, 5), matrices=64, late=-6),
    "crash": Show(columns=512, lines=256, parts=[(62, 1290)], soft=3000000, flat=4000000, step=(8, 5), matrices=64, late=-6),
    "spyro": Show(columns=512, lines=256, parts=[(332, 1550)], soft=3000000, flat=4000000, step=(8, 5), matrices=64, late=3),
    "medievil": Show(columns=512, lines=256, parts=[(200, 900), (1185, 1940)], soft=3000000, flat=4000000, step=(8, 5), matrices=64, late=5),
    "tombi": Show(columns=320, lines=256, parts=[(1745, 3390)], soft=3000000, flat=4000000, step=(8, 5), matrices=64, late=-2),
    "tekken": Show(columns=368, lines=480, parts=[(2146, 3526)], soft=3000000, flat=4000000, step=(8, 5), matrices=96, late=3),
    "groove": Show(columns=512, lines=256, parts=[(2716, 3231), (4330, 5225)], soft=3000000, flat=4000000, step=(8, 5), matrices=96, late=3),
    "kula": Show(columns=320, lines=256, parts=[(320, 2950)], soft=3000000, flat=4000000, step=(8, 5), matrices=64, late=1),
    "gt": Show(columns=320, lines=240, parts=[(260, 1690)], soft=3000000, flat=4000000, step=(8, 5), matrices=96, late=7),
}


class Memory(Memory):
    """The original's video memory after so many uploads: a program may load while it draws"""

    def after(self, count):
        while self.done < count:
            _, x, y, d = self.uploads[self.done]
            self.done += 1
            at = slice(y, y + d.shape[0]), slice(x, x + d.shape[1])
            new = self.words[at] != d
            self.words[at] = d
            self.stamp[at][new] = self.done


def cost(p, dots, first, count):
    """Milliseconds for each of the pictures from FIRST on at 256x240, as measured with these shows
    (cycle-exact Hatari bb1c5b80, all pictures of all seventeen, within 10 ms; OPTIMIZATION.md section 1.5f)"""
    f = p["frame"].astype(int) - first
    f, p = f[(f >= 0) & (f < count)], p[(f >= 0) & (f < count)]
    pixels, runs = p["pixels"].sum(1), p["spans"].sum(1)
    mixed = (p["kind"] > SOLID) & (p["kind"] < HALF_BLACK)
    out = np.array([len(dots.get(k, ())) for k in range(first, first + count)]) * TIMES["dot"] + TIMES["picture"]
    for name, value in (("run", runs * ~mixed), ("mixed run", runs * mixed), ("triangle", (p["pixels"] > 0).sum(1)),
                        ("holes", pixels * (p["kind"] == HOLES)), ("half", pixels * (p["kind"] == HALF)),
                        ("light", pixels * ((p["kind"] == ADD) | (p["kind"] == QUARTER))), ("dark", pixels * (p["kind"] == SUBTRACT))):
        out = out + np.bincount(f, value, count) * TIMES[name]
    return out


def schedule(show, p, dots, times, extra):
    """Pictures of the run and how long each stays, in seconds.  Not always the nearest one: one so many
    milliseconds before or after it has to save as many"""
    out, drawn = [], np.unique(p["frame"][p["op"] > 0])
    for first, last in show.parts:
        ms = cost(p, dots, first, last - first + 1) + show.late + extra
        bare = ~np.isin(np.arange(first, last + 1), drawn)      # the program was late, and nothing was drawn
        at = times[first:last + 2] - times[first]
        t, end, i = 0., at[-1], -1
        while t < end - .06:
            off = np.abs(at[:-1] - t) * 1000 + bare * 1e5
            i = i + 1 + int((off + np.where(off <= NEAR, ms, 1e6))[i + 1:].argmin()) if i < last - first else i
            out.append([first + i, ms[i] / 1000])
            t += ms[i] / 1000
        out[-1][1] += end - t           # so that the sound stays with the pictures
    return out


def distant(p, show, height):
    """How often the columns and the rows of each surface's texture can be halved until its texels are
    no smaller than the Falcon's pixels: whole powers of two in how fast U and V change on the screen"""
    x, y = p["sx"] * 256. / show.columns, p["sy"] * float(height) / show.lines
    out = []
    for w in p["u"].astype(float), p["v"].astype(float):
        least = np.full(len(p), 1e9)
        for a, b, c in ((0, 1, 2), (1, 3, 2)):
            x1, y1, w1, x2, y2, w2 = (k[:, m] - k[:, a] for m in (b, c) for k in (x, y, w))
            cross = x1 * y2 - x2 * y1
            speed = np.hypot(w1 * y2 - w2 * y1, w2 * x1 - w1 * x2) / np.maximum(np.abs(cross), 1e-9)
            ok = (np.abs(cross) > .5) & ((a == 0) | (p["n"] == 4))
            least = np.where(ok, np.minimum(least, speed), least)
        least[least == 1e9] = 1
        out.append(np.clip(np.floor(np.log2(np.maximum(least, 1)) + .2), 0, 3).astype(int))
    return np.stack(out, 1)


def coded(c, seen, kind):
    """Texels as the 68030 needs them.  c: colours 0..31 each, seen: which of them show at all"""
    if kind in (QUARTER, QUARTER_BLACK):
        c = c / 4
    w = screen(c)
    if kind == SOLID:
        return w.astype(np.uint16)
    if kind in (HALF, HALF_BLACK):
        w = w >> 1 & 0x7BEF
    if kind in (HOLES, HALF):
        w = np.where(w == 0, OPAQUE_BLACK, w)
    return np.where(seen, w, 0).astype(np.uint16)


class Textures:
    """The original's textures as pieces of screen words, 256 to a row"""

    def __init__(self, show, height):
        self.show, self.height = show, height
        self.versions, self.cut, self.levels = {}, {}, {}
        self.worth = {}                 # of light in the corners
        self.soft = set()
        self.lights = {}                # texture and part: {its one light, its corners' if they differ: pixels}
        self.instead = {}               # texture, part, light: the one that it gets
        self.own = {}                   # name: number of a picture
        self.pictures = []
        self.union = {}                 # texture: {part: number}, of textures that many surfaces share
        self.whole = {}
        self.pieces = []                # (texture's key, part) by number, or a picture

    # ---- The original's side ----
    def version(self, page, clut, u, v):
        """The key of the texture with these corners and its part.  The key's last part tells versions
        apart: the original loads others as it goes on."""
        rect, now = (min(v), min(u), max(v), max(u)), self.memory.done
        k = now, page, clut, rect
        version = self.versions.get(k)
        if version is None:
            rows, columns, x, y = self.where(page, rect)
            depth = page >> 7 & 3
            cx, cy = (clut & 63) * 16, clut >> 6 & 511
            stamp = self.memory.stamp[np.ix_(y + rows, x + np.unique(columns >> max(0, 2 - depth)) & 1023)].max()
            if depth < 2:
                stamp = max(stamp, self.memory.stamp[cy, cx:cx + (256 if depth else 16)].max())
            version = self.versions[k] = int(stamp)
        return (page, clut, version), rect

    @staticmethod
    def inside(window):
        """Which of 256 rows or columns the GPU takes for each: bits 0-4 of these are fixed (in eights),
        to what bits 10-14 say"""
        fixed, to = (window & 31) * 8, (window >> 10 & 31) * 8
        return np.arange(256) & ~fixed | to & fixed

    def where(self, page, rect):
        rows, columns = (np.unique(self.inside(page >> k)[a:b + 1]) for k, a, b in ((14, rect[0], rect[2]), (9, rect[1], rect[3])))
        return rows, columns, (page & 15) * 64, (page >> 4 & 1) * 256

    def texels(self, page, clut, rows, columns):
        """The words, 15 bits and the one for see-through, at ROWS x COLUMNS"""
        rows, columns = self.inside(page >> 14)[rows], self.inside(page >> 9)[columns]
        x, y, depth, m = (page & 15) * 64, (page >> 4 & 1) * 256, page >> 7 & 3, self.memory.words
        if depth >= 2:
            return m[np.ix_(y + rows, x + columns & 1023)]
        w = m[np.ix_(y + rows, x + (columns >> 2 - depth) & 1023)].astype(int)
        t = w >> (columns & 1) * 8 & 255 if depth else w >> (columns & 3) * 4 & 15
        return m[clut >> 6 & 511, ((clut & 63) * 16 + t) & 1023]

    def colours(self, page, clut, rows, columns, part):
        """Colours 0..31 and which show, of PART of a texture: 0 = all of it, 1 = only what does not mix with
        what is behind it, 2 = only what does"""
        w = self.texels(page, clut, rows, columns).astype(int)
        seen = w != 0
        if part:
            seen &= (w >> 15 == 1) == (part == 2)
        return np.stack([w & 31, w >> 5 & 31, w >> 10 & 31], -1).astype(float), seen

    # ---- First time round: what is there ----
    @staticmethod
    def corners(p):
        colour = [[c >> k & 255 for k in (0, 8, 16)] for c in p["colour"].tolist()[:p["n"]]]
        if p["op"] & 5 == 5 or colour == [[128] * 3] * len(colour):
            return None                         # as it is
        return colour

    def sprite(self, p):
        """Its size in the Falcon's pixels if it is one that the original does not scale"""
        if not p["mixed"] & 2 or not p["op"] & 4:
            return None
        w, h = int(p["sx"][1]) - int(p["sx"][0]), int(p["sy"][2]) - int(p["sy"][0])
        if p["op"] >> 5 == 3 or max(abs(int(p["u"][1]) - int(p["u"][0]) - w), abs(int(p["v"][2]) - int(p["v"][0]) - h)) <= 1:
            n, m = -int(np.floor(-(int(p["x"][1]) - int(p["x"][0])) * .4)), int(p["y"][2]) - int(p["y"][0])
            n = int(round((int(p["x"][1]) - int(p["x"][0])) * .4))
            if 0 < n < 256 and 0 < m < 256 and w > 0 and h > 0:
                # where its first pixel's middle lies: an unscaled picture has few such places
                left = round((int(p["x"][0]) + 161) * .4 + .1)
                top = int(p["y"][0]) + self.height // 2
                a = left * self.show.columns / 256 - int(p["sx"][0])
                b = top * self.show.lines / self.height - int(p["sy"][0])
                return n, m, w, h, round(a, 3), round(b, 3)
        return None

    def light(self, colour, step):
        return tuple(tuple(int(k + step / 2) // step for k in c) for c in colour)

    def look(self, p, level):
        """First every use: how near do they come, and which deserve the light of their corners?"""
        pixels = int(p["pixels"].sum())
        colour = self.corners(p)
        if not p["op"] & 4:
            k = self.gradient(p)
            if k:
                span = max(max(c) - min(c) for c in zip(*k[1])) * self.show.step[0]
                self.worth[k] = self.worth.get(k, 0) + pixels * span
            return
        if self.sprite(p):
            return
        u, v = p["u"].tolist()[:p["n"]], p["v"].tolist()[:p["n"]]
        key, rect = self.version(int(p["page"]) & 0x1FF | int(p["window"]) << 9, int(p["clut"]), u, v)
        levels = self.levels.setdefault(key, {})
        levels[rect] = tuple(map(min, level, levels.get(rect, (9, 9))))
        if colour:
            soft, k = self.light(colour, self.show.step[0]), None
            if len(set(soft)) > 1:
                k = key, tuple(u), tuple(v), soft
                span = max(max(c) - min(c) for c in zip(*colour))
                self.worth[k] = self.worth.get(k, 0) + pixels * span
            lights, k = self.lights.setdefault((key, rect), {}), (self.one(colour), k)
            lights[k] = lights.get(k, 0) + pixels

    def one(self, colour):
        """The light of a surface that has the same everywhere"""
        return tuple(int(k / self.show.step[1] + .5) for k in np.mean(colour, 0))

    def choose(self, most):
        """The levels: what a nearer use has anyway takes no more room.  And the soft ones: as many as there is
        room for, those first that change most over most pixels for their size"""
        for levels in self.levels.values():
            for level in sorted(set(levels.values()), key=sum):
                have = np.zeros((256, 256), bool)
                for (v0, u0, v1, u1), k in levels.items():
                    if k == level:
                        have[v0:v1 + 1, u0:u1 + 1] = True
                for (v0, u0, v1, u1), k in levels.items():
                    if k != level and k[0] >= level[0] and k[1] >= level[1] and have[v0:v1 + 1, u0:u1 + 1].all():
                        levels[v0, u0, v1, u1] = level
        size = {}
        for k in self.worth:
            if k[0] == "grad":
                size[k] = (k[2] + 2) * (k[3] + 2) * 2 + 40
                continue
            key, u, v, _ = k
            level = self.levels[key][min(v), min(u), max(v), max(u)]
            size[k] = ((max(u) - min(u) >> level[0]) + 3) * ((max(v) - min(v) >> level[1]) + 3) * 2 + 40
        total = 0
        for k in sorted(self.worth, key=lambda k: -self.worth[k] / size[k]):
            if total + size[k] > most:
                break
            total += size[k]
            self.soft.add(k)
        print("light in the corners: %d kinds of surfaces, %d bytes; %d of them get it, %d bytes, %.0f%% of what there is to see" % (
            len(size), sum(size.values()), len(self.soft), total,
            100 * sum(self.worth[k] for k in self.soft) / max(1, sum(self.worth.values()))))

        self.merge(self.show.flat)

    def merge(self, most):
        """One light: where there is no room for all, a texture's lights that are nearly the same become one,
        first those where that changes the fewest pixels the least for the bytes it saves"""
        heap, total, before = [], 0, 0

        def nearest(item, a):
            lights = left[item]
            b = min((sum(map(abs, np.subtract(a, k))), k) for k in lights if k != a)
            heapq.heappush(heap, (b[0] * lights[a] / size[item], item, a, b[1], lights[a]))
        left, size = {}, {}
        for item, uses in self.lights.items():
            lights = {}
            for (light, soft), pixels in uses.items():
                if soft not in self.soft:
                    lights[light] = lights.get(light, 0) + pixels
            if lights:
                level, (v0, u0, v1, u1) = self.levels[item[0]][item[1]], item[1]
                left[item], size[item] = lights, ((u1 - u0 >> level[0]) + 1) * ((v1 - v0 >> level[1]) + 1) * 2
                total += size[item] * len(lights)
        before, count, group = total, sum(map(len, left.values())), {}
        for item, lights in left.items():
            for a in lights:
                if len(lights) > 1:
                    nearest(item, a)
        while total > most and heap:
            _, item, a, b, pixels = heapq.heappop(heap)
            lights = left[item]
            if lights.get(a) != pixels:         # it is gone or has more pixels now
                continue
            if b not in lights:
                if len(lights) > 1:
                    nearest(item, a)
                continue
            lights[b] += lights.pop(a)
            group.setdefault((item, b), []).extend([a] + group.pop((item, a), []))
            total -= size[item]
            if len(lights) > 1:
                nearest(item, b)
        for (item, b), all_of_them in group.items():
            for a in all_of_them:
                self.instead[(*item, a)] = b
        print("one light: %d textures with %d lights, %d bytes; now %d, %d bytes" % (
            len(left), count, before, sum(map(len, left.values())), total))

    # ---- Second time: make them ----
    def picture(self, name, make):
        if name not in self.own:
            self.own[name] = len(self.pictures)
            self.pictures.append(make())
        return "own", self.own[name]

    @staticmethod
    def across(u, v, rows, columns, values):
        """VALUES of the three or four corners at U, V, spread over ROWS x COLUMNS as the GPU does: 0 1 2, then 1 2 3"""
        rows, columns = np.meshgrid(rows, columns, indexing="ij")
        values = np.asarray(values, float)
        out, done = np.zeros((*rows.shape, values.shape[1])), np.zeros(rows.shape, bool)
        out[:] = values.mean(0)
        for a, b, c in ((0, 1, 2), (1, 3, 2))[:len(u) - 2]:
            size = (u[b] - u[a]) * (v[c] - v[a]) - (u[c] - u[a]) * (v[b] - v[a])
            if size:
                i = ((columns - u[a]) * (v[c] - v[a]) - (u[c] - u[a]) * (rows - v[a])) / size
                j = ((u[b] - u[a]) * (rows - v[a]) - (columns - u[a]) * (v[b] - v[a])) / size
                here = ~done if a else np.ones(rows.shape, bool)
                out[here] = (values[a] + i[..., None] * (values[b] - values[a]) + j[..., None] * (values[c] - values[a]))[here]
                done |= (i >= -1e-6) & (j >= -1e-6) & (i + j <= 1 + 1e-6)
        return np.clip(out, values.min(0), values.max(0))

    @staticmethod
    def halved(c, seen, level):
        """Colours of the mean of 1 << level texels; half of them have to show"""
        n, m = c.shape[0] >> level[1], c.shape[1] >> level[0]
        if level == (0, 0):
            return c, seen
        a, b = 1 << level[1], 1 << level[0]
        c, seen = c[:n * a, :m * b].reshape(n, a, m, b, 3), seen[:n * a, :m * b].reshape(n, a, m, b)
        count = seen.sum((1, 3))
        return (c * seen[..., None]).sum((1, 3)) / np.maximum(count, 1)[..., None], count * 2 >= a * b

    def surface(self, p, level):
        """What a surface looks like: a list of (texture, U, V, how it mixes or None, as large as on the screen)"""
        kind, colour, n = int(p["kind"]), self.corners(p), int(p["n"])
        if not p["op"] & 4:
            return [self.plain(p, kind)]
        parts = [(kind, 2), (HOLES, 1)] if kind >= HALF and p["mixed"] & 1 else [(kind, 2 if HALF <= kind < HALF_BLACK else 0)]
        page, clut = int(p["page"]) & 0x1FF | int(p["window"]) << 9, int(p["clut"])
        u, v = p["u"].tolist()[:n], p["v"].tolist()[:n]
        out = []
        sprite = self.sprite(p)
        if sprite:
            key, rect = self.version(page, clut, [u[0], min(255, u[0] + sprite[2] - 1)], [v[0], min(255, v[0] + sprite[3] - 1)])
            for kind, part in parts:
                soft = self.light(colour, 4) if colour else None
                part += 4 * int(p["mixed"] & 4 > 0)
                name = "sprite", key, u[0], v[0], sprite, soft, kind, part
                number = self.picture(name, lambda: self.scaled(page, clut, u[0], v[0], sprite, colour, kind, part))
                w, h = sprite[:2]
                a, b = int(w < 254), int(h < 254)
                out.append((number, [a, a + w, a, a + w], [b, b, b + h, b + h], CODES.get(kind), kind == SOLID))
            return out
        key, rect = self.version(page, clut, u, v)
        level = self.levels[key][rect]
        soft = self.light(colour, self.show.step[0]) if colour else None
        low = [k >> level[0] for k in u], [k >> level[1] for k in v]
        if soft and len(set(soft)) > 1 and (key, tuple(u), tuple(v), soft) in self.soft:
            for kind, part in parts:
                part += 4 * int(p["mixed"] & 4 > 0)
                name = "soft", key, tuple(u), tuple(v), soft, kind, part, level
                number = self.picture(name, lambda: self.lit(page, clut, u, v, rect, soft, level, kind, part, self.show.step[0]))
                out.append((number, *self.local(low), CODES.get(kind), False))
            return out
        flat = None
        if soft:
            flat = self.one(colour)
            flat = self.instead.get((key, rect, flat), flat)
        for kind, part in parts:
            if kind != SOLID or p["mixed"] & 4:  # its rim must not show what lies beside it
                part += 4 * int(p["mixed"] & 4 > 0)
                name = "cut", key, rect, flat, kind, part, level
                number = self.picture(name, lambda: self.lit(page, clut, u, v, rect, flat and [flat] * n, level, kind, part, self.show.step[1]))
                out.append((number, *self.local(low), CODES.get(kind), False))
                continue
            k = key, flat, level
            if k not in self.union:
                self.union[k] = {}
                self.whole[k] = self.lit(page, clut, [0, 255], [0, 255], (0, 0, 255, 255), flat and [flat], level, SOLID, 0, self.show.step[1], 0)
            part = tuple(w >> level[1 - i % 2] for i, w in enumerate(rect))
            self.union[k][part] = 0
            out.append((("union", k, part), *low, None, False))
        return out

    @staticmethod
    def local(low):
        """U and V in a piece that begins one texel left of and above them; it may be 256 wide"""
        return tuple([k - min(w) + (max(w) - min(w) < 254) for k in w] for w in low)

    def lit(self, page, clut, u, v, rect, light, level, kind, part, step, rim=1):
        """The texels of RECT with light, one more at each side that is like those beside it"""
        v0, u0, v1, u1 = (rect[0] >> level[1] << level[1], rect[1] >> level[0] << level[0],
                          (rect[2] >> level[1]) + 1 << level[1], (rect[3] >> level[0]) + 1 << level[0])
        rows, columns = np.arange(v0, v1), np.arange(u0, u1)
        c, seen = self.colours(page, clut, rows, columns, part & 3)
        if part & 4:                            # what is see-through looks like the texels beside it
            for _ in range(max(seen.shape)):
                if seen.all() or not seen.any():
                    break
                wide, there = np.pad(c * seen[..., None], ((1, 1), (1, 1), (0, 0))), np.pad(seen, 1).astype(float)
                near = [(slice(a, a + c.shape[0]), slice(b, b + c.shape[1])) for a, b in ((0, 1), (2, 1), (1, 0), (1, 2))]
                count = sum(there[k] for k in near)
                fill = ~seen & (count > 0)
                c[fill] = (sum(wide[k] for k in near) / np.maximum(count, 1)[..., None])[fill]
                seen = seen | fill
        c = c * 8
        if light:
            light = np.array(light, float) * step
            c = c * (light[0] if len(set(map(tuple, light))) == 1 else self.across(u, v, rows, columns, light)) / 128
        c = np.minimum(c, 255) / 8
        c, seen = self.halved(c, seen if kind != SOLID else np.ones(seen.shape, bool), level)
        out = coded(np.minimum(c, 31), seen, kind)
        if rim:
            out = np.pad(out, [(int(n < 255),) * 2 for n in out.shape], "edge")
        return out

    def scaled(self, page, clut, u0, v0, sprite, colour, kind, part):
        """A sprite in the Falcon's pixels: what each of them covers, by area"""
        n, m, w, h, left, top = sprite
        rows, columns = np.minimum(v0 + np.arange(h), 255), np.minimum(u0 + np.arange(w), 255)
        c, seen = self.colours(page, clut, rows, columns, part & 3)
        if colour:
            light = np.array(colour, float)
            if len(light) > 1:
                light = self.across([0, w, 0, w], [0, 0, h, h], np.arange(h), np.arange(w), light)
            c = np.minimum(c * 8 * light / 128, 255) / 8
        seen = np.ones(seen.shape) if kind == SOLID and not part & 4 else seen.astype(float)

        def shares(count, size, start, wide):   # how much of each of SIZE lies in each of COUNT
            a = start + np.arange(count)[:, None] * wide
            if kind != SOLID:                   # letters: sharper, only its middle
                a, wide = a + wide * .2, wide * .6
            k = np.arange(size)[None]
            s = np.clip(np.minimum(a + wide, k + 1) - np.maximum(a, k), 0, None)
            return s / np.maximum(s.sum(1, keepdims=True), 1e-9)
        r, q = shares(m, h, top, self.show.lines / self.height), shares(n, w, left, self.show.columns / 256)
        total = r @ seen @ q.T
        c = np.stack([r @ (c[..., k] * seen) @ q.T for k in range(3)], -1) / np.maximum(total, 1e-9)[..., None]
        out = coded(np.minimum(c, 31), total >= .45, kind)
        return np.pad(out, [(int(k < 254),) * 2 for k in out.shape], "edge")

    def gradient(self, p):
        """The name of the picture of a surface without a texture whose corners differ: their colours and its size,
        which is no larger than on the screen.  None if it has one colour"""
        if not p["op"] & 16 and p["op"] >> 5 != 2:
            return None
        soft = self.light([[c >> k & 255 for k in (0, 8, 16)] for c in p["colour"].tolist()[:p["n"]]], self.show.step[0])
        most = max(max(c) - min(c) for c in zip(*soft)) + 1
        if most < 2:
            return None
        k = slice(0, int(p["n"]))
        extent = max(np.ptp(p["sx"][k].astype(float)) * 256 / self.show.columns, np.ptp(p["sy"][k].astype(float)) * self.height / self.show.lines)
        n = max(2, 1 << int(np.log2(max(2, min(16, most * self.show.step[0] / 8, extent))) + .5))
        return "grad", soft, n, n, int(p["kind"])

    def plain(self, p, kind):
        """Without a texture: one colour, or one that runs across it"""
        name = self.gradient(p)
        if name is None or name not in self.soft:
            colour = [[c >> k & 255 for k in (0, 8, 16)] for c in p["colour"].tolist()[:p["n"]]]
            if name is None:
                colour = colour[:1]
            step = 1 if name is None else self.show.step[1] / 2
            c = np.minimum(np.rint(np.mean(colour, 0) / step) * step / 8, 31)
            w = int(coded(c, True, kind))
            number = self.picture(("flat", w), lambda: np.full((2, 2), w, np.uint16))
            return number, [0] * 4, [0] * 4, FLAT_HALF if kind == HALF else CODES.get(kind), False
        soft, n = name[1:3]
        u, v = [1, n, 1, n][:len(soft)], [1, 1, n, n][:len(soft)]
        number = self.picture(name, lambda: coded(np.minimum(self.across(
            u, v, np.arange(n + 2), np.arange(n + 2), np.array(soft, float) * self.show.step[0] / 8), 31), np.ones((n + 2, n + 2), bool), kind))
        return number, u, v, CODES.get(kind), False

    # ---- Where they go ----
    def place(self):
        """The strip and where each number begins; the numbers of the pictures come first"""
        pieces, origin = list(self.pictures), [(0, 0)] * len(self.pictures)
        for key, used in self.union.items():
            whole = self.whole[key]
            box = np.array(list(used))          # a texel more all around, as steps are rounded
            box = np.concatenate((np.maximum(box[:, :2] - 1, 0), np.minimum(box[:, 2:] + 2, whole.shape)), 1)
            left = np.ones(len(box), bool)
            while left.any():                   # what touches is one piece
                part = left & (np.cumsum(left) == 1)
                while True:
                    v0, u0, v1, u1 = box[part, 0].min(), box[part, 1].min(), box[part, 2].max(), box[part, 3].max()
                    more = left & (box[:, 0] <= v1) & (box[:, 2] >= v0) & (box[:, 1] <= u1) & (box[:, 3] >= u0) | part
                    if (more == part).all():
                        break
                    part = more
                left &= ~part
                for rect, inside in zip(list(used), part):
                    if inside:
                        used[rect] = len(pieces)
                pieces.append(whole[v0:v1, u0:u1])
                origin.append((int(v0), int(u0)))
        same = {}                               # equal ones only once
        which = [same.setdefault((p.shape, p.tobytes()), len(same)) for p in pieces]
        first = {}
        for k, w in enumerate(which):
            first.setdefault(w, k)
        first = [first[w] for w in range(len(same))]
        sizes = [pieces[k].shape[::-1] for k in first]
        places = gapless(sizes)
        rows = max(r + s[1] for (r, _), s in zip(places, sizes))
        strip = np.zeros((rows, 256), ">u2")
        for (r, c), s, k in zip(places, sizes, first):
            strip[r:r + s[1], c:c + s[0]] = pieces[k]
        bases = [((places[w][0] - v) * 256 + places[w][1] - u) * 2 for w, (v, u) in zip(which, origin)]
        kinds = {}
        for name, k in self.own.items():
            kinds.setdefault(name[0], set()).add(which[k])
        for key, used in self.union.items():
            for k in set(used.values()):
                kinds.setdefault("union, lit" if key[1] else "union", set()).add(which[k])
        print("bytes:", {k: (len(v), sum(int(np.prod(sizes[i])) for i in v) * 2) for k, v in kinds.items()})
        print("texels: %d pieces, %d of them different, %.0f%% of %d bytes" % (
            len(pieces), len(same), 100 * sum(np.prod(s) for s in sizes) / strip.size, strip.nbytes))
        # equal ones with the same beginning are one texture
        numbers, table = {}, []
        final = [numbers.setdefault(b, len(numbers)) for b in bases]
        table = list(numbers)
        return strip, table, final


def project(p, m, height):
    """Corners on the screen by the DSP's arithmetic: x in 640ths less 160, y less the middle"""
    x, y, z = (p[k].astype(np.int64) for k in "xyz")
    m = m.astype(np.int64)[:, :, None]
    c2 = ((m[:, 0] << 15) + m[:, 1] * x + m[:, 2] * y + m[:, 3] * z) >> 15
    c0 = ((m[:, 4] << 15) + m[:, 5] * z + m[:, 6] * x + m[:, 7] * y) >> 15
    c1 = ((m[:, 8] << 15) + m[:, 9] * x + m[:, 10] * y + m[:, 11] * z) >> 15
    q = np.where(c2 <= 160, 131071, ((160 << 23) // np.maximum(c2, 1) + 32) >> 6)
    return (np.clip(160 + (c0 * q >> 16), -1024, 1023) - 160).astype(int), (
        np.clip(height // 2 + (c1 * q >> 16), -1024, 1023) - height // 2).astype(int)


def windows(quads, own):
    """The original can keep a surface inside a part of the picture; the DSP cannot.  So the other surfaces there,
    all of them rectangles, are cut around it and what lies outside comes before, that is nearer"""
    out, k = [], 0
    while k < len(quads):
        box = quads[k][-1]
        if box is None:
            out.append(quads[k])
            k += 1
            continue
        end = max(n for n in range(k, len(quads)) if quads[n][-1] == box) + 1
        inside, behind = quads[k:end], []
        for q in quads[end:]:
            behind += around(q, box, own)
        spills = any(q[4] != own or not_in(q, box) for q in inside)
        if spills:
            out += behind
        out += [q[:-1] + (None,) for q in inside]
        k = end
        if spills:                              # (what is behind it inside the box as well)
            continue
    return out


def not_in(q, box):
    x, y = q[0][0::3], q[0][1::3]
    return min(x) < box[0] - 3 or max(x) > box[2] + 3 or min(y) < box[1] or max(y) > box[3]


def around(q, box, own):
    """Those parts of rectangle Q that lie outside BOX"""
    corners, u, v, texture, mat, seen, mix, copy, _ = q
    x, y = corners[0::3], corners[1::3]
    if mat != own or x[0] != x[2] or x[1] != x[3] or y[0] != y[1] or y[2] != y[3]:
        return []
    x0, y0, x1, y1 = x[0], y[0], x[1], y[3]
    a, b, c, d = max(x0, min(x1, box[0])), max(y0, min(y1, box[1])), min(x1, max(x0, box[2])), min(y1, max(y0, box[3]))
    if a >= c or b >= d:
        return [q]
    out = []
    for l, t, r, m in (x0, y0, x1, b), (x0, d, x1, y1), (x0, b, a, d), (c, b, x1, d):
        if l < r and t < m:
            uu = [int(round(u[0] + (u[1] - u[0]) * (k - x0) / (x1 - x0))) for k in (l, r)]
            vv = [int(round(v[0] + (v[2] - v[0]) * (k - y0) / (y1 - y0))) for k in (t, m)]
            out.append(([l, t, 0, r, t, 0, l, m, 0, r, m, 0], uu * 2, [vv[0]] * 2 + [vv[1]] * 2, texture, mat, [True] * 2, mix, copy, None))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--height", type=int, default=240)
    ap.add_argument("--extra", type=float, default=13, help="milliseconds more for every picture: 10 for the sound, and a reserve")
    ap.add_argument("name", choices=SHOWS)
    ap.add_argument("run", type=Path)
    ap.add_argument("out", type=Path)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    show, a.run = SHOWS[a.name], a.run.resolve()

    # ---- What shows ----------------------------------------------------------
    parts = ",".join("%d-%d" % d for d in show.parts)
    shown, stamp = a.run / ("shown%d.bin" % a.height), a.run / ("shown%d.txt" % a.height)
    source, tool = Path(__file__).parent / "ps1ref/show.cpp", a.run / "show.exe"
    if not shown.exists() or shown.stat().st_mtime < source.stat().st_mtime or not stamp.exists() or stamp.read_text() != parts:
        subprocess.run([os.environ.get("CXX", "g++"), "-O2", "-std=c++17", "-static", "-o", tool,
                        source], check=True)
        subprocess.run([tool, a.run, shown, str(show.columns), str(show.lines), str(a.height), parts], check=True)
        stamp.write_text(parts)
    p = np.fromfile(shown, RECORD)
    lenses = np.fromfile(a.run / "lens.bin", "<i4").reshape(-1, 12)
    lenses = np.concatenate((lenses, [IDENTITY]))
    own = np.flatnonzero((lenses == IDENTITY).all(1))[0]
    for k, bits in ("u", 0), ("v", 5):          # what repeats: as far to the left and the top as it goes
        period = 256 - (p["window"] >> bits & 31).astype(int) * 8
        p[k] -= (p[k].min(1) // period * period)[:, None].astype("u1")
    times = [0.] * (p["frame"].max() + 3)
    for line in open(a.run / "log.txt"):
        found = re.match(r"frame (\d+) cycle (\d+)", line)
        if found and int(found[1]) < len(times):
            times[int(found[1])] = int(found[2]) / CLOCK
    times = np.array(times)
    # ---- What is too small for the DSP: pixels -------------------------------
    words, dots, at = np.fromfile(a.run / "dots.bin", "<u2"), {}, 0
    while at < len(words):
        n = int(words[at + 2]) + (int(words[at + 3]) << 16)
        place, w = words[at + 4:at + 4 + 2 * n].reshape(-1, 2).T.astype(int)
        order = np.argsort(place)
        colour = screen(np.stack([w & 31, w >> 5 & 31, w >> 10 & 31], -1).astype(float)).astype(int)
        dots[int(words[at]) + (int(words[at + 1]) << 16)] = ((place - 32768) << 16 | colour)[order]
        at += 4 + 2 * n
    pictures = schedule(show, p, dots, times, a.extra)
    seconds = sum(s for _, s in pictures)
    print("%d pictures in %.2f s: %.2f a second" % (len(pictures), seconds, len(pictures) / seconds))

    # ---- Surfaces and textures -----------------------------------------------
    levels = distant(p, show, a.height)
    first = np.searchsorted(p["frame"], [f for f, _ in pictures])
    last = np.searchsorted(p["frame"], [f + 1 for f, _ in pictures])
    textures = Textures(show, a.height)
    textures.memory = Memory(a.run / "uploads.bin")
    print("%d uploads into the video memory" % len(textures.memory.uploads))
    for (f, _), i, j in zip(pictures, first, last):
        for r, level in zip(p[i:j][::-1], levels[i:j][::-1].tolist()):      # in the original's order
            if r["op"]:
                textures.memory.after(r["state"])
                textures.look(r, level)
    textures.choose(show.soft)
    textures.memory = Memory(a.run / "uploads.bin")             # and once more from the start
    sx, sy = project(p, lenses[p["lens"]], a.height)
    taken, runs, heads = [], 0, 0

    def edges(r):
        """The part of the picture that a surface is kept in, None if that is all of it: as its corners are"""
        c = r["clip"]
        x0, x1 = (int(np.ceil(k * 256. / show.columns - .5)) for k in (c[0], c[2] + 1))
        y0, y1 = (int(np.ceil(k * float(a.height) / show.lines - .5)) for k in (c[1], c[3] + 1))
        if x0 <= 0 and x1 >= 256 and y0 <= 0 and y1 >= a.height:
            return None
        x0, x1, y0, y1 = max(x0, 0), min(x1, 256), max(y0, 0), min(y1, a.height)
        return int(np.floor(x0 * 2.5 - 1)) - 160, y0 - a.height // 2, int(np.floor(x1 * 2.5 - 1)) - 160, y1 - a.height // 2
    for (f, _), i, j in zip(pictures, first, last):
        lens, count = np.unique(p["lens"][i:j], return_counts=True)
        keep = {own} | set(lens[np.argsort(-count)][:show.matrices - 1].tolist())
        quads, special = [], 0
        for n in range(j - 1, i - 1, -1):
            r, level = p[n], tuple(levels[n].tolist())
            if not r["op"]:
                continue
            textures.memory.after(r["state"])
            four = (0, 1, 2, 3) if r["n"] == 4 else (0, 1, 2, 2)
            mat = int(r["lens"])
            if mat in keep:
                corners = [int(r[k][q]) for q in four for k in "xyz"]
            else:                               # one matrix less, for its corners on the screen
                mat, corners = own, [w for q in four for w in (int(sx[n, q]), int(sy[n, q]), 0)]
            for texture, u, v, mix, copy in textures.surface(r, level)[::-1]:
                if mix in (0, 1, 2, 3) and not textures.pictures[texture[1]].any():
                    continue                    # nothing of it shows
                u, v = [u[q % len(u)] if len(u) == 4 else u[min(q, 2)] for q in four], [v[q] if len(v) == 4 else v[min(q, 2)] for q in four]
                quads.append((corners, u, v, texture, mat, (r["pixels"] > 0).tolist(), mix, copy, edges(r)))
                if mix is not None:
                    special += int(r["spans"].sum())
                    heads = max(heads, sum(1 for q in quads if q[6] is not None) * 2)
        runs = max(runs, special)
        quads = windows(quads[::-1], own)
        # where nothing is, there is black
        quads.append(([-160, -a.height // 2, 0, 480, -a.height // 2, 0, -160, a.height // 2, 0, 480, a.height // 2, 0], [0] * 4, [0] * 4,
                      textures.picture(("flat", 0), lambda: np.zeros((2, 2), np.uint16)), own, [True] * 2, None, False, None))
        taken.append(quads)
    strip, table, final = textures.place()
    assert len(table) < 32768, "too many textures"

    # ---- The DSP's lists -----------------------------------------------------
    def number(texture, copy):
        k = texture[1] if texture[0] == "own" else textures.union[texture[1]][texture[2]]
        return final[k] | (COPY if copy else 0)
    votes = {}
    for quads in taken:
        for corners, u, v, texture, *_, copy, _ in quads:
            of = votes.setdefault((*corners, *(b << 8 | c for b, c in zip(u, v))), {})
            k = number(texture, copy)
            of[k] = of.get(k, 0) + 1
    pool = {k: (n, max(of, key=of.get)) for n, (k, of) in enumerate(votes.items())}
    lists = [[(*pool[(*corners, *(b << 8 | c for b, c in zip(u, v)))], number(texture, copy), mat, seen, mix)
              for corners, u, v, texture, mat, seen, mix, copy, _ in quads] for quads in taken]
    most = max(len({e[0] for e in entries}) for entries in lists)
    used = max(len({tuple(lenses[e[3]].tolist()) for e in entries}) for entries in lists)
    count = min((Y_ROOM - 16 * used) // 8, 2047)
    assert most <= count, "too many quads in a picture: %d of %d, %d matrices" % (most, count, used)
    placed = slots([list(dict.fromkeys(e[0] for e in entries)) for entries in lists], count)

    o = Blob()

    def raw(name, data):
        o.add(name, "B", b"")
        o.b += data

    o.add("PD_INV", "L", [0] + [min(0x7FFFFF, round((1 << 23) / n)) for n in range(1, 256)])
    o.add("PD_GRAD", "L", [0] + [max(0, min(0x7FFFFF, (1 << 22) // d - 1)) for d in range(1, 1025)])
    for name, words in zip(("PD_COVERX", "PD_COVERY"), coverage()):
        o.add(name, "L", words)
    o.add("PD_TABLE", "L", [b & 0xFFFFFFFF for b in table])
    o.add("PD_STEPS", "H", np.rint(np.diff(np.cumsum([0] + [s for _, s in pictures])) * 200 * 256 / (1 << STEP_SHIFT)).astype(int).tolist())
    raw("PD_TEXELS", strip.tobytes())
    quads = np.array([(*k, t) for k, (_, t) in pool.items()], int)
    raw("PD_POOL", (quads & 0xFFFF).astype(">u2").tobytes())
    records, longest, upload, news, turns = [], 0, [], [], []
    for (f, _), entries, (new, where) in zip(pictures, lists, placed):
        mats = list(dict.fromkeys(tuple(lenses[e[3]].tolist()) for e in entries))
        turns.append(len(mats))
        words, now = [], None
        for q, usual, k, mat, seen, mix in entries:
            mat = tuple(lenses[mat].tolist())
            if mat != now:
                now = mat
                words.append(0x8000 | mats.index(now))
            words.append(where[q] | (k != usual) << 14 | seen[1] << 13 | seen[0] << 12 | (mix is not None) << 11)
            if k != usual:
                words.append(k)
            if mix is not None:
                words.append(mix)
        words.append(0xC000)
        longest = max(longest, len(words))
        upload.append(len(new) * 17 + len(mats) * 12 + len(words))
        news.append(len(new))
        if len(o.b) & 1:
            o.b += b"\0"
        single = len(o.b)
        o.b += struct.pack(">L", len(dots[f])) + (dots[f] & 0xFFFFFFFF).astype(">u4").tobytes()
        data = struct.pack(">2L", single, len(new)) + b"".join(struct.pack(">HL", s, q * 34) for q, s in new)
        data += struct.pack(">L", len(mats)) + np.array(mats, int).reshape(-1).astype(">i4").tobytes()
        data += struct.pack(">L", len(words)) + np.array(words).astype(">u2").tobytes()
        records.append(len(o.b))
        o.b += data
    o.add("PD_FRAME", "L", records)
    assert 5 * count + longest + 8 <= X_ROOM, "the lists are too long"
    print("%d quads (%d bytes); a picture has %.0f (most %d), gets %.0f new ones (most %d) and %.1f matrices (most %d), %.0f words (most %d), "
          "a list of up to %d; %d places" % (len(pool), len(pool) * 34, np.mean([len(e) for e in lists]), most, np.mean(news), max(news),
                                             np.mean(turns), max(turns), np.mean(upload), max(upload), longest, count))
    print("%.0f single pixels a picture (most %d)" % tuple(f([len(dots[k]) for k, _ in pictures]) for f in (np.mean, max)))
    # what the stream takes, about: a run of up to eight pixels one word for each and one more, a longer one five
    size = p["pixels"] / np.maximum(p["spans"], 1)
    words = (p["spans"] * np.where(size > 9, 5, size + 1) + 6 * (p["pixels"] > 0)).sum(1)
    stream = max(words[i:j].sum() for i, j in zip(first, last)) * 2
    print("a stream of about %d bytes at most; mixed: %d runs, %d triangles" % (stream, runs, heads))
    o.write(a.out / "scene.bin", a.out / "scene.i", [
        ("LV_RIDGE", 1), ("LV_SHOW", 1), ("WIDTH", 256), ("HEIGHT", a.height), ("LIVE", 0), ("SETS", 1), ("SHAPES", 0), ("FILLED", 1),
        ("BLACK", 0), ("POINTS", 0), ("SHADOWS", 0), ("LEVELS", 0), ("DIRECT", 1), ("SMALL", 1),
        ("CELL_LONGS", 1), ("CELL_ROWS", a.height // 4), ("STREAM_KB", 128 if stream < 105000 else 192), ("SAMPLES", len(pictures)),
        ("STEP_TIME", 7000), ("STEP_SHIFT", STEP_SHIFT), ("OBJECTS", 0), ("VERTICES", 0), ("TRIANGLES", len(table)),
        ("DARKS", runs + runs // 8 + 64), ("HEADS", heads + 8), ("DSP_XUV", 0), ("DSP_XPROJ", 0), ("DSP_YTRI", 0)])
    (a.out / "model.inc").write_text("; Written by tools/make_show_demo.py\n" + "".join("%s\t\tequ\t%d\n" % e for e in (
        ("SCENE", 1), ("N_OBJ", 1), ("N_VERT", 0), ("N_TRI", 0), ("SCREEN_W", 256), ("SCREEN_H", a.height),
        ("CENTRE_Y", a.height // 2), ("LIVE", 0), ("DIRECT", 1), ("RING", 512), ("DEPTH", 1), ("SMALL", 1),
        ("N_SLOT", count), ("N_MATRIX", used), ("N_LIST", longest + 8), ("SHOW", 1))))
    (a.out / "show.i").write_text("; Written by tools/make_show_demo.py\n\tdc.b\t\"%s.SND\",0\n" % a.name.upper()[:8])
    (a.out / "pictures.txt").write_text("".join("%d %.4f\n" % (f, s) for f, s in pictures))
    print("%s: %d bytes, %d textures" % (a.out / "scene.bin", len(o.b), len(table)))
    sound(a.run, a.out / (a.name.upper()[:8] + ".SND"), show, times, seconds)


def sound(run, out, show, times, seconds):
    """What the original plays during those pictures (sound.bin: 44,100 Hz, both channels, from the start of the
    run): a whole number of the player's blocks"""
    if not (run / "sound.bin").exists():
        return
    x = np.memmap(run / "sound.bin", "<i2", "r").reshape(-1, 2)
    x = np.concatenate([x[int(times[a] * 44100):int(times[b + 1] * 44100)] for a, b in show.parts]).astype(float).mean(1)
    end = int(round(seconds * RATE / 32)) * 32
    x = resampled(np.concatenate((x, np.zeros(4410))))[:end]
    x = np.concatenate((x, np.zeros(end - len(x))))
    n = int(.03 * RATE)
    x[:n] *= np.linspace(0, 1, n)
    x[end - n:] *= np.linspace(1, 0, n)
    loud = np.percentile(np.abs(x), 99.95)
    x *= min(4, 26000 / max(loud, 1))
    rng = np.random.default_rng(1)
    x = np.clip(np.rint(x / 2 + rng.random(end) - rng.random(end)), -16383, 16383).astype(">i2")
    out.write_bytes(struct.pack(">4sIII", b"PS1M", 16, 16 + end * 2, 0) + x.tobytes())
    print("%s: %.1f s" % (out, end / RATE))


if __name__ == "__main__":
    main()
