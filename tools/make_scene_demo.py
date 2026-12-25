#!/usr/bin/env python3
"""Tables of a film for the scene mode of TREX/ps1 (OPTIMIZATION.md 1.6).

A library: tools/make_hoth_film.py, make_destroyer_film.py and make_chase_film.py
stage a film as a Scene -- triangles with texture pages and ready colour tables, objects, and
per picture a matrix per object, poses, backdrop, shadow, points and colour
table numbers -- and Scene.write() checks it against the DSP's limits and gives

  scene.bin   the tables, scene.i their offsets and the sizes for ps1_demo.s
  model.inc   the sizes for ps1_dsp.asm

Lighting is the film script's work: the DSP does not light scenes.  A triangle
has one colour table, or with levels one per picture out of a row of them.
"""
import re
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_seed_data import read_tmd  # noqa: E402
from make_ps1_demo import Blob, coverage  # noqa: E402

DSP_H, DSP_X = 1000, 400        # the DSP's projection: y = Y*1000/z, x = X*400/z
XTOP, BUCKET, BUCKETS = 0x3EA9, 48, 2048
GAP = 40                        # Scene.fit
MASK = 0x07AA                   # ps1_dsp.asm
TINTS = (1.378, 1.529, 1.649)   # red over green, trex_dsp.asm
EXPORT_PAGES = (10, 12, 14, 26, 28, 30, 16, 18)
CELL = 8, 4                     # pixels and rows ps1_demo.s restores at a time
MARGIN = 3                      # texels around a triangle's own in lit_texels
NEST = 1                        # and in nested_texels, where the nearest go on beyond


def fail(message):
    raise SystemExit("make_scene_demo: " + message)


def rgb565(rgb):
    """0..255 colours to the Falcon's words."""
    c = np.clip(np.asarray(rgb, float), 0, 255)
    r, g, b = (np.rint(c[..., i] * m / 255).astype(int) for i, m in enumerate((31, 63, 31)))
    return r << 11 | g << 5 | b


def dither565(rgb):
    """The same with an ordered dither, for smooth backdrops."""
    bayer = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) / 16 - 15 / 32
    h, w = rgb.shape[:2]
    d = np.tile(bayer, (h // 4 + 1, w // 4 + 1))[:h, :w, None]
    return rgb565(rgb + d * np.array([255 / 31, 255 / 63, 255 / 31]))


def pack(xyz):
    """x<<8 | y>>8, z<<8 | y & 255 for arrays of signed words."""
    v = np.asarray(xyz, dtype=np.int64) & 0xFFFF
    return np.stack([v[..., 0] << 8 | v[..., 1] >> 8, v[..., 2] << 8 | v[..., 1] & 255], -1).astype(">u4")


def shadow_runs(level):
    """The first row, then runs of longs: distance from the last run's start --
    the first one from that row --, longs-1, offset of the darkness in PD_MASKS."""
    if not level.any():
        return None
    first = int(np.nonzero(level.any(1))[0][0])
    out, last = [], first * level.shape[1]
    for y in np.flatnonzero(level.any(1)):
        edges = np.flatnonzero(np.diff(np.concatenate(([0], level[y], [0]))))
        for a, b in zip(edges[:-1], edges[1:]):
            if level[y, a]:
                place = int(y) * level.shape[1] + int(a)
                out += [place - last, int(b - a) - 1, (int(level[y, a]) - 1) * 16]
                last = place
    if max(out) > 65535:
        fail("shadow runs too far apart")
    return np.array([first, len(out) // 3, *out]).astype(">u2").tobytes()


def rigid_parts(poses, tolerance=1.6, least=6):
    """Groups of vertices that share an affine motion through all poses, and
    the vertices left over."""
    count = poses.shape[1]
    rest = (poses[0] - poses[0].mean(0)) / 1000
    track = poses.transpose(1, 0, 2).reshape(count, -1).astype(float)
    one = np.concatenate([rest, np.ones((count, 1))], 1)
    rng = np.random.default_rng(1)
    some = track[:, rng.permutation(track.shape[1])[:72]]
    near = np.argsort(((rest[:, None] - rest[None]) ** 2).sum(-1), 1)[:, :40]
    solve = lambda a, b: np.linalg.lstsq(a, b, rcond=1e-9)[0]
    left, out, misses = np.ones(count, bool), [], 0
    while left.sum() >= least and misses < 6:
        free, best = np.flatnonzero(left), None
        for c in rng.choice(free, min(len(free), 150), replace=False):
            n = near[c][left[near[c]]][:rng.integers(5, 16)]
            if len(n) < 5:
                continue
            q = np.concatenate(([c], rng.choice(n[1:], 4, replace=False)))
            s = np.linalg.svd(rest[q] - rest[q].mean(0), compute_uv=False)
            if s[2] < .05 * s[0]:
                continue
            m = solve(one[q], some[q])
            if np.abs(one[q] @ m - some[q]).max() > tolerance:
                continue
            for _ in range(2):
                ok = np.abs(one[free] @ m - some[free]).max(1) < tolerance * 2
                if ok.sum() >= 5:
                    m = solve(one[free[ok]], some[free[ok]])
            ok = np.abs(one[free] @ m - some[free]).max(1) < tolerance
            if best is None or ok.sum() > best.sum():
                best = ok
        if best is None or best.sum() < least:
            misses += 1
            continue
        m = solve(one[free[best]], track[free[best]])
        group = free[np.abs(one[free] @ m - track[free]).max(1) < tolerance]
        if len(group) < least:
            misses += 1
            continue
        out.append(group)
        left[group] = False
    return out, np.flatnonzero(left)


def gapless(sizes, wide=256):
    """Rows and columns for rectangles (wide, high) in a strip: into the lowest gap goes the
    widest that fits, and of those as wide the highest.  Slower than taking them by height,
    but it leaves little empty where many are nearly as wide as the strip."""
    w, h = np.array(sizes).T
    order = np.lexsort((-h, -w))
    w, h, left = w[order], h[order], np.ones(len(order), bool)
    sky, out = np.zeros(wide, int), [None] * len(order)
    while left.any():
        low = sky.min()
        a = int((sky == low).argmax())
        b = a + int(np.append(sky[a:] != low, True).argmax())
        fits = left & (w <= b - a)
        if not fits.any():                      # nothing is so narrow: up to the lower neighbour
            sky[a:b] = min([sky[c] for c in (a - 1, b) if 0 <= c < wide])
            continue
        k = int(fits.argmax())
        left[k] = False
        # beside the neighbour whose top is nearer to its own
        sides = [abs(low + h[k] - (sky[c] if 0 <= c < wide else 1 << 30)) for c in (a - 1, b)]
        col = a if sides[0] <= sides[1] else b - int(w[k])
        out[order[k]] = int(low), col
        sky[col:col + w[k]] = low + h[k]
    return out


class Scene:
    def __init__(self, width, height, rate, black=False):
        self.width, self.height, self.rate, self.black = width, height, rate, black
        self.dsp_x = DSP_X if width == 256 else DSP_H
        self.pages, self.cluts, self.frames = [], [], []
        self.masks = None
        self.nested = False             # lit texels by the triangles' outlines, not boxes
        self.lights = 0                 # lit texels for so many light levels, each: a page's
                                        # colour tables follow the triangles' one
        self.stream = 0                 # most bytes a picture streams, about
        self.full = False               # do polygons fill the picture?
        self.close_fit = False          # for big ones: no gaps between the texels, and the
                                        # stream's buffer in steps of 64 KB, not doubled
        self.depth = 1                  # so many times finer than BUCKET are the depth buckets,
        self.depth_most = 16            # at most; a live scene's own depth is not known here: 1
        self.windows = False            # has it cockpits?  The DSP then begins each picture with
                                        # the mask that the host left at DSP_WINDOW
        self.steps = None               # how long each picture stays, in blanks of 1/50 s, if
                                        # not all the same: a heavy one gets the time it takes
        self.sets = []
        self.new_set()

    def new_set(self):
        """Another set of objects and triangles: all that follows goes there.  The
        DSP has the tables of one set at a time, so what one shot does not show
        leaves room for the next one's; they change at a cut."""
        self.sets.append(dict(
            counts=[], rest=[],         # per object its vertices, None: from every picture's pose
            tri=[], uv=[], table=[]))
        self.use(len(self.sets) - 1)
        return self.set

    def use(self, number):
        """The set that objects, triangles and pictures belong to from now on."""
        self.set = number
        self.counts, self.rest, self.tri, self.uv, self.table = (
            self.sets[number][k] for k in ("counts", "rest", "tri", "uv", "table"))

    @property
    def vertex_count(self):
        return sum(self.counts)

    def add_object(self, vertices=None, count=0):
        """A rigid object, or room for one whose vertices come with every
        picture, which has to be the last.  Returns its first vertex's number."""
        if self.rest and self.rest[-1] is None:
            fail("only the last object can change its shape")
        first = self.vertex_count
        if vertices is not None:
            vertices = np.rint(vertices).astype(int)
            count = len(vertices)
            if np.abs(vertices).max() > 32767:
                fail("a vertex exceeds 16 bits")
            vertices = np.concatenate((vertices, np.repeat(vertices[:1], -count % 8, 0)))
        self.rest.append(vertices)
        self.counts.append(count + -count % 8)
        return first

    def add_clut(self, words):
        self.cluts.append(np.asarray(words, dtype=np.int64))
        return len(self.cluts) - 1

    def add_page(self, texels):
        self.pages.append(np.asarray(texels, np.uint8).tobytes())
        assert len(self.pages[-1]) == 65536
        return len(self.pages) - 1

    def add_lit(self, words):
        """A page of any size that holds screen words: its triangles have no
        colour table (None) and may each cover up to 250 x 250 texels of it."""
        self.pages.append(np.asarray(words, dtype=np.int64))
        return len(self.pages) - 1

    def add_triangle(self, vertices, uv, clut, page):
        """Front faces are counter-clockwise on the screen, rows downwards."""
        self.tri.append(tuple(int(v) for v in vertices))
        self.uv.append(tuple((int(u), int(v)) for u, v in uv))
        self.table.append((clut, page))

    def matrix(self, rotation, move, focal_x, focal_y):
        """FRAME words: translation and row of z, of x (third factor first), of y."""
        scale = np.array([focal_x / self.dsp_x, focal_y / DSP_H, 1])
        rows = np.rint(np.asarray(rotation) * scale[:, None] * 32768).astype(int)
        if np.abs(rows).max() > 0x7FFFFF:
            fail("the focal length is too long")
        t = np.rint(np.asarray(move) * scale).astype(int)
        return [int(w) for w in (t[2], *rows[2], t[0], rows[0][2], rows[0][0], rows[0][1], t[1], *rows[1])]

    def add_frame(self, matrices, pose=None, backdrop=None, shadow=None, behind=(), front=(), level=None):
        """matrices: 12 words per object; pose: key and vertices of the object
        that changes its shape; backdrop: key and words; shadow: darkness 0..4 per
        pair of pixels; points: (row, column, word)."""
        if pose:
            key, v = pose
            pose = key, np.concatenate((v, np.repeat(v[:1], self.counts[-1] - len(v), 0)))
        self.frames.append(dict(matrices=matrices, pose=pose, backdrop=backdrop, shadow=shadow,
                                behind=behind, front=front, level=level, set=self.set))

    def even_out(self):
        """All sets get as many objects, vertices and triangles: the programs' loops
        are fixed.  What is added stays behind the camera."""
        if len(self.sets) > 1 and any(r is None for s in self.sets for r in s["rest"]):
            fail("an object that changes its shape needs the only set")
        objects = max(len(s["counts"]) for s in self.sets)
        vertices = max(sum(s["counts"]) + 8 * (objects - len(s["counts"])) for s in self.sets)
        triangles = max(len(s["tri"]) for s in self.sets)
        for s in self.sets:
            while len(s["counts"]) < objects:
                s["counts"].append(8)
                s["rest"].append(np.zeros((8, 3), int))
            more = vertices - sum(s["counts"])
            if more:
                s["counts"][-1] += more
                s["rest"][-1] = np.concatenate((s["rest"][-1], np.repeat(s["rest"][-1][:1], more, 0)))
            more = triangles - len(s["tri"])
            s["tri"] += [(0, 0, 0)] * more
            s["uv"] += [((0, 0),) * 3] * more
            s["table"] += s["table"][:1] * more
        for f in self.frames:
            f["matrices"] = list(f["matrices"]) + [[-1000] + [0] * 11] * (objects - len(f["matrices"]))
            if f["level"] is not None:
                f["level"] = np.concatenate((f["level"], np.zeros(triangles - len(f["level"]), np.uint8)))

    def point_list(self, points, f):
        if not len(points):
            return b"\0\0"
        flat = {}
        for y, x, word in points:
            if 0 <= y < self.height and 0 <= x < self.width:
                flat[int(y) * self.width + int(x)] = int(word)
        out, last = [], 0
        for place in sorted(flat):
            while place - last > 65535:         # a step on the way that nobody sees
                if f["backdrop"] is None:
                    fail("a gap of more than 65535 pixels between points")
                hidden = self.covered(f).reshape(-1)[last + 1:last + 65536]
                if f["shadow"] is not None or hidden.all():
                    fail("a gap of more than 65535 pixels between points")
                step = 65535 - int(hidden[::-1].argmin())
                last += step
                out.append(struct.pack(">HH", step, int(np.reshape(f["backdrop"][1], -1)[last])))
            out.append(struct.pack(">HH", place - last, flat[place]))
            last = place
        return struct.pack(">H", len(out)) + b"".join(out)

    def view(self, f):
        """All vertices as the camera of picture f sees them."""
        out, at = np.empty((self.vertex_count, 3)), 0
        for m, rest, count in zip(f["matrices"], self.rest, self.counts):
            r = np.array([[m[6], m[7], m[5]], [m[9], m[10], m[11]], [m[1], m[2], m[3]]]) / 32768
            out[at:at + count] = (f["pose"][1] if rest is None else rest) @ r.T + [m[4], m[8], m[0]]
            at += count
        return out

    def bucket(self, depth):
        """The DSP's depth bucket for a sum of three depths"""
        return np.asarray(depth) * (341 * 512 * self.depth) >> 23

    def finest(self, spread):
        """Sets how fine the depth buckets are: as fine as so deep a model allows"""
        self.depth = 1
        while spread * 3 / BUCKET * 2 * self.depth < BUCKETS - 2 and self.depth < self.depth_most:
            self.depth *= 2

    def check(self):
        """Depth and reach of every vertex, as the DSP will see them."""
        worst = spread = 0
        for n, f in enumerate(self.frames):
            self.use(f["set"])
            view = self.view(f)
            z = view[:, 2]
            bad = (z <= DSP_H / 2) | (z > 65000)
            safe = np.where(bad, 1e9, z)
            x, y = view[:, 0] * self.dsp_x / safe, view[:, 1] * DSP_H / safe
            bad |= (np.abs(x * 1000 / self.dsp_x + 320) > 1020) | (np.abs(y + self.height / 2) > 1020) \
                | (np.abs(y) > 1020)
            good = z[~bad]
            if len(good) and np.ptp(good) * 3 / BUCKET > BUCKETS - 2:
                fail("picture %d is deeper than the depth buckets" % n)
            spread = max(spread, np.ptp(good) if len(good) else 0)
            if bad.any():               # its triangles are not drawn: may nobody see it
                t = np.array(self.tri)
                t = t[bad[t].any(1)]
                front = z[t] > DSP_H / 2
                sx = np.where(front, x[t], 0)
                sy = np.where(front, y[t], 0)
                hit = front.any(1) & (sx.min(1) < self.width / 2) & (sx.max(1) > -self.width / 2) \
                    & (sy.min(1) < self.height / 2) & (sy.max(1) > -self.height / 2) \
                    & (np.abs((x[t] * (z[t] > DSP_H / 2)).min(1)) < 4000)
                worst += int((hit & front.all(1)).sum())
        if self.frames:
            self.finest(spread)
        if worst:
            print("make_scene_demo: %d triangles reach into the picture but have a vertex too far outside" % worst)

    def spans(self, f, tri=None):
        """What ps1_dsp.asm draws in picture f, by its arithmetic, to the bit: per span its
        triangle's number, row, first column and the one after the last, and per triangle
        the sum of its corners' depths."""
        x, y, deep, bad = (np.zeros(self.vertex_count, np.int64) for _ in range(4))
        at = 0
        for m, rest, count in zip(f["matrices"], self.rest, self.counts):
            v = np.asarray(f["pose"][1] if rest is None else rest, np.int64) << 9
            m = [int(w) for w in m]
            vz = (m[0] << 24) + v @ [m[1], m[2], m[3]] >> 24
            vx = (m[4] << 24) + v @ [m[6], m[7], m[5]] >> 24
            vy = (m[8] << 24) + v @ [m[9], m[10], m[11]] >> 24
            no = vz <= 500
            q = ((500 << 23) // np.where(no, 1, vz)) + 32 & 0xFFFFC0
            no |= q < 64000
            sx, sy = (4 * q * vx) + (320 << 24), 4 * q * vy + (1 << 23)
            sy = np.where(sy & 0xFFFFFF, sy >> 24, sy >> 24 & ~1) + self.height // 2
            no |= (np.abs(sx) >= 1024 << 24) | (np.abs(sy) >= 1024)
            wide = self.width > 256
            x[at:at + count] = (sx >> 24) * (4096 if wide else 1638) + 4095 - 2048
            y[at:at + count], bad[at:at + count], deep[at:at + count] = sy, no, vz
            at += count
        t = np.array(self.tri if tri is None else tri)
        depth, number = deep[t].sum(1), np.flatnonzero(~(bad[t] > 0).any(1))
        t = t[number]
        tx, ty = x[t], y[t]
        t = (tx[:, 1] - tx[:, 0]) * (ty[:, 2] - ty[:, 0]) > (tx[:, 2] - tx[:, 0]) * (ty[:, 1] - ty[:, 0])
        t &= (tx.max(1) >= 0) & (tx.min(1) < self.width * 4096) & (tx.min(1) >> 12 != tx.max(1) >> 12)
        order = np.argsort(ty, 1, kind="stable")
        t &= (ty.max(1) > 0) & (ty.min(1) < self.height) & (ty.max(1) > ty.min(1))
        tx, ty, order, number = np.take_along_axis(tx, order, 1)[t], np.take_along_axis(ty, order, 1)[t], order[t], number[t]
        left = (order[:, 1] - order[:, 0]) % 3 == 2         # an odd order: the middle corner is on the left
        (x0, x1, x2), (y0, y1, y2) = tx.T, ty.T

        def slope(dx, rows):
            n = np.maximum(rows, 1)
            inverse = np.where(n < 256, np.minimum(0x7FFFFF, np.rint((1 << 23) / n).astype(np.int64)), (1 << 23) // n)
            return dx * inverse >> 23
        long, upper, lower = slope(x2 - x0, y2 - y0), slope(x1 - x0, y1 - y0), slope(x2 - x1, y2 - y1)
        rows = y2 - y0
        k = np.repeat(np.arange(len(rows)), rows)
        i = np.arange(len(k)) - np.repeat(np.cumsum(rows) - rows, rows)
        line = y0[k] + i
        one = x0[k] + i * long[k]
        low = line >= y1[k]
        two = np.where(low, x1[k] + (line - y1[k]) * lower[k], x0[k] + i * upper[k])
        a = np.clip(np.where(left[k], two, one) >> 12, 0, self.width)
        b = np.clip(np.where(left[k], one, two) >> 12, 0, self.width)
        ok = (b > a) & (line >= 0) & (line < self.height)
        return number[k[ok]], line[ok], a[ok], b[ok], depth

    def covered(self, f):
        """The pixels ps1_dsp.asm draws in picture f"""
        k, line, a, b, far = self.spans(f)
        edge = np.zeros((self.height, self.width + 1), int)
        np.add.at(edge, (line, a), 1)
        np.add.at(edge, (line, b), -1)
        cover = edge.cumsum(1)[:, :-1] > 0
        if cover.mean() > .5:           # a full stream: count its spans, the farthest triangles first
            own, first = -np.ones(cover.size, np.int32), np.argsort(-far[k], kind="stable")
            row = line * self.width
            for p, q, n in zip((row + a)[first].tolist(), (row + b)[first].tolist(), k[first].tolist()):
                own[p:q] = n
            own = np.pad(own.reshape(cover.shape), ((0, 0), (1, 1)), constant_values=-1).ravel()
            ends = np.flatnonzero(own[1:] != own[:-1]) + 1
            long = np.diff(ends)[own[ends[:-1]] >= 0]   # pixels of every span; from 9 on four or five units each
            units = np.where(long > 8, 5, 1 + long).sum()
            self.full, need = True, 2 * units + 16 * (len(np.unique(own)) - 1) + .5 * len(long)
        else:
            need = 2.3 * cover.sum() + 6144
        self.stream = max(self.stream, int(need))
        return cover

    # ---- A film's triangles from its own pictures ----
    def pixels(self, f, tri):
        """Every pixel of every triangle that faces the camera in picture f: triangle, place in
        the picture and how near it is there (1 / distance)."""
        k, line, a, b, depth = self.spans(f, tri)
        wide = b - a
        n = np.repeat(np.arange(len(k)), wide)
        col = a[n] + np.arange(len(n)) - np.repeat(np.cumsum(wide) - wide, wide)
        k, row = k[n], line[n]
        v = self.view(f)[np.asarray(tri)]
        z = np.maximum(v[..., 2], 1.)
        x, y = v[..., 0] / z * self.dsp_x + self.width / 2, v[..., 1] / z * DSP_H + self.height / 2
        near = 1 / z
        ax, ay, bx, by = x[:, 1] - x[:, 0], y[:, 1] - y[:, 0], x[:, 2] - x[:, 0], y[:, 2] - y[:, 0]
        area = ax * by - bx * ay
        area = np.where(np.abs(area) < 1e-9, 1e-9, area)
        px, py = col + .5 - x[k, 0], row + .5 - y[k, 0]
        here = near[k, 0] + ((px * by[k] - bx[k] * py) * (near[k, 1] - near[k, 0])
                             + (ax[k] * py - px * ay[k]) * (near[k, 2] - near[k, 0])) / area[k]
        return k, row * self.width + col, np.clip(here, near.min(1)[k], near.max(1)[k]), depth

    def winners(self, k, at, key):
        """Per pixel of the picture the triangle with the least key, -1: none"""
        first = np.lexsort((key, at))
        first = first[np.append(True, np.diff(at[first]) > 0)] if len(at) else first
        own = -np.ones(self.width * self.height, int)
        own[at[first]] = k[first]
        return own

    def darker(self, table, by):
        """A triangle's colour table and page in the shade"""
        clut, page = table
        words = np.asarray(self.pages[page] if clut is None else self.cluts[clut])
        dark = sum(((words >> s & m) * by).astype(np.int64) << s for s, m in ((11, 31), (5, 63), (0, 31)))
        return (None, self.add_lit(dark)) if clut is None else (self.add_clut(dark), page)

    def fit(self, parts, most, extra=0, inside=0, shade=.5, wrong=0, rounds=12):
        """Makes the only set into one for each of parts (lists of pictures), as these need it:

        - Where they look into the model, at the back of a triangle over more than <inside>
          pixels a picture, the triangle gets a second side, darker by <shade>.
        - With more than <most> triangles in view, those go whose loss shows least: small ones
          with nearly the same surface behind them.  A gap to something farther away or to
          the backdrop counts GAP times as much as another texel.
        - The DSP draws by the mean depth of the triangles, so a long one can cover what is in
          front of it.  Those are halved until no more than <wrong> pixels a picture are
          wrong or <extra> triangles have come of it.
        - Triangles that no picture shows are left out; that changes nothing else.
        """
        if len(self.sets) != 1 or any(r is None for r in self.rest) or any(f["level"] is not None for f in self.frames):
            fail("fit needs one set of rigid objects without light levels")
        owner = np.repeat(np.arange(len(self.counts)), self.counts)
        place = np.concatenate(self.rest).astype(float)
        base_tri, base_uv, base_table = list(self.tri), list(self.uv), list(self.table)
        shaded_tables, results = {}, []
        deep = [self.view(f)[:, 2] for f in self.frames]
        self.finest(max(np.ptp(z[(z > DSP_H / 2) & (z <= 65000)]) for z in deep if (z > DSP_H / 2).any()))

        def load(points, whose, tri):   # the set, for the time being: every vertex may hang on any object
            order = np.argsort(whose, kind="stable")
            self.rest[:] = [points[whose == o] for o in range(len(self.counts))]
            self.counts[:] = [len(r) for r in self.rest]
            to = np.empty(len(order), int)
            to[order] = np.arange(len(order))
            return to[np.asarray(tri)]
        for number, part in enumerate(parts):
            points, whose = place, owner
            tri, uv, table = np.array(base_tri), list(base_uv), list(base_table)
            frames = [self.frames[n] for n in part]
            if inside:
                both, seen = np.concatenate((tri, tri[:, ::-1])), np.zeros(2 * len(tri))
                now = load(points, whose, both)
                for f in frames:
                    k, at, near, _ = self.pixels(f, now)
                    first = self.winners(k, at, -near)
                    front = k < len(tri)
                    behind = np.zeros(len(first))       # nearly as near as the back: an edge, not a view inside
                    np.maximum.at(behind, at[front], near[front])
                    back = np.zeros(len(first))
                    np.maximum.at(back, at[~front], near[~front])
                    look = (first >= len(tri)) & (behind < back * .996)
                    seen += np.bincount(first[look], minlength=len(seen))
                more = np.flatnonzero(seen[len(tri):] > inside * len(frames))
                for i in more:
                    if table[i] not in shaded_tables:
                        shaded_tables[table[i]] = self.darker(table[i], shade)
                    uv.append(uv[i][::-1])
                    table.append(shaded_tables[table[i]])
                tri = np.concatenate((tri, tri[more][:, ::-1]))
                print("part %d: %d triangles get an inside, %.1f of %.1f pixels a picture" % (
                    number, len(more), seen[len(base_tri):][more].sum() / len(frames), seen.sum() / len(frames)))
            while True:
                now, lost, gaps = load(points, whose, tri), np.zeros(len(tri)), np.zeros(len(tri))
                for f in frames[::2]:
                    k, at, near, _ = self.pixels(f, now)
                    order = np.lexsort((-near, at))
                    k, at, near = k[order], at[order], near[order]
                    first = np.flatnonzero(np.append(True, np.diff(at) > 0))
                    second = np.minimum(first + 1, len(at) - 1)
                    same = (second > first) & (at[second] == at[first]) & (near[second] > near[first] * .985)
                    lost += np.bincount(k[first], np.where(same, 1, GAP), len(tri))
                    gaps += np.bincount(k[first], ~same, len(tri))
                left = int((lost > 0).sum())
                keep = lost > 0
                if left > most:         # in steps, as one's loss depends on the others
                    keep[np.argsort(lost)[:len(tri) - max(most, int(left * .88))]] = False
                print("part %d: %d triangles in view, %d stay; without the others %.1f pixels a picture show what is behind" % (
                    number, left, keep.sum(), gaps[~keep].sum() / len(frames[::2])))
                tri, uv, table = tri[keep], [u for u, s in zip(uv, keep) if s], [t for t, s in zip(table, keep) if s]
                if left <= most:
                    break
            room = len(tri) + extra
            for turn in range(rounds + 1):
                now = load(points, whose, tri)
                shown, score, total = np.zeros(len(tri), bool), np.zeros(len(tri)), 0
                for f in frames:
                    k, at, near, depth = self.pixels(f, now)
                    key = self.bucket(depth) * len(tri) + np.arange(len(tri))   # the first of a bucket is in front
                    least = np.full(self.width * self.height, 1 << 60)
                    np.minimum.at(least, at, key[k])
                    shown[k[key[k] <= least[at]]] = True
                    if not wrong:
                        continue
                    drawn, true = self.winners(k, at, key[k]), self.winners(k, at, -near)
                    far = np.zeros(len(drawn))
                    mine = drawn[at] == k
                    far[at[mine]] = near[mine]
                    best = np.zeros(len(drawn))
                    np.maximum.at(best, at, near)
                    bad = (drawn >= 0) & (drawn != true) & (far * 1.01 < best)
                    a, b, total = drawn[bad], true[bad], total + bad.sum()
                    # the one that is farther from its mean depth there is the one to halve
                    off_a, off_b = np.abs(1 / far[bad] - depth[a] / 3), np.abs(1 / best[bad] - depth[b] / 3)
                    score += np.bincount(np.where(off_a > off_b, a, b), minlength=len(score))
                print("part %d, round %d: %d of %d triangles show, %.1f pixels a picture in the wrong order" % (
                    number, turn, shown.sum(), len(tri), total / len(frames)))
                tri, uv, table = tri[shown], [u for u, s in zip(uv, shown) if s], [t for t, s in zip(table, shown) if s]
                score = score[shown]
                if turn == rounds or total <= wrong * len(frames) or len(tri) >= room:
                    break
                points, whose, tri, uv, table = self.halve(points, whose, tri, uv, table, score, room, total)
            results.append((points, whose, tri, uv, table))
        for part, (points, whose, tri, uv, table) in zip(parts, results):
            used = np.zeros(len(points), bool)
            used[np.unique(tri)] = True
            to, keep = np.full(len(points), -1), [o for o in range(len(self.sets[0]["counts"])) if (used & (whose == o)).any()]
            now = self.new_set()
            for o in keep:
                those = np.flatnonzero(used & (whose == o))
                to[those] = self.add_object(points[those]) + np.arange(len(those))
            for t, u, c in zip(tri, uv, table):
                self.add_triangle(to[t], u, *c)
            for n in part:
                self.frames[n]["matrices"] = [self.frames[n]["matrices"][o] for o in keep]
                self.frames[n]["set"] = now - 1
        self.sets.pop(0)
        self.use(0)
        if any(f["set"] is None for f in self.frames) or sorted(n for p in parts for n in p) != list(range(len(self.frames))):
            fail("every picture has to belong to one part")

    @staticmethod
    def halve(points, whose, tri, uv, table, score, room, total):
        """The triangles with the most wrong pixels, cut across their longest edge, and those
        that share it, so that no gap opens."""
        place = np.unique(np.column_stack((whose, points)), axis=0, return_inverse=True)[1].reshape(-1)
        edges = {}
        for i, t in enumerate(tri):
            for j in range(3):
                edges.setdefault(tuple(sorted((place[t[j]], place[t[(j + 1) % 3]]))), []).append((i, j))
        cut, busy, count = {}, set(), len(tri)
        for i in np.argsort(-score):
            if score[i] < max(1, total * .004) or count >= room:
                break
            t = tri[i]
            # only within a rigid part, and not below a hand's breadth
            sides = [(np.linalg.norm(points[t[j]] - points[t[(j + 1) % 3]]), j) for j in range(3) if whose[t[j]] == whose[t[(j + 1) % 3]]]
            if not sides:
                continue
            _, j = max(sides)
            key = tuple(sorted((place[t[j]], place[t[(j + 1) % 3]])))
            those = edges[key]
            if key[0] == key[1] or any(k in busy for k, _ in those) or max(np.abs(np.diff(uv[i], axis=0)).max(), 0) < 2:
                continue
            busy |= {k for k, _ in those}
            count += len(those)
            cut.update(those)
        out, out_uv, out_table, new, new_whose, middle = [], [], [], [], [], {}
        for i, t in enumerate(tri):
            if i not in cut:
                out.append(t); out_uv.append(uv[i]); out_table.append(table[i])
                continue
            j = cut[i]
            a, b, c = (int(t[(j + n) % 3]) for n in range(3))
            ua, ub, uc = (uv[i][(j + n) % 3] for n in range(3))
            key = tuple(sorted((place[a], place[b])))
            if key not in middle:
                middle[key] = len(points) + len(new)
                new.append(np.rint((points[a] + points[b]) / 2))
                new_whose.append(whose[a])
            m, um = middle[key], tuple(int(round((p + q) / 2)) for p, q in zip(ua, ub))
            out += [np.array((a, m, c)), np.array((m, b, c))]
            out_uv += [(ua, um, uc), (um, ub, uc)]
            out_table += [table[i]] * 2
        if new:
            points, whose = np.concatenate((points, new)), np.concatenate((whose, new_whose))
        return points, whose, np.array(out), out_uv, out_table

    def cells(self, f):
        """What picture f does to its page, a bit per CELL: first where anything
        is on the backdrop, then where the model hides all of it.  Cuts the
        model's part off the shadow and leaves that as ps1_demo.s wants it."""
        cover = self.covered(f)
        some = cover.copy()
        if f["shadow"] is not None:
            dark = np.where(cover[:, ::2] & cover[:, 1::2], 0, f["shadow"])
            some |= np.repeat(dark > 0, 2, 1)
            f["shadow"] = shadow_runs(dark)
        out = b""
        for part, all_of_it in ((some, False), (cover, True)):
            c = part.reshape(self.height // CELL[1], CELL[1], self.width // CELL[0], CELL[0])
            c = c.all((1, 3)) if all_of_it else c.any((1, 3))
            c = np.pad(c, ((0, 0), (0, -c.shape[1] % 32)))
            out += np.packbits(c, 1).tobytes()
        return out

    @staticmethod
    def patches(all_uv, table):
        """A number per triangle, the same for those that hang together on their page."""
        above = list(range(len(table)))

        def top(i):
            while above[i] != i:
                above[i] = i = above[above[i]]
            return i
        at = {}
        for i, (uv, (_, page)) in enumerate(zip(all_uv, table)):
            for corner in uv:
                above[top(i)] = top(at.setdefault((page, corner), i))
        return [top(i) for i in range(len(table))]

    def nested_texels(self, all_uv, table):
        """lit_texels for many slanted triangles: only what a triangle needs takes
        room, so that pieces of the pages interlock."""
        pieces = {}
        patches = self.patches(all_uv, table) if self.lights else [0] * len(table)
        for i, (uv, (_, page)) in sorted(enumerate(zip(all_uv, table)), key=lambda e: min(e[1][0])):
            uv = np.array(uv)
            if np.ptp(uv, 0).max() > 255 - 2 * NEST:
                fail("a triangle covers more than 250 texels")
            page = page, patches[i]
            for piece in pieces.setdefault(page, []):
                low, high = np.minimum(piece[0], uv.min(0)), np.maximum(piece[1], uv.max(0))
                if (high - low).max() < 256 - 2 * NEST:
                    piece[0], piece[1] = low, high
                    piece[2].append(i)
                    break
            else:
                pieces[page].append([uv.min(0), uv.max(0), [i]])
        items = []
        for (page, _), those in pieces.items():
            for low, high, who in those:
                low = low - NEST
                w, h = high + NEST + 1 - low
                x, y = np.meshgrid(np.arange(w), np.arange(h))
                need = np.zeros((h, w), bool)
                for i in who:
                    c = np.array(all_uv[i], float) - low
                    inside = (x >= c[:, 0].min() - NEST) & (x <= c[:, 0].max() + NEST) \
                        & (y >= c[:, 1].min() - NEST) & (y <= c[:, 1].max() + NEST)
                    turn = np.cross(np.append(c[1] - c[0], 0), np.append(c[2] - c[0], 0))[2]
                    for a, b in ((0, 1), (1, 2), (2, 0)) if turn else ():
                        n = np.array([c[a, 1] - c[b, 1], c[b, 0] - c[a, 0]]) * np.sign(turn)
                        inside &= (x - c[a, 0]) * n[0] + (y - c[a, 1]) * n[1] >= -NEST * np.abs(n).sum()
                    need |= inside
                items.append((need, page, low, who))
        items.sort(key=lambda e: (-max(e[0].shape), -e[0].size))
        # places on every second column and row, all tried at once
        high = 2048
        taken, used = np.zeros((high // 2, 128), bool), np.zeros((high, 256), bool)
        strip, offsets, uvs = np.zeros((high, 256), int), [0] * len(all_uv), list(all_uv)
        spectrum, last = np.zeros((high // 2, 65), complex), 0
        for need, page, low, who in items:
            h, w = need.shape
            even = np.pad(need, ((0, h % 2), (0, w % 2)))
            even = even.reshape(even.shape[0] // 2, 2, -1, 2).any((1, 3))
            hits = np.fft.irfft2(spectrum * np.conj(np.fft.rfft2(even, taken.shape)), taken.shape)
            free = hits[:len(taken) - len(even) + 1, :128 - even.shape[1] + 1] < .5
            if not free.any():
                fail("more than %d rows of texels" % high)
            row, col = np.unravel_index(free.argmax(), free.shape)
            taken[row:row + even.shape[0], col:col + even.shape[1]] |= even
            spectrum = np.fft.rfft2(taken)
            row, col = 2 * int(row), 2 * int(col)
            last = max(last, row + h)
            source = self.pages[page]
            y, x = np.nonzero(need)
            used[row + y, col + x] = True
            strip[row + y, col + x] = source[np.clip(y + low[1], 0, len(source) - 1), np.clip(x + low[0], 0, source.shape[1] - 1)]
            for i in who:
                uv = np.array(all_uv[i])
                first = uv.min(0) - NEST
                at = first - low + [col, row]
                offsets[i] = int(at[1] * 256 + at[0]) * 2
                uvs[i] = tuple((int(u), int(v)) for u, v in uv - first)
        strip, used = strip[:last], used[:last]
        print("texels: %d needed, room for %d" % (used.sum(), used.size))
        for step in ((0, 1), (0, -1), (1, 0), (-1, 0)) * 2:
            fill = ~used & np.roll(used, step, (0, 1))
            strip[fill] = np.roll(strip, step, (0, 1))[fill]
            used = used | fill
        return strip.astype(">u2").tobytes(), uvs, offsets

    def lit_texels(self, all_uv, table):
        """Every colour table's part of its page as screen words: rectangles in a
        strip 256 wide.  Returns the strip and per triangle its corners' U and
        V in its rectangle and the byte offset of that one."""
        groups = {}
        for i, (uv, key) in enumerate(zip(all_uv, table)):
            u, v = zip(*uv)
            page = self.pages[key[1]]
            high, wide = (256, 256) if isinstance(page, bytes) else page.shape
            box = [max(0, min(u) - MARGIN), max(0, min(v) - MARGIN),
                   min(wide - 1, max(u) + MARGIN), min(high - 1, max(v) + MARGIN)]
            if max(box[2] - box[0], box[3] - box[1]) > 255:
                fail("a triangle covers more than 250 texels")
            groups.setdefault(key, []).append((box, [i]))
        size = lambda b: (b[2] - b[0] + 1) * (b[3] - b[1] + 1)
        rects = []
        for key, boxes in groups.items():
            merged = True
            while merged:
                merged, kept = False, []
                for box, who in sorted(boxes, key=lambda e: -size(e[0])):
                    for k, (other, those) in enumerate(kept):
                        both = [min(box[0], other[0]), min(box[1], other[1]), max(box[2], other[2]), max(box[3], other[3])]
                        if size(both) <= size(box) + size(other) and max(both[2] - both[0], both[3] - both[1]) < 256:
                            kept[k], merged = (both, those + who), True
                            break
                    else:
                        kept.append((box, who))
                boxes = kept
            rects += [(box, who, key) for box, who in boxes]
        rects.sort(key=lambda e: (e[0][1] - e[0][3], e[0][0] - e[0][2]))
        sky, strip, offsets, uvs = np.zeros(256, int), np.zeros((0, 256), int), [0] * len(all_uv), list(all_uv)
        places = gapless([(b[2] - b[0] + 1, b[3] - b[1] + 1) for b, _, _ in rects]) if self.close_fit else None
        for number, (box, who, (clut, page)) in enumerate(rects):
            w, h = box[2] - box[0] + 1, box[3] - box[1] + 1
            if places:
                row, col = places[number]
            else:
                tops = np.array([sky[c:c + w].max() for c in range(256 - w + 1)])
                col = int(tops.argmin())
                row = int(tops[col])
                sky[col:col + w] = row + h
            if row + h > len(strip):
                strip = np.concatenate((strip, np.zeros((row + h - len(strip), 256), int)))
            part = slice(box[1], box[3] + 1), slice(box[0], box[2] + 1)
            if clut is None:
                strip[row:row + h, col:col + w] = self.pages[page][part]
            else:
                texels = np.frombuffer(self.pages[page], np.uint8).reshape(256, 256)
                strip[row:row + h, col:col + w] = self.cluts[clut][texels[part]]
            for i in who:
                offsets[i] = (row * 256 + col) * 2
                uvs[i] = tuple((u - box[0], v - box[1]) for u, v in all_uv[i])
        return strip.astype(">u2").tobytes(), uvs, offsets

    def write(self, out, live=None):
        """live: instead of pictures, a function that adds the tables of a scene that
        ps1_demo.s makes up as it goes (TREX/ps1/chase.s) to a Blob, or bytes to it
        with its second argument, and returns more equates."""
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        self.even_out()
        self.check()
        size, count = len(self.tri), self.vertex_count
        wide = self.width > 256
        cols = (self.width + 23) // 24
        ytri = MASK + (self.height if wide else 240) * cols
        for ring in 2048, 1024, 512:    # the DSP's transmit ring: the larger, the less the DSP waits for the link
            xuv = 0x0800 + ring * (ring > 512) + size + 2       # one of 512 words is below that, as the T-Rex's
            xproj = xuv + 2 * size
            if xproj + 4 * count <= XTOP:
                break
        window = ytri + 3 * size            # where the DSP has the mask of a cockpit's window
        if xproj + 4 * count > XTOP or window + self.windows * self.height * cols > 0x4000 or self.height % 8:
            fail("the model does not fit the DSP: %d vertices, %d triangles" % (count, size))
        o = Blob()

        def raw(name, data):
            o.add(name, "B", b"")
            place = len(o.b)
            o.b += data
            return place

        o.add("PD_INV", "L", [0] + [min(0x7FFFFF, round((1 << 23) / n)) for n in range(1, 256)])
        o.add("PD_GRAD", "L", [0] + [max(0, min(0x7FFFFF, (1 << 22) // d - 1)) for d in range(1, 1025)])
        direct = bool(self.lights) or not live and all(f["level"] is None for f in self.frames)
        tri, uvs, table, rest, counts = ([e for s in self.sets for e in s[k]] for k in ("tri", "uv", "table", "rest", "counts"))
        if self.lights:                 # every level applied: takes memory, saves time
            first = {page: clut for clut, page in table}
            pages, self.pages = self.pages, [np.frombuffer(p, np.uint8).reshape(256, 256).astype(int) + 256 * first.get(k, 0)
                                             for k, p in enumerate(self.pages)]
            strip, uvs, offsets = self.nested_texels(uvs, table)
            self.pages, light_bytes = pages, len(strip)
            strip, cluts = np.frombuffer(strip, ">u2"), np.array(self.cluts)
            texels = b"".join(cluts[(strip >> 8) + k, strip & 255].astype(">u2").tobytes() for k in range(self.lights))
        elif direct:                    # colour tables are applied already
            texels, uvs, offsets = (self.nested_texels if self.nested else self.lit_texels)(uvs, table)
        elif any(clut is None for clut, _ in table):
            fail("levels need colour tables")
        o.add("PD_UV", "L", [w for (a, b, c) in uvs for w in
                             (a[0] << 16 | b[0] << 8 | c[0], a[1] << 16 | b[1] << 8 | c[1])])
        o.add("PD_TRI", "L", [xproj + 4 * v for t in tri for v in t])
        for name, words in zip(("PD_COVERX", "PD_COVERY"), coverage()):
            o.add(name, "L", words)
        o.add("PD_OBJECTS", "H", counts)
        rigid = [pack(v).tobytes() for v in rest if v is not None]
        raw("PD_REST", b"".join(rigid))
        if direct:
            o.add("PD_TABLE", "L", [w & 0xFFFFFFFF for at in offsets for w in (0, at)])
            raw("PD_CLUT", b"")
        else:
            texels = b"".join(self.pages)
            o.add("PD_TABLE", "L", [w for clut, page in table for w in (clut * 512, page * 65536)])
            raw("PD_CLUT", np.array(self.cluts).astype(">u2").tobytes())
        raw("PD_TEXELS", texels)
        if self.masks:                  # shadows: two (shift, mask) per darkness
            o.add("PD_MASKS", "L", [w for level in self.masks for w in level])
        places, records = {}, []
        lights = [("LIGHTS", self.lights), ("LIGHT_BYTES", light_bytes)] if self.lights else []

        def store(kind, key, data):
            if key is None:
                key = data
            if (kind, key) not in places:
                places[kind, key] = raw(kind, data)
                o.eq.pop()              # offsets are in PD_FRAME only
            return places[kind, key]

        for f in self.frames:
            f["at"] = [store("matrix", None, np.array(f["matrices"], np.int64).astype(">i4").tobytes()),
                       store("pose", f["pose"][0], pack(f["pose"][1]).tobytes()) if f["pose"] else f["set"]]
            self.use(f["set"])
            f["cells"] = self.cells(f)
        # If every picture draws on all of the page, the first map says nothing.
        right = np.packbits(np.arange((self.width // CELL[0] + 31) // 32 * 32) >= self.width // CELL[0])    # of the picture
        maps = [np.frombuffer(f["cells"], np.uint8).reshape(2, -1, len(right)) | right for f in self.frames]
        filled = bool(maps) and all((some == 255).all() for some, _ in maps)
        if filled:
            for f, (_, hidden) in zip(self.frames, maps):
                f["cells"] = hidden.tobytes()
        for f in self.frames:
            self.use(f["set"])
            f["at"] += [store("backdrop", f["backdrop"][0], np.asarray(f["backdrop"][1]).astype(">u2").tobytes())
                        if f["backdrop"] else 0,
                        store("shadow", None, f["shadow"]) if f["shadow"] else 0]
            f["at"] += [store("points", None, self.point_list(f[k], f)) for k in ("behind", "front")]
            f["at"] += [store("level", None, bytes(f["level"])) if f["level"] is not None else 0,
                        store("cells", None, f["cells"])]
            records += f["at"]
        o.add("PD_FRAME", "L", records)
        if self.steps is not None:
            if len(self.steps) != len(self.frames):
                fail("%d pictures, but %d steps" % (len(self.frames), len(self.steps)))
            o.add("PD_STEPS", "H", [round(n * 200 / 50 * 256) for n in self.steps])
        points = live or any(len(f["behind"]) or len(f["front"]) for f in self.frames)
        more = live(o, raw) if live else []
        # A picture's stream: at most two bytes a pixel, and more for every span and triangle
        # (measured: up to 2.3 in all).  Of a full picture the spans are counted.  Too small
        # a buffer hangs the program.  The program doubles this for wide films.
        stream = 64
        while self.stream + 2048 > stream * 1024 * (1 + wide):
            stream += 64 if self.close_fit else stream
        o.write(out / "scene.bin", out / "scene.i",
                [("WIDTH", self.width), ("HEIGHT", self.height), ("OBJECTS", len(self.counts)),
                 ("SETS", len(self.sets)), ("SET_REST", 8 * count),
                 ("VERTICES", count), ("TRIANGLES", size), ("SAMPLES", len(self.frames)),
                 ("STEP_TIME", round(200 * 256 / self.rate)), ("DSP_XUV", xuv), ("DSP_XPROJ", xproj),
                 ("DSP_YTRI", ytri), ("BLACK", int(self.black)), ("POINTS", int(bool(points))),
                 ("LIVE", int(bool(live))), ("DIRECT", int(direct)), ("SMALL", int(not self.full)), ("STREAM_KB", stream),
                 ("SHAPES", int(self.rest[-1] is None)),
                 ("CELL_LONGS", (self.width // CELL[0] + 31) // 32), ("CELL_ROWS", self.height // CELL[1]), ("FILLED", int(filled)),
                 ("SHADOWS", int(any(f["shadow"] for f in self.frames))),
                 ("LEVELS", int(bool(live) or any(f["level"] is not None for f in self.frames))), *lights, *[("DSP_WINDOW", window)] * self.windows, *more])
        (out / "model.inc").write_text(
            "; Written by tools/make_scene_demo.py\n" + "".join("%s\t\tequ\t%d\n" % e for e in (
                ("SCENE", 1), ("N_OBJ", len(self.counts)), ("N_VERT", count), ("N_TRI", size),
                ("SCREEN_W", self.width), ("SCREEN_H", self.height), ("CENTRE_Y", self.height // 2),
                ("LIVE", int(bool(live))), ("DIRECT", int(direct)), ("RING", ring), ("DEPTH", self.depth),
                ("SMALL", int(not self.full)),  # small triangles, not a full picture: draw_film.s
                *[("WINDOWS", 1)] * self.windows)))
        kinds = {}
        for (kind, _), place in places.items():
            kinds[kind] = kinds.get(kind, 0) + 1
        print("%s: %d bytes; %d sets of %d objects, %d vertices, %d triangles, %d pictures at %.2f/s, %d colour tables, "
              "%d pages, %d bytes of texels, %s" % (out / "scene.bin", len(o.b), len(self.sets), len(self.counts), count, size,
                                                     len(self.frames), self.rate, len(self.cluts), len(self.pages),
                                                     len(texels), kinds))


# ---- Pace ---------------------------------------------------------------------
def in_view(own):
    """Spans and triangles that show, from a picture of the triangles' numbers, -1: none"""
    edges = np.diff(np.pad(own, ((0, 0), (1, 0)), constant_values=-1), axis=1) != 0
    return (edges & (own >= 0)).sum(), len(np.unique(own))


def timetable(places, cost, seconds, spare):
    """Pictures at a constant speed, each as long as such a one takes (cost: ms at places,
    0 to 1 along the way) and spare blanks more.  Gives their places and how many blanks
    each stays, from a running sum: the player shows a few blanks late, which evens out the
    rest.  The loop closes."""
    cost = np.mean([np.roll(cost, k) for k in range(-2, 3)], 0) / 20
    total = round(seconds * 50)
    at, exact = [0], 0.
    while at[-1] < total - 4:
        exact += np.interp(at[-1] / total % 1, np.append(places, 1), np.append(cost, cost[0])) + spare
        at.append(round(exact))
    at = np.rint(np.array(at) * total / at[-1]).astype(int)
    steps = np.diff(at)
    print("%d pictures of %d to %d blanks, %.2f a second; a picture takes %.0f to %.0f ms, %.0f on average" % (
        len(steps), steps.min(), steps.max(), 50 / steps.mean(), min(cost) * 20, max(cost) * 20, np.mean(cost) * 20))
    return at[:-1] / total, steps


# ---- Scenes exported by the Blender tools ------------------------------------
def numbers(path):
    text = re.sub(r";.*", "", Path(path).read_text())
    return [int(t[1:], 16) if t[0] == "$" else int(t) for t in re.findall(r"\$[0-9a-f]+|\b\d+\b", text)]


def q23(v):
    v &= 0xFFFFFF
    return (v - (1 << 24) if v >> 23 else v) / 8388608


def shaded(colours, factors, grade=(1, 1, 1)):
    """15-bit PS1 colours times 0..63 / 64 * 1.5, as trex_m68030.s shades them."""
    out = 0
    for shift, factor, place in ((0, factors[0], 11), (5, factors[1], 6), (10, factors[2], 0)):
        c = colours >> shift & 31
        s = np.minimum(c * int(factor) * 3 >> 7, 31)
        if place == 6:                  # green has a bit more to offer
            out = out | np.minimum(np.rint(np.where((s == 0) & (c > 0), 1, s) * 2 * grade[1]).astype(int), 63) << 5
        else:
            s = np.minimum(np.rint(s * grade[place == 0 and 2]).astype(int), 31)
            out = out | np.where((s == 0) & (c > 0), 1, s) << place
    return out


class Export:
    """A folder of tools/blender_export_model.py and blender_export_falcon.py: a
    scene with a fixed camera, one flat normal per triangle, no morph targets."""
    def __init__(self, model):
        model = Path(model)
        base, normals, self.triangles = read_tmd(model / "trex.tmd")
        for t in self.triangles:        # they wind the other way than the T-Rex
            for key in ("vertices", "uv"):
                if key in t:
                    t[key] = t[key][::-1]
        data = (model / "backdrop_path.bin").read_bytes()
        lap, self.focal_x, self.focal_y, _ = struct.unpack(">4I", data[:16])
        path = np.frombuffer(data[16:], ">i4").reshape(-1, 13)
        if lap or (path[:, :12] != path[0, :12]).any():
            fail("the loop has to start at sample 0 and the camera to stand still")
        self.rotation, self.move = path[0, :9].reshape(3, 3) / 8388608, path[0, 9:12].astype(float)
        deltas = np.frombuffer((model / "backdrop_poses.bin").read_bytes(), ">i2").reshape(-1, len(base), 3)
        self.poses = (base[None] + deltas)[path[:, 12] // (6 * len(base))]
        if np.abs(self.poses).max() > 32767:
            fail("poses exceed 16 bits")
        # Texture seams double vertices, which only have a place here.
        _, first, same = np.unique(self.poses.transpose(1, 0, 2).reshape(len(base), -1), axis=0,
                                   return_index=True, return_inverse=True)
        self.poses, same = self.poses[:, first], same.reshape(-1)
        for t in self.triangles:
            t["vertices"] = [int(same[v]) for v in t["vertices"]]
        # Light: one level and tint per triangle, as in trex_dsp.asm.
        words = numbers(model / "backdrop_lights.inc")
        lights = np.array([q23(w) for w in words[:18]]).reshape(2, 3, 3)
        ambient = [q23(w) for w in words[18:20]]
        self.ramp = np.array(numbers(model / "backdrop_ramp.inc")).reshape(64, 3)
        if any(len(set(t["normals"])) > 1 for t in self.triangles):
            fail("a triangle with different corner normals")
        faces = normals[[t["normals"][0] for t in self.triangles]] @ self.rotation.T
        red, green = (np.minimum(np.maximum(faces @ lights[c].T, 0).sum(1), .9999999) for c in (0, 1))
        ratio = (red + ambient[0]) / (green + ambient[1])
        self.bank = sum((ratio > t).astype(int) for t in TINTS) * 16 \
            + np.minimum((.299 * red + .701 * green) * 16, 15).astype(int)
        self.tims = {p: (model / ("trex_texture_page_%d.tim" % p)).read_bytes()
                     for p in EXPORT_PAGES if any(t["page"] == p for t in self.triangles)}
        self.fine = {}

    def finer(self, page, path, size=256):
        """Take a page from its square picture instead of the TIM, which has
        256 x 256 texels of 256 colours."""
        image = Image.open(path).convert("RGB")
        rgb = np.asarray(image.resize((size, size), Image.Resampling.BOX), float)
        colours = np.frombuffer(self.tims[page], "<u2", 256, 20).astype(int)
        index = np.frombuffer(self.tims[page], np.uint8, 65536, 544).reshape(256, 256)
        tim = np.stack([(colours >> s & 31) * 255 / 31 for s in (0, 5, 10)], -1)[index]
        small = np.asarray(image.resize((256, 256), Image.Resampling.BOX), float)
        if np.abs(small - tim).mean() > 12:
            fail("%s is not the picture of page %d" % (path, page))
        self.fine[page] = rgb

    def add_to(self, scene, grade=(1, 1, 1)):
        """Its triangles and pages; the colours of a triangle never change."""
        pages, tables = {}, {}
        for p, tim in self.tims.items():
            pages[p] = scene.add_page(np.frombuffer(tim, np.uint8, 65536, 544))
        # Its parts are objects of their own: self.motion has their rotation and
        # place per sample; what is left over changes its shape.
        groups, self.rest = rigid_parts(self.poses)
        groups, self.rest = self.small_parts(groups)
        number, self.motion = np.zeros(self.poses.shape[1], int), []
        for g in groups:
            home = self.home(g)
            home = np.rint(home * min(8, 30000 / max(1, np.abs(home).max())))
            number[g] = scene.add_object(home) + np.arange(len(g))
            track = self.poses[:, g].transpose(1, 0, 2).reshape(len(g), -1).astype(float)
            for least in 1e-9, 1e-3, 1e-2:      # a nearly flat part has no say in its third direction
                fit = np.linalg.lstsq(np.concatenate([home, np.full((len(g), 1), max(1, np.abs(home).max()))], 1), track, rcond=least)[0]
                if np.abs(fit[:3]).max() < 2:
                    break
            fit[3] *= max(1, np.abs(home).max())
            fit = fit.reshape(4, -1, 3).transpose(1, 2, 0)
            self.motion.append((fit[:, :, :3], fit[:, :, 3]))
        if len(self.rest):
            number[self.rest] = scene.add_object(count=len(self.rest)) + np.arange(len(self.rest))
        for t, b in zip(self.triangles, self.bank):
            page = t["page"]
            if page in self.fine:
                if (page, b) not in tables:
                    c = self.fine[page] * self.ramp[b] * 1.5 / 64 * [grade[0], grade[1], grade[2]]
                    tables[page, b] = scene.add_lit(rgb565(c))
                scale = len(self.fine[page]) // 256
                scene.add_triangle(number[list(t["vertices"])],
                                   [(u * scale + scale // 2, v * scale + scale // 2) for u, v in t["uv"]], None, tables[page, b])
                continue
            if page is None:            # a colour table that is the same all over
                colour = sum(c >> 3 << 5 * i for i, c in enumerate(t["colour"]))
                key, colours, uv = (colour, b, None), np.full(256, colour), [(0, 0)] * 3
            else:
                key, colours, uv = (page, b), np.frombuffer(self.tims[page], "<u2", 256, 20).astype(int), t["uv"]
                index = np.frombuffer(self.tims[page], np.uint8, 65536, 544).reshape(256, 256)
                u, v = zip(*uv)
                if (colours[index[min(v):max(v) + 1, min(u):max(u) + 1]] == 0).any():
                    fail("see-through texels are not supported")
            if key not in tables:
                tables[key] = scene.add_clut(shaded(colours, self.ramp[b], grade))
            scene.add_triangle(number[list(t["vertices"])], uv, tables[key], pages.get(page, 0))

    def home(self, group):
        """A part's own shape: from the first sample, or, if it is shrunk there, as a bolt
        between two shots is, from the one in which it is largest."""
        size = np.ptp(self.poses[:, group], axis=1).max(1)
        p = self.poses[0 if size[0] * 2 > size.max() else size.argmax()][group]
        return p - p.mean(0)

    def small_parts(self, groups, tolerance=1.5):
        """What is too flat or too small for rigid_parts: a piece that hangs together is an
object, too, if one matrix a sample moves all of it, or else each of its vertices."""
        left = set(self.rest.tolist())
        for v in self.rest:             # one that rounding keeps from its neighbours' part
            near = {q for t in self.triangles if v in t["vertices"] for q in t["vertices"]} - left
            best = []
            for i, g in enumerate(groups):
                if near & set(g.tolist()):
                    home, at = self.poses[0][g].mean(0), lambda p, h: np.append((p - h) / 1000, 1.)
                    fit = np.linalg.lstsq(np.array([at(p, home) for p in self.poses[0][g]]),
                                          self.poses[:, g].transpose(1, 0, 2).reshape(len(g), -1).astype(float), rcond=1e-9)[0]
                    best.append((np.abs(at(self.poses[0][v], home) @ fit - self.poses[:, v].reshape(-1)).max(), i))
            if best and min(best)[0] < 6 * tolerance:
                i = min(best)[1]
                groups[i] = np.append(groups[i], v)
                left.remove(int(v))
        above = {v: v for v in left}

        def top(v):
            while above[v] != v:
                v = above[v]
            return v
        for t in self.triangles:
            those = [v for v in t["vertices"] if v in left]
            for v in those[1:]:
                above[top(v)] = top(those[0])
        pieces = {}
        for v in above:
            pieces.setdefault(top(v), []).append(v)
        for piece in pieces.values():
            track = self.poses[:, piece].transpose(1, 0, 2).reshape(len(piece), -1).astype(float)
            home = self.home(piece)
            home = np.concatenate((home, np.full((len(piece), 1), max(1, np.abs(home).max()))), 1)
            if np.abs(home @ np.linalg.lstsq(home, track, rcond=1e-3)[0] - track).max() < tolerance:
                groups.append(np.array(piece))
            else:                       # between parts: every vertex goes its own way
                groups += [np.array([v]) for v in piece]
        return groups, np.array([], int)

    def pose(self, scene, sample, rotation, move, focal_x, focal_y):
        """add_frame's matrices and pose for a camera."""
        matrices = [scene.matrix(rotation @ turn[sample], rotation @ place[sample] + move, focal_x, focal_y)
                    for turn, place in self.motion]
        if not len(self.rest):
            return matrices, None
        return matrices + [scene.matrix(rotation, move, focal_x, focal_y)], (sample, self.poses[sample][self.rest])
