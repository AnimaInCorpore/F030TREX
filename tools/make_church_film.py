#!/usr/bin/env python3
"""Sunfall Minster: a slow flight through a church, a film for the scene mode of TREX/ps1
(OPTIMIZATION.md 1.6): 256 x 176, every pixel from a polygon, for 14 MB.  With --hires it is
640 x 216, 2.75 : 1 on the screen, and takes a five minute way that also leads behind the pillars.

  make_church_film.py [--hires] OUT_DIR PICTURES_PER_SECOND [PNG]

With PNG it only draws a sheet of pictures, rightly sorted and with true perspective.

The church, its glass and its light are made here, no game data.  World: metres, x east,
y north to the altar, z up.  All light is painted into the textures (bake_light.py): the
sun, whose rays are followed back through the coloured glass, the sky's light in the windows
and candles, with their shadows, and what all surfaces throw at each other, over and over
until nothing more comes (radiosity).  There is one sun, SUN, for all windows.
Dust floats in its beams: points, which take the glass's colour and are hidden by what is
before them.

The flight is cut into stretches.  Each has a set of triangles of its own: what it shows, as
fine as it is seen there (see make_keep_film.py, whose rules for tiles are the same).
What is flat, or never seen from the side, is painted on the wall behind it, and so are the
light and the shadow the real thing gives (Facet.use, pasted()); what the eye passes or sees
against something farther stays a mesh.

A piece of the church has one picture for all stretches that show it, or a few of half the
size for where it is far.  How fine it is comes from the flight: the most pixels a metre gets
on the screen, along the picture's two sides on their own, less where memory is short (ROOM),
and there first where the fewest pixels would notice (fitting()).
"""
import hashlib
import inspect
import math
import os
import sys
import tempfile
import time
from multiprocessing import Pool
from pathlib import Path

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):       # or numpy takes 4 GB in every process
    os.environ.setdefault(name, "1")
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bake_light as bake  # noqa: E402
import make_keep_film as keep  # noqa: E402
from make_keep_film import TRIANGLES, UNITS, draw, taken, unit, waves  # noqa: E402
from make_scene_demo import Scene, dither565, rgb565  # noqa: E402

HIRES = "--hires" in sys.argv                   # 640 x 216, interlaced, and the long flight
WIDTH, HEIGHT, FX, FY = (640, 216, 380, 351) if HIRES else (keep.WIDTH, 176, keep.FX, keep.FY)
keep.WIDTH, keep.HEIGHT, keep.FX, keep.FY = WIDTH, HEIGHT, FX, FY
if HIRES:
    keep.RIGHT, keep.LEFT = 697, 1335
SECONDS, STRETCHES, WORKERS = (300., 41, 20) if HIRES else (46., 14, 20)
BEND, MARGIN = 8. if HIRES else 5., 2
MOST = (190, 170) if HIRES else (120, 100)      # texels a metre at most: of all, of glass
GRAIN = 170 if HIRES else 100                   # of the windows' pictures
WORTH = 3.                                      # a pixel of glass counts as much as this many others
PASTED = True                                   # windows are painted on one wall with the stone around them
FLAT = not HIRES                                # so are ribs and the choir's shafts, which few pixels show
ROOM = 7.6e6 if HIRES else 9.9e6                # bytes for all texels, which are as fine as fits
# What a picture costs, ms: a span and a triangle that show; a row and a pixel of all the DSP
# tries, hidden ones too (at 256 columns they made no difference); the picture; and spare blanks
PER_SPAN, PER_TRIANGLE, PER_ROW, PER_PIXEL, PER_PICTURE = (.0010, 0., .00285, .000118, 265.) if HIRES else (.0063, .0170, 0., 0., 92.5)
SPARE = .50 if HIRES else .30
UP = np.array([0, 0, 1.])
SUN = unit([.55, .60, .62])                    # to it: beside the choir, on the right, 37 degrees up
SPRING, APEX, LEDGE, UPPER, CROWN = 5.2, 7.5, 8.6, 10.6, 15.2
BAYS, BAY, WEST, EAST, SIDE, AISLE = 5, 5., -14., 11., 5., 8.6
LAYER = {"aisle": 1.05, "wall": 1., "relief": .925, "thing": .87, "flame0": .855, "flame1": .855}


def linear(c):
    return (np.asarray(c, float) / 255) ** 2.2


# ---- Pictures --------------------------------------------------------------------
def noise(h, w, seed, power=.8, low=1, high=14, period=240):
    """About 0 +- 1; repeats after so many texels"""
    return np.tile(waves(seed, low, high, power, period), (h // period + 1, w // period + 1))[:h, :w]


GLASS = np.array([(255, 200, 84), (252, 164, 34), (246, 122, 20), (232, 78, 18), (200, 28, 24), (148, 16, 40),
                  (98, 34, 134), (38, 44, 160), (22, 78, 190), (24, 122, 196), (14, 146, 150), (60, 176, 160)], float)


def shards(u, z, size, seed):
    """Irregular pieces of glass: a random number for each, and metres to its edge"""
    rng = np.random.default_rng(seed)
    n = 64
    dx, dy, value = rng.uniform(.04, .96, (n, n)), rng.uniform(.04, .96, (n, n)), rng.uniform(0, 1, (n, n, 3))
    x, y = u / size * 1.12 + 20, z / size * .88 + 20
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    d, who = np.full((9,) + u.shape, 9.), np.zeros((9, 2) + u.shape, int)
    for k in range(9):
        a, b = (i + k % 3 - 1) % n, (j + k // 3 - 1) % n
        d[k] = np.hypot(i + k % 3 - 1 + dx[b, a] - x, j + k // 3 - 1 + dy[b, a] - y)
        who[k] = b, a
    order = np.argsort(d, 0)[:2]
    one, two = np.take_along_axis(d, order, 0)
    b, a = (np.take_along_axis(who[:, k], order[:1], 0)[0] for k in (0, 1))
    return value[b, a], (two - one) / 2 * size, (dx[b, a] - .5, dy[b, a] - .5)


def coloured(warm, value, edge, u, z, slope):
    """Shards from gold and red to blue and teal: warm is the share of the first"""
    hot = value[..., 0] < warm
    pick = np.where(hot, value[..., 1] ** 1.1 * 6 * (1.25 - .45 * np.clip(warm, 0, 1)), 6 + value[..., 1] * 6)
    rgb = GLASS[np.clip(pick, 0, 11).astype(int)]
    shade = .66 + .36 * value[..., 2] + .9 * ((u * slope[0] + z * slope[1]) % .2 - .1) + np.clip(edge, 0, .07) * 2.2
    return rgb * shade[..., None]


def glass(wide, high, theme, seed, res=GRAIN):
    """A pointed window: two lights under a round one, of shards that are warm where the
    theme says so.  wide, high: metres"""
    w, h = round(wide * res), round(high * res)
    y, x = np.mgrid[:h, :w]
    u, z = (x + .5) / res - wide / 2, high - (y + .5) / res
    arch = lambda u, half, top: np.where(z < top, np.abs(u) / half, np.hypot(np.abs(u) + half * .9, (z - top) * 1.21) / (half * 1.9))
    half = wide / 2 - .15
    top = high - .2 - half * 1.5                # where the arch begins
    r = np.where(z < .16, 2, arch(u, half, top))
    value, edge, slope = shards(u, z, .27, seed)
    first, last = THEMES[theme]
    t = np.clip(z / high, 0, 1)
    warm = last + (first - last) * t ** .8 + .12 * noise(h, w, seed + 3, .9, 1, 4, round(1.4 * res))
    rgb = coloured(warm, value, edge, u, z, slope)
    # stone bars: a mullion, rungs, two small arches and a ring above them
    small = half / 2
    spring = top - .15
    sub = arch(np.abs(u) - small, small, spring)
    ring = np.hypot(u, z - spring - small * 2.45) / (small * .72)
    bars = (np.abs(u) < .032) & (z < spring + small * 1.2)
    bars |= (np.abs(sub - 1) * small < .036) & (z > spring)
    bars |= np.abs(ring - 1) * small < .045
    rungs = max(2, round(spring / 1.25))
    bars |= (np.abs((z - .16) / (spring - .16) * rungs % 1 - .5) > .5 - .020 * rungs / spring) & (z < spring + .05)
    lead = (edge < .011) | (np.abs(r - .93) < .012)
    rgb[lead] *= .10
    more = np.ones((h, w))
    if theme == "sun":                          # in the ring, and its rays all over the window's head
        d, a = np.hypot(u, z - spring - small * 2.45), np.arctan2(z - spring - small * 2.45, u)
        ray = np.maximum(np.cos(a * 8), 0) ** 6 + .6 * np.maximum(np.cos(a * 8 + math.pi), 0) ** 10
        shine = np.exp(-(d / .20) ** 2) * 8 + ray * np.exp(-d / .60) * 4.5 + np.exp(-d / .9) * .9
        mix = np.clip(shine * .42, 0, 1)[..., None]
        rgb, more = rgb * (1 - mix) + np.array([255, 226, 132.]) * mix, 1 + shine
        bars &= d > .30
    stone = np.array([206, 194, 176.]) * (.90 + .07 * noise(h, w, seed + 9, period=round(1.4 * res)))[..., None]
    stone[bars & (r < 1)] = [74, 64, 60]
    return glazed(rgb, stone, (r < 1) & ~bars, res, more, bars & (r < 1))


def glazed(rgb, stone, open_, res, more=1., bars=False):
    """Albedo of a window's picture, the light its glass gives, with a glow around it, and
    what it lets through; the last two are linear"""
    through = np.where(open_[..., None], linear(np.clip(rgb, 0, 255)), 0)
    light = through * np.broadcast_to(more, open_.shape)[..., None]
    glow = lambda metres: bake.blurred(light, metres * res)
    near = np.where((open_ | bars)[..., None], 0, glow(.05) * 1.3 + glow(.16) * .8)     # on the stone beside it
    through = [bake.blurred(through, metres * res) for metres in (.019, .038, .075)]    # the farther the light falls
    return [np.where(open_[..., None], 4., stone), light + glow(.03) * .10 + glow(.12) * .10 + near * .3, *through]


def once(draw_it, *how):
    """A window's pictures take seconds: they are kept in a file, which all processes read"""
    text = "".join(map(inspect.getsource, (rose, glass, shards, coloured, glazed, noise, waves, bake.blurred))) + repr((draw_it.__name__, how, GRAIN, THEMES, GLASS.tolist()))
    name = Path(tempfile.gettempdir()) / "f030trex_windows" / (hashlib.sha1(text.encode()).hexdigest() + ".npy")
    if not name.exists():
        name.parent.mkdir(exist_ok=True)
        part = name.with_suffix(".%d.npy" % os.getpid())
        np.save(part, np.array(draw_it(*how), np.float32))
        try:
            part.replace(name)
        except OSError:                         # another process was faster and reads it already
            part.unlink()
    for _ in range(50):
        try:
            return np.load(name, mmap_mode="r")
        except PermissionError:                 # Windows: it is just being put in its place
            time.sleep(.1)
    raise SystemExit("cannot read " + str(name))




THEMES = {                                      # how many shards are warm: in the head, at the foot
    "sun": (1.05, .42), "red": (.92, .38), "gold": (.80, .50), "violet": (.72, .22), "blue": (.50, .16), "green": (.60, .30)}


def rose(size=6.4, res=GRAIN * 15 // 16):
    """The round window of the west front: shards again, from a golden middle to a blue rim"""
    n = round(size * res)
    y, x = np.mgrid[:n, :n]
    u, z = (x + .5) / res - size / 2, size / 2 - (y + .5) / res
    r, a = np.hypot(u, z) / (size / 2 - .18), np.arctan2(z, u)
    value, edge, slope = shards(u, z, .26, 31)
    fold = lambda k, off=0.: np.abs((a / (2 * math.pi) * k + off) % 1 - .5) * 2     # 0 in the middle of a field, 1 at its sides
    petal = np.hypot((r - .56) / .30, fold(12) / .86)
    small = np.hypot((r - .875) / .085, fold(12, .5) / .42)
    warm = np.where(petal < 1, 1.10 - .95 * np.clip((r - .30) / .5, 0, 1), .16)
    warm = np.where(r < .24, 1.3, np.where(small < 1, .95, warm)) + .10 * noise(n, n, 33, .9, 1, 4, round(1.4 * res))
    rgb = coloured(warm, value, edge, u, z, slope)
    middle = np.exp(-(r / .17) ** 2)[..., None]
    rgb = rgb * (1 - middle) + np.array([255, 226, 130.]) * middle
    bars = (np.abs(petal - 1) < .07) & (r > .24) | (np.abs(small - 1) < .16) | (np.abs(r - .24) < .014) | (np.abs(r - .985) < .012)
    bars |= (fold(12) > 1 - .030 / np.maximum(r, .1)) & (r < .30) & (r > .10)
    rgb[edge < .011] *= .10
    stone = np.array([212, 202, 186.]) * (.90 + .06 * noise(n, n, 5, period=round(1.4 * res)))[..., None]
    stone[np.abs(r - 1.03) < .012] *= .55
    stone[np.abs(r - 1.05) < .010] = [236, 184, 84]
    stone[bars & (r < 1)] = [74, 64, 60]
    return glazed(rgb, stone, (r < 1) & ~bars, res, 1 + 1.0 * np.exp(-(r / .2) ** 2), bars & (r < 1))


def ashlar(n=480, metres=2.4, course=.6, long=1.2):
    """Courses of cut stones, each a little different, with a thin joint and a worn edge"""
    rng = np.random.default_rng(61)
    y, x = (np.mgrid[:n, :n] + .5) / n * metres
    row = (y // course).astype(int)
    along = (x + row * long / 2) % metres
    stone = row, (along // long).astype(int)
    shape = round(metres / course), round(metres / long)
    tone, hue = rng.normal(0, 1, shape)[stone], rng.normal(0, 1, shape)[stone]
    a, b = along % long, y % course
    grain = .05 * (.6 * waves(61, 2, 12, .7, n) + .5 * waves(62, 12, 40, .3, n)) + .022 * waves(63, 40, 150, .1, n)
    out = np.array([220, 209, 192.]) * (1 + .11 * tone + grain)[..., None] + hue[..., None] * np.array([8, 1.6, -8])
    edge = .014 + .003 * waves(64, 2, 20, .5, n)            # the joint is not quite straight
    lit, dark = np.minimum(a, b) - edge, np.minimum(long - a, course - b) - edge
    out *= (1 + .16 * np.clip(1 - np.maximum(lit, 0) / .022, 0, 1) - .20 * np.clip(1 - np.maximum(dark, 0) / .022, 0, 1))[..., None]
    out[np.minimum(lit, dark) < -.004] = np.array([150, 138, 124.])
    return out


def pictures():
    """Name: picture, metres it covers, repeats?"""
    out = {}
    grid = lambda h, w: (np.mgrid[:h, :w] + .5)[::-1] / 2           # places in half texels: x, y
    out["stone"] = ashlar(), (2.4, 2.4), True
    n = 240
    fine = lambda seed: noise(n, n, seed, .15, 40, 110)
    out["smooth"] = np.array([226, 216, 200.]) * (1 + .045 * noise(n, n, 63) + .03 * noise(n, n, 64, .2, 14, 50) + .02 * fine(62))[..., None], (2, 2), True
    # a floor of cream and dark marble with coloured stars
    n = 480
    y, x = (np.mgrid[:n, :n] + .5) / n * 2
    u, v = x % 1 - .5, y % 1 - .5
    odd = (np.floor(x) + np.floor(y)) % 2
    cloud = noise(n, n, 65, .9, 1, 9)
    vein = np.clip(1 - np.abs(cloud + .12 * noise(n, n, 58, .4, 8, 40)) / .10, 0, 1)
    base = np.where((odd == 0)[..., None], [226, 214, 194.], [96, 44, 48.])
    star = np.abs(u) + np.abs(v) < .36
    square = np.maximum(np.abs(u), np.abs(v)) < .25
    base = np.where((star | square)[..., None], np.where((odd == 0)[..., None], [44, 70, 104.], [228, 198, 128.]), base)
    base = np.where((np.hypot(u, v) < .15)[..., None], [222, 206, 176.], base)
    base = base * (1 + .05 * noise(n, n, 66) + .02 * noise(n, n, 57, .15, 30, 100))[..., None]
    base = base * (1 - .2 * vein[..., None]) + 30 * vein[..., None]
    base[(np.abs(np.abs(u) - .5) < .005) | (np.abs(np.abs(v) - .5) < .005)] *= .5
    out["marble"] = base, (3, 3), True
    # the vault: gold stars on blue
    rng = np.random.default_rng(67)
    x, y = grid(n, n)
    sky = np.array([44, 82, 176.]) * (1 + .10 * noise(n, n, 68))[..., None]
    for k in range(24):
        cx, cy, big_one = (k % 4 + .5 + (k // 4 % 2) * .5) * 60 % 240, (k // 4 + .5) * 40, 7.5 if k % 3 == 0 else 5.
        dx, dy = (x - cx + 120) % 240 - 120, (y - cy + 120) % 240 - 120
        r, a = np.hypot(dx, dy), np.arctan2(dy, dx) + rng.uniform(0, 1)
        sky[r < big_one * (.55 + .45 * np.cos(a * 5))] = [250, 208, 92]
        sky[r < big_one * .36] = [255, 232, 150]
    out["stars"] = sky, (3, 3), True
    xx, yy = grid(120, 240)
    band = np.zeros((120, 240, 3)) + [176, 38, 42]           # a painted rib: red, gold and white
    band[(yy < 12) | (yy >= 48)] = [236, 190, 84]
    band[(np.abs(yy - 12) < .6) | (np.abs(yy - 48) < .6)] = [120, 70, 36]
    band[(np.abs(yy - 30) + np.abs((xx % 30) - 15) * 1.2) < 11] = [246, 236, 210]
    out["rib"] = band * (1 + .05 * noise(120, 240, 69))[..., None], (1.2, .6), True
    n = 240
    gold = np.array([232, 178, 66.]) * (1 + .13 * noise(n, n, 70, .9) + .06 * np.sin(np.arange(n) / n * 2 * math.pi * 10) + .03 * fine(56))[..., None]
    out["gold"] = gold, (1, 1), True
    # a capital: gold leaves on red
    xx, yy = grid(160, 240)
    a, b = (xx / 40) % 1 - .5, 1 - yy / 80
    leaf = np.abs(a) < .42 * np.sqrt(np.clip(b * (1.25 - b), 0, 1)) * (1 + .25 * np.sin(b * 28))
    cap = np.where(leaf[..., None], [240, 192, 84.], [120, 28, 36.]) * (.72 + .5 * b)[..., None]
    cap[leaf & (np.abs(a) < .03)] *= .55
    cap[yy < 9] = [250, 222, 140]
    out["leaves"] = cap, (1.2, .8), True
    # a gallery between arcade and windows: three small arches a bay, dark behind
    w, h = 600, 240
    xx, yy = grid(h, w)
    a, b = xx / 60, 2 - yy / 60
    p = (a - .40) % 1.4 - .7
    inner = np.abs(a - 2.5) < 2.1
    arch = np.where(b < 1.05, np.abs(p) / .52, np.hypot(np.abs(p) + .45, (b - 1.05) * 1.1) / .97)
    wall = np.array([214, 196, 166.]) * (1 + .05 * noise(h, w, 71) + .02 * noise(h, w, 55, .15, 40, 110))[..., None]
    wall = np.where(((arch < 1.14) & inner & (b > .16))[..., None], [240, 196, 98.], wall)
    hole = (arch < 1) & inner & (b > .16)
    wall = np.where(hole[..., None], np.array([52, 40, 66.]) * (.6 + .6 * b)[..., None], wall)
    wall[hole & (np.abs(p) < .055)] = [226, 206, 172]
    wall[(b < .13) | (b > 1.9)] = [176, 44, 46]
    wall[np.abs(b - 1.86) < .04] = [240, 196, 98]
    out["gallery"] = wall, (5, 2), False
    xx, yy = grid(n, n)
    plank = (xx // 24).astype(int)
    rng = np.random.default_rng(73)
    grain = np.sin(xx * 1.9 + 2.2 * noise(n, n, 73, 1., 1, 4) + plank * 9) * .07 + .05 * noise(n, n, 74, .2, 5, 40)
    wood = np.array([122, 72, 38.]) * (1 + .13 * rng.normal(0, 1, 5)[plank] + grain)[..., None]
    wood[xx % 24 < .8] *= .42
    wood[np.abs(xx % 24 - 1.3) < .5] *= 1.18
    out["wood"] = wood, (1.4, 1.4), True
    xx, yy = grid(240, 160)
    a, b = np.abs(xx / 80 - .5) * 2, yy / 120
    end = np.array([132, 80, 42.]) * (1 + .08 * noise(240, 160, 75))[..., None]
    end[(np.hypot(a * .9, (b - .34) * 2.2) < .52)] *= .62
    end[np.abs(np.hypot(a * .9, (b - .34) * 2.2) - .52) < .05] = [206, 146, 74]
    end[(np.abs(a - .86) < .04) | (np.abs(b - .05) < .02)] = [196, 134, 68]
    out["pew"] = end, (.5, 1), False
    xx, yy = grid(n, n)
    thread = 1 + .05 * np.sin(xx * math.pi) * np.sin(yy * math.pi)
    cloth = np.array([170, 24, 40.]) * (1 + .07 * noise(n, n, 77))[..., None]
    d = np.abs((xx % 60) - 30) + np.abs((yy % 60) - 30)
    cloth[np.abs(d - 17) < 2.5] = [244, 196, 92]
    cloth[d < 6] = [250, 226, 150]
    cloth *= thread[..., None]
    out["cloth"] = cloth, (1.2, 1.2), True
    runner = cloth.copy()
    runner[:, :16] = runner[:, -16:] = [244, 196, 92]
    out["runner"] = runner, (1.8, 1.8), True
    out["door"] = keep.TEXTURES["gate"][0] * [1.15, 1.0, .85], (3, 4.4), False
    out["pipe"] = np.array([226, 214, 188.]) * (1 + .10 * np.cos(np.arange(120) / 120 * 6.283 * 2))[None, :, None] * np.ones((120, 1, 1)), (.5, 1), True
    out["fire"] = keep.TEXTURES["fire"][0], (1, 1), True
    out["wax"] = np.zeros((16, 16, 3)) + [250, 240, 214], (1, 1), True
    out["iron"] = np.zeros((16, 16, 3)) + [70, 58, 52], (1, 1), True
    return out


# ---- Light -----------------------------------------------------------------------
class Window:
    """at: its lower left as seen from inside; right: its way; what it lets through"""
    def __init__(self, at, right, wide, high, through, name):
        self.at, self.right, self.wide, self.high, self.name = np.array(at, float), np.array(right, float), wide, high, name
        self.inward = np.cross(self.right, UP)
        # as sharp as near the glass, softer, and softest: the sun is no point
        self.through = through
        mean = through[0].sum((0, 1), dtype=float)
        self.colour = mean / mean.max()


def arch_height(y):
    """The arcade's opening above a place along the nave; -1: a pier"""
    a = (np.asarray(y, float) - WEST) % BAY - BAY / 2
    half = BAY / 2 - .62
    t = np.clip(1 - np.abs(a) / half, 0, 1)
    out = SPRING + (APEX - SPRING) * pointed(t)
    return np.where(np.abs(a) < half, out, -1)


def pointed(t):
    """Half an arch: 0 at its foot, 1 at the point, where it is not level"""
    c = lambda s: np.sqrt(np.clip(1 - (1 - .84 * s) ** 2, 0, 1))
    return c(np.asarray(t, float)) / c(1.)


def sunlight(places, windows):
    """The sun at these places, through whatever glass it comes, and how far off that is"""
    out, reach = np.zeros((len(places), 3)), np.zeros(len(places))
    for w in windows:
        across = SUN @ w.inward
        if across > -.05:                       # it does not shine in here
            continue
        far = ((w.at - places) @ w.inward) / across
        hit = places + far[:, None] * SUN - w.at
        a, b = hit @ w.right, hit[:, 2]
        ok = (far > .02) & (a > 0) & (a < w.wide) & (b > 0) & (b < w.high)
        for x in (-SIDE, SIDE):                 # through the arcades?
            t = (x - places[:, 0]) / SUN[0]
            if w.name == "upper" and x == SIDE:
                continue
            crossing = (t > .06) & (t < far - .05)
            for edge in (-.42, .42):
                q = places + (t + edge / SUN[0])[:, None] * SUN
                inside = (q[:, 1] > WEST) & (q[:, 1] < EAST)
                ok &= ~(crossing & inside & (q[:, 2] > np.where(arch_height(q[:, 1]) < 0, -1, arch_height(q[:, 1]))) & (q[:, 2] < UPPER + 4))
        if not ok.any():
            continue
        h, wide = w.through[0].shape[:2]
        i, j = np.clip(((w.high - b[ok]) / w.high * h).astype(int), 0, h - 1), np.clip((a[ok] / w.wide * wide).astype(int), 0, wide - 1)
        soft = np.digitize(far[ok], (3.5, 9.))
        out[ok] += np.choose(soft[:, None], [t[i, j] for t in w.through])
        reach[ok] = far[ok]
    return out, reach


CELL, SUNSHINE, EXPOSURE = .08, 14., 1.8
SKY, SHOWN = 5., 1.7                            # the glass as a light, and as the camera sees it: a film
                                                # that shows the room would have it all white
CANDLE = .07                                    # a lamp's power by daylight; it was 1 when they outshone the sun
MATT = {"gold": .55, "leaves": .7, "pipe": .5, "iron": .5}     # metal mirrors most of the light, away from us
SHADES = np.random.default_rng(3).uniform(-1, 1, (10, 3))


def sunshine(grid, places, normals, windows, samples=8):
    """E from the sun, with the shadows of what stands in its way"""
    out = np.zeros((len(places), 3))
    facing = normals @ SUN
    some = np.flatnonzero(facing > .01)
    light, reach = sunlight(places[some] + normals[some] * .02, windows)
    on = light.max(1) > 1e-3
    some, light, reach = some[on], light[on], reach[on]
    if not len(some):
        return out
    start, _ = bake.stand_off(grid, places[some], normals[some])
    seen = np.zeros(len(some))
    for o in SHADES[:samples]:
        way = unit(SUN + o * .012)
        seen += grid.trace(start + o[[1, 2, 0]] * .035, np.broadcast_to(way, start.shape), np.maximum(reach - .45, 0)) > 1e8
    out[some] = light * (SUNSHINE * facing[some] * seen / samples)[:, None]
    return out


def shown_as(light):
    """Linear light to the screen's 0..255: bright things lose their colour only slowly"""
    x = np.maximum(light * EXPOSURE, 0)
    most = np.maximum(x.max(-1, keepdims=True), 1e-9)
    curve = lambda v: 1 - np.exp(-v * (1 + .25 * v) / (1 + .12 * v))
    y = .72 * x / most * curve(most) + .28 * curve(x)
    return 255 * y ** (1 / 2.2)


# ---- The church ------------------------------------------------------------------
class Facet:
    """Four corners, counter-clockwise from its front (the last two may be the same), where
    they are on the picture in metres, and normals if it is a part of something round."""
    def __init__(self, quad, tex, uv, layer="wall", normals=None, glow=0., item=None, fine=None):
        self.quad, self.tex, self.uv, self.layer = np.array(quad, float), tex, np.array(uv, float), layer
        n = np.cross(self.quad[1] - self.quad[0] + self.quad[2] - self.quad[3], self.quad[3] - self.quad[0] + self.quad[2] - self.quad[1])
        self.normal = unit(n)
        self.normals = np.repeat(self.normal[None], 4, 0) if normals is None else unit(normals)
        self.glow, self.item, self.fine = glow, item, fine
        self.use, self.over, self.glass = None, [], False       # only for the "light" or the "eye"; what is painted over it


class Church:
    def __init__(self):
        self.facets, self.windows, self.lamps, self.items = [], [], [], []
        self.pictures, self.glow, self.pyramids, self.bright = pictures(), {}, {}, {}
        self.item = self.fine = self.use = None
        self.build()
        self.lamps = [(at, colour, power * CANDLE) for at, colour, power in self.lamps]

    # ---- Pieces
    def add(self, quad, tex, uv=None, layer="wall", normals=None, toward=None, glow=0.):
        q = np.array(quad, float)
        n = np.cross(q[1] - q[0] + q[2] - q[3], q[3] - q[0] + q[2] - q[1])
        if toward is not None and n @ (np.asarray(toward, float) - q.mean(0)) < 0:
            order = [1, 0, 3, 2]
            q, n = q[order], -n
            uv = None if uv is None else np.array(uv, float)[order]
            normals = None if normals is None else np.array(normals, float)[order]
        if uv is None:                          # as if the picture hung upright in the world
            n = unit(n)
            right = unit(np.cross(UP, n)) if abs(n[2]) < .9 else np.array([1., 0, 0])
            down = np.cross(right, n) * -1 if abs(n[2]) < .9 else np.array([0, -1., 0]) * np.sign(n[2])
            down = np.cross(n, right) * -1
            uv = np.stack([q @ right, q @ down], -1)
        self.facets.append(Facet(q, tex, uv, layer, normals, glow, self.item, self.fine))
        self.facets[-1].use, self.facets[-1].glass = self.use, tex in self.glow

    def wall(self, a, b, low, top, tex, toward, holes=(), layer="wall"):
        """Upright from a to b (x, y); holes: (from, to, low, top) along it"""
        a, b = np.append(a, 0.), np.append(b, 0.)
        long = np.linalg.norm(b - a)
        way = (b - a) / long
        xs = sorted({0., long, *(h[k] for h in holes for k in (0, 1))})
        for x0, x1 in zip(xs, xs[1:]):
            zs = sorted({low, top, *(h[k] for h in holes for k in (2, 3) if h[0] <= x0 + 1e-6 and h[1] >= x1 - 1e-6)})
            for z0, z1 in zip(zs, zs[1:]):
                if any(h[0] <= x0 + 1e-6 and h[1] >= x1 - 1e-6 and h[2] <= z0 + 1e-6 and h[3] >= z1 - 1e-6 for h in holes):
                    continue
                self.add([a + way * x0 + UP * z0, a + way * x1 + UP * z0, a + way * x1 + UP * z1, a + way * x0 + UP * z1], tex, toward=toward, layer=layer)

    def lathe(self, x, y, profile, sides, tex, layer="relief", first=0., part=1., wide=1.):
        """Rings of (radius, height) around an upright axis"""
        count = round(sides * part)
        a = first + np.arange(count + 1) * 2 * math.pi / sides
        way = np.stack([np.cos(a), np.sin(a) * wide, 0 * a], -1)
        v = 0.
        for (r0, z0), (r1, z1) in zip(profile, profile[1:]):
            long = math.hypot(r1 - r0, z1 - z0)
            slope = np.array([0, 0, (r0 - r1) / max(long, 1e-6)])
            for i in range(count):
                j = i + 1
                u = [a[i] * max(r0, r1), a[j] * max(r0, r1)]
                q = [[x, y, z0] + way[i] * r0, [x, y, z0] + way[j] * r0, [x, y, z1] + way[j] * r1, [x, y, z1] + way[i] * r1]
                n = [way[i] + slope, way[j] + slope, way[j] + slope, way[i] + slope]
                self.add(q, tex, [(u[0], -v), (u[1], -v), (u[1], -v - long), (u[0], -v - long)], layer, n)
            v += long

    def box(self, x0, x1, y0, y1, low, top, tex, lid=None, layer="thing", faces="nsew", under=None):
        c = np.array([(x0 + x1) / 2, (y0 + y1) / 2, 0])
        for f, a, b in (("s", (x0, y0), (x1, y0)), ("e", (x1, y0), (x1, y1)), ("n", (x1, y1), (x0, y1)), ("w", (x0, y1), (x0, y0))):
            if f in faces:
                m = np.append(np.add(a, b) / 2, 0)
                self.wall(a, b, low, top, tex, m + (m - c) * 9, layer=layer)
        for z, t, side in ((top, tex if lid is None else lid, 1), (low, under, -1)):
            if t:
                self.add([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], t, toward=(c[0], c[1], z + side * 9), layer=layer)

    def begin(self, place, near=5.5):
        """What follows is one thing, of which there are two versions: fine up to this far"""
        self.items.append((np.array(place, float), near))
        self.item = len(self.items) - 1

    def end(self):
        self.item = self.fine = None

    def candle(self, x, y, low, top, r, size):
        """Of wax, with its flame"""
        self.begin((x, y, top))
        self.fine = True
        self.lathe(x, y, [(r, low), (r, top)], 4, "wax", "thing")
        self.flame(np.array([x, y, top + .04]), size)
        self.fine = False
        self.lathe(x, y, [(r * 1.1, low), (r * 1.1, top)], 3, "wax", "thing")
        for n, lean in enumerate((-.03, .035)):
            tip = np.array([x + lean * size, y + lean * .6 * size, top + .04 + (.30 + .05 * n) * size])
            a = np.arange(4) * 2 * math.pi / 3 + n
            ring = np.array([x, y, top + .03]) + np.stack([np.cos(a), np.sin(a), 0 * a], -1) * .06 * size
            for k in range(3):
                self.add([ring[k], ring[k + 1], tip, tip], "fire", [(0, .9), (.3, .9), (.15, 0), (.15, 0)], "flame%d" % n, glow=1.25)
        self.end()

    def flame(self, at, size=1.):
        for n, lean in enumerate((-.03, .035)):
            low, top = at - UP * .03 * size, at + np.array([lean, lean * .6, .30 + .05 * n]) * size
            a = np.arange(5) * math.pi / 2 + .6 * n
            ring = at + np.stack([np.cos(a), np.sin(a), 0 * a], -1) * .065 * size + UP * .09 * size
            for k in range(4):
                self.add([ring[k], ring[k + 1], top, top], "fire", [(0, .7), (.3, .7), (.15, 0), (.15, 0)], "flame%d" % n, glow=1.25)
                self.add([low, low, ring[k + 1], ring[k]], "fire", [(.15, 1), (.15, 1), (.3, .7), (0, .7)], "flame%d" % n, glow=1.25)

    def window(self, a, b, middle, low, wide, high, theme, seed, name="aisle", toward=None):
        """In the wall from a to b; the picture is its wall there"""
        a, b = np.append(a, 0.), np.append(b, 0.)
        way = unit(b - a)
        if np.cross(way, UP) @ (np.asarray(toward, float) - a) < 0:
            a, way, middle = b, -way, np.linalg.norm(b - a) - middle
        at = a + way * (middle - wide / 2) + UP * low
        picture, light, *through = once(rose) if theme == "rose" else once(glass, wide, high, theme, seed)
        key = "%s %d" % (theme, seed)
        self.pictures[key], self.glow[key] = (picture, (wide, high), False), (light, (wide, high), False)
        w = Window(at, way, wide, high, through, name)
        self.windows.append(w)
        self.last = key, at @ w.right, -at[2] - high
        self.bright[key] = .45 + 1.6 * max(0., -float(SUN @ w.inward))      # glass scatters the sun that is on it
        if name in ("upper", "rose"):           # two halves, their outer corners cut off below the vault
            low, peak, m = (13.9, 14.4, wide / 2) if name == "upper" else (13.5, 14., wide / 2)
            for x, order in ((0, 1), (wide, -1)):
                e, f = at + way * x, at + way * m
                q = [e, f, f + UP * high, e + UP * (low - at[2])]
                uv = [(x, high), (m, high), (m, 0), (x, high - (low - at[2]))]
                self.add(q, key, uv, toward=toward)
            return
        for k in range(2) if name == "apse" else (0,):
            h = high / 2 if name == "apse" else high
            u = at + UP * h * k
            self.add([u, u + way * wide, u + way * wide + UP * h, u + UP * h], key, [(0, high - h * k), (wide, high - h * k), (wide, high - h * k - h), (0, high - h * k - h)], "aisle" if name == "aisle" else "wall")

    def pane(self, a, b, low, top, seen, hole, theme, seed, name, layer):
        """A wall with a window.  The light's rays meet glass and stone; the eye gets one
        surface with a picture of both, which is fewer triangles and shorter work"""
        x0, x1, z0, z1 = hole
        self.use = "light" if PASTED else None
        self.wall(a, b, low, top, "stone", seen, [hole], layer)
        self.window(a, b, (x0 + x1) / 2, z0, x1 - x0, z1 - z0, theme, seed, name, seen)
        if PASTED:
            self.use = "eye"
            first = len(self.facets)
            self.wall(a, b, low, top, "stone", seen, layer=layer)
            self.paste(first)
        self.use = None

    def paste(self, first):
        """The last window on all facets from this one on"""
        for f in self.facets[first:]:
            f.over, f.glass = f.over + [pasted(*self.last)], True

    def up_to_vault(self, corner, middle, top, low, seen):
        """Half a wall below the vault: two surfaces, not a strip for every part of its edge,
        as each strip costs a span in every row"""
        a, b, c, d, e = self.curve(corner, middle, top)
        foot = np.array([*a[:2], low])
        self.add([foot, (*e[:2], low), e, d], "stone", toward=seen)
        if low < a[2] - .01:
            self.add([foot, d, c, b], "stone", toward=seen)
            self.add([foot, b, a, a], "stone", toward=seen)
        else:
            self.add([foot, d, c, b], "stone", toward=seen)

    # ---- The building
    def build(self):
        middle = lambda z: np.array([0, 0, z])
        ys = WEST + np.arange(BAYS + 1) * BAY
        self.floor()
        for side in (-1, 1):
            for k in range(BAYS):
                self.bay(side, ys[k], k)
            for k in range(BAYS + 1):
                self.pier(side * SIDE, ys[k], side)
            for y in (WEST, EAST):
                low = 0
                if HIRES:                           # with a window
                    low, seen, a, b = 6.6, (side * 7.1, 0, 3), (side * SIDE, y), (side * AISLE, y)
                    self.pane(a, b, 0, low, seen, (1.05, 3.15, 1.9, 6.3), "gold" if y == WEST else "red", 400 + side + (y > 0) * 4, "aisle", "aisle")
                for x0, x1, z0, z1 in ((SIDE, 7., 7.86, 8.2), (7., AISLE, 8.2, 6.6)):
                    if min(z0, z1) > low or not low:
                        self.add([(side * x0, y, low), (side * x1, y, low), (side * x1, y, z1), (side * x0, y, z0)], "stone", layer="aisle", toward=(side * 7, 0, 3))
                    else:
                        self.add([(side * x0, y, low), (side * x1, y, low), (side * x1, y, low), (side * x0, y, z0)], "stone", layer="aisle", toward=(side * 7, 0, 3))
        for k in range(BAYS):
            self.vault(ys[k], k)
        for y in ys:
            self.span(y)
        self.west_front()
        self.apse()
        for k, y in enumerate(np.arange(-10.2, 2., 1.5)):
            for side in (-1, 1):
                self.pew(side, y)
        self.chandelier(-.1, -4.)
        self.chandelier(.1, 3.7)
        self.altar()
        if HIRES:
            self.aisles()

    def aisles(self):
        """What the long flight passes behind the pillars: hangings, candles, a font and a shrine"""
        for side in (-1, 1):
            x = side * AISLE
            for y in WEST + BAY * np.arange(1, BAYS):
                x1, seen = x - side * .05, (0, y, 3.5)
                self.add([(x1, y - .55, 5.5), (x1, y + .55, 5.5), (x1, y + .55, 2.1), (x1, y - .55, 2.1)], "cloth", [(0, 0), (1.1, 0), (1.1, 3.4), (0, 3.4)], "relief", toward=seen)
                for z0, z1, w in ((5.5, 5.64, .66), (1.96, 2.1, .55)):
                    self.add([(x1, y - w, z0), (x1, y + w, z0), (x1, y + w, z1), (x1, y - w, z1)], "gold", layer="relief", toward=seen)
            for y in (-6.5, -1.5, 3.5):             # candles below the windows
                x0, x1 = sorted((x - side * .06, x - side * .52))
                self.box(x0, x1, y - .8, y + .8, .72, .84, "gold", "gold")
                self.box(x0 + .08, x1 - .08, y - .7, y + .7, 0, .72, "wood", "")
                for k in range(6):
                    at = x - side * (.2 + .18 * (k % 2)), y - .65 + .26 * k
                    self.candle(*at, .84, 1.12 + .05 * (k * 2 % 3), .03, .8)
                self.lamps.append((np.array([x - side * .5, y, 1.75]), (1, .56, .22), 1.3))
        x, y = 7.15, WEST + 1.5                     # the font, with a golden lid
        self.lathe(x, y, [(.62, 0), (.62, .14), (.26, .34), (.2, .7), (.56, 1.), (.6, 1.16)], 8, "smooth", "thing")
        self.lathe(x, y, [(.64, 1.16), (.6, 1.26), (.3, 1.52), (.1, 1.9), (0, 2.1)], 8, "gold", "thing")
        x, y = -7.15, WEST + .75                    # and a small altar
        self.box(x - .95, x + .95, y - .4, y + .4, 0, 1.0, "cloth", "wax")
        self.box(x - 1.02, x + 1.02, y - .46, y + .46, 1.0, 1.09, "gold", "wax")
        for sx in (-1, 1):
            for x in (7.15 + sx * 1.05, -7.15 + sx * .7):
                z, y = (0, WEST + 1.2) if x > 0 else (1.09, WEST + .75)
                top = 1.6 if x > 0 else 1.5
                self.lathe(x, y, [(.16, z), (.04, z + .12), (.04, top - .08), (.11, top)], 5, "gold", "thing")
                self.candle(x, y, top, top + .4, .045, 1.1)
                self.lamps.append((np.array([x, y + .1, top + .75]), (1, .56, .22), .8))

    def floor(self):
        xs = (-AISLE, -SIDE, -.9, .9, SIDE, AISLE)
        for x0, x1 in zip(xs, xs[1:]):
            tex = "runner" if x0 == -.9 else "marble"
            for y0, y1 in ((WEST, WEST + BAY), (WEST + BAY, WEST + 2 * BAY), (WEST + 2 * BAY, WEST + 3 * BAY), (WEST + 3 * BAY, 5.5), (5.5, 7.2), (7.2, EAST)):
                t = tex if y1 <= 1 else "marble"
                self.add([(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)], t, [(x0 + .9, -y0), (x1 + .9, -y0), (x1 + .9, -y1), (x0 + .9, -y1)] if t == "runner" else None, "aisle")

    def bay(self, side, y0, k):
        nave, aisle = np.array([0, y0 + 2.5, 3]), np.array([side * 7, y0 + 2.5, 3])
        half, c = BAY / 2 - .62, y0 + BAY / 2
        t = np.array([0, .10, .28, .55, 1.])
        self.begin((side * SIDE, c, 7), 7.5)
        for fine in (True, False):
            self.fine = fine
            self.arch(side, y0, half, c, t if fine else t[[0, 1, 3, 4]], nave, aisle)
        self.end()
        self.high_wall(side, y0, k, c, nave, aisle)

    def arch(self, side, y0, half, c, t, nave, aisle):
        ways = [(c - half * (1 - s), SPRING + (APEX - SPRING) * float(pointed(s))) for s in t] + [(c + half * (1 - s), SPRING + (APEX - SPRING) * float(pointed(s))) for s in t[-2::-1]]
        for x, seen in ((side * (SIDE - .45), nave), (side * (SIDE + .45), aisle)):
            # fans from the corners and from above the point: fewer and wider than strips
            n = len(ways) // 2
            m = n // 2
            for one, y in ((ways[:n + 1], y0), (ways[:n - 1:-1], y0 + BAY)):
                p = [np.array([x, *e]) for e in one]
                corner, above = np.array([x, y, LEDGE]), np.array([x, c, LEDGE])
                self.add([(x, y, SPRING), p[0], p[1], corner], "stone", toward=seen)
                for i in range(1, n):
                    if i < m:
                        self.add([p[i], p[i + 1], corner, corner], "stone", toward=seen)
                    elif i == m:
                        self.add([p[i], p[i + 1], above, corner], "stone", toward=seen)
                    else:
                        self.add([p[i], p[i + 1], above, above], "stone", toward=seen)
        long = 0
        for (ya, za), (yb, zb) in zip(ways, ways[1:]):      # the arch from below, painted
            step = math.hypot(yb - ya, zb - za)
            a, b = side * (SIDE - .45), side * (SIDE + .45)
            self.add([(a, ya, za), (a, yb, zb), (b, yb, zb), (b, ya, za)], "rib", [(long, 0), (long + step, 0), (long + step, .6), (long, .6)], toward=(side * SIDE, c, 3))
            long += step
            if not self.fine:
                continue
            # and a moulding that stands out around it
            m = np.array([0, c, SPRING - 1.])
            out = lambda y, z, d: (np.array([0, y, z]) + unit(np.array([0, y, z]) - m) * d)
            pa, pb, qa, qb = out(ya, za, 0), out(yb, zb, 0), out(ya, za, .26), out(yb, zb, .26)
            put = lambda p, x: (x, p[1], p[2])
            for x1, seen in ((SIDE - .57, nave), (SIDE + .57, aisle))[:1 + HIRES]:
                x1 *= side
                self.add([put(pa, x1), put(pb, x1), put(qb, x1), put(qa, x1)], "gold", [(long, 0), (long + step, 0), (long + step, .26), (long, .26)], "relief", toward=seen)

    def high_wall(self, side, y0, k, c, nave, aisle):
        # above the arcade: the gallery, ledges, and the upper window in its wall
        x = side * (SIDE - .45)
        a, b = (x, y0), (x, y0 + BAY)
        self.add([(x, y0, LEDGE), (x, y0 + BAY, LEDGE), (x, y0 + BAY, UPPER), (x, y0, UPPER)], "gallery", [(0, 2), (5, 2), (5, 0), (0, 0)], toward=nave)
        for z in (LEDGE, UPPER):
            for zz, xx in ((z - .10, x - side * .16),):
                self.add([(xx, y0, zz), (xx, y0 + BAY, zz), (xx, y0 + BAY, zz + .2), (xx, y0, zz + .2)], "gold", layer="relief", toward=nave)
                if FLAT:                        # its upper and lower side are a row or two high
                    continue
                self.add([(xx, y0, zz), (xx, y0 + BAY, zz), (x, y0 + BAY, zz), (x, y0, zz)], "smooth", layer="relief", toward=(x, c, 0))
                self.add([(xx, y0, zz + .2), (xx, y0 + BAY, zz + .2), (x, y0 + BAY, zz + .2), (x, y0, zz + .2)], "smooth", layer="relief", toward=(x, c, 20))
        self.use = "light" if PASTED else None
        for y in (y0, y0 + BAY):
            self.below_vault((x, y), (x, c), CROWN - .5, UPPER, 1.25, 11, 13.9, 14.4, (0, c, 9))
        names = ("blue", "red", "green", "violet", "gold")
        self.window(a, b, 2.5, 11, 2.5, 3.4, names[(k * 2 + (side > 0)) % 5], 100 + k + 10 * (side > 0), "upper", (0, c, 9))
        if PASTED:
            self.use, first = "eye", len(self.facets)
            for y in (y0, y0 + BAY):
                self.up_to_vault((x, y), (x, c), CROWN - .5, UPPER, (0, c, 9))
            self.paste(first)
        self.use = None
        x = side * AISLE
        a, b = (x, y0), (x, y0 + BAY)
        self.pane(a, b, 0, 6.6, aisle, (1.4, 3.6, 1.7, 6.1), names[(k * 2 + 3 * (side > 0) + 1) % 5], 200 + k + 10 * (side > 0), "aisle", "aisle")
        # the aisle's own vault, a low tent
        for s0, s1 in ((SIDE + .45, 7.0), (7.0, AISLE)):
            z0, z1 = (7.9, 8.2) if s0 < 6 else (8.2, 6.6)
            self.add([(side * s0, y0, z0), (side * s0, y0 + BAY, z0), (side * s1, y0 + BAY, z1), (side * s1, y0, z1)], "stars", layer="aisle", toward=aisle)

    def pier(self, x, y, side):
        """A core with four shafts, a foot and a capital; and the shaft up to the vault.
        Those at the ends stand in the wall: half of each"""
        first, part = {WEST: (0., .5), EAST: (math.pi, .5)}.get(float(y), (0., 1.))
        self.begin((x, y, 3))
        whole = [(.80, 0), (.80, .30), (.62, .48), (.52, .62), (.52, SPRING - .75), (.60, SPRING - .68), (.80, SPRING - .06), (.80, SPRING)]
        plain = [(.80, 0), (.80, .30), (.55, .60), (.55, SPRING - .70), (.80, SPRING)]
        for fine, sides, profile in ((True, 12, whole), (False, 6, plain)):
            self.fine = fine
            for k, (a, b) in enumerate(zip(profile, profile[1:])):
                tex = "smooth" if k < 4 - (not fine) else ("gold", "leaves", "gold")[k - 4] if fine else "leaves"
                if fine and k == 3:
                    self.clover(x, y, a[1] - .07, b[1] + .05, [0, 1] if y == WEST else [2, 3] if y == EAST else range(4))
                else:
                    self.lathe(x, y, [a, b], sides, tex, "thing", first, part)
        self.fine = None
        self.end()
        a = 0 if side < 0 else math.pi
        self.shaft(x - side * .45, y, a, .24, SPRING, .42, "thing")

    def clover(self, x, y, low, top, quarters):
        """A pier's outline, a round core with four shafts, without what they hide of it"""
        angle, r = math.radians(14.5), .52
        for q in quarters:
            m = q * math.pi / 2 + math.pi / 4
            out, along = np.array([math.cos(m), math.sin(m), 0]), np.array([-math.sin(m), math.cos(m), 0])
            f = np.arange(-3, 4, 2) * math.pi / 6           # three faces: an ellipse from the core on
            shaft = [out * (r * math.cos(angle) + .19 * math.cos(e)) + along * r * math.sin(angle) * math.sin(e) for e in f]
            normals = [unit(out * math.cos(e) + along * math.sin(e)) for e in f]
            a = [[m - math.pi / 4, m - angle], [m + angle, m + math.pi / 4]]
            core = [[np.array([math.cos(e), math.sin(e), 0]) for e in two] for two in a]
            faces = [([core[0][0] * r, core[0][1] * r], core[0], "smooth"), ([core[1][0] * r, core[1][1] * r], core[1], "smooth")]
            faces += [(shaft[i:i + 2], normals[i:i + 2], "gold" if q % 2 else "smooth") for i in range(3)]
            for (a, b), (na, nb), tex in faces:
                wide, at = np.linalg.norm(b - a), np.array([x, y, 0])
                u = 0 if tex == "gold" else (m + math.atan2(a @ along, a @ out)) * r
                self.add([at + a + UP * low, at + b + UP * low, at + b + UP * top, at + a + UP * top], tex, [(u, -low), (u + wide, -low), (u + wide, -top), (u, -top)], "thing", [na, nb, nb, na])

    def shaft(self, x, y, turn, r, low, wide, layer):
        """Half a round one before a wall, with its capital: three faces, or two"""
        self.begin((x, y, (low + UPPER) / 2))
        for self.fine, sides in ((True, 6), (False, 4)):
            self.lathe(x, y, [(r, low), (r, UPPER - .5)], sides, "smooth", layer, turn - math.pi / 2, .5)
            self.lathe(x, y, [(r, UPPER - .5), (wide, UPPER)], sides, "leaves", layer, turn - math.pi / 2, .5)
        self.end()

    # The vault: from each corner a rib runs to the boss in the bay's middle; between those
    # and the arches over nave and windows are eight surfaces of straight lines.
    T = np.array([0, .07, .22, .48, 1.])

    def curve(self, corner, end, top):
        corner, end = np.append(corner, UPPER), np.append(end, 0.)
        return np.array([[*(corner + (end - corner) * s)[:2], UPPER + (top - UPPER) * float(pointed(s))] for s in self.T])

    def vault(self, y0, k):
        s, c, y1 = SIDE - .45, y0 + BAY / 2, y0 + BAY
        eye = np.array([0, c, 8.])
        for sx in (-1, 1):
            for y in (y0, y1):
                corner = (sx * s, y)
                rib = self.curve(corner, (0, c), CROWN)
                for other in (self.curve(corner, (0, y), CROWN - .15), self.curve(corner, (sx * s, c), CROWN - .5)):
                    long = np.concatenate(([0], np.cumsum(np.linalg.norm(np.diff(rib, axis=0), axis=1))))
                    for i in range(4):
                        q = [rib[i], rib[i + 1], other[i + 1], other[i]]
                        wide = [np.linalg.norm(rib[j] - other[j]) for j in (i, i + 1)]
                        uv = [(long[i], 0), (long[i + 1], 0), (long[i + 1], wide[1]), (long[i], wide[0])]
                        if i == 0:
                            q, uv = [rib[0], rib[1], other[1], other[1]], [uv[0], uv[1], uv[2], uv[2]]
                        self.add(q, "stars", uv, toward=eye)
                        if FLAT:
                            self.facets[-1].over = [painted_rib(.17)]
                if not FLAT:
                    self.two_ribs(rib, .15, .22, eye)
        self.lathe(0, c, [(0, CROWN - .55), (.34, CROWN - .42), (.42, CROWN - .15)], 8, "gold", "thing")

    def two_ribs(self, line, half, deep, eye):
        self.begin((line[0] + line[-1]) / 2)
        for self.fine in (True, False):
            self.rib(line, half, deep, eye, "rib")
        self.end()

    def below_vault(self, corner, middle, top, low, start, sill, side, peak, seen):
        """Half a wall up to the vault, with room for half a window that begins this far
        from the corner and is this high there and in the middle"""
        line = self.curve(corner, middle, top)
        long = np.linalg.norm(np.subtract(middle, corner))
        at = lambda s: np.array([np.interp(s, self.T, line[:, k]) for k in range(3)])
        flat = lambda s, z: np.array([*at(s)[:2], z])
        h = start / long
        cuts = [t for t in self.T if t < h - .03] + [h]
        for a, b in zip(cuts, cuts[1:]):
            self.add([flat(a, low), flat(b, low), at(b), at(a)], "stone", toward=seen)
        if sill > low:
            self.add([flat(h, low), flat(1, low), flat(1, sill), flat(h, sill)], "stone", toward=seen)
        inner = [h] + [t for t in self.T if t > h + .03]
        edge = lambda s: flat(s, side + (peak - side) * (s - h) / (1 - h))
        for a, b in zip(inner, inner[1:]):
            self.add([edge(a), edge(b), at(b), at(a)], "stone", toward=seen)

    def rib(self, line, half, deep, eye, tex, layer="relief"):
        """Two slopes and a flat front that stand out below the vault"""
        side = unit(np.cross(line[-1] - line[0], UP)) * half
        long = 0
        for a, b in zip(line, line[1:]):
            way = unit(b - a)
            down = unit(np.cross(way, unit(side)))
            down = down if down[2] < 0 else -down
            step = np.linalg.norm(b - a)
            uv = [(long, .15), (long + step, .15), (long + step, .45), (long, .45)]
            front = down * deep
            self.add([a - side * .7 + front, b - side * .7 + front, b + side * .7 + front, a + side * .7 + front], tex, uv, layer, toward=a + down * 9)
            for s in (-1, 1) if self.fine is not False else ():
                self.add([a + side * s, b + side * s, b + side * .7 * s + front, a + side * .7 * s + front], "gold", uv, layer, toward=(a + b) / 2 + side * s * 60 + down * 2)
            long += step

    def span(self, y):
        """The arch across the nave between two bays"""
        s = SIDE - .45
        for sx in (-1, 1):
            self.two_ribs(self.curve((sx * s, y), (0, y), CROWN - .15), .34, .34, np.array([0, y, 8.]))

    def west_front(self):
        seen = (0, 0, 6)
        a, b = (SIDE - .45, WEST), (-SIDE + .45, WEST)
        s = SIDE - .45
        self.wall(a, b, 0, 7.61, "stone", seen, [(s - 1.5, s + 1.5, 0, 4.4)])
        self.use = "light" if PASTED else None
        for sx in (-1, 1):
            self.below_vault((sx * s, WEST), (0, WEST), CROWN - .15, 7.6, s - 3.2, 7.6, 13.5, 14., seen)
        self.window(a, b, s, 7.6, 6.4, 6.4, "rose", 1, "rose", seen)
        if PASTED:
            self.use, first = "eye", len(self.facets)
            for sx in (-1, 1):
                self.up_to_vault((sx * s, WEST), (0, WEST), CROWN - .15, 7.6, seen)
            self.paste(first)
        self.use = None
        self.add([(1.5, WEST, 0), (-1.5, WEST, 0), (-1.5, WEST, 4.4), (1.5, WEST, 4.4)], "door", [(0, 4.4), (3, 4.4), (3, 0), (0, 0)], toward=seen)
        # the organ: a loft with a rail, and pipes on either side of the rose
        y = WEST + 1.7
        self.box(-s, s, WEST, y, 5.2, 5.5, "wood", faces="n", under="wood")
        self.box(-s, s, y - .14, y, 5.5, 6.5, "wood", "gold", faces="ns")
        for x in np.arange(-4.1, 4.2, .82):
            self.add([(x + .28, y + .02, 5.65), (x - .28, y + .02, 5.65), (x - .28, y + .02, 6.35), (x + .28, y + .02, 6.35)], "leaves", [(0, .8), (.8, .8), (.8, 0), (0, 0)], "relief", toward=seen)
        for sx in (-1, 1):
            self.box(sx * 4 - .62, sx * 4 + .62, WEST, WEST + 1.05, 5.5, 7.3, "wood", "gold", faces="new")
            for k in range(5):
                x, r = sx * 4 + (k - 2) * .25, .115
                top = 11.3 - abs(k - 2) * .75 - .3 * (k % 2)
                y = WEST + .78 + .10 * (k % 2 == 0)
                self.begin((x, y, 9))
                self.fine = True
                self.lathe(x, y, [(.05, 7.3), (r, 7.75), (r, top)], 6, "pipe", "thing", 0, .5)
                self.lathe(x, y, [(r, top), (0, top + .03)], 6, "gold", "thing", 0, .5)
                self.fine = False
                self.add([(x + r, y + .06, 7.3), (x - r, y + .06, 7.3), (x - r, y + .06, top), (x + r, y + .06, top)], "pipe", [(0, 0), (2 * r, 0), (2 * r, 7.3 - top), (0, 7.3 - top)], "thing")
                self.facets[-1].over = [rounded(r, r)]
                self.end()
        self.lamps.append((np.array([0, WEST + 2.6, 7.2]), (1, .56, .22), .9))

    def apse(self):
        a = np.arange(6) * math.pi / 5
        p = np.stack([np.cos(a) * (SIDE - .45), EAST + np.sin(a) * (SIDE - .45)], -1)
        seen = np.array([0, EAST, 6.])
        for k, theme in enumerate(("violet", "red", "sun", "red", "violet")):
            long = np.linalg.norm(p[k + 1] - p[k])
            before = len(self.facets)
            self.pane(p[k], p[k + 1], 0, UPPER + .02, seen, (long / 2 - 1.05, long / 2 + 1.05, 2.6, 10.4), theme, 300 + k, "apse", "wall")
            if FLAT:                            # its corners' shafts, as painters do them
                for f in self.facets[before:]:
                    if f.use == "eye":
                        way = np.cross(UP, f.normal)
                        ends = [q @ way for q in (np.append(p[k], 0), np.append(p[k + 1], 0))]
                        f.over = f.over + [painted_shaft(e, .19) for e in (ends if 0 < k < 4 else ends[1:] if k == 0 else ends[:1])]
            self.add([(0, EAST, 0), (*p[k], 0), (*p[k + 1], 0), (*p[k + 1], 0)], "marble", layer="aisle", toward=seen)
            ribs = [self.curve(q, (0, EAST), CROWN - .15) for q in (p[k], p[k + 1])]
            u = np.concatenate(([0], np.cumsum(np.linalg.norm(np.diff(ribs[0], axis=0), axis=1))))
            for i in range(4):
                w = [np.linalg.norm(ribs[0][j] - ribs[1][j]) for j in (i, i + 1)]
                self.add([ribs[0][i], ribs[0][i + 1], ribs[1][i + 1], ribs[1][i]], "stars", [(u[i], -w[0] / 2), (u[i + 1], -w[1] / 2), (u[i + 1], w[1] / 2), (u[i], w[0] / 2)], toward=seen)
                if FLAT:
                    self.facets[-1].over = [painted_rib(.14, u[i], w[0] / 2, u[i + 1], w[1] / 2)]
            if k and not FLAT:
                q = p[k]
                turn = a[k] + math.pi
                self.shaft(*q, turn, .17, 0, .34, "relief")
                self.rib(ribs[0], .13, .2, seen, "rib")
            # a dado of gold and cloth below the windows
            m, way = (p[k] + p[k + 1]) / 2, unit(p[k + 1] - p[k])
            inn = unit(np.array([0, EAST]) - m) * .05
            q0, q1 = m - way * 1.15 + inn, m + way * 1.15 + inn
            self.add([(*q0, .3), (*q1, .3), (*q1, 2.3), (*q0, 2.3)], "cloth", layer="relief", toward=seen)
            self.add([(*q0, 2.3), (*q1, 2.3), (*q1, 2.45), (*q0, 2.45)], "gold", layer="relief", toward=seen)

    def pew(self, side, y):
        x0, x1 = (1.25, 3.95) if side > 0 else (-3.95, -1.25)
        self.begin(((x0 + x1) / 2, y, .5))
        for self.fine in (True, False):
            if self.fine:
                self.whole_pew(x0, x1, y)
                continue
            for x, out in ((x0, -1), (x1, 1)):
                self.add([(x, y - .1, 0), (x, y + .55, 0), (x, y + .55, .62), (x, y - .1, 1.08)], "pew", [(0, 1), (.5, 1), (.5, .4), (0, 0)], "thing", toward=(x + out * 9, y, .5))
            self.wall((x0, y - .08), (x1, y - .08), .12, 1.02, "wood", (0, y - 9, .5), layer="thing")
            self.wall((x0, y - .03), (x1, y - .03), .45, 1.02, "wood", (0, y + 9, .5), layer="thing")
            self.add([(x0, y - .03, .48), (x1, y - .03, .48), (x1, y + .45, .48), (x0, y + .45, .48)], "wood", None, "thing", toward=(0, y, 9))
        self.end()

    def whole_pew(self, x0, x1, y):
        for x, out in ((x0, -1), (x1, 1)):          # carved ends
            self.add([(x, y - .1, 0), (x, y + .55, 0), (x, y + .55, .62), (x, y - .1, 1.08)], "pew", [(0, 1), (.5, 1), (.5, .4), (0, 0)], "thing", toward=(x + out * 9, y, .5))
            self.add([(x, y - .1, 0), (x, y + .55, 0), (x, y + .55, .62), (x, y - .1, 1.08)], "wood", None, "thing", toward=(x - out * 9, y, .5))
        self.wall((x0, y - .08), (x1, y - .08), .12, 1., "wood", (0, y - 9, .5), layer="thing")
        self.wall((x0, y - .03), (x1, y - .03), .5, 1., "wood", (0, y + 9, .5), layer="thing")
        self.add([(x0, y - .08, 1.), (x1, y - .08, 1.), (x1, y - .02, 1.02), (x0, y - .02, 1.02)], "gold", None, "thing", toward=(0, y, 9))
        self.add([(x0, y - .03, .48), (x1, y - .03, .48), (x1, y + .45, .48), (x0, y + .45, .48)], "wood", None, "thing", toward=(0, y, 9))
        self.wall((x0, y + .45), (x1, y + .45), .2, .48, "wood", (0, y + 9, .5), layer="thing")

    def chandelier(self, x, y, z=6.9, radius=1.15):
        self.begin((x, y, z))
        for fine in (True, False):
            self.fine = fine
            n = 12 if fine else 8
            self.lathe(x, y, [(radius, z), (radius + .05, z + .11), (radius, z + .22)] if fine else [(radius, z), (radius, z + .22)], n, "gold", "thing")
            a = np.arange(n + 1) * 2 * math.pi / n
            ring = np.stack([x + np.cos(a) * (radius - .05), y + np.sin(a) * (radius - .05), 0 * a], -1)
            for i in range(n):
                self.add([ring[i] + UP * z, ring[i + 1] + UP * z, ring[i + 1] + UP * (z + .22), ring[i] + UP * (z + .22)], "gold", layer="thing", toward=(x, y, z))
            self.lathe(x, y, [(0, z - .5), (.16, z - .3), (.10, z - .05), (.22, z + .15), (.05, z + .6)] if fine else [(0, z - .4), (.18, z), (.05, z + .6)], 6 if fine else 4, "gold", "thing")
            for k in range(4):                      # arms to the ring
                b = k * math.pi / 2 + .4
                d = np.array([math.cos(b), math.sin(b), 0])
                e = np.array([-d[1], d[0], 0]) * .03
                p, q = np.array([x, y, z + .06]) + d * .1, np.array([x, y, z + .06]) + d * (radius - .04)
                self.add([p - e, q - e, q + e, p + e], "gold", layer="thing", toward=(p + q) / 2 - UP)
                self.add([p - e, q - e, q + e, p + e], "gold", layer="thing", toward=(p + q) / 2 + UP)
        self.end()
        for k in range(8):                          # its candles
            b = k * math.pi / 4 + .2
            self.candle(x + math.cos(b) * radius, y + math.sin(b) * radius, z + .2, z + .42, .035, .85)
        self.begin((x, y, z + 1), 7.)
        self.fine = True
        for k in range(3):                          # and its chains, too thin from afar
            b = k * 2 * math.pi / 3 + .3
            low, top = np.array([x + math.cos(b) * radius, y + math.sin(b) * radius, z + .2]), np.array([x, y, z + 2.4])
            e = np.array([-math.sin(b), math.cos(b), 0]) * .018
            for s in (-1, 1):
                self.add([low - e, low + e, top + e, top - e], "iron", [(0, 0)] * 4, "thing", toward=low + np.array([math.cos(b), math.sin(b), 0]) * 9 * s)
        self.end()
        self.lathe(x, y, [(.035, z + .55), (.035, CROWN - .5)], 3, "iron", "thing")
        for k in range(4):
            b = k * math.pi / 2 + .6
            self.lamps.append((np.array([x + math.cos(b) * radius * 1.12, y + math.sin(b) * radius * 1.12, z + .6]), (1, .56, .22), 1.5))

    def altar(self):
        for k, (w, y0) in enumerate(((3.3, 7.9), (2.8, 8.5), (2.3, 9.1))):
            z, back = (k + 1) * .17, 14.3 - k * .2
            self.box(-w, w, y0, back, z - .17, z, "smooth", "", "relief", "sew")
            # its top only where the next step or the altar does not hide it, or it would be sorted before them
            u, near, far = (w - .52, y0 + .62, back) if k < 2 else (1.48, 11.42, 12.38)
            for x0, x1, a, b in ((-w, w, y0, near), (-w, -u, near, far), (u, w, near, far), (-w, w, far, back)):
                if b > a:
                    self.add([(x0, a, z), (x1, a, z), (x1, b, z), (x0, b, z)], "marble" if k == 2 else "smooth", toward=(0, 11, 9), layer="relief")
        z = .51
        self.box(-1.5, 1.5, 11.4, 12.4, z, z + 1.05, "cloth", "wax")
        self.box(-1.62, 1.62, 11.3, 12.5, z + 1.05, z + 1.15, "gold", "wax")
        self.add([(-1.3, 11.36, z + .1), (1.3, 11.36, z + .1), (1.3, 11.36, z + .95), (-1.3, 11.36, z + .95)], "leaves", layer="thing", toward=(0, 0, 1))
        # a golden cross on a stem, and candles
        y = 12.9
        self.lathe(0, y, [(.42, z), (.36, z + .22), (.12, z + .4), (.09, z + 2.1), (.2, z + 2.2), (.09, z + 2.32)], 8, "gold", "thing")
        self.box(-.09, .09, y - .07, y + .07, z + 2.3, z + 4.4, "gold", "gold")
        self.box(-.75, .75, y - .075, y + .075, z + 3.45, z + 3.65, "gold", "gold", under="gold")
        self.lathe(0, y, [(.34, z + 3.46), (.34, z + 3.64)], 10, "gold", "thing")
        for sx in (-1, 1):
            for k in range(3):
                x, top = sx * (.55 + .38 * k), z + 1.55 + .16 * k
                self.begin((x, 11.95, top))
                for self.fine, sides, line in ((True, 5, [(.10, z + 1.15), (.03, z + 1.25), (.03, top - .25), (.07, top - .2)]), (False, 3, [(.07, z + 1.15), (.045, top - .2)])):
                    self.lathe(x, 11.95, line, sides, "gold", "thing")
                self.end()
                self.candle(x, 11.95, top - .2, top, .03, .9)
            for y in (8.9, 13.4):                   # tall ones on the steps
                x = sx * 2.55
                self.begin((x, y, 1.6))
                for self.fine, sides, line in ((True, 6, [(.24, .17), (.05, .4), (.05, 1.3), (.12, 1.4), (.05, 1.5), (.05, 2.2), (.16, 2.28)]), (False, 3, [(.24, .17), (.06, .4), (.06, 2.2), (.16, 2.28)])):
                    self.lathe(x, y, line, sides, "gold", "thing")
                self.end()
                self.candle(x, y, 2.28, 2.8, .06, 1.3)
                self.lamps.append((np.array([x, y, 3.25]), (1, .56, .22), 1.1))
            self.lamps.append((np.array([sx * 1.0, 11.75, z + 2.1]), (1, .56, .22), 1.0))


# ---- The flight ------------------------------------------------------------------
FLIGHT = [                                      # the eye and what it looks at
    ((0, -12.0, 1.7), (0, 12, 3.9)), ((.2, -8.9, 2.0), (0, 12, 3.4)), ((-.4, -5.4, 2.6), (.1, 13, 3.1)), ((-.7, -2.2, 2.9), (.1, 14, 3.9)),
    ((-.2, .9, 2.7), (0, 15, 6.0)), ((.6, 4.2, 2.8), (0, 15.5, 7.8)), ((1.6, 7.3, 4.2), (-.8, 15.5, 6.6)), ((2.4, 9.4, 4.9), (-2.6, 13.8, 5.4)),
    ((2.2, 11.7, 5.0), (-5, 9.0, 6.4)), ((.6, 12.6, 6.4), (-3.4, 0, 8.2)), ((-.3, 10.4, 8.0), (-.6, -12, 9.8)), ((1.2, 7.2, 9.4), (.4, -14, 10.6)),
    ((2.3, 3.4, 10.0), (0, -14, 10.4)), ((2.4, -.6, 9.8), (-.2, -14, 10.3)), ((2.0, -4.4, 8.6), (-.4, -14, 10.0)), ((1.7, -7.4, 6.6), (-3.2, -13.0, 7.6)),
    ((1.7, -9.6, 4.4), (-7.5, -9.0, 4.4)), ((1.1, -11.4, 2.7), (-5.5, 1.0, 3.4))]


if HIRES:
    FLIGHT = [
        # in below the organ, over the runner and between the pews
        ((0, -12.4, 1.7), (0, 12, 3.9)), ((.2, -9.2, 1.8), (0, 12, 3.6)), ((0, -6.2, 2.2), (.2, 13, 3.3)), ((0, -3.1, 2.4), (1.5, 10, 3.4)),
        # to the right through the arcade, and down the aisle behind the pillars
        ((.3, .1, 2.4), (5, 8, 3.0)), ((1.7, 2.5, 2.4), (8.6, 5, 3.1)), ((4.2, 3.6, 2.4), (10, 1, 3.1)), ((6.6, 2.9, 2.4), (8, -7, 3.1)),
        ((7.2, .4, 2.4), (7.1, -13, 3.1)), ((7.2, -2.8, 2.3), (6.2, -14, 3.0)), ((7.1, -5.8, 2.3), (1, -11.5, 3.4)), ((7.0, -8.4, 2.4), (2.5, -13.5, 3.2)),
        # across the nave at its end
        ((6.4, -10.7, 2.7), (-4, -12.5, 3.4)), ((4.0, -11.5, 3.0), (-8, -8, 3.8)), ((1.2, -11.4, 3.1), (-5, 3, 4.6)), ((-1.6, -11.3, 3.0), (-5.5, 4, 3.8)),
        # up the other aisle, towards the sun in its window, past the pillars
        ((-4.4, -11.8, 2.8), (-8.0, 0, 3.2)), ((-6.95, -10.35, 2.6), (-7.3, 8, 3.0)), ((-7.2, -6.6, 2.4), (-7.1, 11, 3.1)), ((-7.2, -3.4, 2.3), (-6, 11, 3.2)),
        ((-7.1, -.2, 2.3), (-1.5, 9, 3.4)), ((-7.2, 2.9, 2.4), (.5, 13.5, 3.8)), ((-7.3, 6.2, 2.6), (1.5, 13.5, 4.0)), ((-6.1, 8.6, 3.0), (2.5, 13.8, 4.6)),
        # along the windows of the choir, rising
        ((-3.4, 8.4, 4.2), (2.2, 15, 5.2)), ((-1.0, 8.9, 4.9), (.6, 15.5, 5.7)), ((.9, 9.7, 5.4), (-.2, 15.5, 6.3)), ((1.5, 10.7, 6.0), (-2.8, 15, 7.0)),
        ((1.1, 10.6, 7.2), (-6, 11.5, 7.6)), ((.7, 8.6, 7.7), (-6, 3, 7.4)),
        # round a chandelier and below the vault to the rose
        ((1.9, 6.1, 7.4), (-1.5, 1.5, 7.0)), ((2.6, 3.2, 7.6), (-2.5, -1.5, 7.1)), ((2.3, .2, 8.3), (-1.2, -8, 8.4)), ((1.6, -2.8, 9.3), (-.2, -14, 9.9)),
        ((1.4, -5.8, 9.6), (.2, -14, 10.1)), ((.4, -8.2, 8.9), (.6, -14, 9.6)), ((.6, -9.8, 7.6), (3.6, -14, 8.2)),
        # down past the pipes
        ((1.6, -10.6, 6.0), (8, -10.8, 6.4)), ((1.6, -10.6, 4.4), (6.5, -2, 5.0)), ((.9, -11.4, 2.8), (2, 8, 4.4))]


def camera(f):
    """Place and rows right, down, ahead at this part of the round"""
    p = np.array(FLIGHT, float)
    n = len(p)
    i, u = int(math.floor(f * n)), f * n % 1
    w = ((1 - u) ** 3 / 6, (3 * u ** 3 - 6 * u ** 2 + 4) / 6, (-3 * u ** 3 + 3 * u ** 2 + 3 * u + 1) / 6, u ** 3 / 6)
    eye, goal = sum(w[k] * p[(i + k - 1) % n] for k in range(4))
    before, after = (sum(v[k] * p[(i + j + k - 1) % n][1] for k in range(4)) for j, v in ((-1, w), (1, w)))
    look = unit(goal - eye)
    turn = np.cross(unit(before - eye), unit(after - eye))[2]
    right = unit(np.cross(look, UP) - UP * np.clip(turn * .10, -.10, .10))
    right = unit(right - look * (right @ look))
    return eye, np.stack([right, np.cross(look, right), look])


# ---- Tiles -----------------------------------------------------------------------
class Piece:
    """A part of a facet that has a texture of its own"""
    def __init__(self, facet, s0, s1, t0, t1):
        self.facet, self.box = facet, (s0, s1, t0, t1)
        self.tiles = None

    def at(self, values, s, t):
        """Between four values: s along the first edge, t from it to the opposite one"""
        a, b, c, d = values
        return (a * (1 - s) + b * s) * (1 - t) + (d * (1 - s) + c * s) * t


class Tile:
    def __init__(self, piece, box):
        self.piece, self.box = piece, box
        f, (s0, s1, t0, t1) = piece.facet, box
        ends = ((s0, t0), (s1, t0), (s1, t1), (s0, t1))
        self.corners = np.array([piece.at(f.quad, s, t) for s, t in ends])
        self.uv = np.array([piece.at(f.uv, s, t) for s, t in ends])
        d = lambda a, b: np.linalg.norm(self.corners[a] - self.corners[b])
        self.wide, self.high = max(d(0, 1), d(2, 3)), max(d(1, 2), d(3, 0))

    def halves(self, across):
        s0, s1, t0, t1 = self.box
        s, t = (s0 + s1) / 2, (t0 + t1) / 2
        return [Tile(self.piece, b) for b in (((s0, s, t0, t1), (s, s1, t0, t1)) if across else ((s0, s1, t0, t), (s0, s1, t, t1)))]


def pieces_of(church, longest):
    """The facets in parts; things that glow are small enough already"""
    out = []
    for f in church.facets:
        q = f.quad
        d = lambda a, b: np.linalg.norm(q[a] - q[b])
        a, b = (max(1, math.ceil(max(d(*e), d(*g)) / longest - .01)) for e, g in (((0, 1), (2, 3)), ((1, 2), (3, 0))))
        out.append([Piece(f, i / a, (i + 1) / a, j / b, (j + 1) / b) for i in range(a) for j in range(b)])
    return out


def seen_by(tiles, eye, turn):
    f = np.array([LAYER[t.piece.facet.layer] for t in tiles])[:, None, None]
    return (np.array([t.corners for t in tiles]) - eye) @ turn.T * f


def shown(q, tiles):
    """Those worth a closer look: before the eye, near the picture, their front to it"""
    z = q[..., 2]
    n = np.cross(q[:, 1] - q[:, 0] + q[:, 2] - q[:, 3], q[:, 3] - q[:, 0] + q[:, 2] - q[:, 1])
    ok = (z.max(1) > .1) & ((n * q.mean(1)).sum(1) < 0)
    for axis, f, half in ((0, FX, WIDTH / 2), (1, FY, HEIGHT / 2)):
        ok &= ~((q[..., axis] * f > z * half + .01).all(1) | (q[..., axis] * f < -z * half - .01).all(1))
    return np.flatnonzero(ok)


def look_at(q, some, order=None):
    own, w = draw(q[some], order)
    return np.where(own >= 0, some[np.maximum(own, 0) // 2] * 2 + own % 2, -1), w


CHURCH = None


def church():
    global CHURCH
    if CHURCH is None:
        CHURCH = c = Church()
        c.pieces, c.parts = [], []              # each facet in small parts and in large ones
        for small, large in zip(pieces_of(c, 2.6), pieces_of(c, 5.2)):
            c.parts.append((small, large if len(large) < len(small) else small))
            for p in small + (large if len(large) < len(small) else []):
                p.number = len(c.pieces)
                c.pieces.append(p)
    return CHURCH


def versions(c, eyes):
    """The pieces for this distance"""
    fine = [min(np.linalg.norm(e - place) for e in eyes) < near for place, near in c.items]
    out = []
    for f, parts in zip(c.facets, c.parts):
        if f.use != "light" and (f.item is None or f.fine is None or f.fine == fine[f.item]):
            low, high = f.quad.min(0), f.quad.max(0)
            far = min(np.linalg.norm(e - np.clip(e, low, high)) for e in eyes)
            out += parts[int(far > 4)]
    return out


def stretch(places):
    """The tiles for some pictures: numbers of pieces, their parts, how near they are"""
    c = church()
    cameras = [camera(f) for f in places]
    tiles = [Tile(p, p.box) for p in versions(c, [e for e, _ in cameras])]
    seen = np.zeros(len(tiles), bool)
    for eye, turn in cameras:
        q = seen_by(tiles, eye, turn)
        own, _ = look_at(q, shown(q, tiles))
        seen[np.unique(own[own >= 0]) // 2] = True
    tiles = [t for t, s in zip(tiles, seen) if s]
    for step in range(12):
        split, pixels, order = {}, np.zeros(len(tiles)), 0
        for number, (eye, turn) in enumerate(cameras):
            q = seen_by(tiles, eye, turn)
            some = shown(q, tiles)
            own, _ = look_at(q, some)
            count = np.bincount(own[own >= 0] // 2, minlength=len(tiles))
            pixels = np.maximum(pixels, count)
            good = taken(q)
            for k in np.flatnonzero(count):
                t, z = tiles[k], np.maximum(q[k, :, 2], .3)
                bent = 0
                for i, across in ((0, True), (2, True), (1, False), (3, False)):
                    j = (i + 1) % 4
                    r = math.sqrt(z[i] / z[j])
                    long = math.hypot(q[k, i, 0] / z[i] * FX - q[k, j, 0] / z[j] * FX, q[k, i, 1] / z[i] * FY - q[k, j, 1] / z[j] * FY)
                    e = abs(r - 1) / (r + 1) * min(long, WIDTH + 4)
                    if e > bent:
                        bent, which = e, across
                if not good[k].all():
                    split[k] = t.wide >= t.high
                elif bent > BEND and count[k] > 60 and k not in split:
                    split[k] = which
            if step > 1 and number % 2 == 0:        # what the DSP would put before something nearer
                other, _ = look_at(q, some, True)
                a, b = own // 2, other // 2
                z = q[..., 2].mean(1)
                bad = (own >= 0) & (other >= 0) & (a != b)
                pairs, n = np.unique(a[bad] * len(tiles) + b[bad], return_counts=True)
                for p, m in zip(pairs, n):
                    i, j = divmod(int(p), len(tiles))
                    if m > 12 and z[j] > z[i] * .9 and tiles[i].piece.facet is not tiles[j].piece.facet:
                        deep = np.abs(q[[i, j], :, 2] - np.roll(q[[i, j], :, 2], -1, 1)).reshape(2, 2, 2).max(1)
                        k, (a_long, a_high) = (i, deep[0]) if deep[0].max() > deep[1].max() else (j, deep[1])
                        if k not in split and max(a_long, a_high) > .25:
                            split[k] = a_long >= a_high
                            order += 1
        split = {k: a for k, a in split.items() if max(tiles[k].wide, tiles[k].high) > .3}
        if not split or len(tiles) > 1150 and order >= len(split) - 2:
            break
        tiles = [h for k, t in enumerate(tiles) for h in (t.halves(split[k] if (t.wide if split[k] else t.high) > .3 else not split[k]) if k in split else [t])]
    tiles = [t for t, n in zip(tiles, pixels) if n]
    for step in range(3):
        need, count, looks = np.zeros((len(tiles), 2)), np.zeros(len(tiles)), []
        for eye, turn in cameras:
            q = seen_by(tiles, eye, turn)
            some = shown(q, tiles)
            looks.append((q, some, *look_at(q, some)))
            resolved(q, looks[-1][2], looks[-1][3], tiles, need, count)
        # a triangle has room for 236 texels either way: halves of what should have many more
        long = np.array([[np.abs((t.uv[k] - t.uv[0]) * n).max() for k in (1, 3)] for t, n in zip(tiles, need)])
        split = (long.max(1) > 1.4 * 236) & (count > 700 * len(cameras))
        if step == 2 or not split.any():
            break
        tiles = [h for t, two, (a, b) in zip(tiles, split, long) for h in (t.halves(a >= b) if two else [t])]
    gaps = wrong = 0
    for q, some, right, _ in looks[::2]:
        own = look_at(q, some, True)[0]
        deep = lambda o: np.where(o >= 0, q[o // 2, :, 2].mean(-1), 0)
        gaps = max(gaps, int(((own < 0) & (right >= 0)).sum()))
        wrong = max(wrong, int(((own >= 0) & (own // 2 != right // 2) & (np.abs(deep(own) - deep(right)) > .04 * deep(right))).sum()))
    some = count > 0
    return [(t.piece.number, t.box) for t, one in zip(tiles, some) if one], need[some], count[some], gaps, wrong


def resolved(q, own, w, tiles, need, count):
    """How many pixels a metre of each tile's texture covers in a picture, along both of its
    axes (nine tenths have fewer), and how many show: raises need and count"""
    y, x = np.nonzero(own >= 0)
    who = own[y, x]
    order = np.argsort(who, kind="stable")
    numbers, first = np.unique(who[order], return_index=True)
    for k, some in zip(numbers, np.split(order, first[1:])):
        n, corners = k // 2, list(TRIANGLES[k & 1])
        p, uv = q[n, corners], tiles[n].uv[corners]
        sides = uv[1:] - uv[0]
        count[n] += len(some)
        if abs(np.linalg.det(sides)) < 1e-9:    # of one colour
            continue
        way = np.linalg.inv(sides) @ (p[1:] - p[0])     # where a metre along u and along v leads
        z = w[y[some], x[some]] @ p[:, 2]
        a, b = (x[some] + .5 - WIDTH / 2) / FX, (y[some] + .5 - HEIGHT / 2) / FY
        e = np.hypot((way[:, :1] - a * way[:, 2:]) * FX, (way[:, 1:2] - b * way[:, 2:]) * FY) / z
        need[n] = np.maximum(need[n], np.quantile(e, .9, axis=1))


# ---- Painting --------------------------------------------------------------------
def sampled(c, name, uv, density, of="pictures"):
    """The picture at places (metres), averaged to this many texels a metre"""
    if (of, name) not in c.pyramids:
        picture, _, repeats = getattr(c, of)[name]
        levels = [picture]
        while min(levels[-1].shape[:2]) > 7:
            a = levels[-1]
            a = a[:a.shape[0] // 2 * 2, :a.shape[1] // 2 * 2]
            levels.append(a.reshape(a.shape[0] // 2, 2, a.shape[1] // 2, 2, 3).mean((1, 3)))
        c.pyramids[of, name] = levels
    _, (wide, high), repeats = getattr(c, of)[name]
    levels = c.pyramids[of, name]
    own = levels[0].shape[1] / wide
    a = levels[int(np.clip(round(math.log2(max(own / density, 1)) - .15), 0, len(levels) - 1))]
    h, w = a.shape[:2]
    x, y = uv[:, 0] / wide * w - .5, uv[:, 1] / high * h - .5
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    f, g = (x - i)[:, None], (y - j)[:, None]
    at = (lambda y, x: a[y % h, x % w]) if repeats else (lambda y, x: a[np.clip(y, 0, h - 1), np.clip(x, 0, w - 1)])
    return (at(j, i) * (1 - f) + at(j, i + 1) * f) * (1 - g) + (at(j + 1, i) * (1 - f) + at(j + 1, i + 1) * f) * g


def pasted(key, u0, v0):
    """A window's picture, its upper left corner here"""
    def put(c, uv, density, of, out):
        e = uv - np.array([u0, v0])
        on = ((e >= 0) & (e < c.pictures[key][1])).all(1)
        if on.any():
            out[on] = sampled(c, key, e[on], density, of) * (1 if of == "pictures" else SHOWN * c.bright[key] ** .5)
    return put


def painted_rib(half, u0=None, w0=0., u1=1., w1=0.):
    """A rib along the edge v = 0, or along both of a surface that is 2 w wide, with its shadow"""
    def put(c, uv, density, of, out):
        if of == "pictures":
            d = np.abs(uv[:, 1])
            if u0 is not None:
                d = w0 + (w1 - w0) * np.clip((uv[:, 0] - u0) / (u1 - u0), 0, 1) - d
            on = d < half
            out *= (1 - .45 * np.exp(-np.maximum(d - half, 0) / .07))[:, None]
            tone = np.interp(d[on] / half, (0, .62, .72, 1), (1.06, 1.06, .74, .50))       # its front, and its side
            out[on] = sampled(c, "rib", np.stack([uv[on, 0], .30 - d[on] / half * .28], -1), density) * tone[:, None]
    return put


def painted_shaft(at, r):
    """A round shaft in a corner, half of it on each wall"""
    def put(c, uv, density, of, out):
        d = np.abs(uv[:, 0] - at) / r
        on = d < 1
        if of == "pictures":
            out *= (1 - .45 * np.exp(-np.maximum(d - 1, 0) / .5))[:, None]
            leaf = on & (uv[:, 1] < -UPPER + .5)
            out[on] = sampled(c, "smooth", uv[on], density) * (.62 + .46 * np.sqrt(1 - d[on] ** 2))[:, None]
            if leaf.any():
                out[leaf] = sampled(c, "leaves", (uv[leaf] + [0, UPPER]) * [1, 1.6], density) * (.62 + .46 * np.sqrt(1 - d[leaf] ** 2))[:, None]
        else:
            out[on] = 0
    return put


def rounded(at, r):
    """Shade that has a flat strip look round"""
    def put(c, uv, density, of, out):
        if of == "pictures":
            out *= (.60 + .50 * np.sqrt(np.clip(1 - ((uv[:, 0] - at) / r) ** 2, 0, 1)))[:, None]
    return put


def surface(c, f, uv, density, of="pictures"):
    """What a facet shows at these places: the colour of its surface, or the light it gives"""
    if of == "pictures":
        out = sampled(c, f.tex, uv, density)
    else:
        out = sampled(c, f.tex, uv, density, of) * SHOWN * c.bright[f.tex] ** .5 if f.tex in c.glow else np.zeros((len(uv), 3))
    for put in f.over:
        put(c, uv, density, of, out)
    return out


def spread(p, step, least=2):
    """Places on a piece, a grid that reaches its edges: s, t and where that is"""
    s0, s1, t0, t1 = p.box
    q = np.array([p.at(p.facet.quad, s, t) for s, t in ((s0, t0), (s1, t0), (s1, t1), (s0, t1))])
    d = lambda a, b: np.linalg.norm(q[a] - q[b])
    m, n = (max(least, math.ceil(max(v) / step) + 1) for v in ((d(0, 1), d(2, 3)), (d(1, 2), d(3, 0))))
    t, s = np.meshgrid(np.linspace(t0, t1, n), np.linspace(s0, s1, m), indexing="ij")
    s, t = s.reshape(-1, 1), t.reshape(-1, 1)
    at, normal = p.at(p.facet.quad, s, t), unit(p.at(p.facet.normals, s, t))
    middle = p.at(p.facet.quad, (s0 + s1) / 2, (t0 + t1) / 2)
    return (n, m), at + (middle - at) * .02, normal, p.at(p.facet.uv, s, t), max(d(0, 1), d(2, 3)) * max(d(1, 2), d(3, 0)) / (m * n)


def whole(values, good):
    """A grid of values, those that are missing from their neighbours"""
    return values if good.all() or not good.any() else bake.filled(values, good, 99)


class Light:
    """What bake.py finds out, kept in a file for all processes"""
    def __init__(self, folder):
        self.folder = Path(folder)
        low, cell = self.load("low")
        self.grid, self.around = bake.Grid(low, cell[0], self.load("free")), None

    def load(self, name):
        return np.load(self.folder / (name + ".npy"), mmap_mode="r")

    def indirect(self, number):
        if self.around is None:
            self.around, self.first, self.shape = (self.load(n) for n in ("around", "first", "shape"))
        n, m = self.shape[number]
        return np.asarray(self.around[self.first[number]:self.first[number] + n * m], float).reshape(n, m, 3)


LIGHT = None


def lit_by(folder):
    global LIGHT
    if LIGHT is None:
        LIGHT = Light(folder)
    return LIGHT


def direct(job):
    """E from sun and lamps on some places"""
    folder, places, normals = job
    grid, c = lit_by(folder).grid, church()
    return sunshine(grid, places, normals, c.windows, 4) + bake.shaded(grid, places, normals, c.lamps, SHADES[:3] * .12)[0]


def bounce(job):
    folder, places, normals, rays = job
    light = lit_by(folder)
    if getattr(light, "round", None) != rays[0]:
        light.round = rays[0]
        glow = object.__new__(bake.Glow)
        glow.grid, glow.cell, glow.shape = light.grid, 2 * light.grid.cell, rays[3]
        glow.light = np.load(rays[1], mmap_mode="r")
        light.glow = glow
    return bake.gathered(light.grid, light.glow, places, normals, bake.directions(rays[2]))


OPAQUE = ("fire", "wax", "iron")


def illuminate(folder, pool):
    """Fills the folder: the grid, and E from all around on a grid for every piece"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "around.npy").unlink(missing_ok=True)     # or the processes would hold on to an old one
    c = church()
    grid = bake.Grid.of(np.array([f.quad for f in c.facets if f.tex not in OPAQUE and f.fine is not False and f.use != "eye"]), CELL)
    np.save(folder / "free.npy", grid.free)
    np.save(folder / "low.npy", np.array([grid.low, [grid.cell] * 3]))
    small = [p for parts in c.parts for p in parts[0] if p.facet.tex != "fire" and p.facet.fine is not False and p.facet.use != "eye"]
    grids = [spread(p, .2) for p in small]
    places, normals = (np.concatenate([g[k] for g in grids]) for k in (1, 2))
    weights = np.concatenate([np.full(len(g[1]), g[4]) for g in grids])
    albedo = np.concatenate([linear(sampled(c, p.facet.tex, g[3], 6)) * MATT.get(p.facet.tex, 1) for p, g in zip(small, grids)]) * .85
    glow = np.concatenate([sampled(c, p.facet.tex, g[3], 6, "glow") * c.bright[p.facet.tex] if p.facet.tex in c.glow else np.zeros((len(g[1]), 3)) for p, g in zip(small, grids)]) * SKY
    cuts = lambda a: np.array_split(a, max(1, len(a) // 4000))
    first = np.concatenate(pool.map(direct, [(folder, *e) for e in zip(cuts(places), cuts(normals))]))

    def leaving(arriving, turn):
        cells = bake.Glow(grid, places, albedo * arriving + glow, weights)
        name = folder / ("glow%d.npy" % turn)
        np.save(name, cells.light)
        return name, cells.shape

    def thrown_back(arriving, turn):
        name, cells = leaving(arriving, turn)
        return np.concatenate([e for e, _ in pool.map(bounce, [(folder, *e, (turn, name, 96, cells)) for e in zip(cuts(places), cuts(normals))])])
    arriving, turns = bake.radiosity(first, thrown_back)
    name, cells = leaving(arriving, 99)
    grids = [spread(p, .18) for p in c.pieces]
    shape = np.array([g[0] for g in grids])
    places, normals = (np.concatenate([g[k] for g in grids]) for k in (1, 2))
    around, good = (np.concatenate(e) for e in zip(*pool.map(bounce, [(folder, *e, (99, name, 256, cells)) for e in zip(cuts(places), cuts(normals))])))
    first = np.concatenate(([0], np.cumsum(shape.prod(1))))
    for k, (n, m) in enumerate(shape):
        part = slice(first[k], first[k + 1])
        around[part] = whole(around[part].reshape(n, m, 3), good[part].reshape(n, m)).reshape(-1, 3)
    for name, a in (("around", around.astype(np.float32)), ("first", first), ("shape", shape)):
        np.save(folder / (name + ".npy"), a)
    print("light: %d cells, %d patches, settled after %d bounces, %d places on pieces; around %.3f, direct %.3f" % (
        grid.free.size, len(albedo), turns, len(places), around.mean(), arriving.mean() - around.mean()))


def between(grid, x, y):
    """Values of a grid at x, y from 0 to 1"""
    n, m = grid.shape[:2]
    x, y = np.clip(x, 0, 1) * (m - 1), np.clip(y, 0, 1) * (n - 1)
    i, j = np.minimum(x.astype(int), m - 2), np.minimum(y.astype(int), n - 2)
    f, g = (x - i)[:, None], (y - j)[:, None]
    return (grid[j, i] * (1 - f) + grid[j, i + 1] * f) * (1 - g) + (grid[j + 1, i] * (1 - f) + grid[j + 1, i + 1] * f) * g


def paint(job):
    """A piece's texture: its corner on the picture, texels per metre, screen colours"""
    folder, number, density = job
    c, light = church(), lit_by(folder)
    p = c.pieces[number]
    f = p.facet
    s0, s1, t0, t1 = p.box
    ends = np.array([p.at(f.uv, s, t) for s, t in ((s0, t0), (s1, t0), (s1, t1), (s0, t1))])
    low = ends.min(0)
    density = np.array(density)
    w, h = (int(math.ceil(v)) + 2 * MARGIN + 1 for v in np.ptp(ends, 0) * density)
    x, y = np.meshgrid(np.arange(w), np.arange(h))
    uv = (np.stack([x, y], -1).reshape(-1, 2) - MARGIN) / density + low
    # texels are often longer than wide: a mean of square ones
    parts = [min(8, max(1, round(density.max() / d))) for d in density]
    inside = [((i + .5) / parts[0] - .5, (j + .5) / parts[1] - .5) for i in range(parts[0]) for j in range(parts[1])]
    look = lambda of: np.mean([surface(c, f, uv + np.array(e) / density, density.max(), of) for e in inside], 0)
    colour = linear(look("pictures")) * MATT.get(f.tex, 1)
    if f.glow:
        return low, density, np.clip(shown_as(colour * f.glow), 0, 255).reshape(h, w, 3).astype(np.float32)
    # from the picture back to the facet: s and t of every texel
    guess = np.full((len(uv), 2), .5)
    for _ in range(6):                          # quads are not always parallelograms
        s, t = guess[:, :1], guess[:, 1:]
        e = uv - p.at(f.uv, s, t)
        ds = (f.uv[1] - f.uv[0]) * (1 - t) + (f.uv[2] - f.uv[3]) * t
        dt = (f.uv[3] - f.uv[0]) * (1 - s) + (f.uv[2] - f.uv[1]) * s
        det = ds[:, 0] * dt[:, 1] - ds[:, 1] * dt[:, 0]
        det = np.where(np.abs(det) < 1e-7, 1e9, det)
        guess = np.clip(guess + np.stack([(e[:, 0] * dt[:, 1] - e[:, 1] * dt[:, 0]) / det, (ds[:, 0] * e[:, 1] - ds[:, 1] * e[:, 0]) / det], -1), -.02, 1.02)
    s, t = np.clip(guess[:, :1], s0, s1), np.clip(guess[:, 1:], t0, t1)
    x, y = (s[:, 0] - s0) / (s1 - s0), (t[:, 0] - t0) / (t1 - t0)
    e = between(light.indirect(number), x, y)
    (n, m), places, normals, _, _ = spread(p, .11)
    lamps, good = bake.shaded(light.grid, places, normals, c.lamps, SHADES[:7] * .13)
    e = e + between(whole(lamps.reshape(n, m, 3), good.reshape(n, m)), x, y)
    e = e + sunshine(light.grid, p.at(f.quad, s, t), unit(p.at(f.normals, s, t)), c.windows)
    out = colour * e
    if f.glass:
        out = out + look("glow")
    return low, density, np.clip(shown_as(out), 0, 255).reshape(h, w, 3).astype(np.float32)


# ---- Dust ------------------------------------------------------------------------
def dust(folder, count=60000, seed=5):
    """Places where the sun shines, and the colour it has there"""
    c = church()
    if not hasattr(c, "dust"):
        rng = np.random.default_rng(seed)
        p = np.stack([rng.uniform(-4.4, AISLE - .1, count), rng.uniform(WEST + .3, EAST + 3, count), rng.uniform(.2, 13.5, count)], -1)
        light, reach = sunlight(p, c.windows)
        on = light.max(1) > .12
        p, light, reach = p[on], light[on], reach[on]
        on = lit_by(folder).grid.trace(p, np.broadcast_to(SUN, p.shape), np.maximum(reach - .45, 0)) > 1e8
        c.dust = p[on], light[on], rng.uniform(0, 1, (on.sum(), 4))
    return c.dust


def sparks(folder, f, eye, turn, depth, picture):
    """The dust at this moment, before what stands this far off, as a little light on top of
    the picture (0..255): row, column, word"""
    places, light, chance = dust(folder)
    a = 2 * math.pi * f
    away = np.stack([np.sin(a * 3 + chance[:, 0] * 6.28), np.sin(a * 2 + chance[:, 1] * 6.28), np.sin(a * 4 + chance[:, 2] * 6.28)], -1)
    q = (places + away * [.35, .35, .22] - eye) @ turn.T
    z = np.maximum(q[:, 2], .01)
    x, y = np.floor(q[:, 0] / z * FX + WIDTH / 2).astype(int), np.floor(q[:, 1] / z * FY + HEIGHT / 2).astype(int)
    ok = (q[:, 2] > 1.) & (q[:, 2] < 24) & (x >= 0) & (x < WIDTH - 1) & (y >= 0) & (y < HEIGHT)
    k = np.flatnonzero(ok)
    k = k[z[k] < depth[y[k], x[k]] - .1][:300 if HIRES else 700]
    tint = light[k] / np.maximum(light[k].max(1, keepdims=True), 1e-6) * .55 + np.array([.45, .41, .33])
    strong = (30 + 95 * chance[k, 3] ** 2) * np.clip(1.3 - z[k] / 20, .3, 1.1) * (.8 + .2 * np.sin(a * 23 + chance[k, 2] * 40))
    rgb = np.clip(picture[y[k], x[k]] + tint * strong[:, None], 0, 255)
    out = list(zip(y[k].tolist(), x[k].tolist(), rgb565(rgb).tolist()))
    if HIRES:                                   # near ones wider; and points nobody sees, as a gap has 16 bits
        out += [(r, col + 1, w) for (r, col, w), far in zip(out, z[k]) if far < 8]
        out += [(r, WIDTH // 2, int(rgb565(picture[r, WIDTH // 2]))) for r in range(40, HEIGHT, 80)]
    return out


def drawn(tiles, eye, turn, page_of):
    """The picture, 0..255, and how far off everything is"""
    q = seen_by(tiles, eye, turn)
    own, w = look_at(q, shown(q, tiles))
    rgb, depth = np.zeros((HEIGHT, WIDTH, 3)), np.zeros((HEIGHT, WIDTH))
    for k in np.unique(own[own >= 0]):
        t, on = tiles[k // 2], own == k
        low, density, page = page_of(t.piece.number, q[k // 2])
        at = np.rint((w[on] @ t.uv[list(TRIANGLES[k & 1])] - low) * density + MARGIN).astype(int)
        rgb[on] = page[np.clip(at[:, 1], 0, page.shape[0] - 1), np.clip(at[:, 0], 0, page.shape[1] - 1)]
        depth[on] = w[on] @ q[k // 2, list(TRIANGLES[k & 1]), 2] / LAYER[t.piece.facet.layer]
    return rgb, depth


def moments(job):
    """The dust of some pictures"""
    folder, places, parts, pages = job
    c = church()
    tiles, out = [Tile(c.pieces[k], box) for k, box in parts], []
    for f in places:
        eye, turn = camera(f)
        rgb, depth = drawn(tiles, eye, turn, lambda number, _: pages[number])
        out.append(sparks(folder, f, eye, turn, depth, rgb))
    return out


# ---- The film --------------------------------------------------------------------
def extent(p, box):
    """Metres of the texture that a part of a piece takes"""
    s0, s1, t0, t1 = box
    return np.maximum(np.ptp([p.at(p.facet.uv, s, t) for s, t in ((s0, t0), (s1, t0), (s1, t1), (s0, t1))], 0), 1e-3)


def fitting(ready):
    """How fine each piece is in each stretch: what the screen shows of it or, as that is
    too much for ROOM, less, most so where few pixels gain by it.  One version serves all
    stretches, but where it is far finer than what shows there is one of half as many texels
    either way, or a quarter."""
    c, shows = church(), {}
    for number, (tiles, need, count, _, _) in enumerate(ready):
        for (k, box), n, m in zip(tiles, need, count):
            one = shows.setdefault(k, {}).setdefault(number, [np.full(2, .5), 0, np.zeros(2)])
            one[0], one[1], one[2] = np.maximum(one[0], n), one[1] + m, np.maximum(one[2], extent(c.pieces[k], box))
    plans = []
    for k, places in shows.items():
        p = c.pieces[k]
        glass = p.facet.glass
        most, size = np.max([e[0] for e in places.values()], 0), extent(p, p.box)
        worth = (sum(e[1] for e in places.values()) * (WORTH if glass else 1) / (size * most).prod()) ** (1 / 3)
        cap = np.minimum(MOST[glass], 236 / np.max([e[2] for e in places.values()], 0))
        plans.append((k, places, most, size, worth, cap))

    def with_(scale):
        fine, total = [{} for _ in ready], 0
        for k, places, most, size, worth, cap in plans:
            best = np.maximum(np.minimum(most * min(1, scale * worth), cap), .5)
            versions = set()
            for number, (need, _, _) in places.items():
                half = 2 ** max(0, min(2, math.floor(math.log2(math.sqrt((best / need).prod()) / 1.4))))
                fine[number][k] = tuple(np.round(best / half, 2).tolist())
                versions.add(fine[number][k])
            total += sum(2 * np.prod([math.ceil(a * d) + 2 * MARGIN + 1 for a, d in zip(size, v)]) for v in versions)
        return total, fine
    low, high = 0., 1e3
    if with_(high)[0] > ROOM:
        for _ in range(30):
            scale = math.sqrt(max(low, 1e-3) * high)
            low, high = (scale, high) if with_(scale)[0] <= ROOM else (low, scale)
    else:
        low = high
    total, fine = with_(low)
    share = [min(1, math.sqrt((np.array(fine[number][k]) / e[0]).prod())) for k, places, *_ in plans for number, e in places.items()]
    seen = [e[1] for _, places, *_ in plans for e in places.values()]
    order = np.argsort(share)
    at = np.cumsum(np.array(seen)[order]) / sum(seen)
    print("texels: %.1f MB in %d versions of %d pieces; per pixel, along a line, %.2f, half of the picture %.2f or more, a tenth less than %.2f" % (
        total / 1e6, len({e for w in fine for e in w.items()}), len(plans), np.average(share, weights=seen),
        np.array(share)[order][np.searchsorted(at, .5)], np.array(share)[order][np.searchsorted(at, .1)]))
    return fine


def tried(q):
    """Rows and pixels of all triangles the DSP takes, hidden or not"""
    good, p = taken(q)[:, TRIANGLES].all(-1), q[:, TRIANGLES]         # tiles x 2 x 3 corners
    x, y = p[good][..., 0] / p[good][..., 2] * FX + WIDTH / 2, p[good][..., 1] / p[good][..., 2] * FY + HEIGHT / 2
    d = (x[:, 1] - x[:, 0]) * (y[:, 2] - y[:, 0]) - (x[:, 2] - x[:, 0]) * (y[:, 1] - y[:, 0])
    rows = np.maximum(np.minimum(HEIGHT, y.max(1)) - np.maximum(0, y.min(1)), 0)
    wide = np.maximum(np.minimum(WIDTH, x.max(1)) - np.maximum(0, x.min(1)), 0)
    on = (d < 0) & (wide > 0)
    return rows[on].sum(), np.minimum(-d / 2, rows * wide)[on].sum()


def effort(job):
    """How long a stock Falcon with 14 MB takes for some pictures, ms: fitted to Hatari's times"""
    places, parts = job
    c = church()
    tiles, out = [Tile(c.pieces[k], box) for k, box in parts], []
    for f in places:
        q = seen_by(tiles, *camera(f))
        own, _ = look_at(q, shown(q, tiles), True)
        edges = np.diff(np.pad(own, ((0, 0), (1, 0)), constant_values=-1), axis=1) != 0
        rows, pixels = tried(q[shown(q, tiles)]) if PER_ROW else (0, 0)
        out.append(PER_SPAN * (edges & (own >= 0)).sum() + PER_TRIANGLE * len(np.unique(own)) + PER_ROW * rows + PER_PIXEL * pixels + PER_PICTURE)
    return out


def timetable(places, cost):
    """Pictures at a constant speed of flight, each as long as such a one takes, in blanks,
    as a running sum: the player shows a few blanks late, which evens out the rest.  The
    loop closes."""
    cost = np.mean([np.roll(cost, k) for k in range(-2, 3)], 0) / 20
    total = round(SECONDS * 50)
    at, exact = [0], 0.
    while at[-1] < total - 4:
        exact += np.interp(at[-1] / total % 1, np.append(places, 1), np.append(cost, cost[0])) + SPARE
        at.append(round(exact))
    at = np.rint(np.array(at) * total / at[-1]).astype(int)
    return at[:-1] / total, np.diff(at)


def main(out, rate=6.25, sheet=None):
    n = round(SECONDS * rate)
    places = np.arange(n) / n
    church()                                    # its windows are drawn before the processes ask for them
    if sheet:
        n = 40 if HIRES else 24
        places = np.arange(n) / n
        with Pool(WORKERS) as pool:
            illuminate(out, pool)
            needs = pool.map(visible, places, 1)
            keys = sorted({e for _, need in needs for e in need.items()})
            pages = dict(zip(keys, pool.map(paint, [(out, *k) for k in keys], 24)))
            tiles = pool.map(preview, [(out, f, t, {k: pages[k, d] for k, d in need.items()}) for f, (t, need) in zip(places, needs)], 1)
        rows = [np.concatenate(tiles[k:k + 4], 1) for k in range(0, n, 4)]
        Image.fromarray(np.concatenate(rows)).save(sheet)
        return
    c = church()
    jobs = np.array_split(places, STRETCHES)
    with Pool(WORKERS) as pool:
        folder = Path(out) / "light"
        illuminate(folder, pool)
        ready = pool.map(stretch, jobs, 1)
        cost = [e for part in pool.map(effort, [(j, r[0]) for j, r in zip(jobs, ready)], 1) for e in part]
        places, steps = timetable(places, cost)
        n = len(places)
        print("%d pictures of %d to %d blanks, %.2f a second; a picture takes %.0f to %.0f ms, %.0f on average" % (
            n, steps.min(), steps.max(), 50 / steps.mean(), min(cost), max(cost), np.mean(cost)))
        jobs = [places[(places >= k / STRETCHES) & (places < (k + 1) / STRETCHES)] for k in range(STRETCHES)]
        ready = pool.map(stretch, jobs, 1)
        wanted = fitting(ready)
        keys = sorted({e for w in wanted for e in w.items()})
        pages = dict(zip(keys, pool.map(paint, [(folder, *k) for k in keys], 24)))
        points = [p for part in pool.map(moments, [(folder, j, r[0], {k: pages[k, d] for k, d in w.items()}) for j, r, w in zip(jobs, ready, wanted)], 1) for p in part]
    scene = Scene(WIDTH, HEIGHT, 50 / steps.mean())
    scene.steps, scene.close_fit = steps, HIRES
    words = {k: scene.add_lit(dither565(rgb)) for k, (_, _, rgb) in pages.items()}
    objects = []
    for number, ((tiles, _, _, gaps, wrong), fine) in enumerate(zip(ready, wanted)):
        if number:
            scene.new_set()
        objects.append([])
        tiles = [Tile(c.pieces[k], box) for k, box in tiles]
        for layer in LAYER:
            those = [t for t in tiles if t.piece.facet.layer == layer]
            if not those:
                continue
            corners = np.rint(np.array([t.corners for t in those]) * UNITS).astype(int)
            spots, index = np.unique(corners.reshape(-1, 3), axis=0, return_inverse=True)
            first, index = scene.add_object(spots), index.reshape(-1, 4)
            objects[-1].append(layer)
            for t, corner in zip(those, index):
                key = t.piece.number, fine[t.piece.number]
                low, density, _ = pages[key]
                uv = np.rint((t.uv - low) * density + MARGIN).astype(int)
                for f in TRIANGLES:
                    f = list(f)
                    if len(set(corner[f].tolist())) == 3:
                        scene.add_triangle(first + corner[f][::-1], uv[f][::-1], None, words[key])
        print("stretch %2d, %2d pictures: %4d triangles, %4d vertices; at most %d pixels missing, %d in the wrong order" % (
            number + 1, len(jobs[number]), len(scene.tri), scene.vertex_count, gaps, wrong))
    print("%d pictures, %d pieces painted, %d points of dust a picture, at most %d" % (
        n, len(pages), np.mean([len(p) for p in points]), max(len(p) for p in points)))
    dark = np.full((HEIGHT, WIDTH), int(rgb565([112, 82, 62])))    # through hairlines between tiles
    number = 0
    for part, those in enumerate(jobs):
        scene.use(part)
        for f in those:
            eye, turn = camera(f)
            matrices = []
            for layer in objects[part]:
                if layer == "flame%d" % (number & 1):
                    matrices.append([-30000] + [0] * 11)
                else:
                    matrices.append(scene.matrix(turn * LAYER[layer], turn @ -eye * LAYER[layer] * UNITS, FX, FY))
            scene.add_frame(matrices, None, ("dark", dark), front=points[number])
            number += 1
    scene.write(out)


def visible(f):
    """What a single picture shows, and as which pages"""
    eye, turn = camera(f)
    c = church()
    tiles = [Tile(p, p.box) for p in versions(c, [eye]) if p.facet.layer != "flame1"]
    need, count = np.zeros((len(tiles), 2)), np.zeros(len(tiles))
    q = seen_by(tiles, eye, turn)
    resolved(q, *look_at(q, shown(q, tiles)), tiles, need, count)
    share = [.8, 1.] if HIRES else [1., 1.]
    return [(t.piece.number, t.box) for t in tiles], {t.piece.number: tuple(np.minimum(np.maximum(n, .5) * share[t.piece.facet.glass], np.minimum(MOST[t.piece.facet.glass], 236 / extent(t.piece, t.box))).round(2).tolist())
                   for t, n, m in zip(tiles, need, count) if m}


def preview(job):
    folder, f, tiles, pages = job
    tiles = [Tile(church().pieces[k], box) for k, box in tiles]
    eye, turn = camera(f)
    rgb, depth = drawn(tiles, eye, turn, lambda number, _: pages[number])
    for r, col, word in sparks(folder, f, eye, turn, depth, rgb):
        rgb[r, col] = [(word >> 11) * 255 / 31, (word >> 5 & 63) * 255 / 63, (word & 31) * 255 / 31]
    return np.uint8(rgb)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--hires"]
    if len(args) not in (2, 3):
        raise SystemExit(__doc__)
    main(args[0], float(args[1]), *args[2:])
