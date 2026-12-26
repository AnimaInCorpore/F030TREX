#!/usr/bin/env python3
"""Ridge Racer's self-running drive for TREX/ps1 (OPTIMIZATION.md section 1.5c).

    make_ridge_demo.py [--height ROWS] RUN_DIRECTORY OUTPUT_DIRECTORY

RUN_DIRECTORY is what tools/ps1ref/psx.cpp leaves of the demo on "PlayStation Picks" with its
option `corners`: see docs/ridge-racer.md.  Nothing of it may go into this repository.

The original decides where cars and cameras are, which surfaces it draws and in what order;
that is taken from its draw calls, with the corners as its geometry unit got them and the
matrices.  Here only what never shows is left out (tools/ps1ref/polygons.cpp).  The Falcon
transforms, projects and draws the rest.

Written to OUTPUT_DIRECTORY:
  scene.bin, scene.i   tables and sizes for ps1_demo.s
  model.inc            sizes and addresses for ps1_dsp.asm
  RIDGE.SND            the music, if the run directory has the track
"""

import argparse
import os
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

from make_manta_demo import RATE, dithered, resampled, screen
from make_ps1_demo import Blob, coverage
from make_scene_demo import gapless

BLANK = 1 / 59.94                       # NTSC
DRIVES = (1289, 2460), (2915, 4413)     # pictures of the run, two blanks each
TABLE = 2690                            # the best times stand in between for
TABLE_SECONDS = 452 * BLANK
FIRST = 1000                            # the run's first picture in frames.bin
SKY = 0x7983                            # its palette
CLEAR = 0, 2, 16                        # colour of what nothing covers
MATRICES = 40                           # and
SLOTS = (0x4000 - 0x1280) // 8 - 2 * MATRICES       # quads the DSP keeps, ridge_dsp.asm
IDENTITY = 320, 0, 0, 32768, 0, 0, 32768, 0, 0, 0, 32768, 0   # the screen's own corners
COPY = 0x8000                           # a texture as large as on the screen, see ridge_dsp.asm
SHADE = 16                              # steps of the cars' light, of 128
SOFT = 600000                           # bytes for car parts whose light changes across them
STEP_SHIFT = 3
POLYGON = np.dtype([
    ("frame", "<u4"), ("op", "u1"), ("n", "u1"), ("spare", "<u2"), ("colour", "<u4", 4), ("u", "u1", 4), ("v", "u1", 4),
    ("clut", "<u2"), ("page", "<u2"), ("x", "<i2", 4), ("y", "<i2", 4), ("z", "<i2", 4), ("sx", "<i2", 4), ("sy", "<i2", 4),
    ("matrix", "<u4"), ("pixels", "<i4", 2), ("spans", "<i4", 2), ("window", "<u4")])


def cost(polygons, first, last):
    """Milliseconds for each of the pictures first..last at 256x240: fitted to all 711 of 2026-12-26
    in Hatari, which it misses by 10 (standard deviation)"""
    f = polygons["frame"] - first
    inside = f <= last - first
    f, p = f[inside], polygons[inside]

    def total(value):
        return np.bincount(f, value, last - first + 1)
    return 60.1 + .00888 * total(p["spans"].sum(1)) + .01333 * total((p["pixels"] > 0).sum(1))


def schedule(polygons, extra):
    """Pictures of the run and how long each stays, in seconds"""
    out = []
    for k, (first, last) in enumerate(DRIVES):
        ms = cost(polygons, first, last) + extra
        t, end = 0., (last + 1 - first) * 2 * BLANK
        while t < end - .06:
            i = min(int(t / (2 * BLANK) + .5), last - first)
            step = ms[i] / 1000
            out.append([first + i, step])
            t += step
        out[-1][1] += end - t           # so that the music stays with the pictures
        if not k:
            out.append([TABLE, TABLE_SECONDS])
    return out


class Memory:
    """The original's video memory as its pictures find it"""

    def __init__(self, path):
        d = np.fromfile(path, "<u4")
        self.uploads, i = [], 0
        while i < len(d):
            frame, x, y, w, h = d[i:i + 5].tolist()
            n = (w * h + 1) // 2
            self.uploads.append((frame, x, y, d[i + 5:i + 5 + n].view("<u2")[:w * h].reshape(h, w)))
            i += 5 + n
        self.words = np.zeros((512, 1024), "<u2")
        self.stamp = np.zeros((512, 1024), int)         # which upload a word is from
        self.done = 0

    def advance(self, frame):
        while self.done < len(self.uploads) and self.uploads[self.done][0] <= frame:
            _, x, y, d = self.uploads[self.done]
            self.done += 1
            at = slice(y, y + d.shape[0]), slice(x, x + d.shape[1])
            new = self.words[at] != d
            self.words[at] = d
            self.stamp[at][new] = self.done


class Texels:
    """Pieces of the original's textures as screen words, 256 to a row: a texel's address is
    that of its texture + V << 8 + U.  A piece is what is used of a texture with a palette, or of
    one in one light; parts that do not touch lie apart.  `page` is the GPU's 9 bits and above them
    those of the texture window: a part that repeats all over the texture."""

    def __init__(self, memory):
        self.memory, self.want, self.flat, self.whole, self.versions, self.levels = memory, {}, {}, {}, {}, {}
        self.ready = {}                         # name: picture of its own

    def version(self, page, clut, u, v):
        """The key of the texture with these corners and its part.  The key's last part tells versions
        apart: the original loads others as the course goes on."""
        rect, now = (min(v), min(u), max(v), max(u)), self.memory.done
        version = self.versions.get((now, page, clut, rect))
        if version is None:
            x, y, cx, cy = (page & 15) * 64, (page >> 4 & 1) * 256, (clut & 63) * 16, clut >> 6
            rows, columns = (np.unique(self.inside(page >> k)[a:b + 1]) for k, a, b in ((14, rect[0], rect[2]), (9, rect[1], rect[3])))
            version = self.versions[now, page, clut, rect] = int(max(
                self.memory.stamp[np.ix_(y + rows, x + np.unique(columns // 4))].max(),
                self.memory.stamp[cy, cx:cx + 16].max()))
        return (page, clut, version), rect

    @staticmethod
    def inside(window):
        """Which of 256 rows or columns the GPU takes for each: bits 0-4 of these are fixed (in eights),
        to what bits 10-14 say"""
        fixed, to = (window & 31) * 8, (window >> 10 & 31) * 8
        return np.arange(256) & ~fixed | to & fixed

    def look(self, page, clut, level, u, v):
        """First every use of a texture that is always as bright: is any of them near?"""
        key, rect = self.version(page, clut, u, v)
        levels = self.levels.setdefault(key, {})
        levels[rect] = tuple(map(min, level, levels.get(rect, (9, 9))))

    def looked(self):
        for levels in self.levels.values():     # what a nearer one has anyway takes no more room
            for level in sorted(set(levels.values()), key=sum):
                have = np.zeros((256, 256), bool)
                for (v0, u0, v1, u1), k in levels.items():
                    if k == level:
                        have[v0:v1 + 1, u0:u1 + 1] = True
                for (v0, u0, v1, u1), k in levels.items():
                    if k != level and k[0] >= level[0] and k[1] >= level[1] and have[v0:v1 + 1, u0:u1 + 1].all():
                        levels[v0, u0, v1, u1] = level

    def add(self, page, clut, light, level, u, v):
        """level, for columns and rows: only every second (1), fourth (2) ... texel, for what is so far
        away that the picture has no more of them."""
        (page, clut, version), rect = self.version(page, clut, u, v)
        if light is None:
            level = self.levels[page, clut, version][rect]
        key = page, clut, light, level, version
        if key not in self.want:
            self.want[key], self.whole[key] = {}, self.texture(page, clut, light)[tuple(
                slice((1 << k) // 2, None, 1 << k) for k in level[::-1])]
        rect = tuple(k >> level[1 - i % 2] for i, k in enumerate(rect))
        self.want[key][rect] = 0
        return key, rect

    def colours(self, clut):
        """The palette, 0..31 each, and which of it is see-through"""
        x, y = (clut & 63) * 16, clut >> 6
        c = self.memory.words[y, x:x + 16].astype(int)
        return np.stack([c & 31, c >> 5 & 31, c >> 10 & 31], -1), c == 0

    def indexes(self, page):
        assert page >> 7 & 3 == 0, "not of 4 bits"
        x, y = (page & 15) * 64, (page >> 4 & 1) * 256
        w = self.memory.words[y:y + 256, x:x + 64].astype(int)
        t = np.stack([w >> k & 15 for k in (0, 4, 8, 12)], -1).reshape(256, 256)
        return t[np.ix_(self.inside(page >> 14), self.inside(page >> 9))]

    def texture(self, page, clut, light):
        """light: None or (that of a car in steps or None, the colour behind see-through texels or None)"""
        c, hole = self.colours(clut)
        lit, behind = light or (None, None)
        if lit:
            c = dithered(np.minimum(c * 8 * np.array(lit) * SHADE >> 7, 255))
        if behind:
            c[hole] = behind
        return screen(c)[self.indexes(page)].astype(np.uint16)

    def behind(self, p, picture):
        """What the original's picture has where quad P's texture is see-through"""
        page, clut = int(p["page"]) & 0x1FF | int(p["window"]) << 9, int(p["clut"])
        hole = self.colours(clut)[1]
        if not hole.any():
            return None
        x, y, u, v = (p[k].astype(float) for k in ("sx", "sy", "u", "v"))
        t = hole[self.indexes(page)]
        if not t[int(v.min()):int(v.max()) + 1, int(u.min()):int(u.max()) + 1].any():
            return None
        rows, columns = np.mgrid[max(y.min(), 0):min(y.max(), 240), max(x.min(), 0):min(x.max(), 320)]
        found = []
        for a, b, c in (0, 1, 2), (1, 3, 2):
            size = (x[b] - x[a]) * (y[c] - y[a]) - (x[c] - x[a]) * (y[b] - y[a])
            if size:
                i = ((columns - x[a]) * (y[c] - y[a]) - (x[c] - x[a]) * (rows - y[a])) / size
                j = ((x[b] - x[a]) * (rows - y[a]) - (columns - x[a]) * (y[b] - y[a])) / size
                at = (i >= 0) & (j >= 0) & (i + j < 1)
                tu, tv = ((w[a] + i * (w[b] - w[a]) + j * (w[c] - w[a]))[at].astype(int) for w in (u, v))
                through = t[tv, tu]
                found.append(picture[rows[at][through].astype(int), columns[at][through].astype(int)].astype(int))
        c = np.concatenate(found) if found else np.zeros(0, int)
        if not len(c):
            return None
        return tuple(int(np.median(c >> k & 31)) for k in (0, 5, 10))

    def soft(self, p):
        """The part of a texture that quad P shows, a texel more all around, with the light of each corner"""
        u, v = p["u"].astype(int), p["v"].astype(int)
        light = np.stack([p["colour"] >> k & 255 for k in (0, 8, 16)], -1).astype(float)
        rows, columns = np.mgrid[v.min() - 1:v.max() + 2, u.min() - 1:u.max() + 2]
        out = np.zeros((*rows.shape, 3))
        done = np.zeros(rows.shape, bool)
        for a, b, c in (0, 1, 2), (1, 3, 2):
            size = (u[b] - u[a]) * (v[c] - v[a]) - (u[c] - u[a]) * (v[b] - v[a])
            if size:
                i = ((columns - u[a]) * (v[c] - v[a]) - (u[c] - u[a]) * (rows - v[a])) / size
                j = ((u[b] - u[a]) * (rows - v[a]) - (columns - u[a]) * (v[b] - v[a])) / size
                here = ~done if a else np.ones(rows.shape, bool)
                out[here] = (light[a] + i[..., None] * (light[b] - light[a]) + j[..., None] * (light[c] - light[a]))[here]
                done |= (i >= 0) & (j >= 0) & (i + j <= 1)
        out = np.clip(out, light.min(0), light.max(0))
        t = self.indexes(int(p["page"]) & 0x1FF | int(p["window"]) << 9)[np.clip(rows, 0, 255), np.clip(columns, 0, 255)]
        return screen(dithered(np.minimum(self.colours(int(p["clut"]))[0][t] * 8 * out / 128, 255).astype(int))).astype(np.uint16)

    def place(self):
        """Numbers per texture and place, and where each of them begins"""
        sizes, pieces = [(2, 2)], [np.full((2, 2), int(screen(np.array(CLEAR))))]
        origin = [(0, 0)]
        for colour in self.flat:
            self.flat[colour] = len(sizes)
            sizes.append((2, 2))
            origin.append((0, 0))
            pieces.append(np.full((2, 2), int(screen(np.array(colour) / 8))))
        for name, picture in self.ready.items():
            self.ready[name] = len(sizes) | (COPY if name[0] == "sky" else 0)
            sizes.append(picture.shape[::-1])
            origin.append((0, 0))
            pieces.append(picture)
        for key, used in self.want.items():
            box = np.array(list(used))          # a texel more all around, as steps are rounded
            box = np.concatenate((np.maximum(box[:, :2] - 1, 0), np.minimum(box[:, 2:] + 2, self.whole[key].shape)), 1)
            left = np.ones(len(box), bool)
            while left.any():                   # what touches is one piece
                part = left & (np.cumsum(left) == 1)
                while True:
                    more = part.copy()
                    for v0, u0, v1, u1 in np.unique(box[part], axis=0):
                        more |= left & (box[:, 0] <= v1) & (box[:, 2] >= v0) & (box[:, 1] <= u1) & (box[:, 3] >= u0)
                    if (more == part).all():
                        break
                    part = more
                left &= ~part
                (v0, u0), (v1, u1) = box[part, :2].min(0), box[part, 2:].max(0)
                for rect, inside in zip(list(used), part):
                    if inside:
                        used[rect] = len(sizes)
                pieces.append(self.whole[key][v0:v1, u0:u1])
                sizes.append((int(u1 - u0), int(v1 - v0)))
                origin.append((int(v0), int(u0)))
        same = {}                               # equal ones only once
        which = [same.setdefault((p.shape, p.tobytes()), len(same)) for p in pieces]
        first = [which.index(k) for k in range(len(same))]
        places = gapless([sizes[k] for k in first])
        rows = max(r + sizes[k][1] for (r, _), k in zip(places, first))
        strip = np.zeros((rows, 256), ">u2")
        for (r, c), k in zip(places, first):
            strip[r:r + sizes[k][1], c:c + sizes[k][0]] = pieces[k]
        bases = [((places[k][0] - v) * 256 + places[k][1] - u) * 2 for k, (v, u) in zip(which, origin)]
        kinds = {}
        for key, used in self.want.items():
            for k in set(used.values()):
                kinds.setdefault(("lit" if key[2] else "plain", sum(key[3])), set()).add(which[k])
        print("bytes:", {k: sum(int(np.prod(sizes[first[i]])) for i in v) * 2 for k, v in kinds.items()})
        print("texels: %d textures in %d pieces, %d of them different, %.0f%% of %d bytes" % (
            len(self.want), len(sizes), len(same), 100 * sum(np.prod(sizes[k]) for k in first) / strip.size, strip.nbytes))
        return strip, bases


def distant(p):
    """How often the columns and the rows of each quad's texture can be halved until its texels are
    no smaller than the Falcon's pixels: whole powers of two in how fast U and V change on the screen"""
    x, y = p["sx"] * .8, p["sy"].astype(float)
    out = []
    for w in p["u"].astype(float), p["v"].astype(float):
        least = np.full(len(p), 1e9)
        for a, b, c in ((0, 1, 2), (1, 3, 2)):
            x1, y1, w1, x2, y2, w2 = (k[:, m] - k[:, a] for m in (b, c) for k in (x, y, w))
            cross = x1 * y2 - x2 * y1
            speed = np.hypot(w1 * y2 - w2 * y1, w2 * x1 - w1 * x2) / np.maximum(np.abs(cross), 1e-9)
            least = np.where(np.abs(cross) > .5, np.minimum(least, speed), least)
        least[least == 1e9] = 1
        out.append(np.clip(np.floor(np.log2(np.maximum(least, 1)) + .2), 0, 3).astype(int))
    return np.stack(out, 1)


class Sky:
    """The original's sky is a ring of 16 tiles, 64 x 128 each, with the same upside down above it.
    Here it is six wide ones in the Falcon's pixels, which the 68030 only has to copy: 240 of the
    original's columns are 192 of its."""
    # page - 21, U / 64, V / 128
    RING = tuple(tuple(map(int, n)) for n in "000 010 020 131 030 001 011 021 131 030 121 131 031 001 011 021".split())
    WIDE = 240

    def __init__(self, texels):
        self.texels, self.made = texels, set()

    def picture(self, k):
        """Wide tile k, a column and a row more than it shows"""
        ring = []
        for page, u, v in self.RING:
            ring.append(self.texels.texture(21 + page, SKY, None)[v * 128:, u * 64:][:128, :64].astype(int))
        ring = np.concatenate(ring * 2, 1)[:, k * self.WIDE:][:, :self.WIDE + 5]
        c = np.stack([ring >> 11, ring >> 6 & 31, ring & 31], -1).astype(float)
        c = np.add.reduceat(np.repeat(c, 4, 1), np.arange(0, c.shape[1] * 4, 5), 1) / 5
        return screen(np.concatenate((c, c[-1:])))[:, :193]

    def quads(self, polygons):
        """For the tiles of a picture that show, None if they do not lie side by side"""
        p = polygons[(polygons["clut"] == SKY) & (polygons["matrix"] == 0) & (polygons["op"] & 4 > 0)]
        if not len(p) or (p["sy"][:, 0] != p["sy"][:, 1]).any():
            return None
        out = []
        for up in True, False:
            q = p[(p["sy"][:, 2] < p["sy"][:, 0]) == up]
            if not len(q):
                continue
            x, seam = q["sx"].min(1).astype(int), q["sy"][0, 0]
            n = list(zip(((q["page"] & 31) - 21).tolist(), (q["u"].min(1) // 64).tolist(), (q["v"].min(1) // 128).tolist()))
            at = [a for a in range(16) if all(self.RING[(a + (b - x[0]) // 64) % 16] == c for b, c in zip(x.tolist(), n))]
            if not at or (q["sy"][:, 0] != seam).any() or ((x - x[0]) % 64).any():
                return None                             # as in the very first picture
            start = (at[0] * 64 - x[0]) % 1024          # the ring's column at the left of the picture
            left, right = max(x.min(), 0), min(x.max() + 64, 320)
            for k in range((start + left) // self.WIDE, (start + right - 1) // self.WIDE + 1):
                if k not in self.made:
                    self.made.add(k)
                    self.texels.ready["sky", k] = self.picture(k)
                a, b = int(k * self.WIDE - start) - 160, int(seam) - 120
                corners = [w for y in (b, b + (-128 if up else 128)) for c in (a, a + self.WIDE) for w in (c, y, 0)]
                out.append((corners, [0, 192, 0, 192], [0, 0, 128, 128], ("sky", k), 0, [True, True], 0x28))
        return out


def softest(polygons, first, last):
    """Those of the cars' quads that shall have the light of their corners instead of its mean: where it
    changes most over most pixels, as many as SOFT bytes hold"""
    used = np.zeros(len(polygons), bool)
    for i, j in zip(first, last):
        used[i:j] = True
    light = np.stack([polygons["colour"] >> k & 255 for k in (0, 8, 16)], -1).astype(int)
    u, v = polygons["u"].astype(int), polygons["v"].astype(int)
    size = (u.max(1) - u.min(1) + 3) * (v.max(1) - v.min(1) + 3) * 2
    flat = (u[:, 1] - u[:, 0]) * (v[:, 2] - v[:, 0]) == (u[:, 2] - u[:, 0]) * (v[:, 1] - v[:, 0])
    worth = (light.max(1) - light.min(1)).max(1) * polygons["pixels"].sum(1) / size
    worth[~used | flat | (polygons["op"] != 0x3C) | (polygons["pixels"].sum(1) < 60) | (polygons["frame"] == TABLE)] = 0
    order = np.argsort(-worth)[:np.count_nonzero(worth)]
    out = np.zeros(len(polygons), bool)
    out[order[np.cumsum(size[order]) <= SOFT]] = True
    return out


def slots(pictures, count):
    """Which quads the DSP has to get for each picture, and where they go: the one that will not
    be needed for longest makes room.  Gives per picture (quad, slot) and a dictionary quad: slot."""
    uses = {}
    for k, quads in enumerate(pictures):
        for q in quads:
            uses.setdefault(q, []).append(k)
    nexts = {q: iter(u) for q, u in uses.items()}
    held, when, out = np.full(count, -1), np.full(count, 1 << 30), []
    where = {}
    for quads in pictures:
        now = set(quads)
        for q in now:
            next(nexts[q])
        new = [q for q in now if q not in where]
        place = []
        if new:
            busy = np.array([where[q] for q in now if q in where], int)
            order = when.copy()
            order[busy] = -1
            best = np.argsort(-order, kind="stable")[:len(new)]
            assert (order[best] >= 0).all(), "too many quads in a picture"
            for q, s in zip(new, best.tolist()):
                if held[s] >= 0:
                    del where[held[s]]
                held[s], where[q] = q, s
                place.append((q, s))
        for q in now:
            when[where[q]] = next(nexts[q], 1 << 29)
            nexts[q] = iter([when[where[q]], *nexts[q]]) if when[where[q]] < 1 << 29 else nexts[q]
        out.append((place, {q: where[q] for q in now}))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--height", type=int, default=240)
    ap.add_argument("--extra", type=float, default=13, help="milliseconds more for every picture: 10 for the music, and a reserve")
    ap.add_argument("run", type=Path)
    ap.add_argument("out", type=Path)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    # ---- What shows ----------------------------------------------------------
    shown = a.run / ("shown%d.bin" % a.height)
    if not shown.exists():
        tool = a.run / "polygons.exe"
        subprocess.run([os.environ.get("CXX", "g++"), "-O2", "-std=c++17", "-static", "-o", tool,
                        Path(__file__).parent / "ps1ref/polygons.cpp"], check=True)
        subprocess.run([tool, a.run, shown, str(a.height), ",".join("%d-%d" % d for d in DRIVES)], check=True)
    polygons = np.fromfile(shown, POLYGON)
    for k, bits in ("u", 0), ("v", 5):          # what repeats: as far to the left and the top as it goes
        period = 256 - (polygons["window"] >> bits & 31).astype(int) * 8
        polygons[k] -= (polygons[k].min(1) // period * period)[:, None].astype("u1")
    pictures = schedule(polygons, a.extra)
    print("%d pictures in %.2f s: %.2f a second" % (len(pictures), sum(s for _, s in pictures), (len(pictures) - 1) / (
        sum(s for _, s in pictures) - TABLE_SECONDS)))
    m = np.fromfile(a.run / "matrix.bin", "<u4").reshape(-1, 14)
    assert (m[:, 0] == np.arange(1, len(m) + 1)).all()
    known = {0: IDENTITY}

    def matrix(k):                      # in the order the DSP reads it
        if k not in known:
            r = (m[k - 1, 3:8].copy().view("<i2")[:9].astype(int) * 8).tolist()
            t = m[k - 1, 8:11].astype(np.int32).tolist()
            known[k] = t[2], *r[6:9], t[0], r[2], r[0], r[1], t[1], *r[3:6]
        return known[k]

    # ---- Quads and textures --------------------------------------------------
    levels = distant(polygons)
    first = np.searchsorted(polygons["frame"], [f for f, _ in pictures])
    last = np.searchsorted(polygons["frame"], [f + 1 for f, _ in pictures])
    memory = Memory(a.run / "uploads.bin")
    print("%d uploads into the video memory" % len(memory.uploads))
    texels, taken = Texels(memory), []
    for (f, _), i, j in zip(pictures, first, last):
        memory.advance(f)
        for p, level in zip(polygons[i:j], levels[i:j].tolist()) if f != TABLE else ():
            if p["op"] & 4 and (p["op"] & 1 or (p["colour"] & 0xFFFFFF == 0x808080).all()):
                texels.look(int(p["page"]) & 0x1FF | int(p["window"]) << 9, int(p["clut"]), level, p["u"].tolist(), p["v"].tolist())
    texels.looked()
    memory = texels.memory = Memory(a.run / "uploads.bin")      # and once more from the start
    sky = Sky(texels)
    frames = np.memmap(a.run / "frames.bin", "<u2", "r").reshape(-1, 240, 320)
    soft = softest(polygons, first, last)
    print("%d car parts with soft light" % soft.sum())
    for (f, _), i, j in zip(pictures, first, last):
        quads = []
        memory.advance(f)
        behind = sky.quads(polygons[i:j]) if f != TABLE else None
        for n, p, level in zip(range(i, j), polygons[i:j], levels[i:j].tolist()) if f != TABLE else ():
            if not p["op"] or behind and p["clut"] == SKY and p["matrix"] == 0 and p["op"] & 4:
                continue
            assert p["n"] == 4
            u, v = p["u"].tolist(), p["v"].tolist()
            colour = [[c >> k & 255 for k in (0, 8, 16)] for c in p["colour"].tolist()]
            light, op = None, p["op"]
            if soft[n]:
                key, op = ("soft", n), 0x28
                texels.ready[key] = texels.soft(p)
                u, v = [k - min(u) + 1 for k in u], [k - min(v) + 1 for k in v]
            elif p["op"] & 4:
                lit = tuple(np.rint(np.mean(colour, 0) / SHADE).astype(int).tolist()) if (
                    p["op"] & 1 == 0 and colour != [[128] * 3] * 4) else None
                seen = texels.behind(p, frames[f + 1 - FIRST])      # (a frame's polygons are in the next picture)
                light = (lit, seen) if lit or seen else None
                key = texels.add(int(p["page"]) & 0x1FF | int(p["window"]) << 9, int(p["clut"]), light, tuple(level), u, v)
                u, v = [k >> key[0][3][0] for k in u], [k >> key[0][3][1] for k in v]
            else:
                key = None if p["op"] & 2 else tuple(np.rint(np.mean(colour, 0)).astype(int).tolist())
                assert key or max(map(max, colour)) == 0, "a shadow with a colour"
                if key:
                    texels.flat[key] = 0
            corners = [int(w) for k in range(4) for w in (p["x"][k], p["y"][k], p["z"][k])]
            quads.append((corners, u, v, key, int(p["matrix"]), (p["pixels"] > 0).tolist(), op))
        quads += behind or []
        # Where nothing is, the original's background shows
        quads.append(([-160, -120, 0, 160, -120, 0, -160, 120, 0, 160, 120, 0], [0] * 4, [0] * 4, (), 0, [True] * 2, 0x28))
        taken.append(quads if f != TABLE else [])
    strip, bases = texels.place()

    # ---- The DSP's lists -----------------------------------------------------
    pool, numbers, lists = [], {}, []
    for quads in taken:
        entries = []
        for corners, u, v, key, mat, seen, op in quads:
            lit = op & 4 and key[0][2] is not None
            if op & 4:
                number = texels.want[key[0]][key[1]]
            else:
                number = texels.ready[key] if key in texels.ready else texels.flat[key] if key else 0
            words = tuple(corners + [a << 8 | b for a, b in zip(u, v)] + [0 if lit else number])
            q = numbers.setdefault(words, len(pool))
            if q == len(pool):
                pool.append(words)
            entries.append((q, mat, seen, number if lit else None, op == 0x2B))
        lists.append(entries)
    pool = np.array(pool, int)
    placed = slots([list(dict.fromkeys(q for q, *_ in e)) for e in lists], SLOTS)

    o = Blob()

    def raw(name, data):
        o.add(name, "B", b"")
        o.b += data

    o.add("PD_INV", "L", [0] + [min(0x7FFFFF, round((1 << 23) / n)) for n in range(1, 256)])
    o.add("PD_GRAD", "L", [0] + [max(0, min(0x7FFFFF, (1 << 22) // d - 1)) for d in range(1, 1025)])
    for name, words in zip(("PD_COVERX", "PD_COVERY"), coverage()):
        o.add(name, "L", words)
    o.add("PD_TABLE", "L", [b & 0xFFFFFFFF for b in bases])
    o.add("PD_STEPS", "H", np.rint(np.diff(np.cumsum([0] + [s for _, s in pictures])) * 200 * 256 / (1 << STEP_SHIFT)).astype(int).tolist())
    raw("PD_TEXELS", strip.tobytes())
    raw("PD_POOL", (pool & 0xFFFF).astype(">u2").tobytes())
    records, longest, upload, count, turns = [], 0, [], [], []
    for (f, _), entries, (new, where) in zip(pictures, lists, placed):
        still = 0
        if f == TABLE:                  # to 256 columns: what each of them covers, by area
            c = frames[f - FIRST, 120 - a.height // 2:120 + a.height // 2]
            c = np.stack([c & 31, c >> 5 & 31, c >> 10 & 31], -1).astype(float)
            c = np.add.reduceat(np.repeat(c, 4, 1), np.arange(0, 1280, 5), 1) / 5
            raw("PD_STILL", screen(c).astype(">u2").tobytes())
            still = o.eq[-1][1]
        used = list(dict.fromkeys(matrix(mat) for _, mat, *_ in entries)) or [IDENTITY]
        turns.append(len(used))
        assert len(used) <= MATRICES
        words, now = [], None
        for q, mat, seen, number, dark in entries:
            if matrix(mat) != now:
                now = matrix(mat)
                words.append(0x8000 | used.index(now))
            words.append(where[q] | (number is not None) << 14 | seen[1] << 13 | seen[0] << 12 | dark << 11)
            if number is not None:
                words.append(number)
        words.append(0xC000)
        longest = max(longest, len(words))
        upload.append(len(new) * 17 + len(used) * 12 + len(words))
        count.append(len(new))
        data = struct.pack(">2L", still, len(new)) + b"".join(struct.pack(">HL", s, q * 34) for q, s in new)
        data += struct.pack(">L", len(used)) + np.array(used, int).reshape(-1).astype(">i4").tobytes()
        data += struct.pack(">L", len(words)) + np.array(words).astype(">u2").tobytes()
        if len(o.b) & 1:
            o.b += b"\0"
        records.append(len(o.b))
        o.b += data
    o.add("PD_FRAME", "L", records)
    print("%d quads (%d bytes); a picture gets %.0f new ones (most %d) and %.1f matrices (most %d), %.0f words (most %d), "
          "a list of up to %d" % (len(pool), len(pool) * 34, np.mean(count), max(count), np.mean(turns), max(turns),
                                  np.mean(upload), max(upload), longest))
    darks = max(int(polygons["spans"][i:j][polygons["op"][i:j] == 0x2B].sum()) for i, j in zip(first, last))
    o.write(a.out / "scene.bin", a.out / "scene.i", [
        ("LV_RIDGE", 1), ("WIDTH", 256), ("HEIGHT", a.height), ("LIVE", 0), ("SETS", 1), ("SHAPES", 0), ("FILLED", 1),
        ("BLACK", 0), ("POINTS", 0), ("SHADOWS", 0), ("LEVELS", 0), ("DIRECT", 1), ("SMALL", 1),
        ("CELL_LONGS", 1), ("CELL_ROWS", a.height // 4), ("STREAM_KB", 128), ("SAMPLES", len(pictures)), ("STEP_TIME", 7000),
        ("STEP_SHIFT", STEP_SHIFT), ("OBJECTS", 0), ("VERTICES", 0), ("TRIANGLES", len(bases)), ("DARKS", darks + 64),
        ("DSP_XUV", 0), ("DSP_XPROJ", 0), ("DSP_YTRI", 0)])
    (a.out / "model.inc").write_text("; Written by tools/make_ridge_demo.py\n" + "".join("%s\t\tequ\t%d\n" % e for e in (
        ("SCENE", 1), ("N_OBJ", 1), ("N_VERT", 0), ("N_TRI", 0), ("SCREEN_W", 256), ("SCREEN_H", a.height),
        ("CENTRE_Y", a.height // 2), ("LIVE", 0), ("DIRECT", 1), ("RING", 512), ("DEPTH", 1), ("SMALL", 1),
        ("N_SLOT", SLOTS), ("N_MATRIX", MATRICES), ("N_LIST", longest + 8))))
    (a.out / "pictures.txt").write_text("".join("%d %.4f\n" % (f, s) for f, s in pictures))
    print("%s: %d bytes, %d texture numbers" % (a.out / "scene.bin", len(o.b), len(bases)))
    track, seconds = a.run / "music.bin", sum(s for _, s in pictures)
    end, out = int(round(seconds * RATE / 32)) * 32, a.out / "RIDGE.SND"
    if track.exists() and not (out.exists() and out.stat().st_size == 16 + end * 2):
        music(track, out, seconds, end)


def music(track, out, seconds, end):
    """The disc's track from its start, as long as the pictures: END samples"""
    x = np.fromfile(track, "<i2").reshape(-1, 2).astype(float).mean(1)
    x = x[np.flatnonzero(np.abs(x) > 8)[0]:][:int((seconds + 1) * 44100)]
    x = resampled(x)
    assert len(x) >= end, "the track is too short"
    n = int(.03 * RATE)
    x = x[:end]
    x[end - n:] *= np.linspace(1, 0, n)
    rng = np.random.default_rng(1)
    x = np.clip(np.rint(x / 2 + rng.random(end) - rng.random(end)), -16383, 16383).astype(">i2")
    out.write_bytes(struct.pack(">4sIII", b"PS1M", 16, 16 + end * 2, 0) + x.tobytes())
    print("%s: %.1f s" % (out, end / RATE))


if __name__ == "__main__":
    main()
