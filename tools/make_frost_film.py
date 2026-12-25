#!/usr/bin/env python3
"""Frostline: gliders attack two walking ice-drilling rigs on a frozen sea, for ever and
never the same way twice: the tables of TREX/ps1/frost.s for the scene mode of TREX/ps1
(OPTIMIZATION.md 1.6).

  make_frost_film.py OUT_DIR [PICTURES [SEED [LATE]]]

256 x 136 at 12.5 pictures a second.  With PICTURES it writes a film of the battle that
starts with SEED instead, computed by frost_model.py: what the Falcon has to show.  LATE
starts it that many times 192 steps later (LIVE_SEED and LIVE_LATE in the program).

Everything in it is made here: the machines (frost_meshes.py), their page and the
landscape.  So unlike the other films this one may be published.

World: x left, y up, z ahead, where the rigs walk to.  The camera stands still in every
shot, so that the ice can be a painted backdrop too; shadows are flat dark shapes on it.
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
import frost_meshes as meshes  # noqa: E402
import frost_model as model  # noqa: E402
from chase_model import LEVEL, brightness  # noqa: E402
from make_chase_film import by_normal, clouds, unit  # noqa: E402
from make_scene_demo import Scene, dither565, rgb565  # noqa: E402

WIDTH, HEIGHT, ONE, LEVELS = model.WIDTH, model.HEIGHT, model.ONE, 16
UNITS = 400                             # per metre in the DSP's words
SUN = unit([.52, .56, .64])             # to it: the rigs walk towards the light
SLANT = SUN[[0, 2]] / SUN[1]            # how far shadows fall per height
STANCE, LIFTED = 20, 190                # steps of a stride a foot stands; how high it swings, cm
PLATES = []                             # ready ones, for tests
SHADOW = np.array([118, 150, 186.])


class Mesh:
    def __init__(self, part):
        corners, texels = part
        words = np.rint(corners * UNITS).astype(int)
        self.points, index = np.unique(words.reshape(-1, 3), axis=0, return_inverse=True)
        self.faces = index.reshape(-1, 3)
        self.normals = unit(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]))
        self.uv = np.clip(np.rint(texels), 0, 255).astype(int)
        # what shines by itself is on the other page
        self.page = ((texels[..., 0] >= 128) & (texels[..., 1] >= 192)).all(1).astype(int)


# ---- Walking -------------------------------------------------------------------
def foot(k, phase):
    """Where foot k is, from the rig's place; the three of a tripod stand together."""
    out = meshes.rest_leg(k)[1] * 100
    p = (phase + 16 * (k & 1)) % model.PHASES
    reach = STANCE * model.WALK / 2
    if p < STANCE:
        return out + [0, 0, reach - p * model.WALK]
    u = (p - STANCE) / (model.PHASES - STANCE)
    return out + [0, math.sin(u * math.pi) ** 1.5 * LIFTED, reach * (2 * u * u * (3 - 2 * u) - 1)]


def hull(phase):
    """Its rotation and place: it heaves and rolls a little."""
    a = 2 * math.pi * phase / model.PHASES
    roll, pitch = .011 * math.sin(a), .008 * math.sin(2 * a + 1)
    c, s, d, e = math.cos(roll), math.sin(roll), math.cos(pitch), math.sin(pitch)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ np.array([[1, 0, 0], [0, d, -e], [0, e, d]]), np.array([0, 14 * math.sin(2 * a), 0])


SOLID = 1 + 2 * meshes.LEGS             # parts of a rig; the rest are shadows
LONG = 28.                              # metres of a limb's shadow in its mesh


def shade(p):
    """Along the light to the ice"""
    p = np.asarray(p, float)
    return np.stack([p[..., 0] - p[..., 1] * SLANT[0], 0 * p[..., 1], p[..., 2] - p[..., 1] * SLANT[1]], -1)


def rig_poses(fine):
    """Per phase and part: place, axes, is it a shadow"""
    out = []
    for phase in range(model.PHASES):
        turn, move = hull(phase)
        parts, dark = [(move, turn, False)], [(shade(move), np.eye(3), True)]
        for k in range(meshes.LEGS):
            hip, _, away = meshes.rest_leg(k)
            pose = meshes.leg_pose(turn @ hip + move / 100, foot(k, phase) / 100, away)
            parts += [(at * 100, axes, False) for axes, at in pose]
            joints = [shade(at * 100) for _, at in pose] + [shade(foot(k, phase))]
            for a, b in zip(joints, joints[1:]):
                along = (b - a) / (100 * LONG)
                across = unit(np.cross(along, [0, 1, 0]))
                assert np.linalg.norm(along) < 1
                dark.append((a, np.stack([across, along, [0, 0, 0]], -1), True))
        parts += dark if fine else dark[:1]
        out.append([([int(round(v)) for v in at], [[int(round(v * (ONE - 1))) for v in axes[:, c]] for c in range(3)], flat)
                    for at, axes, flat in parts])
    return out


def flat(outline):
    """A dark shape on the ice, seen from above, around its first corner"""
    p = np.array([[outline[0], outline[k], outline[k + 1]] for k in range(1, len(outline) - 1)], float)
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    if n[:, 1].sum() < 0:
        p = p[:, ::-1]
    return p, np.clip(np.abs(p[..., [0, 2]]) * 7, 0, 120)


def hull_outline(most=12):
    """What the hull's shadow looks like"""
    p = shade(meshes.crawler_hull()[0].reshape(-1, 3))[:, [0, 2]]
    a = np.arange(most) * 2 * math.pi / most
    d = np.stack([np.sin(a), np.cos(a)], -1)                    # the corners that reach farthest
    corners = p[(p @ d.T).argmax(0)]
    keep = [k for k in range(most) if np.abs(corners[k] - corners[k - 1]).max() > .05]
    return [(x, 0, z) for x, z in corners[keep]]


def rig_meshes(fine):
    parts = [meshes.crawler_hull(fine)] + [meshes.crawler_upper(fine), meshes.crawler_lower(fine)] * meshes.LEGS + [flat(hull_outline(12 if fine else 7))]
    if fine:
        strip = lambda w, v: (lambda p, t: (p[:, ::-1], t[:, ::-1]))(*flat([(-w, 0, 0), (w, 0, 0), (v, 0, LONG), (-v, 0, LONG)]))
        for _ in range(meshes.LEGS):
            for w, v in ((.95, .9), (.9, .6)):
                p, t = strip(w, v)
                parts.append((p[..., [0, 2, 1]], t))            # along y
    return [Mesh(p) for p in parts]


# ---- The landscape ---------------------------------------------------------------
TOWERS = [(a, far, high, wide, lean) for a, far, high, wide, lean in (
    (-2.90, 620, 190, .060, .10), (-2.62, 480, 120, .050, -.16), (-2.20, 900, 260, .055, .05), (-1.60, 700, 150, .06, .12), (-1.05, 560, 170, .055, -.08),
    (-.62, 820, 300, .060, .06), (-.40, 640, 130, .045, -.15), (.05, 900, 340, .062, -.05), (.33, 600, 140, .05, .14), (.85, 760, 230, .06, -.1),
    (1.35, 520, 130, .055, .12), (1.90, 840, 280, .058, -.06), (2.45, 700, 210, .062, .1), (2.75, 560, 110, .045, -.1), (3.05, 880, 300, .05, .08))]


def landscape(rays, eye):
    """Colour of what is seen from eye (metres) in these directions"""
    d = unit(rays)
    flat_way = np.maximum(np.hypot(d[..., 0], d[..., 2]), 1e-6)
    azimuth, rise = np.arctan2(d[..., 0], d[..., 2]), d[..., 1] / flat_way
    sun = np.clip(d @ SUN, 0, 1)
    # the sky: deep blue above, pale at the horizon, combed clouds
    up = np.clip(rise, 0, 2)[..., None]
    rgb = np.array([196, 220, 236.]) * np.exp(-up / .16) + np.array([58, 116, 184.]) * (1 - np.exp(-up / .16))
    q = np.stack([d[..., 0] / (np.abs(d[..., 1]) + .14), d[..., 2] / (np.abs(d[..., 1]) + .14)], -1)
    comb = np.stack([q[..., 0] * .55 + q[..., 1] * .3, q[..., 1] * 1.7 - q[..., 0] * .8, 0 * q[..., 0]], -1)
    veil = np.clip(clouds(comb + 1.2 * clouds(comb * .7, 3, 3)[..., None], 71) * 2.3 - .98, 0, 1)[..., None]
    rgb = rgb + (np.array([246, 248, 250.]) - rgb) * veil * .85
    rgb = rgb + np.exp((sun - 1) / .02)[..., None] * [120, 104, 70] + np.exp((sun - 1) / .16)[..., None] * [26, 20, 8]
    # a far shore, then towers of blue ice
    ridge = .018 + .050 * clouds(np.stack([np.sin(azimuth) * 3, np.cos(azimuth) * 3, 0 * azimuth], -1), 81, 5) ** 1.6
    slope = clouds(np.stack([azimuth * 14, rise * 60, 0 * azimuth], -1), 83, 4)[..., None]
    shore = np.array([164, 190, 214.]) + (slope - .5) * [70, 60, 46]
    rgb = np.where((rise < ridge)[..., None], shore, rgb)
    for a, far, high, wide, lean in sorted(TOWERS, key=lambda t: -t[1]):
        off = (azimuth - a + math.pi) % (2 * math.pi) - math.pi
        top = (high - eye[1]) / far
        t = np.clip((rise + eye[1] / far) / (top + eye[1] / far), 0, 1.2)
        off = off - lean * wide * t
        rough = .16 * (clouds(np.stack([azimuth * 40, t * 9, 0 * t + a], -1), 87, 3) - .5)
        half = wide * (np.clip(1 - t, 0, 1) ** .7 * .85 + .15 * (t < 1)) * (1 + rough * 2)
        inside = (np.abs(off) < half) & (t < 1 - np.abs(off / wide) * .3) & (rise > -eye[1] / far)
        sunny = off * np.sign(math.sin(math.atan2(SUN[0], SUN[2]) - a)) > (.15 + .5 * rough) * half
        facet = clouds(np.stack([off / wide * 5, t * 7 + off / wide * 2, 0 * t + a], -1), 89, 3)[..., None]
        ice = np.where(sunny[..., None], [206, 232, 244.], [84, 142, 192.]) * (.78 + .44 * facet)
        haze = min(.62, far / 1700)
        ice = ice * (1 - haze) + np.array([190, 214, 232.]) * haze + np.clip(t - .8, 0, 1)[..., None] * 60
        rgb = np.where(inside[..., None], ice, rgb)
    # the ice itself, out to where it meets the haze
    ground = rise < -.0005
    far = np.where(ground, eye[1] / np.maximum(-rise, .0005), 1e5)
    x, z = eye[0] + d[..., 0] / flat_way * far, eye[2] + d[..., 2] / flat_way * far
    place = lambda s, t=1.: np.stack([x / s, z / (s * t), 0 * x], -1)
    fine = np.clip(1.6 - far / 90, 0, 1)
    e = .35
    drift = lambda dx, dz: clouds(np.stack([(x + dx) / 17, (z + dz) / 9, 0 * x], -1), 91, 4) * 2.6 + fine * clouds(np.stack([(x + dx) / 2.1, (z + dz) / 1.2, 0 * x], -1), 93, 3) * .34
    here = drift(0, 0)
    light = np.clip(.80 + ((drift(-e, 0) - here) * SUN[0] + (drift(0, -e) - here) * SUN[2]) / e * 1.5, .42, 1.12)[..., None]
    snow = np.array([222, 233, 244.]) * light + (1 - light) * [0, 14, 40]
    bare = np.clip(clouds(place(34, .6), 95, 4) * 4.2 - 2.45, 0, 1)[..., None]      # swept ice
    crack = np.abs(clouds(place(11), 97, 4) - .5)
    blue = np.array([116, 172, 206.]) * (.86 + .3 * clouds(place(5), 99, 3))[..., None] + np.exp(-(crack / .012) ** 2)[..., None] * 60 * fine[..., None]
    snow = snow * (1 - bare * .75) + blue * bare * .75
    haze = (1 - np.exp(-far / 420))[..., None]
    snow = snow * (1 - haze) + np.array([198, 218, 234.]) * haze
    return np.where(ground[..., None], snow, rgb)


class Camera:
    def __init__(self, eye, goal, lens):
        ahead = unit(np.array(goal, float) - eye)
        right = unit(np.cross(ahead, [0, 1, 0]))
        self.eye, self.turn = np.array(eye) / 100, np.stack([right, np.cross(ahead, right), ahead])
        self.fy, self.fx = model.LENS * lens, .48 * model.ACROSS * lens

    def backdrop(self):
        over = 3
        x = ((np.arange(WIDTH * over) + .5) / over - WIDTH / 2) / self.fx
        y = ((np.arange(HEIGHT * over) + .5) / over - HEIGHT / 2) / self.fy
        x, y = np.meshgrid(x, y)
        rgb = landscape(np.stack([x, y, np.ones_like(x)], -1) @ self.turn, self.eye)
        return dither565(np.clip(rgb, 0, 255).reshape(HEIGHT, over, WIDTH, over, 3).mean((1, 3)))


def shots():
    out = []

    def shot(eye, goal, lens, jitter, seconds, finer=0):
        camera = Camera(eye, goal, lens)
        kind = model.Shot(camera.turn, lens, eye, jitter, [round(v / .08) for v in seconds], finer, len(out))
        kind.camera = camera
        out.append(kind)
    shot((2600, 210, 6200), (-700, 1250, 0), 1.0, (250, 0, 250), (6.0, 2.4))              # both, from the front
    shot((-420, 140, 3500), (60, 1080, 0), 1.0, (120, 0, 120), (4.8, 2.0))                # before its feet
    shot((-4300, 4300, 8200), (-2700, 500, -1800), 1.0, (250, 0, 250), (5.6, 2.4))        # from above
    shot((10900, 420, 1300), (0, 1350, -300), 1.5, (250, 0, 250), (5.2, 2.2))            # far off, a long lens
    shot((2300, 260, -5600), (-700, 1500, 1200), 1.0, (200, 0, 200), (5.0, 2.2))          # from behind, against the light
    shot((-12900, 230, -12000), (-5200, 1450, -3400), 1.0, (150, 0, 150), (5.4, 2.2), 1)  # past the other one
    shot((900, 2350, 10600), (-200, 900, 0), 1.25, (150, 0, 150), (5.0, 2.0))             # where they come in
    return out


def quads(box):
    """A bolt: two crossed quads, 7 m long, seen from both sides"""
    (u0, u1, v0, v1), places, texels = box, [], []
    for side in np.eye(3)[:2] * .17:
        q = [-side, side, side + [0, 0, 7], -side + [0, 0, 7]]
        t = [(u0, v0), (u0, v1), (u1, v1), (u1, v0)]
        for f in ((0, 1, 2), (0, 2, 3), (2, 1, 0), (3, 2, 0)):
            places.append([q[c] for c in f])
            texels.append([t[c] for c in f])
    return np.array(places), np.array(texels, float)


def main(out, film=0, seed=1, late=0):
    scene = Scene(WIDTH, HEIGHT, 12.5)
    scene.depth_most = 1
    page = meshes.page()
    glows = np.zeros((256, 256, 3))
    glows[128:, 128:] = page[128:, 128:]
    glows[:128, :128] = SHADOW + np.random.default_rng(5).normal(0, 2.5, (128, 128, 1))
    tables = []
    glow = np.linspace(0, 1, LEVELS) ** 1.1
    lights = np.array([.40, .47, .60]) + glow[:, None] * np.array([.86, .76, .60])
    for number, rgb in enumerate((page, glows)):
        q = Image.fromarray(np.uint8(np.clip(rgb, 0, 255))).quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        palette, used = np.zeros((256, 3)), np.array(q.getpalette(), float).reshape(-1, 3)
        palette[:len(used)] = used
        scene.add_page(np.asarray(q))
        tables.append([scene.add_clut(rgb565(palette if number else palette * light)) for light in lights][0])
    glider = Mesh(meshes.halo())
    normals = by_normal(glider, 90)
    glider.page = ((glider.uv[..., 0] >= 128) & (glider.uv[..., 1] >= 192)).all(1).astype(int)
    a = np.arange(8) * math.pi / 4
    spot = Mesh(flat([(2.9 * math.sin(v), 0, 2.9 * math.cos(v)) for v in a]))
    bolt = Mesh(quads(meshes.BEAM))
    first = [np.zeros((256, 3)), np.array(Image.fromarray(np.uint8(np.clip(glows, 0, 255))).quantize(
        256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).getpalette(), float).reshape(-1, 3)]
    first[0][:len(first[1])] = first[1]
    beams = [scene.add_clut(rgb565(c)) for c in (first[0], first[0][:, ::-1])][0]       # the gliders' orange, the rigs' blue
    rigs = rig_meshes(True), rig_meshes(False)
    cast = [*rigs[0], *rigs[1], *[glider, spot] * model.GLIDERS, *[bolt] * model.BOLTS]
    for mesh in cast:
        dark = mesh is spot or any(mesh is m for those in rigs for m in those[SOLID:])
        first = scene.add_object(mesh.points)
        for f, uv, p in zip(mesh.faces, mesh.uv, mesh.page):
            p = 1 if dark else int(p)
            scene.add_triangle(first + f[::-1], uv[::-1], beams if mesh is bolt else tables[p], p)
    poses = rig_poses(True), rig_poses(False)
    # the light on a rig's faces, per phase: it always walks the same way
    rows = [[np.array([0 if part[2] else brightness(v) for part, mesh in zip(parts, those)
                       for v in (mesh.normals @ (np.array(part[1]) / ONE)) @ SUN], np.uint8) for parts in poses[k]] for k, those in enumerate(rigs)]
    kinds = shots()
    motes = np.random.default_rng(78).integers(0, model.BOX, (model.MOTES, 3)).tolist()
    whites = [np.array([250, 252, 255.]) * (1 - .03 * k) for k in range(8)]
    shades = [int(rgb565(c)) for c in whites + [np.array(c, float) for c in (
        (255, 250, 210), (255, 214, 110), (255, 150, 50), (190, 80, 30), (255, 255, 255), (244, 248, 252), (228, 236, 244), (210, 222, 234))]]
    with Pool(7) as pool:
        plates = PLATES or pool.map(Camera.backdrop, [s.camera for s in kinds])
    battle = model.Battle(kinds, normals, poses, [[int(v) for v in g * 100] for g in meshes.GUNS], SUN, motes, seed, late)
    battle.slant = [round(v * ONE) for v in SLANT]
    battle.falls = {0: (0, 2, 4), 16: (1, 3, 5)}
    battle.feet = [[[int(round(v)) for v in foot(k, p)] for k in range(meshes.LEGS)] for p in range(model.PHASES)]
    print("%d triangles, %d vertices, %d objects, %d groups of like faces" % (len(scene.tri), scene.vertex_count, len(cast), len(normals)))
    for _ in range(film):
        battle.step()
        p = battle.picture()
        shot = kinds[p["shot"]]
        level = [rows[k][p["phases"][k]] for k in (0, 1)]
        for row in p["levels"]:
            level += [np.array(row, np.uint8), np.zeros(len(spot.faces), np.uint8)]
        level.append(np.repeat(np.array(p["kinds"], np.uint8), len(bolt.faces)))
        scene.add_frame(p["matrices"], None, (shot.plate, plates[shot.plate]), level=np.concatenate(level),
                        front=[(at // WIDTH, at % WIDTH, shades[k]) for at, k in p["points"]])

    def live(o, raw):
        def halves(at):                 # of a long word
            return at >> 16, at & 0xFFFF

        def offset(data):
            place = raw("LV_x", data)
            o.eq.pop()
            return place
        assert len(bolt.faces) == 8
        o.add("LV_SPLINE", "H", [w for row in model.SPLINE for w in row])
        o.add("LV_COMPASS", "H", [w for pair in model.COMPASS for w in pair])
        o.add("LV_HEIGHTS", "H", [w for row in model.HEIGHTS for w in row])
        o.add("LV_GLIDER", "H", [w for k, (azimuth, stage) in enumerate(model.START)
                                 for w in (azimuth, stage, model.BAND[k], model.NEAR_BAND[k], model.TARGET[k])])
        o.add("LV_SUN", "H", battle.sun)
        o.add("LV_SLANT", "H", battle.slant)
        o.add("LV_FLAT_AXES", "H", [ONE - 1, 0, 0, 0, 0, 0, 0, 0, ONE - 1])
        o.add("LV_GUNS", "H", [v for g in battle.guns for v in g])
        o.add("LV_FEET", "H", [v for phase in (0, model.PHASES // 2) for k in battle.falls[phase] for v in battle.feet[phase][k]])
        o.add("LV_SHADES", "H", shades)
        o.add("LV_MOTES_AT", "H", [w for mote in motes for w in mote])
        o.add("LV_NORMALS", "H", [w for n, count in normals for w in (*n, count - 1)])
        o.add("LV_LEVEL", "B", LEVEL)
        drift = (model.WIND[0], model.WIND[1], model.WIND[2] - model.WALK)
        o.add("LV_SHOTS", "H", [w for s, plate in zip(kinds, plates) for w in (
            *sum(s.view, []), *(sum(v * d for v, d in zip(row, drift)) >> 15 for row in s.view), *s.eye, *s.jitter, *s.length, s.finer,
            *halves(offset(np.asarray(plate).astype(">u2").tobytes())))])
        table = []
        for those, light in zip(poses, rows):
            wide = len(light[0]) + -len(light[0]) % 4
            table += [SOLID, len(those[0]) - SOLID, len(light[0]), wide, len(those[0]) * 24,
                      *halves(offset(np.array([[*at, *sum(axes, [])] for parts in those for at, axes, _ in parts]).astype(">i2").tobytes())),
                      *halves(offset(b"".join(np.pad(row, (0, wide - len(row))).tobytes() for row in light)))]
        o.add("LV_RIGS", "H", table)
        return [("LV_" + name, value) for name, value in (
            ("PACE", 1), ("KNOT", model.KNOT), ("AHEAD", model.AHEAD), ("AROUND", model.AROUND), ("LEG", model.LEG), ("APART", model.APART), ("LIFT", model.LIFT),
            ("SIDE", model.SIDE), ("OVER", model.OVER), ("UNDER", model.UNDER), ("GLIDERS", model.GLIDERS), ("WALK", model.WALK), ("PHASES", model.PHASES),
            ("OTHER_X", model.OTHER[0]), ("OTHER_Z", model.OTHER[2]), ("OTHER_PHASE", model.OTHER_PHASE), ("BOLTS", model.BOLTS), ("BOLT_STEP", model.BOLT_STEP),
            ("FAR", model.FAR), ("REACH", model.REACH), ("FIRES", sum(1 << s for s in model.FIRES)), ("SPARKS", model.SPARKS), ("SPARK_LIFE", model.SPARK_LIFE), ("FALL", model.FALL),
            ("WIND_X", model.WIND[0]), ("WIND_Y", model.WIND[1]), ("WIND_Z", model.WIND[2]), ("MOTES", model.MOTES), ("ACROSS", model.ACROSS),
            ("BOX_X", model.BOX[0]), ("BOX_Y", model.BOX[1]), ("BOX_Z", model.BOX[2]), ("SHOT_COUNT", len(kinds)), ("GROUPS", len(normals)), ("SPOT_FACES", len(spot.faces)))]
    if out:
        scene.write(out, None if film else live)
    return scene, kinds, plates


if __name__ == "__main__":
    if not 2 <= len(sys.argv) <= 5:
        raise SystemExit(__doc__)
    main(sys.argv[1], *map(int, sys.argv[2:]))
