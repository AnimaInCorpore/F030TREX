#!/usr/bin/env python3
"""Light for textures that have it painted in: a room of facets as a grid of cells, rays
through it, and light that bounces between its surfaces (tools/make_church_film.py).

All light is linear, not as a screen wants it.  E is what arrives at a surface, B what
leaves it, both without the factor pi: B = albedo * E + glow.
"""
import math

import numpy as np

STEP = 1 / 8                                    # of a cell: the unit of Grid.free


def directions(n, seed=1):
    """n directions around +z, as many as their cosine wants, evenly spread"""
    k = np.arange(n) + .5
    a, r = k * math.pi * (3 - math.sqrt(5)) + seed, np.sqrt(k / n)
    return np.stack([np.cos(a) * r, np.sin(a) * r, np.sqrt(1 - r * r)], -1)


def frames(normals):
    """Two axes across each normal"""
    n = np.asarray(normals, float)
    s = np.where(n[:, 2:3] >= 0, 1., -1.)
    a = -1 / (s + n[:, 2:3])
    b = n[:, :1] * n[:, 1:2] * a
    return (np.concatenate([1 + s * n[:, :1] ** 2 * a, s * b, -s * n[:, :1]], 1),
            np.concatenate([b, s + n[:, 1:2] ** 2 * a, -n[:, 1:2]], 1))


def distances(solid, reach=32):
    """How far the next solid cell is, in cells, up to reach: exact, an axis at a time"""
    far = np.where(solid, 0, np.float32(reach * reach))
    for axis in range(solid.ndim):
        a = np.moveaxis(far, axis, 0)
        best = a.copy()
        for k in range(1, min(reach, len(a))):
            np.minimum(best[k:], a[:-k] + np.float32(k * k), out=best[k:])
            np.minimum(best[:-k], a[k:] + np.float32(k * k), out=best[:-k])
        far = np.moveaxis(best, 0, axis)
    return np.sqrt(far)


def filled(values, good, turns=4):
    """Values on a grid (its last axis: colours); those that are missing from their neighbours"""
    values, good = np.where(good[..., None], values, 0).astype(np.float32), good.copy()
    for _ in range(turns):
        if good.all():
            break
        total, count = np.zeros_like(values), np.zeros(good.shape, np.float32)
        for axis in range(good.ndim):
            v, g, t, c = (np.moveaxis(a, axis, 0) for a in (values, good, total, count))
            t[1:] += v[:-1]
            c[1:] += g[:-1]
            t[:-1] += v[1:]
            c[:-1] += g[1:]
        new = ~good & (count > 0)
        values[new] = total[new] / count[new][:, None]
        good |= new
    return values


def blurred(picture, size):
    """By a Gaussian of this many pixels, or three boxes that come close to a large one"""
    out = np.asarray(picture, float)
    if size < 3:
        n = math.ceil(size * 4)
        kernel = np.exp(-.5 * (np.arange(-n, n + 1) / size) ** 2)
        boxes = [kernel / kernel.sum()]
    else:
        n = max(1, round((math.sqrt(4 * size * size + 1) - 1) / 2))
        boxes = [None] * 3
    for axis in (0, 1):
        for kernel in boxes:
            a = np.moveaxis(out, axis, 0)
            long = len(a)
            a = np.concatenate([np.repeat(a[:1], n, 0), a, np.repeat(a[-1:], n, 0)])
            if kernel is None:
                total = np.concatenate([np.zeros_like(a[:1]), np.cumsum(a, 0)])
                a = (total[2 * n + 1:] - total[:-2 * n - 1]) / (2 * n + 1)
            else:
                a = sum(k * a[i:i + long] for i, k in enumerate(kernel))
            out = np.moveaxis(a, 0, axis)
    return out


class Grid:
    """Which cells have a surface in them, and for all others how far the next one is"""
    def __init__(self, low, cell, free):
        self.low, self.cell, self.free = np.asarray(low, float), cell, free

    @classmethod
    def of(cls, quads, cell):
        """quads: n x 4 x 3 corners"""
        low, high = quads.reshape(-1, 3).min(0) - 3 * cell, quads.reshape(-1, 3).max(0) + 3 * cell
        solid = np.zeros(np.ceil((high - low) / cell).astype(int), bool)
        for a, b, c, d in quads:
            m = max(2, math.ceil(max(np.linalg.norm(b - a), np.linalg.norm(c - d)) / cell * 2) + 1)
            n = max(2, math.ceil(max(np.linalg.norm(d - a), np.linalg.norm(c - b)) / cell * 2) + 1)
            s, t = np.linspace(0, 1, m)[:, None, None], np.linspace(0, 1, n)[None, :, None]
            p = (a * (1 - s) + b * s) * (1 - t) + (d * (1 - s) + c * s) * t
            i = ((p.reshape(-1, 3) - low) / cell).astype(int)
            solid[i[:, 0], i[:, 1], i[:, 2]] = True
        far = distances(solid)
        return cls(low, cell, np.minimum(np.ceil(far / STEP), 255).astype(np.uint8))

    def number(self, places):
        """Cell of each place, or -1"""
        i = np.floor((places - self.low) / self.cell).astype(np.int64)
        inside = ((i >= 0) & (i < self.free.shape)).all(-1)
        return np.where(inside, (i[..., 0] * self.free.shape[1] + i[..., 1]) * self.free.shape[2] + i[..., 2], -1)

    def trace(self, start, way, reach=1e9):
        """How far each ray gets; where nothing is in its way, 1e9"""
        flat, out = self.free.reshape(-1), np.full(len(start), 1e9)
        reach = np.broadcast_to(reach, len(start)).copy()
        far, at = np.zeros(len(start)), np.arange(len(start))
        for _ in range(160):
            i = self.number(start + way * far[:, None])
            free = np.where(i >= 0, flat[np.maximum(i, 0)], 0) * STEP
            hit = (free == 0) & (i >= 0) & (far < reach)
            out[at[hit]] = far[hit]
            far = far + np.maximum(free - 1.75, .55) * self.cell
            on = (i >= 0) & ~hit & (far < reach)
            if not on.any():
                break
            start, way, far, at, reach = start[on], way[on], far[on], at[on], reach[on]
        return out

    def is_free(self, places):
        i = self.number(places)
        return (i >= 0) & (self.free.reshape(-1)[np.maximum(i, 0)] > 0)


class Glow:
    """What leaves the surfaces, by cells twice as large"""
    def __init__(self, grid, places, light, weights):
        self.grid, self.cell = grid, 2 * grid.cell
        self.shape = tuple((np.array(grid.free.shape) + 1) // 2)
        i = self.number(places)
        size = int(np.prod(self.shape))
        total = np.bincount(i, weights, size)
        self.light = np.stack([np.bincount(i, weights * light[:, k], size) / np.maximum(total, 1e-12) for k in range(3)], -1).astype(np.float32)
        self.light = filled(self.light.reshape(*self.shape, 3), (total > 0).reshape(self.shape)).reshape(-1, 3)

    def number(self, places):
        i = np.clip(((places - self.grid.low) / self.cell).astype(int), 0, np.array(self.shape) - 1)
        return (i[..., 0] * self.shape[1] + i[..., 1]) * self.shape[2] + i[..., 2]


def stand_off(grid, places, normals):
    """Where rays may start: before the surface, and is that a free place?"""
    start = places + normals * 1.6 * grid.cell
    return start, grid.is_free(start)


def gathered(grid, glow, places, normals, rays):
    """E from all other surfaces, and which places had a free start"""
    start, good = stand_off(grid, places, normals)
    a, b = frames(normals)
    out = np.zeros((len(places), 3))
    for d in rays:
        way = a * d[0] + b * d[1] + normals * d[2]
        far = grid.trace(start, way)
        hit = far < 1e8
        out[hit] += glow.light[glow.number(start[hit] + way[hit] * (far[hit] + .3 * grid.cell)[:, None])]
    return out / len(rays), good


def radiosity(first, bounce, limit=.01, most=16):
    """What arrives everywhere, when light goes back and forth until it does not matter any
    more: first arrives directly, bounce(E, turn) is what E throws back at all places"""
    arriving = first
    for turn in range(most):
        now = first + bounce(arriving, turn)
        change = np.abs(now - arriving).sum() / now.sum()
        arriving = now
        if change < limit:
            break
    return arriving, turn + 1


def shaded(grid, places, normals, lamps, spread):
    """E from lamps (place, colour, power) of some size, softly shadowed: power is E far off,
    times metres squared"""
    start, good = stand_off(grid, places, normals)
    out = np.zeros((len(places), 3))
    for lamp, colour, power in lamps:
        d = lamp - places
        far = np.linalg.norm(d, axis=1)
        e = power * np.maximum((d * normals).sum(1), 0) / (far * far + .04) ** 1.5
        some = np.flatnonzero(e > .0003)
        if not len(some):
            continue
        seen = np.zeros(len(some))
        for o in spread:
            to = lamp + o - start[some]
            long = np.linalg.norm(to, axis=1)
            seen += grid.trace(start[some], to / long[:, None], np.maximum(long - 3 * grid.cell, 0)) > 1e8
        out[some] += (e[some] * seen / len(spread))[:, None] * np.asarray(colour)
    return out, good
