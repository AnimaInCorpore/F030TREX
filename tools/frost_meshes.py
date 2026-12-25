#!/usr/bin/env python3
"""The machines of the Frostline film (OPTIMIZATION.md 1.6), made from nothing but
the numbers below: no game data, so they may be published with the repository.

  frost_meshes.py OUT.png [SCALE]      a sheet of all models, for looking at them

Rimecrawler  an ice-drilling rig, 21 m high, on six legs that stand around it like a
             crab's, with their knees above the domed hull; a drill hangs under it and
             a lamp ring looks out below the dome.
Halo         a glider, 8 m long: a slim body in a ring-shaped wing.

Metres; x left, y up, z ahead.  A part is (corners, texels): triangles x 3 corners x 3
or 2, outside counter-clockwise, texels 0..256 of the one page all of them share.
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

LEGS = 6
HIP, HIP_HIGH = 5.6, 12.2               # a hip's distance from the middle, and height
UPPER, LOWER = 7.4, 16.6                # lengths of a leg's two parts
STAND = 13.2                            # a foot's distance from the middle at rest
LEG_ANGLES = [math.radians(a) for a in (32, 90, 148, 212, 270, 328)]    # from ahead to the left

# Boxes on the page: first and last U, first and last V
DOME, TEAL, STEEL, SKIN = (2, 125, 2, 125), (130, 253, 2, 61), (130, 253, 66, 125), (2, 125, 130, 189)
VENT, GLASS, RIME, GLOW = (130, 189, 130, 189), (194, 253, 130, 189), (2, 125, 194, 253), (194, 253, 194, 253)
BEAM = (130, 189, 194, 253)


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


# ---- Building blocks -----------------------------------------------------------
def at(box, u, v):
    return box[0] + (box[1] - box[0]) * u, box[2] + (box[3] - box[2]) * v


def loft(rings, box, repeat=1, along=None, closed=True):
    """A skin over rings of as many points each; a ring may be a single point.  The
    points go round to the left as seen from where the rings lead to."""
    n = max(len(r) for r in rings)
    along = along or [k / (len(rings) - 1) for k in range(len(rings))]
    places, texels = [], []
    for k in range(len(rings) - 1):
        a, b = np.asarray(rings[k], float), np.asarray(rings[k + 1], float)
        for i in range(n if closed else n - 1):
            j = (i + 1) % n
            u0 = i * repeat / n % 1
            u1 = u0 + repeat / n
            if u1 > 1.0001:                     # the page does not repeat: go back
                u0, u1 = 1 - repeat / n, 1.
            corner = lambda r, m: r[m if len(r) > 1 else 0]
            quad = [(corner(a, i), at(box, u0, along[k])), (corner(a, j), at(box, u1, along[k])),
                    (corner(b, j), at(box, u1, along[k + 1])), (corner(b, i), at(box, u0, along[k + 1]))]
            for t in ((0, 1, 2), (0, 2, 3)):
                p = [quad[c][0] for c in t]
                if np.linalg.norm(np.cross(p[1] - p[0], p[2] - p[0])) > 1e-6:
                    places.append(p)
                    texels.append([quad[c][1] for c in t])
    return np.array(places), np.array(texels)


def ring(radius, n, y, turn=0., wide=1., deep=1.):
    """Around the upright axis"""
    a = np.arange(n) * 2 * math.pi / n + turn
    return np.stack([np.sin(a) * radius * wide, np.full(n, y), np.cos(a) * radius * deep], -1)


def section(n, z, wide, high, y=0., turn=0.):
    """Around the way ahead"""
    a = np.arange(n) * 2 * math.pi / n + turn
    return np.stack([np.cos(a) * wide, y + np.sin(a) * high, np.full(n, z)], -1)


def box_part(low, high, box):
    """A block"""
    x0, y0, z0 = low
    x1, y1, z1 = high
    a = np.array([[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], float)
    faces = ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (3, 0, 4, 7))
    t = [at(box, *c) for c in ((0, 1), (1, 1), (1, 0), (0, 0))]
    places = [[a[f[c]] for c in tri] for f in faces for tri in ((0, 1, 2), (0, 2, 3))]
    return np.array(places), np.array([[t[c] for c in tri] for f in faces for tri in ((0, 1, 2), (0, 2, 3))])


def join(*parts):
    return np.concatenate([p for p, _ in parts]), np.concatenate([t for _, t in parts])


def outward(part, middle=None):
    """Turn a closed convex part's faces outside if they are not."""
    p, t = part
    middle = p.reshape(-1, 3).mean(0) if middle is None else np.asarray(middle, float)
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    bad = np.einsum("ij,ij->i", n, p.mean(1) - middle) < 0
    p, t = p.copy(), t.copy()
    p[bad], t[bad] = p[bad][:, ::-1], t[bad][:, ::-1]
    return p, t


# ---- The rig -------------------------------------------------------------------
def crawler_hull(fine=True):
    """Its origin is on the ground below its middle."""
    n = 12 if fine else 6
    turn = math.pi / n
    axis = lambda y: [0, y, 0]
    dome = [(6.3, 12.6), (6.0, 14.4), (4.7, 16.4), (2.6, 17.7), (0, 18.1)] if fine else [(6.3, 12.6), (5.2, 15.8), (0, 18.1)]
    parts = [outward(loft([ring(max(r, 0), n, y, turn, 1, 1.12) if r else np.array([axis(y)]) for r, y in dome], DOME, 3 if fine else 2), axis(13))]
    belt = [(4.6, 11.0), (6.3, 11.5), (6.3, 12.6)] if fine else [(4.6, 11.0), (6.3, 12.6)]
    parts.append(outward(loft([ring(r, n, y, turn, 1, 1.12) for r, y in belt], TEAL, 3 if fine else 2), axis(14)))
    parts.append(outward(loft([np.array([axis(10.3)]), ring(4.6, n, 11.0, turn, 1, 1.12)], VENT, 2), axis(14)))
    # the lamp ring looks ahead
    a = np.linspace(-.62, .62, 5 if fine else 3)
    low, high = (np.stack([np.sin(a) * r, np.full(len(a), y), np.cos(a) * r * 1.12], -1) for r, y in ((6.62, 11.75), (6.55, 13.05)))
    parts.append(outward(loft([low, high], GLASS, 1, closed=False), axis(12.4)))
    # the drill, drawn up for the march: gliders pass below it
    m = 6 if fine else 4
    parts.append(outward(loft([np.array([[0, 7.1, 0]]), ring(2.1, m, 9.6), ring(1.6, m, 10.2)], STEEL, 2), [0, 9.3, 0]))
    if fine:
        # a mast with a winch house behind the top, off the middle
        parts.append(box_part((-3.1, 16.2, -3.6), (-1.1, 18.9, -1.4), RIME))
        parts.append(outward(loft([ring(.28, 3, 18.6) + [-2.1, 0, -2.5], np.array([[-2.1, 23.4, -2.5]])], STEEL), [-2.1, 20, -2.5]))
        # two guns under the lamps
        for side in (-1, 1):
            parts.append(outward(loft([section(4, 4.9, .42, .42, 11.0) + [side * 1.9, 0, 0], section(4, 9.4, .26, .26, 11.0) + [side * 1.9, 0, 0],
                                       np.array([[side * 1.9, 11.0, 9.4]])], STEEL),
                                 [side * 1.9, 11, 7.5]))
    return join(*parts)


GUNS = np.array([[-1.9, 11.0, 9.4], [1.9, 11.0, 9.4]])


def limb(stations, n, box):
    """Along y from the joint at 0; stations: y, half width, half depth."""
    rings = [np.array([[0, y, 0]]) if w == 0 else ring(1, n, y, math.pi / n, w, d) for y, w, d in stations]
    return outward(loft(rings, box, 1), [0, (stations[0][0] + stations[-1][0]) / 2, 0])


PLATES = 2


def crawler_upper(fine=True):
    if fine:
        # The limb and the plate on it are cut at the same places, or their triangles' mean
        # depths, by which the DSP sorts, would not tell which is in front.
        cuts = [1.2 + (UPPER - 2.6) * k / PLATES for k in range(PLATES + 1)]
        wide = [(y, 1.25 - .4 * k / PLATES, 1.15 - .35 * k / PLATES) for k, y in enumerate(cuts)]
        plate = [np.array([[-.62, y, 1.35], [.62, y, 1.35], [.62, y, .7], [-.62, y, .7]]) for y in cuts]
        middle = lambda ring: ring.mean(0, keepdims=True)
        return join(limb([(-.7, .8, .8), *wide, (UPPER + .7, 1.0, .95)], 6, TEAL),
                    outward(loft([middle(plate[0]), *plate, middle(plate[-1])], DOME), [0, UPPER / 2, 1.05]))
    return limb([(-.4, 1.1, 1.0), (UPPER + .5, .95, .9)], 4, TEAL)


def crawler_lower(fine=True):
    """From the knee to the ground, with a spiked pad"""
    if fine:
        return join(limb([(-.9, 0, 0), (-.9, .95, .95), (1.2, 1.05, 1.0), (LOWER * .55, .62, .62), (LOWER - 1.2, .5, .5)], 6, STEEL),
                    limb([(LOWER - 1.5, .7, .7), (LOWER - .35, 1.75, 1.75), (LOWER, 1.55, 1.55), (LOWER, 0, 0)], 6, DOME))
    return join(limb([(-.7, 0, 0), (-.7, 1.0, 1.0), (LOWER - 1.3, .55, .55)], 4, STEEL),       # each convex, for outward
                limb([(LOWER - 1.3, .55, .55), (LOWER, 1.5, 1.5), (LOWER, 0, 0)], 4, STEEL))


def leg_pose(hip, foot, out):
    """Two joints: rotation (columns: the part's x, y, z) and place of the upper and
    the lower part.  out: away from the hull, where the knee goes, with the height."""
    hip, foot, out = (np.asarray(v, float) for v in (hip, foot, out))
    way = foot - hip
    far = min(np.linalg.norm(way), (UPPER + LOWER) * .999)
    ahead = unit(way)
    bend = np.array([0, 1., 0]) + out * .35
    bend = unit(bend - ahead * (bend @ ahead))
    c = (UPPER ** 2 + far ** 2 - LOWER ** 2) / (2 * UPPER * far)
    knee = hip + ahead * UPPER * c + bend * UPPER * math.sqrt(max(0, 1 - c * c))
    parts = []
    for a, b in ((hip, knee), (knee, foot)):
        y = unit(b - a)
        x = unit(np.cross(y, out))
        parts.append((np.stack([x, y, np.cross(x, y)], -1), a))
    return parts


def rest_leg(k):
    a = LEG_ANGLES[k]
    out = np.array([math.sin(a), 0, math.cos(a)])
    return out * HIP + [0, HIP_HIGH, 0], out * STAND, out


# ---- The glider ----------------------------------------------------------------
def halo(fine=True, size=1.25):
    n = 8 if fine else 5
    sizes = [(3.6, 0, 0, -.1), (2.9, .30, .26, -.08), (1.6, .62, .56, 0), (.2, .78, .74, .06), (-1.6, .66, .62, .05), (-2.9, .42, .40, 0)] \
        if fine else [(3.6, 0, 0, -.1), (1.2, .70, .64, 0), (-2.9, .45, .42, 0)]
    body = [np.array([[0, y, z]]) if not w else section(n, z, w, h, y, math.pi / 2) for z, w, h, y in sizes]
    parts = [outward(loft(body, SKIN, 2), [0, 0, 0])]
    parts.append(outward(loft([section(n, -2.9, .42, .40, 0, math.pi / 2), np.array([[0, 0, -2.75]])], GLOW), [0, 0, 5]))
    if fine:                                    # the canopy
        parts.append(outward(loft([np.array([[0, .42, 2.3]]), section(4, 1.2, .40, .52, .5, 0), section(4, .1, .42, .50, .62, 0), np.array([[0, .72, -1.3]])], GLASS),
                             [0, .4, .5]))
    # the wing: a ring around the way ahead, its nose edge thinner
    m = 12 if fine else 8
    radius, turn = 2.35, math.pi / m
    profile = [(1.0, 0), (.3, .17), (-1.1, .10)] if fine else [(1.0, 0), (-1.1, 0)]
    outer = [section(m, z - 1.0, radius + t, radius + t, .05, turn) for z, t in profile]
    inner = [section(m, z - 1.0, radius - t, radius - t, .05, turn) for z, t in profile]
    parts.append(outward(loft(outer, SKIN, 3), [0, .05, -1.0]))
    p, t = outward(loft(inner, TEAL, 3), [0, .05, -1.0])
    parts.append((p[:, ::-1], t[:, ::-1]))
    if fine:                                    # its blunt rear edge
        p, t = loft([outer[-1], inner[-1]], VENT, 3)
        back = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])[:, 2] > 0
        p[back], t[back] = p[back][:, ::-1], t[back][:, ::-1]
        parts.append((p, t))
    # three struts from the body to the ring
    for a in (math.pi / 2, math.pi * 7 / 6, math.pi * 11 / 6):
        d, side = np.array([math.cos(a), math.sin(a), 0]), np.array([-math.sin(a), math.cos(a), 0])
        near, far = d * .5 + [0, .04, 0], d * 2.3 + [0, .05, 0]
        z0, z1, thick = -.5, -1.9, .10
        if fine:
            rings = [np.array([c + [0, 0, z0], c + side * thick + [0, 0, -1.2], c + [0, 0, z1], c - side * thick + [0, 0, -1.2]]) for c in (near, far)]
            parts.append(outward(loft(rings, STEEL), (near + far) / 2 + [0, 0, -1.2]))
        else:
            q = [near + [0, 0, z0], far + [0, 0, z0], far + [0, 0, z1], near + [0, 0, z1]]
            t = [at(STEEL, *c) for c in ((0, 0), (1, 0), (1, 1), (0, 1))]
            for f in ((0, 1, 2), (0, 2, 3), (2, 1, 0), (3, 2, 0)):
                parts.append((np.array([[q[c] for c in f]]), np.array([[t[c] for c in f]])))
    places, texels = join(*parts)
    return places * size, texels


# ---- The page ------------------------------------------------------------------
def noise(h, w, cell, rng):
    """Smooth, 0..1"""
    small = rng.uniform(0, 255, (h // cell + 2, w // cell + 2)).astype(np.uint8)
    big = Image.fromarray(small).resize((w + 2 * cell, h + 2 * cell), Image.Resampling.BICUBIC)
    return np.asarray(big, float)[cell:cell + h, cell:cell + w] / 255


def page():
    """256 x 256 texels, 0..255"""
    rng = np.random.default_rng(12)
    out = np.zeros((256, 256, 3))
    grain = .55 * noise(256, 256, 24, rng) + .3 * noise(256, 256, 7, rng) + .15 * rng.uniform(0, 1, (256, 256))

    def field(box, colour, rough=.35):
        part = slice(box[2] - 2, box[3] + 3), slice(box[0] - 2, box[1] + 3)
        out[part] = np.array(colour, float) * (1 - rough / 2 + rough * grain[part])[..., None]
        return out[part]

    def seams(a, across, down, dark=.55, light=1.18):
        for y in across:
            a[y] *= dark
            a[min(y + 1, len(a) - 1)] *= light
        for x in down:
            a[:, x] *= dark
            a[:, min(x + 1, a.shape[1] - 1)] *= light

    def rivets(a, across, down, step=8):
        for y in across:
            a[y, 3::step] *= .6
        for x in down:
            a[3::step, x] *= .6
    rust = field(DOME, (206, 98, 44), .5)               # plates, worn to bare metal at the seams
    seams(rust, (30, 62, 94), (31, 63, 95))
    rivets(rust, (27, 59, 91), (28, 60, 92))
    worn = noise(*rust.shape[:2], 9, rng) > .74
    rust[worn] = rust[worn] * .45 + np.array([150, 138, 128]) * .45
    rust[100:108, :] = np.where((np.arange(128) // 8 % 2)[None, :, None], [232, 226, 210], rust[100:108, :] * .5)
    teal = field(TEAL, (44, 92, 96), .45)
    seams(teal, (15, 47), (31, 63, 95), .5)
    rivets(teal, (12, 44), (), 6)
    steel = field(STEEL, (142, 146, 150), .5)
    seams(steel, (9, 25, 41, 57), (), .62)
    steel[:, 40:48] *= .72
    skin = field(SKIN, (240, 186, 38), .22)
    seams(skin, (20, 44), (31, 63, 95), .7, 1.08)
    skin[24:32] = np.array([240, 238, 228]) * (.88 + .2 * grain[24:32, :128])[..., None]
    skin[34:37] = [36, 84, 90]
    skin[4:14, 68:90] *= .35                            # intakes
    vent = field(VENT, (52, 50, 54), .4)
    vent[::6] *= .45
    vent[1::6] *= 1.5
    glass = field(GLASS, (20, 50, 66), .2)
    y = np.linspace(0, 1, len(glass))[:, None, None]
    glass += np.exp(-((y - .45) / .22) ** 2) * np.array([70, 170, 176])
    glass[:, ::16] *= .35
    rime = field(RIME, (214, 224, 232), .18)
    seams(rime, (20, 42), (40, 86), .75, 1.03)
    g = np.linspace(-1, 1, 64)
    x, y = np.meshgrid(g, g)
    r = np.hypot(x, y)[..., None]
    out[192:256, 192:256] = 255 * np.exp(-(r / .5) ** 2) * [.9, .95, 1] + 230 * np.exp(-(r / 1.1) ** 4) * [.25, .75, 1]
    out[192:256, 128:192] = 255 * np.exp(-(y[..., None] / .28) ** 2) + np.exp(-(y[..., None] / .8) ** 2) * [255, 150, 40]
    return np.clip(out, 0, 255)


# ---- Looking at them -------------------------------------------------------------
def draw(picture, depth, corners, texels, texture, view, move, focal, sun, ambient=.34):
    """A plain textured rasterizer; view: rows right, down, ahead."""
    h, w = depth.shape
    p = corners @ view.T + move
    n = unit(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]))
    light = ambient + (1.12 - ambient) * np.clip(n @ sun, 0, 1)
    for q, t, l in zip(p, texels, light):
        if q[:, 2].min() < .5:
            continue
        x, y = q[:, 0] / q[:, 2] * focal + w / 2, q[:, 1] / q[:, 2] * focal + h / 2
        area = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
        if area >= 0:                           # counter-clockwise with rows downwards
            continue
        x0, x1 = max(0, int(x.min())), min(w, int(x.max()) + 2)
        y0, y1 = max(0, int(y.min())), min(h, int(y.max()) + 2)
        if x0 >= x1 or y0 >= y1:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
        b = ((x[2] - gx) * (y[0] - gy) - (x[0] - gx) * (y[2] - gy)) / area
        c = ((x[0] - gx) * (y[1] - gy) - (x[1] - gx) * (y[0] - gy)) / area
        a = 1 - b - c
        inside = (a >= 0) & (b >= 0) & (c >= 0)
        z = a * q[0, 2] + b * q[1, 2] + c * q[2, 2]
        inside &= z < depth[y0:y1, x0:x1]
        u, v = (np.clip(a * t[0, k] + b * t[1, k] + c * t[2, k], 0, 255).astype(int) for k in (0, 1))
        picture[y0:y1, x0:x1][inside] = np.clip(texture[v, u] * l, 0, 255)[inside]
        depth[y0:y1, x0:x1][inside] = z[inside]


def standing(fine=True):
    """The rig at rest, all of its parts in place"""
    parts = [crawler_hull(fine)]
    for k in range(LEGS):
        for (turn, place), (p, t) in zip(leg_pose(*rest_leg(k)), (crawler_upper(fine), crawler_lower(fine))):
            parts.append((p @ turn.T + place, t))
    return join(*parts)


def look(yaw, pitch):
    c, s, d, e = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    ahead = np.array([s * d, -e, c * d])
    right = unit(np.cross(ahead, [0, 1, 0]))
    return np.stack([right, np.cross(ahead, right), ahead])


def sheet(path, scale=1.):
    texture = page()
    sun = unit([.55, .62, -.56])
    size = int(420 * scale), int(520 * scale)
    tiles = []
    for part, middle, far, turns in ((standing(), 10, 62, ((.5, .12), (2.6, .05), (1.57, .5))), (standing(False), 10, 62, ((.5, .12),)),
                                     (halo(), 0, 12, ((.6, .25), (2.5, .2), (3.7, -.2))), (halo(False), 0, 12, ((.6, .25),))):
        for yaw, pitch in turns:
            picture, depth = np.full((*size, 3), (150, 186, 214), float), np.full(size, 1e9)
            view = look(yaw, pitch)
            draw(picture, depth, *part, texture, view, view @ [0, -middle, 0] + [0, 0, far], 900 * scale, sun)
            tiles.append(picture)
        print("%d triangles" % len(part[0]))
    rows = [np.concatenate(tiles[k:k + 4], 1) for k in (0, 4)]
    Image.fromarray(np.uint8(np.concatenate(rows))).save(path)
    Image.fromarray(np.uint8(texture)).resize((768, 768), Image.Resampling.NEAREST).save(Path(path).with_name("frost_page.png"))


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit(__doc__)
    sheet(sys.argv[1], *map(float, sys.argv[2:]))
