#!/usr/bin/env python3
"""A Star Destroyer cruises past the second Death Star: a hi-res film for the
scene mode of TREX/ps1 (OPTIMIZATION.md 1.6).

  make_destroyer_film.py MODELS OUT_DIR [SAMPLES_PER_SECOND]

MODELS is the local blender/swbf folder (docs/asset-conversion.md): space/ has the
2015 game's Star Destroyer, the 2017 game's Death Star and the TIE fighter of
tools/blender_film_ship.py.

World: the ship's own units (it is 1255 long, so one is about 1.3 m), x left, y up,
z ahead.  Nothing turns during a shot and the camera keeps its direction: ships only
glide.  So
- the Death Star is part of the backdrop;
- light, cast shadows, lit windows and the engines' glow are texels: every face is
  drawn once, alone, from where the camera sees it largest, and its corners' places in
  that picture are its texels.  One texel is one pixel there and hardly less elsewhere;
- a shot's meshes hold only what it shows, and long triangles are split where the
  DSP's order by mean depth would let a far one hide a near one.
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
from make_scene_demo import BUCKET, Scene, dither565, rgb565  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
WIDTH, HEIGHT = 640, 256        # 2.31 : 1 on a 4 : 3 screen
FOCAL = 500                     # rows
PIXEL = 480 * 4 / 3 / 640 * .923    # a pixel's width in rows
UNITS = 16                      # the DSP's per unit of the world: the near plane is at
NEAR = 32                       # 31, the last depth bucket at 2048
TIE = 1.27                      # metres of the fighter to a unit
SPEED = 26                      # units a second
SUN_COLOUR, SKY = np.array([1.12, 1.05, .95]), np.array([.060, .075, .110])
BOUNCE = np.array([.10, .125, .165])        # light from the Death Star's day side
ENGINES = [(x, 0, -588, 43) for x in (-163.5, 0, 163.5)] + [(x, y, -588, 17) for x in (-79, 79) for y in (-27, 27)]
OVER = 3


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def normals(corners):
    n = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None]


# ---- Drawing ----------------------------------------------------------------
def raster(corners, width, height, order=None):
    """corners: screen column, row and 1/z of triangles, outside counter-clockwise.
    The nearest one of every pixel and the weights of its last two corners; or, with
    an order, the first one in that order."""
    own, near = -np.ones((height, width), int), np.zeros((height, width))
    wb, wc = np.zeros((height, width)), np.zeros((height, width))
    for t in range(len(corners)) if order is None else order:
        (x0, y0, i0), (x1, y1, i1), (x2, y2, i2) = corners[t]
        d = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if d >= -1e-9:
            continue
        a, b = max(0, math.ceil(min(x0, x1, x2) - .5)), min(width - 1, math.floor(max(x0, x1, x2) - .5))
        c, e = max(0, math.ceil(min(y0, y1, y2) - .5)), min(height - 1, math.floor(max(y0, y1, y2) - .5))
        if a > b or c > e:
            continue
        x, y = np.arange(a, b + 1) + .5 - x0, (np.arange(c, e + 1) + .5 - y0)[:, None]
        u, v = (x * (y2 - y0) - (x2 - x0) * y) / d, ((x1 - x0) * y - x * (y1 - y0)) / d
        z = i0 + u * (i1 - i0) + v * (i2 - i0)
        part = slice(c, e + 1), slice(a, b + 1)
        ok = (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (z > near[part] if order is None else own[part] < 0)
        if ok.any():
            own[part][ok], near[part][ok] = t, z[ok]
            wb[part][ok], wc[part][ok] = (u * i1 / z)[ok], (v * i2 / z)[ok]
    return own, near, wb, wc


class Camera:
    def __init__(self, ahead, lens):
        ahead = unit(ahead)
        right = unit(np.cross(ahead, [0, 1, 0]))
        self.turn = np.stack([right, np.cross(ahead, right), ahead])
        self.fy, self.fx = FOCAL * lens, FOCAL * lens / PIXEL

    def screen(self, points):
        """Places relative to the camera to columns, rows, 1/z; 0 if too near."""
        q = np.asarray(points) @ self.turn.T
        z = q[..., 2]
        ok = z > NEAR
        z = np.where(ok, z, 1)
        out = np.stack([q[..., 0] / z * self.fx + WIDTH / 2, q[..., 1] / z * self.fy + HEIGHT / 2, 1 / z], -1)
        out[~ok] = 0
        return out

    def rays(self, over):
        x = ((np.arange(WIDTH * over) + .5) / over - WIDTH / 2) / self.fx
        y = ((np.arange(HEIGHT * over) + .5) / over - HEIGHT / 2) / self.fy
        x, y = np.meshgrid(x, y)
        return unit(np.stack([x, y, np.ones_like(x)], -1) @ self.turn)


# ---- Models -----------------------------------------------------------------
def read_obj(path):
    """Corner places, texels and normals of the triangles, and their group."""
    v, vt, vn, faces, groups, group = [], [], [], [], [], ""
    for line in open(path):
        w = line.split()
        if not w:
            continue
        if w[0] == "v":
            v.append([float(c) for c in w[1:4]])
        elif w[0] == "vt":
            vt.append([float(c) for c in w[1:3]])
        elif w[0] == "vn":
            vn.append([float(c) for c in w[1:4]])
        elif w[0] == "g":
            group = w[1]
        elif w[0] == "f":
            faces.append([[int(k) - 1 for k in c.split("/")] for c in w[1:4]])
            groups.append(group)
    f = np.array(faces)
    p = np.array(v)[f[..., 0]]
    return p, np.array(vt)[f[..., 1]], np.array(vn)[f[..., 2]] if vn else np.repeat(normals(p)[:, None], 3, 1), groups


def texture(path, channels=3):
    return np.asarray(Image.open(path), float)[..., :channels] / 255


class Model:
    """corners, uv, smooth normals, material of every triangle; materials: colour,
    glow and relief, square pictures; or None for an engine's light."""
    def __init__(self, corners, uv, smooth, material, materials):
        self.corners, self.uv, self.smooth, self.material, self.materials = corners, uv, smooth, material, materials
        # the way U and V run on each triangle, for the relief
        e1, e2 = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
        a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
        d = a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1]
        d = np.where(np.abs(d) < 1e-12, np.inf, d)[:, None]
        self.along_u, self.along_v = (e1 * b[:, 1:] - e2 * a[:, 1:]) / d, (e2 * a[:, :1] - e1 * b[:, :1]) / d
        self.along_u /= np.maximum(np.linalg.norm(self.along_u, axis=1), 1e-9)[:, None]
        self.along_v /= np.maximum(np.linalg.norm(self.along_v, axis=1), 1e-9)[:, None]


def star_destroyer(space):
    p, uv, n, groups = read_obj(space / "stardestroyer_01_scale80_lod3_mesh.obj")
    material = np.array([int("Panels" in g) for g in groups])
    materials = []
    for name in ("Details", "Panels"):
        path = lambda kind: space / ("T_StarDestroyer%s_01_%s.png" % (name, kind))
        colour, dark = texture(path("CS")), texture(path("M"))
        # its lines and dirt are faint: more contrast, and what lies deep is darker
        colour = np.clip(.60 + (colour - colour.mean((0, 1))) * 2.1, .1, 1) * [.97, .99, 1.03] * dark ** 1.8
        glow = texture(path("EM")) if name == "Details" else np.zeros((2, 2, 3))
        materials.append(dict(colour=colour, glow=glow, relief=texture(path("NW"), 2) * 2 - 1))
    parts = [(p, uv, n, material)]
    for x, y, z, r in ENGINES:          # discs that face back, in the nozzles
        a = np.linspace(0, 2 * math.pi, 13 if r > 20 else 9)
        rim = np.stack([np.cos(a), np.sin(a)], 1)
        c = np.zeros((len(a) - 1, 3, 2))
        c[:, 1], c[:, 2] = rim[1:], rim[:-1]
        parts.append((np.concatenate([c * r + [x, y], np.full((len(c), 3, 1), z)], -1), c,
                      np.tile([0, 0, -1.], (len(c), 3, 1)), np.full(len(c), 2)))
    return Model(*(np.concatenate([q[k] for q in parts]) for k in range(4)), materials + [None])


def tie_fighter(space, size=240):
    p, uv, n, _ = read_obj(space / ("tiefighter_%d.obj" % size))
    colour = np.clip((texture(space / ("tiefighter_%d.png" % size)) - .5) * 1.1 + .42, .02, 1)
    return Model(p / TIE, uv, n, np.zeros(len(p), int), [dict(colour=colour, glow=np.zeros((2, 2, 3)), relief=np.zeros((2, 2, 2)))])


def sample(picture, uv):
    h, w = picture.shape[:2]
    return picture[((1 - uv[..., 1]) % 1 * h).astype(int) % h, (uv[..., 0] % 1 * w).astype(int) % w]


class Shadows:
    """What the sun reaches of a mesh."""
    def __init__(self, corners, sun, size=3000):
        side = unit(np.cross(sun, [0, 1, 0]))
        self.turn = np.stack([side, np.cross(sun, side), sun])      # towards the sun is near
        q = corners @ self.turn.T
        self.low = q.reshape(-1, 3).min(0) - 2
        self.scale = (size - 1) / (np.ptp(q.reshape(-1, 3)[:, :2]) + 4)
        s = (q - self.low) * [self.scale, self.scale, 1]
        s[..., 2] = 1e-3 + s[..., 2]        # the raster keeps the highest value
        # either side of a face casts a shadow
        both = np.concatenate([s, s[:, ::-1]])
        self.map = raster(both, size, size)[1]

    def lit(self, points, width=1.4, bias=1.2):
        q = (points @ self.turn.T - self.low) * [self.scale, self.scale, 1]
        out = np.zeros(points.shape[:-1])
        ways = [(math.cos(a) * r, math.sin(a) * r) for r, count in ((0, 1), (.6, 5), (1, 8)) for a in np.arange(count) * 6.283 / count]
        for dx, dy in ways:
            x = np.clip((q[..., 0] + dx * width * self.scale).astype(int), 0, self.map.shape[1] - 1)
            y = np.clip((q[..., 1] + dy * width * self.scale).astype(int), 0, self.map.shape[0] - 1)
            out += self.map[y, x] < q[..., 2] + 1e-3 + bias
        return out / len(ways)


def shade(model, t, wb, wc, sun, shadows, sky, glows):
    """Colours, linear 0..1 and more, of points on triangles t."""
    w = np.stack([1 - wb - wc, wb, wc], -1)[..., None]
    place = (model.corners[t] * w).sum(-2)
    uv = (model.uv[t] * w).sum(-2)
    flat = normals(model.corners)[t]
    n = unit((model.smooth[t] * w).sum(-2))
    n = np.where((n * flat).sum(-1, keepdims=True) > .5, n, flat)
    rgb = np.zeros(place.shape)
    free = shadows.lit(place + flat * 1.5)
    for k, m in enumerate(model.materials):
        mine = model.material[t] == k
        if not mine.any():
            continue
        if m is None:                   # an engine: white in the middle, blue at the rim
            r = np.linalg.norm(uv[mine], axis=-1)[..., None]
            rgb[mine] = np.exp(-(r / .55) ** 2) * [1.0, 1.05, 1.1] + np.exp(-(r / .95) ** 4) * [.22, .50, .95] + [.05, .12, .30]
            continue
        bump = sample(m["relief"], uv[mine])
        tk, nk = t[mine], n[mine]
        nk = unit(nk + .9 * (bump[..., :1] * model.along_u[tk] - bump[..., 1:] * model.along_v[tk]))
        light = np.clip(nk @ sun, 0, None)[..., None] * free[mine][..., None] * SUN_COLOUR
        light = light + SKY * (.75 + .25 * nk[..., 1:2]) + BOUNCE * np.clip(nk @ sky, 0, None)[..., None]
        for x, y, z, r in glows:        # the engines light what is around them
            to = np.array([x, y, z - 12]) - place[mine]
            far = np.linalg.norm(to, axis=-1, keepdims=True)
            light = light + np.array([.20, .45, 1.]) * (r / 43) ** 2 * 2600 * np.clip((nk * to).sum(-1, keepdims=True) / far, 0, None) / (far ** 2 + 500)
        rgb[mine] = sample(m["colour"], uv[mine]) * light + sample(m["glow"], uv[mine]) * [1.25, 1.05, .75]
    return rgb


def film_look(rgb):
    """Linear light to 0..255 with a shoulder."""
    rgb = np.maximum(rgb, 0)
    return 255 * np.clip((rgb * (1 + rgb / 2.6)) / (1 + rgb * .80), 0, 1) ** (1 / 1.75)


# ---- Actors: meshes for a shot ----------------------------------------------
class Actor:
    """A model in a shot: turned, and at a place per moment."""
    def __init__(self, model, turn, path):
        self.turn, self.path = np.asarray(turn, float), path
        self.model = Model(model.corners @ self.turn.T, model.uv, model.smooth @ self.turn.T, model.material, model.materials)
        self.glows = []

    def keep(self, which):
        m = self.model
        self.model = Model(m.corners[which], m.uv[which], m.smooth[which], m.material[which], m.materials)

    def close(self, reach):
        """Split edges at the corners of others that lie on them: rounded to pixels,
        those would leave cracks."""
        m = self.model
        points = np.unique(np.rint(m.corners.reshape(-1, 3) * 1000).astype(np.int64), axis=0) / 1000
        work, done = [(m.corners[t], m.uv[t], m.smooth[t], m.material[t]) for t in range(len(m.corners))], []
        while work:
            c, uv, n, k = work.pop()
            for e in range(3):
                a, b = c[e], c[(e + 1) % 3]
                length = np.linalg.norm(b - a)
                if length < 4 * reach:
                    continue
                along = (points - a) @ (b - a) / length
                off = np.linalg.norm(points - a - along[:, None] * (b - a) / length, axis=1)
                hit = np.flatnonzero((off < reach) & (along > 1.5 * reach) & (along < length - 1.5 * reach))
                if len(hit):
                    i = hit[np.abs(along[hit] - length / 2).argmin()]
                    f, o = along[i] / length, (e + 2) % 3
                    at = [points[i]] + [q[e] * (1 - f) + q[(e + 1) % 3] * f for q in (uv, n)]
                    for first, second in ((None, (e + 1) % 3), (e, None)):
                        work.append(tuple(np.stack([mid if first is None else q[first], mid if second is None else q[second], q[o]])
                                          for q, mid in zip((c, uv, n), at)) + (k,))
                    break
            else:
                if np.linalg.norm(np.cross(c[1] - c[0], c[2] - c[0])) > 1e-3:
                    done.append((c, uv, n, k))
        self.model = Model(*(np.array([d[j] for d in done]) for j in range(4)), m.materials)

    def split(self, which):
        """Halve the longest edge of these triangles, in all that share it."""
        m = self.model
        key = np.rint(m.corners * 100).astype(np.int64)
        length = np.linalg.norm(m.corners - np.roll(m.corners, -1, 1), axis=-1)
        name = lambda t, e: tuple(sorted((tuple(key[t, e]), tuple(key[t, (e + 1) % 3]))))
        cut = {name(t, length[t].argmax()) for t in which}
        parts = [[] for _ in range(4)]
        for t in range(len(m.corners)):
            for e in np.argsort(-length[t]):
                if name(t, e) in cut:
                    a, b, c = e, (e + 1) % 3, (e + 2) % 3
                    for source, out in zip((m.corners, m.uv, m.smooth), parts):
                        mid = (source[t, a] + source[t, b]) / 2
                        out += [[source[t, a], mid, source[t, c]], [mid, source[t, b], source[t, c]]]
                    parts[3] += [m.material[t]] * 2
                    break
            else:
                for source, out in zip((m.corners, m.uv, m.smooth), parts):
                    out.append(source[t])
                parts[3].append(m.material[t])
        self.model = Model(*(np.array(q) for q in parts), m.materials)

    def charts(self):
        """Number per triangle: neighbours in one plane with the same material."""
        m = self.model
        n, key = normals(m.corners), np.rint(m.corners * 100).astype(np.int64)
        up = np.arange(len(n))

        def root(k):
            while up[k] != k:
                up[k] = up[up[k]]
                k = up[k]
            return k
        edges = {}
        for t in range(len(n)):
            for e in range(3):
                edges.setdefault(tuple(sorted((tuple(key[t, e]), tuple(key[t, (e + 1) % 3])))), []).append(t)
        for who in edges.values():
            for a, b in zip(who, who[1:]):
                if n[a] @ n[b] > .9995 and m.material[a] == m.material[b]:
                    up[root(a)] = root(b)
        return np.array([root(t) for t in range(len(n))])


# ---- Shots ------------------------------------------------------------------
class Shot:
    """look, lens: of the camera; eye(t): where it is; star: direction and radius
    (degrees) of the Death Star; cast: (name, turn, path)."""
    def __init__(self, seconds, look, lens, eye, sun, star, cast, seed):
        self.seconds, self.camera, self.eye, self.sun = seconds, Camera(look, lens), eye, unit(sun)
        self.star, self.radius, self.cast, self.seed = unit(star), math.radians(radius_of(star)), cast, seed


def radius_of(star):
    return np.linalg.norm(star)         # a direction as long as the disc's radius in degrees


def towards(left, up, radius):
    """A Death Star there on the screen, that large."""
    return unit([left, up, 1]) * radius


def heading(yaw, pitch=0., roll=0.):
    """A ship's rotation: yaw to the left, nose up, left wing up; degrees."""
    a, b, c = (math.radians(v) for v in (yaw, pitch, roll))
    y = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
    x = np.array([[1, 0, 0], [0, math.cos(b), math.sin(b)], [0, -math.sin(b), math.cos(b)]])
    z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return y @ x @ z


def glide(start, turn, speed=SPEED):
    ahead = turn @ [0, 0, 1.]
    return lambda t: np.asarray(start, float) + ahead * speed * t


def shots():
    out = []
    still = lambda *p: lambda t: np.array(p, float)
    # Towards us and past, the Death Star behind.
    a = heading(214)
    out.append(Shot(9.6, [0, 0, 1], 1.0, still(0, 190, 0), [.36, .60, -.72],
                    towards(.17, .015, 12.4), [("destroyer", a, glide([75, 28, 1220], a))], 3))
    # From behind: engines, the Death Star ahead.
    b = heading(-14)
    out.append(Shot(8.4, [0, 0, 1], 1.0, still(0, 175, 0), [.70, .55, -.35],
                    towards(-.27, .035, 11.6), [("destroyer", b, glide([182, 92, 1370], b))], 7))
    # The bridge, from below; two fighters go ahead.
    c, d, e = heading(150), heading(-3, 4, 10), heading(-1, 5, 14)
    out.append(Shot(7.2, [0, .09, 1], 1.0, still(0, 120, 0), [.36, .60, -.72], towards(-.25, .11, 15),
                    [("destroyer", c, glide([400, 0, 330], c, 20)), ("tie", d, glide([-21, 113, 0], d, 30)),
                     ("tie", e, glide([-36, 124, -34], e, 33))], 11))
    return out


def death_star(space):
    """Its lit half as a picture, seen from the front, and what it covers."""
    p, uv, _, _ = read_obj(space / "planetfrontenddeathstarii_01_mesh.obj")
    colour = texture(space / "T_PlanetFrontendDeathStarII_01_C.png")
    size, r = 1600, np.abs(p[..., 1]).max()
    s = np.stack([-p[..., 2] / r * size / 2 * .995 + size / 2, -p[..., 1] / r * size / 2 * .995 + size / 2, 1 / (30 - p[..., 0])], -1)
    if normals(s)[:, 2].mean() > 0:
        s = s[:, ::-1]
        uv = uv[:, ::-1]
    own, _, wb, wc = raster(s, size, size)
    w = np.stack([1 - wb - wc, wb, wc], -1)[..., None]
    rgb = np.where(own[..., None] >= 0, sample(colour, (uv[own] * w).sum(-2)), 0)
    return rgb, own >= 0


def backdrop(shot, star):
    """Stars, a trace of a nebula and the Death Star, whose light comes from the
    upper left of its picture."""
    over = 3
    cam = shot.camera
    rays = cam.rays(over)
    h, w = rays.shape[:2]
    rng = np.random.default_rng(shot.seed)
    rgb = np.zeros((h, w, 3))
    for k in range(7):                      # clouds: a few wide waves
        d = unit(rng.normal(size=3))
        f = rng.uniform(1.5, 6)
        rgb += (.5 + .5 * np.sin(f * (rays @ d) + rng.uniform(0, 6.3) + 1.3 * np.sin(2.1 * f * (rays @ unit(rng.normal(size=3))))))[..., None] ** 3 \
            * rng.uniform(.4, 1, 3) * [.0035, .0045, .0085]
    small = rgb.reshape(HEIGHT, over, WIDTH, over, 3).mean((1, 3))
    for _ in range(760):
        x, y, m = rng.integers(0, WIDTH), rng.integers(0, HEIGHT), rng.uniform(0, 1) ** 9
        tint = np.array([1, 1, 1]) + rng.normal(0, .16) * np.array([1, 0, -1])
        small[y, x] += (.05 + 1.1 * m) * tint
        if m > .5:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if 0 <= x + dx < WIDTH and 0 <= y + dy < HEIGHT:
                    small[y + dy, x + dx] += .16 * m * tint
    picture, solid = star
    size = len(picture)
    right = unit(np.cross(shot.star, [0, 1, 0]))
    down = np.cross(shot.star, right)
    depth = rays @ shot.star
    x, y = rays @ right / depth / math.tan(shot.radius), rays @ down / depth / math.tan(shot.radius)
    r = np.hypot(x, y)
    inside = (r < 1) & (depth > 0)
    ix, iy = ((np.clip(v, -1, 1) * .5 + .5) * (size - 1) for v in (x, y))
    disc = picture[iy.astype(int), ix.astype(int)] ** 1.9 * 1.55
    hidden = inside & solid[iy.astype(int), ix.astype(int)]
    hidden |= r < .995                      # its night side and gaps hide the stars, too
    mean = lambda v: v.reshape(HEIGHT, over, WIDTH, over, -1).mean((1, 3))
    cover = mean(hidden[..., None].astype(float))
    small = small * (1 - cover) + mean(np.where(hidden[..., None], disc, 0))
    halo = np.exp(-np.clip(r - 1, 0, None) / .035) * np.clip(-(x * .75 + y * .65), 0, 1) * (r >= .995) * (depth > 0)
    small += mean(halo[..., None]) * [.020, .030, .050]
    rgb = film_look(small)
    x, y = np.meshgrid(np.linspace(-1, 1, WIDTH), np.linspace(-1, 1, HEIGHT))
    rgb *= (1 - .22 * np.clip(x * x * .8 + y * y * .5 - .3, 0, 1))[..., None]
    return dither565(rgb)


# ---- Making a shot's meshes --------------------------------------------------
def together(actors, shot, t):
    """All triangles on the screen at a time, and where each actor's begin."""
    eye = shot.eye(t)
    parts = [shot.camera.screen(a.model.corners + a.path(t) - eye) for a in actors]
    starts = np.cumsum([0] + [len(p) for p in parts])
    return np.concatenate(parts), starts


def as_drawn(corners):
    """What the DSP makes of them: buckets of mean depth, the nearest first."""
    z = np.where(corners[..., 2] > 0, 1 / np.maximum(corners[..., 2], 1e-9), 1e9)
    key = np.floor(z.sum(1) * UNITS / BUCKET)
    return raster(corners, WIDTH, HEIGHT, np.argsort(key, kind="stable"))[0]


def prune(actors, shot, times):
    """Drop what no picture shows."""
    seen = None
    for t in times:
        corners, starts = together(actors, shot, t)
        own = raster(corners, WIDTH, HEIGHT)[0]
        seen = np.zeros(len(corners), bool) if seen is None else seen
        seen[np.unique(own[own >= 0])] = True
    for a, first, last in zip(actors, starts, starts[1:]):
        a.keep(seen[first:last])


def refine(actors, shot, times, most, limit=240):
    """Split triangles that are too long for a texture and those that the DSP would
    draw in the wrong order."""
    for step in range(24):
        bad, wrong = {}, 0
        for t in times:
            corners, starts = together(actors, shot, t)
            size = np.ptp(corners[..., :2], axis=1).max(1)
            for k in np.flatnonzero(size > limit):
                bad[k] = bad.get(k, 0) + 1e6
            right, drawn = raster(corners, WIDTH, HEIGHT), as_drawn(corners)
            off = (right[0] != drawn) & (right[0] >= 0)
            a, b = right[0][off], drawn[off]
            # neighbours in one plane may take each other's pixels at the seam
            n = normals(np.concatenate([q.model.corners for q in actors]))
            keep = (n[a] * n[b]).sum(1) < .999
            wrong = max(wrong, int(keep.sum()))
            length = np.ptp(1 / np.maximum(corners[..., 2], 1e-9), axis=1)
            for x, y in zip(a[keep], b[keep]):
                k = x if length[x] > length[y] else y
                bad[k] = bad.get(k, 0) + 1
        total = sum(len(a.model.corners) for a in actors)
        worst = [k for k, v in sorted(bad.items(), key=lambda e: -e[1]) if v >= 6 * len(times) ** .5 or v >= 1e6]
        long = [k for k in worst if bad[k] >= 1e6]
        worst = long + [k for k in worst if k not in long][:max(4, min(40, len(worst) // 2))]
        if not worst or total > most and not long:
            return wrong
        for a, first, last in zip(actors, starts, starts[1:]):
            mine = [k - first for k in worst if first <= k < last]
            if mine:
                a.split(mine)
                a.close(.05)
    return wrong


def paint(actor, shot, times):
    """The object's vertices, its triangles with their texels, and the pages of
    those: the faces' pictures."""
    m, cam = actor.model, shot.camera
    places = [cam.screen(m.corners + actor.path(t) - shot.eye(t)) for t in times]
    area = np.array([np.where((p[..., 2] > 0).all(1), -((p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1])
                                                      - (p[:, 2, 0] - p[:, 0, 0]) * (p[:, 1, 1] - p[:, 0, 1])), -1) for p in places])
    inside = np.array([((p[..., 0].max(1) > 0) & (p[..., 0].min(1) < WIDTH) & (p[..., 1].max(1) > 0) & (p[..., 1].min(1) < HEIGHT)) for p in places])
    chart = actor.charts()
    shadows = Shadows(m.corners, shot.sun)
    words, index = np.unique(np.rint(m.corners.reshape(-1, 3) * actor.scale).astype(int), axis=0, return_inverse=True)
    index = index.reshape(-1, 3)
    triangles, pages = [], []
    for c in np.unique(chart):
        who = np.flatnonzero(chart == c)
        ok = (area[:, who] > 0).all(1)
        score = np.where(ok, (area[:, who] * (.02 + inside[:, who])).sum(1), -1)
        best = int(score.argmax())
        p = places[best][who]
        lo = np.floor(p[..., :2].min((0, 1))) - 4
        size = np.ceil(p[..., :2].max((0, 1)) + 4 - lo).astype(int)
        s = (p - [*lo, 0]) * [OVER, OVER, 1]
        own, _, wb, wc = raster(s, size[0] * OVER, size[1] * OVER)
        rgb = np.zeros((size[1] * OVER, size[0] * OVER, 3))
        on = own >= 0
        if not on.any():                # thinner than a sample: its middle
            rgb[:] = shade(m, who[:1], np.array([1 / 3]), np.array([1 / 3]), shot.sun, shadows, shot.star, actor.glows)
            on[:] = True
        else:
            rgb[on] = shade(m, who[own[on]], wb[on], wc[on], shot.sun, shadows, shot.star, actor.glows)
        cells = lambda v: v.reshape(size[1], OVER, size[0], OVER, -1).sum((1, 3))
        weight = cells(on.astype(float))[..., 0]
        rgb = cells(rgb * on[..., None]) / np.maximum(weight, 1)[..., None]
        for _ in range(6):              # beyond the edge the nearest colour goes on
            empty = weight == 0
            if not empty.any():
                break
            total, count = np.zeros_like(rgb), np.zeros(weight.shape)
            for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                near = np.roll(~empty, (dy, dx), (0, 1))
                total += np.where(near[..., None], np.roll(rgb, (dy, dx), (0, 1)), 0)
                count += near
            fill = empty & (count > 0)
            rgb[fill], weight[fill] = total[fill] / count[fill][:, None], 1
        for t, q in zip(who, p):
            uv = [(int(np.clip(x - lo[0], 0, size[0] - 1)), int(np.clip(y - lo[1], 0, size[1] - 1))) for x, y, _ in q]
            triangles.append((index[t][::-1], uv[::-1], len(pages)))
        pages.append(rgb565(film_look(rgb)))
    return words, triangles, pages


def prepare(job):
    """A shot's meshes and its backdrop: takes a while, so all at once."""
    space, rate, number = job
    shot = shots()[number]
    library = dict(destroyer=star_destroyer(space), tie=tie_fighter(space))
    times = [i / rate for i in range(round(shot.seconds * rate))]
    actors = []
    for name, turn, path in shot.cast:
        a = Actor(library[name], turn, path)
        a.scale = 31000 / np.abs(a.model.corners).max()
        if name == "destroyer":
            a.glows = [(*(a.turn @ e[:3]), e[3]) for e in ENGINES]
        actors.append(a)
    prune(actors, shot, times[::3] + times[-1:])
    seen = [len(a.model.corners) for a in actors]
    for a in actors:
        if a.glows:
            a.close(.3)
    wrong = refine(actors, shot, times[::max(1, len(times) // 6)] + times[-1:], 1500)
    prune(actors, shot, times[::2] + times[-1:])
    objects = []
    for a in actors:
        a.close(.05)
        objects.append(paint(a, shot, times))
    print("shot %d: %s triangles in sight, %s after splitting, at most %d pixels in the wrong order" % (
        number, seen, [len(a.model.corners) for a in actors], wrong), flush=True)
    return [a.scale for a in actors], objects, backdrop(shot, death_star(space))


def main(models, out, rate=8.3333333):
    scene = Scene(WIDTH, HEIGHT, rate)
    scene.nested = True
    film = shots()
    with Pool(len(film)) as pool:
        ready = pool.map(prepare, [(Path(models) / "space", rate, n) for n in range(len(film))])
    for number, (shot, (scales, objects, plate)) in enumerate(zip(film, ready)):
        if number:
            scene.new_set()
        for words, triangles, pages in objects:
            base = scene.add_object(words)
            for corners, uv, page in triangles:
                scene.add_triangle(base + corners, uv, None, len(scene.pages) + page)
            for page in pages:
                scene.add_lit(page)
        cam = shot.camera
        for t in [i / rate for i in range(round(shot.seconds * rate))]:
            matrices = [scene.matrix(cam.turn * UNITS / scale, cam.turn @ (path(t) - shot.eye(t)) * UNITS, cam.fx, cam.fy)
                        for (_, _, path), scale in zip(shot.cast, scales)]
            scene.add_frame(matrices, None, (number, plate))
    scene.write(out)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2], *map(float, sys.argv[3:]))
