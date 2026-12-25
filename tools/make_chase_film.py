#!/usr/bin/env python3
"""A TIE fighter hunts an X-wing through an asteroid field, for ever and never the
same way twice: the tables of TREX/ps1/chase.s for the scene mode of TREX/ps1
(OPTIMIZATION.md 1.6).

  make_chase_film.py [--hires | --cockpits] MODELS OUT_DIR [PICTURES [SEED [LATE]]]

It is 256 x 136 at 16.7 pictures a second, or with --hires 640 x 256 at 10, of the
same view: two steps of the model a picture, which last 50 ms then instead of 60, so
all is a fifth faster.  --cockpits adds what the two pilots see, from inside their
cockpits.  With PICTURES it writes a film of the flight that starts with SEED instead, computed
by chase_model.py: what the Falcon has to show, for tests.  LATE starts that many
times 336 steps later (LIVE_SEED and LIVE_LATE in the program).

MODELS is the local blender/swbf folder, of which space/ has the ships of
tools/blender_film_ship.py and the 2015 game's asteroids, all from the game's own
low LODs (docs/asset-conversion.md), and cockpit/ what tools/blender_film_cockpit.py
has made of its cockpits.

World: metres here and centimetres in the tables, x left, y up, z ahead; the ships fly
along z.  Every object is rigid, so a picture is a matrix per object, a light level
per triangle and a few points.  The camera keeps its direction for a whole shot: then
the sky, which is infinitely far away, can be a painted backdrop however fast the
camera moves.  A pilot's view turns with the ship: there the painting is the cockpit, whose
frame the DSP leaves out, and the sky a mesh around the camera, and stars.  Every kind of shot has its own cast of meshes, which all have to fit
the DSP: the ships are as fine as they show.  Rocks are recycled, but only unseen: so
none changes its shape, appears or vanishes.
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
import chase_model as model  # noqa: E402
import make_chase_sounds  # noqa: E402
from make_scene_demo import Scene, dither565, rgb565  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
HIRES, COCKPITS = "--hires" in sys.argv, "--cockpits" in sys.argv       # not both: 14 MB are full
if HIRES:
    model.hires()
WIDTH, HEIGHT = model.WIDTH, model.HEIGHT       # 2.2 : 1 on a 4 : 3 screen, --hires 2.3 : 1
UNITS = 100                     # per metre: the near plane is at 5 m
LEVELS = 16
SUN = np.array([.72, .42, .30]) / np.linalg.norm([.72, .42, .30])
MOON, MOON_SIZE = np.array([.60, -.03, .80]) / np.linalg.norm([.60, -.03, .80]), math.radians(8)
PLANET, PLANET_SIZE = np.array([-.40, -.10, .91]) / np.linalg.norm([-.40, -.10, .91]), math.radians(15)


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


# ---- Meshes -----------------------------------------------------------------
def read_obj(path, group=None):
    """Corner places and texels of the triangles, outside counter-clockwise."""
    v, vt, faces, active = [], [], [], True
    for line in open(path):
        w = line.split()
        if not w:
            continue
        if w[0] == "v":
            v.append([float(c) for c in w[1:4]])
        elif w[0] == "vt":
            vt.append([float(c) for c in w[1:3]])
        elif w[0] == "g" and group:
            active = w[1].endswith(group)
        elif w[0] == "f" and active:
            c = [[int(k) - 1 for k in p.split("/")[:2]] for p in w[1:]]
            faces += [(c[0], c[i], c[i + 1]) for i in range(1, len(c) - 1)]
    f = np.array(faces)
    p, t = np.array(v)[f[..., 0]], np.array(vt)[f[..., 1]]
    if np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() < 0:
        p, t = p[:, ::-1], t[:, ::-1]
    return p, t


class Mesh:
    """Places once each, as integers; normals; texels of the page."""
    def __init__(self, corners, texels, page, most=0):
        """most: the largest radius it is drawn with, cm, if it has no size of its own"""
        size = np.abs(corners).max()
        self.scale = min(30000 / size, 4 * UNITS)       # units per metre in the DSP's words
        if most:
            self.scale = 1.02 * most / np.linalg.norm(corners, axis=-1).max()
        words = np.rint(corners * self.scale).astype(int)
        self.points, index = np.unique(words.reshape(-1, 3), axis=0, return_inverse=True)
        self.faces = index.reshape(-1, 3)
        n = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        ok = np.linalg.norm(n, axis=1) > 1e-7
        ok &= (self.faces[:, 0] != self.faces[:, 1]) & (self.faces[:, 1] != self.faces[:, 2]) \
            & (self.faces[:, 2] != self.faces[:, 0])
        self.faces, self.normals = self.faces[ok], unit(n[ok])
        self.uv = np.clip(np.rint(np.stack([texels[..., 0] * 256 - .5, (1 - texels[..., 1]) * 256 - .5], -1)), 0, 255).astype(int)[ok]
        self.page, self.radius = page, np.linalg.norm(corners, axis=-1).max()


def rock_page(path, mesh, seed):
    """The game's rocks have relief (R, G), hollows (B) and edges (A), and get their colour
    from a shader: here a warm grey.  Only what is the same from all sides goes into it, as
    the light is the film's: hollows are darker, edges brighter, and the stone has patches
    that run on in space, so that no seam of the page shows."""
    size = 512
    image = np.asarray(Image.open(path), np.float32) / 255
    step = len(image) // size
    known = image[..., 3] > .02
    # reduced from known texels only: what is between the islands is black
    small = lambda x: x.reshape(size, step, size, step).mean((1, 3))
    share = small(known.astype(np.float32))
    hollow, edge = (small(image[..., k] * known) / np.maximum(share, 1e-6) for k in (2, 3))
    known = share > .3
    even = lambda x: (x - np.median(x[known])) / np.ptp(np.percentile(x[known], (10, 90)))
    tone = np.exp(.38 * np.clip(even(hollow), -1.8, .8) + .26 * np.clip(even(edge), -1.2, 1.2))
    # where on the rock a texel lies
    corners, texels = mesh
    place, found = np.zeros((size, size, 3)), np.zeros((size, size), bool)
    radius = np.linalg.norm(corners, axis=-1).max()
    for p, t in zip(corners / radius, np.stack([texels[..., 0], 1 - texels[..., 1]], -1) * size - .5):
        x0, y0 = np.maximum(np.floor(t.min(0)).astype(int) - 2, 0)
        x1, y1 = np.minimum(np.ceil(t.max(0)).astype(int) + 3, size)
        y, x = np.mgrid[y0:y1, x0:x1]
        m = np.linalg.pinv(np.concatenate([t.T, np.ones((1, 3))]))
        w = np.stack([x, y, np.ones_like(x)], -1) @ m.T
        far = np.maximum(0, -w.min(-1))                 # a little beyond the edges, too
        inside = (far < 1e-6) | (far < .2) & ~found[y0:y1, x0:x1]
        place[y0:y1, x0:x1][inside] = (w @ p)[inside]
        found[y0:y1, x0:x1] |= far < 1e-6
    # The hollows jump at the seams.  Close to them a texel takes the mean of what is around it
    # on the rock, from either side, by way of a grid in space.
    known &= found
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1).sum() / 2 / radius ** 2
    at = (place[known] + 1) / (2.5 * np.sqrt(area / known.sum())) + 3
    shape = tuple(np.ceil(at.max(0)).astype(int) + 4)
    low = np.floor(at).astype(int)
    near = [(low + d, np.prod(np.where(np.array(d) == 1, at - low, 1 - at + low), 1)) for d in np.ndindex(2, 2, 2)]
    sums = np.zeros((2,) + shape)
    for cell, share in near:
        np.add.at(sums[0], tuple(cell.T), share * tone[known])
        np.add.at(sums[1], tuple(cell.T), share)
    for axis in (1, 2, 3) * 2:
        sums = (np.roll(sums, 1, axis) + 2 * sums + np.roll(sums, -1, axis)) / 4
    mean = sum(sums[0][tuple(c.T)] * share for c, share in near) / sum(sums[1][tuple(c.T)] * share for c, share in near)
    inner, depth = known.copy(), known.astype(float)        # texels from the island's edge
    for _ in range(9):
        inner = inner & np.all([np.roll(inner, s, a) for a in (0, 1) for s in (1, -1)], 0)
        depth += inner
    tone[known] += (mean - tone[known]) * np.clip(1.25 - depth[known] / 8, 0, 1)
    tone *= .56 / tone[known].mean()
    patch = clouds(place * 2.3 + 40, seed, 4) - .5
    warm = clouds(place * 1.5 + 90, seed + 50, 3) - .5
    grain = clouds(place * 19 + 200, seed + 90, 2) - .5
    rgb = (tone * (1 + .55 * patch + .40 * grain))[..., None] * (np.array([1.0, .93, .84]) + warm[..., None] * [.12, 0, -.16])
    rgb = np.where(known[..., None], rgb, np.nan)
    for _ in range(12):                                 # margins
        shifts = np.array([np.roll(rgb, s, a) for a in (0, 1) for s in (1, -1)])
        none = np.isnan(shifts).all(0)
        near = np.nanmean(np.where(none, 0, shifts), 0)
        rgb = np.where(np.isnan(rgb) & ~none, near, rgb)
    rgb = np.nan_to_num(rgb, nan=.5).reshape(256, 2, 256, 2, 3).mean((1, 3))
    return np.clip(rgb * 255, 0, 255)


def effects_page():
    """Bolts and engines, their own light."""
    page = np.zeros((256, 256, 3))
    x = np.linspace(-1, 1, 64)
    beam = np.exp(-(x / .30) ** 2)[:, None]
    page[:64, :64] = (np.exp(-(x / .75) ** 2)[:, None] * [30, 235, 60] + beam * [215, 40, 190])[:, None]
    gx, gy = np.meshgrid(x, x)
    r = np.hypot(gx, gy)
    page[:64, 64:128] = np.clip(255 * (np.exp(-(r / .50) ** 2)[..., None] * [.35, .85, .80] + np.exp(-(r / 1.1) ** 4)[..., None] * [1., .34, .42]), 0, 255)
    return np.clip(page, 0, 255)


def quad(a, b, c, d, box, both=True):
    """Two triangles, seen from either side or only from where the corners go
    clockwise; box: first and last U and V."""
    u0, u1, v0, v1 = [(k + .5) / 256 for k in box]
    p, t = np.array([a, b, c, d], float), np.array([[u0, 1 - v0], [u1, 1 - v0], [u1, 1 - v1], [u0, 1 - v1]])
    sides = [(2, 1, 0), (3, 2, 0)] + [(0, 1, 2), (0, 2, 3)] * both
    return p[np.array(sides)], t[np.array(sides)]


def joined(parts):
    return np.concatenate([p for p, _ in parts]), np.concatenate([t for _, t in parts])


# ---- The sky ----------------------------------------------------------------
def noise(p, seed):
    """Smooth value noise at points p."""
    cell = np.floor(p).astype(np.int64)
    f = p - cell
    f = f * f * (3 - 2 * f)
    out = 0
    for corner in range(8):
        d = np.array([corner & 1, corner >> 1 & 1, corner >> 2])
        c = cell + d
        h = (c[..., 0] * 374761393 + c[..., 1] * 668265263 + c[..., 2] * 2147483647 + seed * 974634777) & 0xFFFFFFFF
        h = ((h ^ h >> 13) * 1274126177) & 0xFFFFFFFF
        value = ((h ^ h >> 16) & 0xFFFF) / 65535
        out = out + value * np.prod(np.where(d == 1, f, 1 - f), -1)
    return out


def clouds(p, seed, octaves=5):
    return sum(noise(p * 2 ** k + 17 * k, seed + k) / 2 ** k for k in range(octaves)) / (2 - 2 ** (1 - octaves))


SEAT_SKY = .75                  # planet and moon are so much smaller there: what they cover takes time
NIGHT = np.array([8.2, 8.1, 16.5])       # the sky where nothing is, before the pilots: a colour of the screen


def sky(rays, bodies=False):
    """Colour of the sky in these directions, 0..255; bodies: planet, ring and moon only."""
    d = unit(rays)
    if bodies:
        rgb = np.broadcast_to(NIGHT, d.shape)
    else:
        warp = np.stack([clouds(d * 2.1, 5), clouds(d * 2.1, 6), clouds(d * 2.1, 7)], -1) - .5
        q = d * 2.6 + warp * 2.2
        band = np.exp(-((d @ unit([.25, .85, .45]) + .12 * warp[..., 0]) / .42) ** 2)
        veil = np.clip(clouds(q, 11) * 1.9 - .62, 0, 1) ** 1.5 * (.25 + band)
        core = np.clip(clouds(q * 1.7, 23) * 2.1 - .95, 0, 1) ** 1.4 * band
        dust = np.clip(clouds(q * 2.6, 31) * 2 - .8, 0, 1)
        rgb = np.array([5, 7, 13.]) + veil[..., None] * [26, 56, 84] + core[..., None] * [120, 58, 66]
        rgb = rgb * (1 - .55 * dust * band)[..., None]
        sun = d @ SUN
        rgb += np.exp((sun - 1) / .010)[..., None] * [255, 236, 200] + np.exp((sun - 1) / .10)[..., None] * [70, 52, 34]
    # a gas giant with a ring
    # an icy moon
    near = d @ MOON
    side = unit(np.cross([.2, 1, 0], MOON))
    up = np.cross(MOON, side)
    px, py = d @ side / math.sin(MOON_SIZE), d @ up / math.sin(MOON_SIZE)
    r2 = px ** 2 + py ** 2
    n = px[..., None] * side + py[..., None] * up - np.sqrt(np.clip(1 - r2, 0, 1))[..., None] * MOON
    light = np.clip(n @ SUN * 1.1 + .05, 0, 1) ** .8
    ground = clouds(n * 2.6 + 9, 61, 5)
    skin = np.array([150, 176, 196.]) * (.35 + .95 * ground)[..., None] - np.clip(clouds(n * 5 + 3, 67, 4) - .55, 0, 1)[..., None] * [220, 190, 150]
    sunward = np.clip(.45 + .75 * (px * (side @ SUN) + py * (up @ SUN)) / np.maximum(np.sqrt(r2), 1e-6), 0, 1)
    air = np.clip(r2, 0, 1)[..., None] ** 5 * sunward[..., None] * [70, 150, 215]
    night = np.array([9, 15, 26]) + 26 * np.clip(ground - .45, 0, 1)[..., None] * [.6, .9, 1.3]
    rgb = np.where(((r2 < 1) & (near > 0))[..., None], np.clip(skin, 0, 255) * light[..., None] + night + air, rgb)
    haze = np.exp(-np.clip(np.sqrt(r2) - 1, 0, 9) / .07) * (near > 0) * (r2 >= 1) * sunward
    rgb = rgb + haze[..., None] * [52, 112, 170]
    along = d @ PLANET
    side = unit(np.cross([.34, 1, .1], PLANET))
    up = np.cross(PLANET, side)
    px, py = d @ side / math.sin(PLANET_SIZE), d @ up / math.sin(PLANET_SIZE)
    r2 = px ** 2 + py ** 2
    disc = (r2 < 1) & (along > 0)
    n = px[..., None] * side + py[..., None] * up - np.sqrt(np.clip(1 - r2, 0, 1))[..., None] * PLANET
    light = np.clip(n @ SUN * 1.15 + .06, 0, 1) ** .8
    belts = clouds(np.stack([py * 7 + 1.1 * clouds(n * 3, 41), n[..., 0] * .5, n[..., 2] * .5], -1), 43, 4)
    skin = np.array([214, 168, 122.]) * (.55 + .75 * belts)[..., None] + np.array([-20, 0, 26.]) * (belts[..., None] > .55)
    body = skin * light[..., None] + np.clip(r2, 0, 1)[..., None] ** 6 * light[..., None] * [30, 46, 70]
    rgb = np.where(disc[..., None], body, rgb)
    halo = np.exp(-np.clip(np.sqrt(r2) - 1, 0, 9) / .05) * (along > 0) * np.clip(px * (side @ SUN) + py * (up @ SUN) + .2, 0, 1)
    rgb = rgb + np.where(disc, 0, halo)[..., None] * [36, 46, 60]
    ring = np.hypot(px, py / .22)
    grain = clouds(np.stack([ring * 9, ring * 0, ring * 0], -1), 51, 3)
    on = (ring > 1.35) & (ring < 2.15) & (along > 0) & ~(disc & (py > 0))
    # the planet's shadow on it: a cylinder away from the sun
    place = px[..., None] * side + py[..., None] / .22 * (.22 * up + math.sqrt(1 - .22 ** 2) * PLANET)
    depth = place @ SUN
    beside = np.sqrt(np.maximum((place ** 2).sum(-1) - depth ** 2, 0))
    shade = np.where(depth < 0, .3 + .7 * np.clip((beside - .93) / .12, 0, 1), 1)
    a = np.where(on, np.clip(grain * 1.5 - .25, 0, .85), 0)[..., None]
    return rgb * (1 - a) + a * np.array([196, 176, 150.]) * shade[..., None]


def screen_colours(rgb):
    """The nearest that the screen has, 0..255"""
    top = np.array([31, 63, 31])
    return np.rint(np.rint(np.clip(rgb, 0, 255) * top / 255) * 255 / top)


class Nothing:
    """A ship that is not there"""
    points, faces, uv, page = np.zeros((8, 3), int), np.zeros((0, 3), int), np.zeros((0, 3, 2), int), 0


class SkyMesh:
    """Planet, ring and moon as they are painted, on a grid of a few flat pieces around the
    camera, and a page of texels for them.  Pieces with nothing on them are left out."""
    def __init__(self):
        self.picture = np.broadcast_to(NIGHT, (256, 256, 3)).copy()
        self.points, self.faces, self.uv, nodes = [], [], [], {}
        for body, size, tilt, xs, ys, top, texels in (
                (PLANET, PLANET_SIZE, [.34, 1, .1], np.linspace(-2.2, 2.2, 9), np.linspace(-1.1, 1.1, 5), 0, 255 / 4.4),
                (MOON, MOON_SIZE, [.2, 1, 0], np.linspace(-1.26, 1.26, 5), np.linspace(-1.26, 1.26, 5), 128, 127 / 2.52)):
            side = unit(np.cross(tilt, body))
            up = np.cross(body, side)

            def ray(x, y, size=size):
                x, y = np.asarray(x)[..., None] * math.sin(size), np.asarray(y)[..., None] * math.sin(size)
                return x * side + y * up + np.sqrt(1 - x * x - y * y) * body
            over, rows, cols = 4, int((ys[-1] - ys[0]) * texels), int((xs[-1] - xs[0]) * texels)
            x, y = np.meshgrid(xs[0] + (np.arange(cols * over) + .5) / over / texels, ys[0] + (np.arange(rows * over) + .5) / over / texels)
            image = np.clip(sky(ray(x, y), bodies=True), 0, 255).reshape(rows, over, cols, over, 3).mean((1, 3))
            image[np.abs(image - NIGHT).max(-1) < 5] = NIGHT
            self.picture[top:top + rows, :cols] = image
            for i in range(len(ys) - 1):
                for j in range(len(xs) - 1):
                    a, b, c, d = (int(round((v - o[0]) * texels)) for v, o in ((ys[i], ys), (ys[i + 1], ys), (xs[j], xs), (xs[j + 1], xs)))
                    if (np.abs(image[a:b, c:d] - NIGHT).max(-1) > 8).mean() < .004:
                        continue
                    corner = []
                    for u, v in ((j, i), (j + 1, i), (j + 1, i + 1), (j, i + 1)):
                        key = top, u, v
                        if key not in nodes:
                            nodes[key] = len(self.points)
                            self.points.append(np.rint(ray(xs[u], ys[v], size * SEAT_SKY) * model.SKY_AT).astype(int))
                        corner.append((nodes[key], (min(cols - 1, round((xs[u] - xs[0]) * texels)), top + min(rows - 1, round((ys[v] - ys[0]) * texels)))))
                    for face in ((0, 1, 2), (0, 2, 3)):
                        p = [self.points[corner[k][0]] for k in face]
                        if np.cross(p[1] - p[0], p[2] - p[0]).astype(float) @ p[0] > 0:      # to be seen from within
                            face = face[::-1]
                        self.faces.append([corner[k][0] for k in face])
                        self.uv.append([corner[k][1] for k in face])
        self.points, self.faces, self.uv = np.array(self.points), np.array(self.faces), np.array(self.uv)
        # no more than 256 of the screen's own colours, dithered
        image, some = Image.fromarray(np.uint8(np.rint(self.picture))), Image.new("P", (1, 1))
        few = np.array(image.quantize(255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).getpalette()[:765], float).reshape(-1, 3)
        few = screen_colours(np.concatenate([np.zeros((256 - len(few), 3)) + NIGHT, few]))
        some.putpalette(np.uint8(few).ravel().tolist())
        self.picture = np.asarray(image.quantize(palette=some, dither=Image.Dither.FLOYDSTEINBERG).convert("RGB"), float)


def star_table(seed=9, count=1500, groups=24):
    """The stars that a pilot can get to see, those near each other in a group: what
    chase_model.Chase wants to know"""
    rng = np.random.default_rng(seed)
    d, bright = unit(rng.normal(size=(count, 3))), rng.uniform(0, 1, count) ** 5
    tint = np.array([[255, 236, 214], [226, 234, 255], [255, 255, 255]])[rng.integers(0, 3, count)]
    ok = (d[:, 2] > math.cos(math.radians(72))) & (d @ PLANET < math.cos(PLANET_SIZE * SEAT_SKY * 1.02)) & (d @ MOON < math.cos(MOON_SIZE * SEAT_SKY * 1.02))
    d, colours = d[ok], rgb565(tint[ok] * (.25 + .75 * bright[ok])[:, None])
    middle = d[:groups]
    for _ in range(30):
        own = (d @ middle.T).argmax(1)
        middle = unit(np.array([d[own == k].sum(0) for k in range(groups)]))
    corner = math.atan(math.hypot(WIDTH / 2 / (.48 * model.ACROSS), HEIGHT / 2 / model.LENS))
    out = []
    for k in range(groups):
        wide = math.acos((d[own == k] @ middle[k]).min()) + corner + .01
        out.append(([int(v) for v in np.rint(middle[k] * (model.ONE - 1))], math.floor(math.cos(wide) * model.ONE) - 4,
                    [(*map(int, np.rint(v * (model.ONE - 1))), int(c)) for v, c in zip(d[own == k], colours[own == k])]))
    return out


def stars(camera, seed=9, count=2600):
    """Rows, columns and colours of the stars a camera sees."""
    rng = np.random.default_rng(seed)
    d = unit(rng.normal(size=(count, 3)))
    bright = rng.uniform(0, 1, count) ** 5
    v = d @ camera.turn.T
    ok = v[:, 2] > .1
    x, y = v[ok, 0] / v[ok, 2] * camera.fx + WIDTH / 2, v[ok, 1] / v[ok, 2] * camera.fy + HEIGHT / 2
    tint = np.array([[255, 236, 214], [226, 234, 255], [255, 255, 255]])[rng.integers(0, 3, ok.sum())]
    clear = (d[ok] @ PLANET < math.cos(PLANET_SIZE * 1.02)) & (d[ok] @ MOON < math.cos(MOON_SIZE * 1.02))
    return [(int(b), int(a), c * (.22 + .78 * s)) for a, b, c, s, k in zip(x, y, tint, bright[ok], clear)
            if k and 0 <= a < WIDTH and 0 <= b < HEIGHT]


class Camera:
    def __init__(self, ahead, lens=1., roll=0.):
        ahead = unit(ahead)
        right = unit(np.cross(ahead, [0, 1, 0]))
        down = np.cross(ahead, right)
        c, s = math.cos(roll), math.sin(roll)
        self.turn = np.stack([right * c + down * s, down * c - right * s, ahead])
        self.fy, self.fx = model.LENS * lens, .48 * model.ACROSS * lens

    def backdrop(self, inside=None):
        """The sky as this camera sees it; inside: a cockpit, around which it is a mesh"""
        if inside:
            return np.where(inside[1], rgb565(NIGHT), dither565(inside[0]))
        over = 3
        x = ((np.arange(WIDTH * over) + .5) / over - WIDTH / 2) / self.fx
        y = ((np.arange(HEIGHT * over) + .5) / over - HEIGHT / 2) / self.fy
        x, y = np.meshgrid(x, y)
        rgb = sky(np.stack([x, y, np.ones_like(x)], -1) @ self.turn)
        rgb = rgb.reshape(HEIGHT, over, WIDTH, over, 3).mean((1, 3))
        for row, col, colour in stars(self):
            rgb[row, col] = np.maximum(rgb[row, col], colour)
        return dither565(rgb)


# ---- Cockpits -----------------------------------------------------------------
def cockpit(models, ship):
    """Its colours, 0..255, and of each pixel if it is seen through a window"""
    image = Image.open(models / "cockpit" / (ship + "_cockpit.png")).convert("RGBA").resize((WIDTH, HEIGHT), Image.BOX)
    image = np.asarray(image, float)
    return image[..., :3] * .8, image[..., 3] < 128


def window_words(glass):
    """The DSP's mask at the start of a picture: 24 pixels a word, 1 = to be drawn"""
    bits = np.pad(glass, ((0, 0), (0, -WIDTH % 24))).reshape(-1, 24)
    return bits @ (1 << np.arange(23, -1, -1))


# ---- The endless flight -------------------------------------------------------
def shots():
    """The kinds of shots, each with a sky of its own; chase_model.Shot has the
    meanings; times are seconds here, of steps of 60 ms."""
    def steps(seconds):
        if isinstance(seconds, tuple):
            return tuple(map(steps, seconds))
        return seconds if seconds in (None, model.Shot.TIE) else round(seconds / .06)

    def shot(look, lens, anchor, offset, jitter, drift, grip, length, *rest, lag, wait=0, run=0, pilot=0):
        rest = [anchor, offset, jitter, drift, grip, length, *rest]
        camera = Camera(look, lens)
        for k in 0, 5:                  # seconds
            rest[k] = steps(rest[k])
        kind = model.Shot(camera.turn, lens, *rest, plate=len(out), wait=steps(wait), run=run if model.WILD else run & 1, pilot=pilot,
                          lag=[round(v / .06 * model.FINE) for v in lag])
        kind.camera = camera
        out.append(kind)
    out = []
    # They come out of the depth and tear past.
    shot([.14, .10, -1], 1.0, None, (-550, -340, 0), (150, 120, 0), (0, 0, 0), 0, (5.4, .6), (1500, 24000), 0, wait=3.28, lag=(1.0, .4, .3), run=2 + 4 + 8)
    # Behind the TIE.
    shot([.02, -.06, 1], 1.0, model.Shot.TIE, (150, 420, -2100), (260, 90, 250), (30, 15, 22), 2, (5.1, 3.2), (1300, 5500), 1, lag=(1.2, .4, .3), run=1 + 4)
    # In front of the X-wing, looking back.
    shot([.10, -.13, -1], 1.0, 0, (-220, 340, 1750), (150, 60, 200), (22, 9, 15), 2, (4.5, 2.9), (1300, 6500), 0, lag=(.95, .4, .3), run=1 + 8)
    # From the side, past the rocks in between.
    shot([-1, -.05, -.14], 1.12, .42, (5500, 420, 960), (400, 250, 200), (0, 15, 37), 2, (4.6, 2.6), (1300, 16000), 0, lag=(.75, .14, .16))
    # Close behind the X-wing, with the bolts coming past: the rocks of a run grow ahead of it.
    shot([.07, -.07, 1], 1.0, 0, (-260, 330, -1950), (110, 60, 150), (8, 4, 12), 3, (4.6, 2.8), (1300, 5500), 0, lag=(1.1, .5, .3), run=1)
    # From high behind.
    shot([-.45, -.31, .84], 1.0, .4, (3900, 2550, -6300), (350, 200, 300), (37, 15, 37), 2, (4.4, 2.6), (1500, 10000), 1, lag=(.75, .2, .2))
    # What the TIE's pilot sees.
    if not COCKPITS:
        shot([0, -.01, 1], 1.1, model.Shot.TIE, (0, 90, 480), (40, 30, 0), (0, 0, 0), 3, (3.8, 2.6), (1300, 5500), 1, lag=(1.1, .4, .35))
    else:
        shot([0, -.01, 1], 1.1, model.Shot.TIE, (0, 40, -25), (0, 0, 0), (0, 0, 0), 4, (4.2, 2.8), (1300, 5500), 2, lag=(1.1, .4, .35), run=1 + 2, pilot=2)
    # From the front, on the sunny side.
    shot([-.655, .10, -.75], 1.0, 0, (2050, -330, 1550), (200, 90, 160), (15, 11, 37), 3, (4.2, 2.6), (1300, 12000), 0, lag=(.9, .15, .25))
    # What the X-wing's pilot sees: the rocks come, the bolts go by.
    if COCKPITS:
        shot([0, -.01, 1], 1.0, 0, (0, 65, 0), (0, 0, 0), (0, 0, 0), 4, (4.2, 2.8), (1300, 5500), 2, lag=(.95, .4, .3), run=1 + 2, pilot=1)
    return out


# Versions of X-wing and TIE (blender_film_ship.py); objects for large and small rocks and pebbles
SETS = (("fine", "lod5"), (2, 4, 5)), (("lod5", "lod5"), (4, 4, 4))
SIZES = (3000, 4000), (1000, 2000), (120, 240)    # their radii, cm: least, most further
if HIRES:                       # wider pictures leave the DSP less memory, and lit texels
                                # the 68030 none for more than two X-wings
    SETS = (("fine", "lod5"), (2, 3, 4)), (("lod5", "lod5"), (4, 3, 3))
    SIZES = (700, 1500), (240, 480), (90, 170)
if COCKPITS:                    # the seats' own: the fighter is behind the one and around the
    SETS += (("lod5", None), (5, 4, 3)),        # other, which leaves room for the sky


REACH = max(sum(SIZES[0]), model.BIG + model.BIG_MORE)      # the larger two take each other's place in a run


def by_normal(mesh, most):
    """Sort the faces by their normals, those alike being merged until `most` are
    left: [(normal, faces)]."""
    area = np.linalg.norm(np.cross(mesh.points[mesh.faces[:, 1]] - mesh.points[mesh.faces[:, 0]],
                                   mesh.points[mesh.faces[:, 2]] - mesh.points[mesh.faces[:, 0]]).astype(float), axis=1) + 1e-3
    groups = {}
    for k, n in enumerate(mesh.normals):
        groups.setdefault(tuple(np.rint(n * 60).astype(int)), []).append(k)
    groups = list(groups.values())
    total = np.array([(mesh.normals[g] * area[g][:, None]).sum(0) for g in groups])
    while len(groups) > most:
        size = np.maximum(np.linalg.norm(total, axis=1), 1e-9)
        d = total / size[:, None]
        cost = (1 - d @ d.T) * np.minimum(size[:, None], size)
        np.fill_diagonal(cost, np.inf)
        a, b = sorted(np.unravel_index(cost.argmin(), cost.shape))
        groups[a] += groups.pop(b)
        total[a] += total[b]
        total = np.delete(total, b, 0)
    order = np.concatenate(groups).astype(int)
    mesh.faces, mesh.uv, mesh.normals = mesh.faces[order], mesh.uv[order], mesh.normals[order]
    return [(tuple(int(v) for v in np.rint(unit(t) * 16383)), len(g)) for t, g in zip(total, groups)]


def main(models, out, film=0, seed=1, late=0):
    models = Path(models)
    scene = Scene(WIDTH, HEIGHT, 10 if HIRES else 50 / 3)
    scene.depth_most = 1
    # Pages of 256 colours; a colour table per light level.
    space = models / "space"
    pictures = [rock_page(space / ("T_Asteroid_%s_01_RGBA.png" % n), read_obj(space / ("asteroid_%s_01_mesh.obj" % n.lower()), g), seed)
                for n, g, seed in (("Small", ":lod4", 5), ("Large", ":lod5", 6))] + [effects_page()]
    EFFECTS, ships, normals = 2, {}, {}
    for name, sizes, most in zip(("xwing", "tiefighter"), zip(*(s for s, _ in SETS)), (200, 70)):
        for n in filter(None, dict.fromkeys(sizes)):
            rgb = np.asarray(Image.open(space / ("%s_%s.png" % (name, n))).convert("RGB"), float)
            rgb = (rgb - 100) * 1.2 + 118 if name == "xwing" else ((rgb - 128) * 1.1 + 132) * [.93, .97, 1.04]
            ships[name, n] = Mesh(*read_obj(space / ("%s_%s.obj" % (name, n))), len(pictures))
            assert ships[name, n].scale == 4 * UNITS
            normals[name, n] = by_normal(ships[name, n], most)
            pictures.append(np.clip(rgb, 0, 255))
    ships["tiefighter", None], normals["tiefighter", None] = Nothing(), []
    if COCKPITS:
        heaven = SkyMesh()
        heaven.page = len(pictures)
        pictures.append(heaven.picture)
        GLOWING = EFFECTS, heaven.page
    else:
        heaven, GLOWING = None, (EFFECTS,)
    glow = np.linspace(0, 1, LEVELS) ** 1.15
    lights = np.array([.19, .215, .29]) + glow[:, None] * np.array([1.22, 1.12, .98])
    tables = []
    for number, rgb in enumerate(pictures):
        q = Image.fromarray(np.uint8(np.clip(rgb, 0, 255))).quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        palette = np.zeros((256, 3))
        used = np.array(q.getpalette(), float).reshape(-1, 3)
        palette[:len(used)] = used
        scene.add_page(np.asarray(q))
        rows = [scene.add_clut(rgb565(palette if number in GLOWING else palette * light)) for light in lights]
        tables.append(rows[0])
    rocks = [Mesh(*read_obj(space / ("asteroid_%s_01_mesh.obj" % n), g), p, most)
             for n, g, p, most in (("large", ":lod5", 1, REACH), ("small", ":lod4", 0, REACH), ("small", ":lod5", 0, 0))]
    bolt = Mesh(*joined([quad([-.16, 0, 0], [.16, 0, 0], [.16, 0, 8], [-.16, 0, 8], (0, 0, 2, 61)),
                         quad([0, -.16, 0], [0, .16, 0], [0, .16, 8], [0, -.16, 8], (0, 0, 2, 61))]), EFFECTS)
    # across V lies the beam's profile
    bolt.uv = np.array([[[30, 2 if p[0] < 0 or p[1] < 0 else 61] for p in bolt.points[f]] for f in bolt.faces])
    # the nozzles of the open wings, from behind
    rim = np.array([[math.cos(k * math.pi / 3), math.sin(k * math.pi / 3)] for k in range(6)])
    fan = np.array([(k + 2, k + 1, 0) for k in range(4)])
    flame = Mesh(np.concatenate([np.concatenate([rim * .40 + [x, y], np.full((6, 1), -6.2)], 1)[fan] for x in (-1.27, 1.27) for y in (-1.19, 1.19)]),
                 np.tile(([96 / 256, 1 - 32 / 256] + rim * 27 / 256)[fan], (4, 1, 1)), EFFECTS)
    kinds = [dict(size=size, factor=round(32768 * 1024 / (mesh.radius * mesh.scale)), levels=model.rock_levels(mesh.normals))
             for size, mesh in zip(SIZES, rocks)]
    casts = []
    for number, ((xwing, tie), rooms) in enumerate(SETS):
        if number:
            scene.new_set()
        cast = [ships["xwing", xwing], ships["tiefighter", tie]] + [mesh for mesh, n in zip(rocks, rooms) for _ in range(n)] \
            + [bolt] * model.BOLTS + [flame] + [heaven] * (number == 2)
        for mesh in cast:
            first = scene.add_object(mesh.points)
            for f, uv in zip(mesh.faces, mesh.uv):      # the DSP wants them the other way round
                scene.add_triangle(first + f[::-1], uv[::-1], tables[mesh.page], mesh.page)
        casts.append(model.Cast((normals["xwing", xwing], normals["tiefighter", tie]), rooms))
        casts[-1].faces = [len(mesh.faces) for mesh in cast]
        print("set %d: %d triangles, %d vertices" % (number, len(scene.tri), scene.vertex_count))
    if HIRES:                           # 14 MB: every light's texels
        scene.nested, scene.lights = True, LEVELS
    kinds_of_shots = shots()
    cockpits = {k + 1: cockpit(models, ship) for k, ship in enumerate(("xwing", "tiefighter")) if any(s.pilot == k + 1 for s in kinds_of_shots)}
    for s in kinds_of_shots:
        if s.pilot:
            s.glass = cockpits[s.pilot][1].ravel().tolist()
    motes = np.random.default_rng(77).integers(0, model.BOX, (model.MOTES, 3)).tolist()
    heavens = star_table() if cockpits else []
    shades = [int(rgb565(np.array([150, 160, 176]) * min(1, 9 / (k * 2.56 + 1.28) + .18))) for k in range(16)]
    with Pool(8) as pool:
        plates = pool.starmap(Camera.backdrop, [(s.camera, cockpits.get(s.pilot)) for s in kinds_of_shots])
    if film:                            # so many pictures of the model's, for the tools
        chase = model.Chase(kinds_of_shots, casts, kinds, SUN, motes, seed, late, heavens)
        for _ in range(film):
            for _ in range(model.PACE):
                chase.step()
            p = chase.picture()
            shot = kinds_of_shots[p["shot"]]
            scene.use(shot.meshes)
            rows = [np.asarray(row, np.uint8) if row is not None else np.zeros(n, np.uint8)
                    for row, n in zip(p["levels"] + [None] * 6, casts[shot.meshes].faces)]
            scene.add_frame(p["matrices"], None, (shot.plate, plates[shot.plate]), level=np.concatenate(rows),
                            front=[(at // WIDTH, at % WIDTH, shades[k]) for at, k in p["dust"]],
                            behind=[(at // WIDTH, at % WIDTH, colour) for at, colour in p["stars"]])
        print(chase.stats)
        scene.write(out)
        return

    scene.windows = bool(cockpits)

    def live(o, raw):
        o.add("LV_SPLINE", "H", [w for row in model.SPLINE for w in row])
        o.add("LV_SINE", "H", model.SINE)
        o.add("LV_ROLLS", "H", model.ROLLS)
        o.add("LV_TURNS", "H", [w for turn in model.TURNS for w in turn])
        o.add("LV_SUN", "H", [round(v * (model.ONE - 1)) for v in SUN])
        o.add("LV_SHADES", "H", shades)
        o.add("LV_MOTES_AT", "H", [w for mote in motes for w in mote])
        if cockpits:
            o.add("LV_STARS", "H", [w & 0xFFFF for middle, limit, stars in heavens for w in (
                *middle, limit, len(stars) - 1, *(v for star in stars for v in star))])
        o.add("LV_LEVEL", "B", model.LEVEL)

        def halves(at):                 # of a long word
            return at >> 16, at & 0xFFFF

        def offsets(tables):
            names = len(o.eq)
            places = [raw("LV_x", t) for t in tables]
            del o.eq[names:]
            return places
        skies = offsets([np.asarray(p[1] if isinstance(p, tuple) else p).astype(">u2").tobytes() for p in plates])
        # per cockpit, and for none: the DSP's mask, and a bit per pixel for the dust
        glass = {0: np.ones((HEIGHT, WIDTH), bool), **{k: c[1] for k, c in cockpits.items()}} if cockpits else {}
        masks = dict(zip(glass, offsets([window_words(g).astype(">u4").tobytes() for g in glass.values()])))
        clear = {0: 0, **dict(zip(cockpits, offsets([np.packbits(c[1]).tobytes() for c in cockpits.values()])))}
        o.add("LV_SHOTS", "H", [w for s in kinds_of_shots for w in (
            *sum(s.turn, []), *sum(s.view, []),
            *([0] * 3 if s.anchor is None else [-(row[2] * model.STEP) >> 14 for row in s.view]),
            s.wide, s.high, -1 if s.anchor is None else s.anchor, *s.offset, *s.jitter, *s.drift, s.grip, *s.length,
            *s.depth, s.meshes, *s.lag, s.wait, *halves(skies[s.plate]), s.run,
            *((s.pilot, *halves(masks[s.pilot]), *halves(clear[s.pilot])) if cockpits else ()))])
        lists = offsets([np.array([w for n, count in ship for w in (*n, count - 1)]).astype(">i2").tobytes()
                         for c in casts for ship in c.normals])
        o.add("LV_CASTS", "H", [w for k, c in enumerate(casts) for w in (
            *c.rooms, *map(len, c.normals), 0, *(v for at in lists[2 * k:2 * k + 2] for v in halves(at)),
            *np.cumsum([0] + c.faces)[:-1], *[0] * (len(scene.counts) - len(c.faces)))])
        rows = offsets([np.pad(k["levels"], ((0, 0), (0, -k["levels"].shape[1] % 4))).tobytes() for k in kinds])
        o.add("LV_KINDS", "H", [w for k, at in zip(kinds, rows) for w in (
            *k["size"], k["factor"], (k["levels"].shape[1] + 3) // 4 * 4, *halves(at))])
        heard = [("SOUNDS", 1)] if sounds else []
        heard += [("LV_WINDOWS", 1), ("LV_SKY", model.SKY), ("LV_STAR_GROUPS", len(heavens)), ("LV_STARS_MOST", model.STARS_MOST)] if cockpits else []
        heard += [("LV_" + name, value) for name, value in (     # where the ships part
            ("SPLIT", model.SPLIT), ("SPLIT_MORE", model.SPLIT_MORE), ("SPLIT_SEES", model.SPLIT_SEES),
            ("SPLIT_R", model.SPLIT_R[0][0]), ("SPLIT_R_MORE", model.SPLIT_R[0][1]), ("SPLIT_R2", model.SPLIT_R[1][0]), ("SPLIT_R2M", model.SPLIT_R[1][1]),
            ("SPLIT_NEAR", model.SPLIT_NEAR[0]), ("NEAR_BY", model.SPLIT_NEAR[1]), ("SPLIT_FAR", model.SPLIT_FAR[0]), ("FAR_BY", model.SPLIT_FAR[1]))] if model.WILD else []
        return heard + [("LV_" + name, value) for name, value in (
            ("STEP", model.STEP), ("PACE", model.PACE), ("ACROSS", model.ACROSS), ("KNOT", model.KNOT), ("FINE", model.FINE), ("AHEAD", model.AHEAD), ("RING", model.RING), ("WILD", int(model.WILD)), ("POINTS", model.POINTS), ("LIFT", model.LIFT[0]), ("LIFT_TIE", model.LIFT[1]), ("AFAR", model.AFAR), ("TRAP_MOST", model.TRAP_MOST), ("SALVO", model.SALVO), ("PAUSE", model.PAUSE),
            ("PAUSE_MORE", model.PAUSE_MORE), ("STRAIGHT", model.STRAIGHT), ("TRAP", model.TRAP), ("LEAD", model.LEAD), ("TRIES", model.TRIES), ("RUN", model.RUN), ("RUN_MORE", model.RUN_MORE), ("SWERVE", model.SWERVE), ("SWERVE_MORE", model.SWERVE_MORE),
            ("NARROW", model.NARROW), ("NARROW_MORE", model.NARROW_MORE), ("BIG", model.BIG), ("BIG_MORE", model.BIG_MORE), ("LESS", model.LESS), ("LESS_MORE", model.LESS_MORE),
            ("SPARE", model.SPARE), ("SPARE_MORE", model.SPARE_MORE), ("PATIENCE", model.PATIENCE), ("PASSED", model.PASSED),
            ("SPIN", model.SPIN), ("SPIN_RIM", model.SPIN_RIM), ("ASIDE", model.ASIDE), ("FAR", model.FAR), ("GROWN", model.GROWN), ("ROLL", model.ROLL),
            ("BOLTS", model.BOLTS), ("BOLT_LIFE", model.BOLT_LIFE), ("BOLT_STEP", model.BOLT_STEP), ("MOTES", model.MOTES),
            ("BOX_X", model.BOX[0]), ("BOX_Y", model.BOX[1]), ("BOX_Z", model.BOX[2]), ("WIDE", model.WIDE), ("HIGH", model.HIGH),
            ("SHOT_COUNT", len(kinds_of_shots)), ("ROCKS", max(sum(c.rooms) for c in casts)))]
    sounds = models / "sounds"          # WAVs of the game's own, if there are any
    sounds = not HIRES and sounds.is_dir() and sounds   # 640 columns leave no memory for them
    if sounds:
        make_chase_sounds.main(sounds, out, seats=COCKPITS)
    scene.write(out, live)


if __name__ == "__main__":
    words = [w for w in sys.argv[1:] if w not in ("--hires", "--cockpits")]
    if not 2 <= len(words) <= 5 or HIRES and COCKPITS:
        raise SystemExit(__doc__)
    main(words[0], words[1], *map(int, words[2:]))
