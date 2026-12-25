#!/usr/bin/env python3
"""Two AT-ATs in a snowstorm as a film for the scene mode of TREX/ps1.

  make_hoth_film.py MODEL_DIR OUT_DIR SAMPLES_PER_SECOND [HEIGHT]

MODEL_DIR is the export of three-patrol/whiteout/falcon.py's scene at that rate
(OPTIMIZATION.md 1.6).  This adds what makes a film of it: a wide shot and a
long-lens one from the same place, so that what the export left out as never
visible stays invisible; a letterbox; the backdrop drawn anew for each lens
from the plate; soft shadows cast by the light that shades the walkers; snow.
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_scene_demo import EXPORT_PAGES, Export, Scene, dither565, fail, rgb565  # noqa: E402

PLATE = Path(__file__).resolve().parents[1] / "TREX/textures/atat_glacier.png"
UNITS = 220                     # per metre
PITCH, EYE = .137, 2.65         # the scene's camera looks up, at a man's height
LIGHT = np.array([-.9, .24, .63]) / np.linalg.norm([-.9, .24, .63])    # to the light; x right, y ahead, z up
PLATE_HORIZON = 748
WALK = 16                       # seconds in the export
# name, first and last second of the walk, zoom, aim: columns and rows of the
# wide 256x224 picture that move to the middle
SHOTS = (("wide", 0, 11.2, 1, (128, 107)), ("far", 11.2, 16, 1.95, (66, 131)))
SOLO_SHOTS = (("wide", 0, 10.8, 1, (128, 112)), ("feet", 10.8, 16, 1.5, (166, 165)))

# Scene.fit: triangles a shot keeps of what is in view, how many may come of halving long
# ones, and the pixels a picture from which on a view into the hull and a wrong order are
# mended, by the picture's width
MOST = {256: 1050, 640: 760}
EXTRA, INSIDE, WRONG = {256: 100, 640: 60}, {256: .2, 640: .5}, {256: 5, 640: 15}


class Shot:
    def __init__(self, export, width, height, zoom, aim):
        self.w, self.h = width, height
        self.fx, self.fy = export.focal_x * zoom, export.focal_y * zoom
        s = width / 256                     # the wide picture's measure
        full = 224 if width == 256 else 400
        yaw = math.atan((aim[0] - 128) * s / export.focal_x)
        pitch = math.atan((aim[1] - 112) * full / 224 / export.focal_y)
        cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
        # view of the wide camera (x right, y down, z ahead) to this one's
        self.turn = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]) @ np.array([[cy, 0, -sy], [0, 1, 0], [sy, 0, cy]])
        self.rotation, self.move = self.turn @ export.rotation, self.turn @ export.move
        # world (x right, y ahead, z up) to the wide camera's view
        ca, sa = math.cos(PITCH), math.sin(PITCH)
        self.world = self.turn @ np.array([[1, 0, 0], [0, sa, -ca], [0, ca, sa]])

    def rays(self, over):
        """World directions of the pixels, over*over per pixel."""
        x = ((np.arange(self.w * over) + .5) / over - self.w / 2) / self.fx
        y = ((np.arange(self.h * over) + .5) / over - self.h / 2) / self.fy
        x, y = np.meshgrid(x, y)
        return np.stack([x, y, np.ones_like(x)], -1) @ self.world

    def project(self, world):
        """World points, metres, to columns, rows, distance."""
        v = (world - [0, 0, EYE]) @ self.world.T
        return v[..., 0] / v[..., 2] * self.fx + self.w / 2, v[..., 1] / v[..., 2] * self.fy + self.h / 2, v[..., 2]


def backdrop(shot, export):
    """The plate behind the wide camera's picture, graded as in falcon.py, with
    its sky pulled down a little so that the sun stays under the letterbox."""
    over = 3
    plate = np.asarray(Image.open(PLATE).convert("RGB"), float)
    rays = shot.rays(over)
    # where the wide 256x224 picture has this direction
    ca, sa = math.cos(PITCH), math.sin(PITCH)
    depth = rays[..., 1] * ca + rays[..., 2] * sa
    col = rays[..., 0] / depth * 298 + 128
    row = (rays[..., 1] * sa - rays[..., 2] * ca) / depth * 352 + 112
    horizon, top = 112 + 352 * math.tan(PITCH), 12
    py = np.where(row < horizon, (row - top) / (horizon - top) * PLATE_HORIZON,
                  PLATE_HORIZON + (row - horizon) / (224 - horizon) * (plate.shape[0] - PLATE_HORIZON))
    px = np.clip(col / 256 * plate.shape[1], 0, plate.shape[1] - 1.001)
    py = np.clip(py, 0, plate.shape[0] - 1.001)
    ix, iy = px.astype(int), py.astype(int)
    ax, ay = (px - ix)[..., None], (py - iy)[..., None]
    rgb = (plate[iy, ix] * (1 - ax) + plate[iy, ix + 1] * ax) * (1 - ay) \
        + (plate[iy + 1, ix] * (1 - ax) + plate[iy + 1, ix + 1] * ax) * ay
    small = lambda a: a.reshape(shot.h, over, shot.w, over, -1).mean((1, 3))
    rgb, col, row = small(rgb), small(col)[..., 0], small(row)[..., 0]
    luma = rgb @ [.21, .72, .07]
    rgb = .62 * rgb + .38 * luma[..., None]
    sky = (row < horizon)[..., None]
    sun = np.exp(-((col - 18) ** 2 + ((row - 34) * 1.18) ** 2) / 1500)[..., None]
    rgb += np.where(sky, sun * [34, 20, 0] + [-6, -4, 0], [-9, 0, 5])
    rgb *= np.where(sky, 1, np.interp(row, [horizon, horizon + 20, 224], [1, .80, .66])[..., None])
    # contrast around the middle, cool shadows, and darker corners
    rgb = 128 + (rgb - 128) * 1.14
    rgb += np.clip((110 - luma) / 110, 0, 1)[..., None] * [-10, -2, 6]
    x, y = np.meshgrid(np.linspace(-1, 1, shot.w), np.linspace(-1, 1, shot.h))
    rgb *= (1 - .17 * np.clip(x * x * .8 + y * y * .5 - .25, 0, 1))[..., None]
    rgb += np.random.default_rng(42).normal(0, 1.6, (shot.h, shot.w, 1))
    return dither565(rgb)


def darkness(shot, export, sample, walkers):
    """0..1 per pixel: what the walkers take from the ground's light."""
    ox, oy = 2, 6
    view = export.poses[sample] @ export.rotation.T + export.move
    wide = np.array([[1, 0, 0], [0, math.sin(PITCH), -math.cos(PITCH)], [0, math.cos(PITCH), math.sin(PITCH)]])
    world = view / UNITS @ wide + [0, 0, EYE]
    high = world[:, 2:]
    flat = world - LIGHT * (high / LIGHT[2])                 # along the light
    image = Image.new("L", (shot.w * ox, shot.h * oy))
    pen = ImageDraw.Draw(image)
    x, y, z = shot.project(flat)
    for t in export.solid:
        if z[t].min() > 1:
            pen.polygon([(x[k] * ox, y[k] * oy) for k in t], fill=255)
    cast = np.asarray(image.resize((shot.w, shot.h), Image.Resampling.BOX).filter(ImageFilter.GaussianBlur(.7 * shot.w / 256)),
                      float) / 255
    # and the sky they hide: a wide soft patch, darker close to the feet
    rays = shot.rays(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        far = np.where(rays[..., 2] < -1e-4, -EYE / rays[..., 2], np.nan)
    gx, gy = rays[..., 0] * far, rays[..., 1] * far
    hidden = np.zeros(gx.shape)
    for part in walkers:
        w = world[part]
        w = w[w[:, 1] > 0]                  # what a shot leaves out is behind the camera
        if not len(w):
            continue
        low = w[w[:, 2] < 2.2]
        mid = (w.min(0) + w.max(0)) / 2
        hidden = np.maximum(hidden, .42 * np.exp(-((gx - mid[0]) / 6.5) ** 2 - ((gy - mid[1]) / 8.5) ** 2))
        for foot in range(4):               # the export keeps the legs apart by their place
            sel = low[((low[:, 0] > mid[0]) == bool(foot & 1)) & ((low[:, 1] > mid[1]) == bool(foot & 2))]
            if len(sel):
                f, up = (sel.min(0) + sel.max(0)) / 2, max(0, sel[:, 2].min())
                hidden = np.maximum(hidden, .8 / (1 + up) * np.exp(-((gx - f[0]) ** 2 + (gy - f[1]) ** 2) / 7))
    return np.nan_to_num(np.maximum(cast * .85, hidden))


# Two steps per darkness, each taking 1/2^shift from some of the colours: red
# loses most, as the sky still lights the shadows.
def mask(shift, channels="rgb"):
    one = sum((field >> shift) & field for name, field in (("r", 0xF800), ("g", 0x07E0), ("b", 0x001F)) if name in channels)
    return shift, one << 16 | one


DARK = [(*mask(4), *mask(3, "r")), (*mask(3), *mask(3, "r")), (*mask(2), *mask(3, "r")), (*mask(2), *mask(2, "r"))]
STEPS = (.12, .30, .50, .72)


def shadow_levels(dark):
    """0..4 per pair of pixels"""
    pairs = np.maximum(dark[:, ::2], dark[:, 1::2])
    return sum((pairs > s).astype(int) for s in STEPS)


class Snow:
    """Flakes that cross the picture against the walkers' march, slow and faint
    ones far away, streaks close by, and drift along the ground.  All come back
    to where they were at the end of the loop."""
    def __init__(self, shot, frames, zoom, seed, horizon):
        rng, s, self.shot = np.random.default_rng(seed), shot.w / 256, shot
        self.kinds = []
        for count, speed, fall, length, colour in (
                (46, 34, 13, 1, (206, 217, 226)), (26, 78, 26, 2, (226, 234, 240)), (9, 170, 46, 5, (243, 247, 250))):
            count = round(count * s ** .5)
            wide, high = shot.w * 1.25, shot.h * 1.2
            self.kinds.append(dict(x=rng.uniform(0, wide, count), y=rng.uniform(0, high, count), wide=wide, high=high,
                                   vx=np.maximum(1, np.rint(speed * s * zoom ** .5 * rng.uniform(.8, 1.25, count) * frames / wide)) * wide / frames,
                                   vy=np.rint(fall * s * zoom ** .5 * rng.uniform(.6, 1.4, count) * frames / high) * high / frames,
                                   length=max(1, round(length * s)), colour=colour, wave=rng.uniform(0, 6.28, count)))
        count = round(34 * s ** .5)
        low = min(shot.h * 1., horizon + 1)
        self.kinds.append(dict(x=rng.uniform(0, shot.w * 1.3, count),
                               y=low + (shot.h - low) * rng.uniform(0, 1, count) ** 1.7, wide=shot.w * 1.3, high=1e9,
                               vx=np.rint(rng.uniform(120, 230, count) * s * zoom ** .5 * frames / (shot.w * 1.3)) * shot.w * 1.3 / frames,
                               vy=0, length=max(2, round(4 * s)), colour=(180, 197, 211), wave=rng.uniform(0, 6.28, count)))
        self.frames = frames

    def points(self, n):
        out = []
        for k in self.kinds:
            t = n * 1.
            x = (k["x"] + k["vx"] * t) % k["wide"] - k["wide"] * .1
            y = (k["y"] + k["vy"] * t) % k["high"] - (0 if k["high"] > 1e8 else k["high"] * .08)
            y = y + 1.3 * np.sin(k["wave"] + 6.283 * 7 * n / self.frames)
            word = int(rgb565(k["colour"]))
            slope = np.broadcast_to(k["vy"] / k["vx"], x.shape)
            for x0, y0, m in zip(x, y, slope):
                out += [(int(y0 - i * m), int(x0 - i), word) for i in range(k["length"])]
        return [p for p in out if 0 <= p[0] < self.shot.h and 0 <= p[1] < self.shot.w]


def clothe(export, size=20):
    """The collar and the gun barrels come in plain grey: give them a patch of
    a leg's steel, the one that is nearest to their colour but not flat."""
    page = min(export.tims)
    index = np.frombuffer(export.tims[page], np.uint8, 65536, 544).reshape(256, 256)
    colours = np.frombuffer(export.tims[page], "<u2", 256, 20).astype(int)
    rgb = np.stack([(colours >> s & 31) * 255 / 31 for s in (0, 5, 10)], -1)[index]
    best = {}
    for t in export.triangles:
        if t["page"] is None:
            if t["colour"] not in best:
                scores = []
                for v in range(0, 256 - size, 4):
                    for u in range(0, 256 - size, 4):
                        patch = rgb[v:v + size, u:u + size]
                        spread = patch.std((0, 1)).mean()
                        if spread > 7:
                            scores.append((np.abs(patch.mean((0, 1)) - t["colour"]).sum() + spread, u, v))
                best[t["colour"]] = min(scores)[1:]
            u, v = best[t["colour"]]
            t.update(page=page, uv=[(u, v), (u + size - 1, v), (u, v + size - 1)])


def main(model, out, rate, height=None):
    export = Export(model)
    clothe(export)
    # The exported scene's own pictures in full colour.  At 640 columns a texel
    # of the legs would cover 3 x 3 pixels: take all there are.
    names = [n for n in ("Legs0", "Armour00", "Armour01", "Armour20", "Armour21", "Legs1", "Armour10", "Armour11")
             if (Path(model).parent / (n + ".png")).exists()]
    for page, name in zip(sorted(export.tims, key=EXPORT_PAGES.index), names):
        export.finer(page, Path(model).parent / (name + ".png"), 512 if export.focal_x > 400 and name == "Legs0" else 256)
    width = 256 if export.focal_x < 400 else 640
    height = height or (176 if width == 256 else 312)
    scene = Scene(width, height, rate)
    scene.masks = DARK
    export.add_to(scene, (.94, 1.02, 1.0))      # steel rather than violet
    # the walkers' own parts, for the shadows: bolts cast none
    beams = {i for i, t in enumerate(export.triangles) if t["page"] is not None and min(v for _, v in t["uv"]) < 8
             and max(v for _, v in t["uv"]) < 9}
    export.solid = [np.array(t["vertices"]) for i, t in enumerate(export.triangles) if i not in beams]
    used = np.unique(np.concatenate(export.solid))
    x = (export.poses[0] @ export.rotation.T + export.move)[used]
    split = x[:, 2] > 85 * UNITS
    walkers = [used[~split]] + ([used[split]] if split.any() else [])
    film, parts = [], []
    samples = len(export.poses)
    if len(walkers) > 1:
        cut = round(SHOTS[1][1] * rate)
        if np.abs(export.poses[cut] - export.poses[cut - 1]).max() < 20 * UNITS:
            fail("the finer walker has to take the far one's place at the cut: WHITEOUT_SWAP=%g" % SHOTS[1][1])
    for name, start, stop, zoom, aim in SHOTS if len(walkers) > 1 else SOLO_SHOTS:
        film.append((name, zoom, aim, range(round(start * rate), min(samples, round(stop * rate)))))
    for name, zoom, aim, span in film:
        shot = Shot(export, width, height, zoom, aim)
        plate = backdrop(shot, export)
        horizon = shot.project(np.array([[0, 1e5, EYE]]))[1][0]
        snow = Snow(shot, len(span), zoom, len(name), horizon)
        parts.append([len(scene.frames) + i for i in range(len(span))])
        for i, n in enumerate(span):
            scene.add_frame(*export.pose(scene, n, shot.rotation, shot.move, shot.fx, shot.fy), (name, plate),
                            shadow_levels(darkness(shot, export, n, walkers)), front=snow.points(i))
    scene.fit(parts, MOST[width], EXTRA[width], inside=INSIDE[width], wrong=WRONG[width])
    scene.write(out)


if __name__ == "__main__":
    if len(sys.argv) not in (4, 5):
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]), *map(int, sys.argv[4:]))
