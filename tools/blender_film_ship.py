"""The ships of tools/make_chase_film.py and make_destroyer_film.py: the 2015 game's own
coarse meshes, symmetric, the X-wing's wings open.

  blender -b --factory-startup --python-exit-code 1 --python tools/blender_film_ship.py -- LODBENCH OUT SHIP VERSION...

LODBENCH is the local blender/swbf/lodbench (docs/asset-conversion.md), SHIP xwing or
tiefighter.  Versions: lod5, the game's coarsest, and for the X-wing fine, the same with
LOD4's engines, guns (not their thin barrels) and droid, for near by.  The X-wing's folded upper and lower wings are
turned apart about the ship's axis; the TIE's LOD5 lacks the window, so its frame is
closed and gets a picture of LOD0's.

Nothing is collapsed: Blender's collapse tore these meshes, which consist of many small
parts, open (OPTIMIZATION.md 1.6).  Only what no direction sees is dropped, and what is
almost flat is joined.  The left half is
unwrapped onto one page and the right half is its mirror image, texels included, so
the ship cannot come out lopsided and a texel serves twice.
Writes OUT/SHIP_<version>.obj and .png (256 x 256, with the light that the ship's
own parts keep off each other).
"""
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from PIL import Image

args = sys.argv[sys.argv.index("--") + 1:]
BENCH, OUT, SHIP, VERSIONS = Path(args[0]), Path(args[1]), args[2], args[3:]
FOLDER = BENCH / "export"
OPEN = math.radians(13)             # each wing's way from the folded position
SOURCE = FOLDER / (SHIP + "_mesh.obj")
TEXTURES = dict(                    # of the meshes' groups
    xwing=dict(FuselageShader="T_Fuselage_01_C", Wings="T_Wings_01_C", Astrodroid_mat="T_AstroDroid_02_C",
               pilot="T_XWingCockpit_01_CS"),
    tiefighter=dict(Body_Mat="T_TieFighterBody_01_C", Wings_Mat="T_TieFighterWing_01_C", window=None))[SHIP]
GLASS = 30, 34, 42
FLAT = 5.                           # degrees between triangles that become one polygon
OVER = 4                            # samples per texel and direction


def read(path, lod, names=tuple(TEXTURES)):
    """Corner places, texels and texture number of a LOD's triangles."""
    v, vt, parts, name = [], [], [], None
    for line in open(path):
        w = line.split()
        if not w:
            continue
        if w[0] == "v":
            v.append([float(c) for c in w[1:4]])
        elif w[0] == "vt":
            vt.append([float(c) for c in w[1:3]])
        elif w[0] in ("g", "usemtl"):
            base, _, level = w[1].partition(":")
            base = base.split("_NSclash")[0]
            name = names.index(base) if level == lod and base in names else None
        elif w[0] == "f" and name is not None:
            parts.append(([[int(k) - 1 for k in c.split("/")[:2]] for c in w[1:4]], name))
    f = np.array([p[0] for p in parts])
    return np.array(v)[f[..., 0]], np.array(vt)[f[..., 1]], np.array([p[1] for p in parts])


def pieces(corners):
    """Number of the connected piece of every triangle."""
    index = np.unique(np.rint(corners.reshape(-1, 3) * 500).astype(int), axis=0, return_inverse=True)[1].reshape(-1, 3)
    up = np.arange(index.max() + 1)

    def root(k):
        while up[k] != k:
            up[k] = up[up[k]]
            k = up[k]
        return k
    for a, b, c in index:
        up[root(a)] = root(b)
        up[root(b)] = root(c)
    return np.array([root(t[0]) for t in index])


def opened(corners, kind):
    """The wings with engines and guns turned apart; whole pieces, by where they are."""
    out, wing = corners.copy(), list(TEXTURES).index("Wings")
    number = pieces(corners)
    for k in np.unique(number[kind == wing]):
        mine = (number == k) & (kind == wing)
        x, y, _ = corners[mine].mean((0, 1))
        a = OPEN * np.sign(x) * np.sign(y)
        turn = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        out[mine] = corners[mine] @ turn.T
    return out


def fine():
    """LOD5 with LOD4's engine tubes, guns (but for the barrels, 10 cm thin) and droid.
    Both consist of whole pieces, so there is nothing to join."""
    out = []
    for lod in "lod5", "lod4":
        corners, texels, kind = read(SOURCE, lod)
        number, take = pieces(corners), np.zeros(len(corners), bool)
        for k in np.unique(number):
            mine = number == k
            x, _, z = corners[mine].mean((0, 1))
            part, size = list(TEXTURES)[kind[mine][0]], np.ptp(corners[mine].reshape(-1, 3), 0)
            barrel = abs(x) > 4.5 and size[2] > 3
            detail = part == "Wings" and (abs(x) > 4.5 or z < -5) and not barrel or part == "Astrodroid_mat"
            if lod == "lod4" and (part == "Wings" and (abs(x) > 5.42 or size[:2].max() < .06) or
                                  part == "Astrodroid_mat" and size[0] < .2):
                continue                # plates on the guns, their points, the droid's neck
            take |= mine & (detail == (lod == "lod4"))
        out.append((corners[take], texels[take], kind[take]))
    return [np.concatenate(p) for p in zip(*out)]


def windowed(corners, texels, kind):
    """The TIE with its window: a flat cone on the inner rim of the frame, whose texels
    are places in window_picture()."""
    rim = np.unique(np.rint(corners[(corners[..., 2] > .87).all(1) | (np.abs(corners[..., 2] - .88) < .006).any(1)].reshape(-1, 3) * 1000), axis=0) / 1000
    rim = rim[np.abs(rim[:, 2] - .88) < .006]
    rim = rim[np.argsort(np.arctan2(rim[:, 1], rim[:, 0]))]
    assert len(rim) == 8, rim
    new = np.array([(p, q, (0, 0, .97)) for p, q in zip(rim, np.roll(rim, -1, 0))])
    return (np.concatenate([corners, new]), np.concatenate([texels, new[..., :2] / 1.4 + .5]),
            np.concatenate([kind, np.full(8, list(TEXTURES).index("window"))]))


def window_picture(size=256):
    """LOD0 from ahead, 1.4 m wide, with dark glass."""
    names = "Body_Mat", "Window_Mat"
    corners, texels, kind = read(SOURCE, "lod0", names)
    near = (corners[..., 2].max(1) > .5) & (np.abs(corners[..., :2]).min(1) < .8).all(1)
    corners, texels, kind = corners[near], texels[near], kind[near]
    body = texture(TEXTURES["Body_Mat"])
    tree, image = tree_of(corners), np.zeros((size, size, 3))
    for j in range(size):
        for i in range(size):
            x, y = (np.array([i, size - 1 - j]) + .5) / size * 1.4 - .7
            hit = tree.ray_cast(Vector((x, y, 3)), Vector((0, 0, -1)), 3.)
            image[j, i] = GLASS
            if hit[0] is None or kind[hit[2]]:
                continue
            a, b, c = corners[hit[2]][:, :2]
            u, v = np.linalg.solve(np.array([b - a, c - a]).T, np.array([x, y]) - a)
            uv = np.array([1 - u - v, u, v]) @ texels[hit[2]]
            h, w = body.shape[:2]
            if hit[0][2] > .84:         # not what lies behind the glass
                image[j, i] = body[int((1 - uv[1]) % 1 * h) % h, int(uv[0] % 1 * w) % w]
    return image


def texture(name):
    im = Image.open(FOLDER / (name + ".png")).convert("RGB")
    if im.width > 256:
        im = im.resize((im.width // 2, im.height // 2), Image.Resampling.BOX)
    return np.asarray(im, float)


def sphere(count):
    k = np.arange(count) + .5
    z, a = 1 - 2 * k / count, math.pi * (1 + 5 ** .5) * k
    r = np.sqrt(1 - z * z)
    return np.stack([r * np.cos(a), r * np.sin(a), z], 1)


def tree_of(corners):
    return BVHTree.FromPolygons(corners.reshape(-1, 3).tolist(), np.arange(3 * len(corners)).reshape(-1, 3).tolist(),
                                all_triangles=True)


def seen(corners, tree, directions):
    """Triangles that any direction sees from their front, at any of 21 places."""
    a, b, c = corners.transpose(1, 0, 2)
    normal = np.cross(b - a, c - a)
    normal /= np.linalg.norm(normal, axis=1)[:, None] + 1e-12
    places = [(i + 1 / 3, j + 1 / 3, 5 - i - j + 1 / 3) for i in range(6) for j in range(6 - i)]
    places = np.array(places) / 6
    return np.array([any(tree.ray_cast(Vector(w @ t + n * .004), Vector(d), 30.)[0] is None
                         for w in places for d in directions[directions @ n > .02])
                     for t, n in zip(corners, normal)])


def mirrored(corners):
    return (corners * [-1, 1, 1])[:, ::-1]


def half(corners, texels, kind):
    """What is left of the plane x = 0, cut there, as a Blender mesh."""
    bm = bmesh.new()
    layer = bm.loops.layers.uv.new("game")
    points, index = np.unique(np.rint(corners.reshape(-1, 3) * 2000).astype(int), axis=0, return_inverse=True)
    index = index.reshape(-1, 3)
    own = {}
    vertex = [bm.verts.new(p / 2000) for p in points]
    for t, u, k in zip(index, texels, kind):
        if len(set(t)) < 3 or tuple(sorted(t)) in own:
            continue
        own[tuple(sorted(t))] = 1
        f = bm.faces.new([vertex[i] for i in t])
        f.material_index = int(k)
        for loop, uv in zip(f.loops, u):
            loop[layer].uv = uv
    bmesh.ops.bisect_plane(bm, geom=list(bm.verts) + list(bm.edges) + list(bm.faces), dist=1e-5,
                           plane_co=(0, 0, 0), plane_no=(1, 0, 0), clear_inner=True)
    bmesh.ops.triangulate(bm, faces=list(bm.faces))
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    mesh = bpy.data.meshes.new("half")
    for name in TEXTURES:
        mesh.materials.append(bpy.data.materials.new(name))
    bm.to_mesh(mesh)
    return mesh


def flattened(mesh):
    """The mesh with one polygon for what is flat; the game cuts that where a texture
    begins anew, which does not matter to the page."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(FLAT), use_dissolve_boundaries=False, verts=list(bm.verts),
                             edges=list(bm.edges))
    bmesh.ops.triangulate(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)


def corners_of(mesh, layer):
    v = np.array([p.co[:] for p in mesh.vertices])
    f = np.array([p.vertices[:] for p in mesh.polygons])
    uv = np.array([d.uv[:] for d in mesh.uv_layers[layer].data]).reshape(-1, 3, 2)
    return v, f, uv, np.array([p.material_index for p in mesh.polygons])


def unwrap(mesh):
    """Islands on one page, equally dense."""
    o = bpy.data.objects.new("low", mesh)
    bpy.context.scene.collection.objects.link(o)
    bpy.ops.object.select_all(action="DESELECT")       # all selected ones share the page
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    layer = mesh.uv_layers.new(name="page")
    mesh.uv_layers.active = layer
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(50), island_margin=0, area_weight=.3, correct_aspect=False)
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.average_islands_scale()
    bpy.ops.uv.pack_islands(rotate=True, scale=True, margin_method="FRACTION", margin=1.6 / 256, shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")


def bake(corners, page, source, tree, size=256):
    """The page: the game's texels at the same places of the source, darkened where
    the ship keeps the sky away."""
    from_, game, kind = source
    first, e1, e2 = from_[:, 0], from_[:, 1] - from_[:, 0], from_[:, 2] - from_[:, 0]
    out = np.cross(e1, e2)
    twice = np.linalg.norm(out, axis=1)
    out /= twice[:, None] + 1e-12
    low, high = from_.min(1) - .03, from_.max(1) + .03

    def texel(t, w):
        """Colours at places w of triangle t."""
        p = w @ corners[t]
        near = np.flatnonzero((low < corners[t].max(0)).all(1) & (high > corners[t].min(0)).all(1) & (out @ normal[t] > .9)
                              & (twice > 1e-7))
        best, colours = np.full(len(p), -np.inf), np.zeros((len(p), 3))
        for k in near:
            d = p - first[k]
            u, v = np.cross(d, e2[k]) @ out[k] / twice[k], np.cross(e1[k], d) @ out[k] / twice[k]
            # metres beyond its edges and off its plane
            good = np.minimum(0, np.minimum(np.minimum(u, v), 1 - u - v)) * twice[k] ** .5 - np.abs(d @ out[k])
            mine = good > best
            uv = np.stack([1 - u - v, u, v], 1)[mine]
            uv = np.clip(uv, 0, None)
            uv = uv / uv.sum(1, keepdims=True) @ game[k]
            im = images[kind[k]]
            h, wide = im.shape[:2]
            colours[mine] = im[((1 - uv[:, 1]) % 1 * h).astype(int) % h, (uv[:, 0] % 1 * wide).astype(int) % wide]
            best[mine] = good[mine]
        assert len(near), t
        return colours

    images = [texture(name) if name else window_picture() for name in TEXTURES.values()]
    rays = sphere(160)
    big = size * OVER
    colour, weight = np.zeros((big, big, 3)), np.zeros((big, big))
    dark = np.ones((size, size))
    a, b, c = corners.transpose(1, 0, 2)
    normal = np.cross(b - a, c - a)
    normal /= np.linalg.norm(normal, axis=1)[:, None] + 1e-12

    def inside(t, res, grow):
        """Texels of a triangle and their weights, a little beyond its edges."""
        q = np.stack([page[t][:, 0] * res, (1 - page[t][:, 1]) * res], 1)
        lo, hi = np.maximum(0, np.floor(q.min(0) - grow)).astype(int), np.minimum(res - 1, np.ceil(q.max(0) + grow)).astype(int)
        x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
        e1, e2 = q[1] - q[0], q[2] - q[0]
        d = e1[0] * e2[1] - e1[1] * e2[0]
        if abs(d) < 1e-9:
            return None
        px, py = x + .5 - q[0, 0], y + .5 - q[0, 1]
        u, v = (px * e2[1] - py * e2[0]) / d, (e1[0] * py - e1[1] * px) / d
        w = np.stack([1 - u - v, u, v], -1)
        high = abs(d) / np.array([np.linalg.norm(q[2] - q[1]), np.linalg.norm(e2), np.linalg.norm(e1)])
        ok = (w * high > -grow).all(-1)
        return x[ok], y[ok], w[ok]
    for grow in (2.2 * OVER, 0):            # the margins first, then each triangle's own
        for t in range(len(corners)):
            got = inside(t, big, grow)
            if got is None:
                continue
            x, y, w = got
            if grow:
                free = weight[y, x] == 0
                x, y, w = x[free], y[free], np.clip(w[free], 0, None)
                w /= w.sum(1, keepdims=True)
            colour[y, x] = texel(t, w)
            weight[y, x] = 1
    for grow in 2.2, .5:
        for t in range(len(corners)):
            got = inside(t, size, grow)
            if got is None:
                continue
            ways = rays[rays @ normal[t] > .05]
            power = ways @ normal[t]
            for x, y, w in zip(*got):
                w = np.clip(w, .02, None)
                p = Vector(w / w.sum() @ corners[t] + normal[t] * .012)
                hit = [tree.ray_cast(p, Vector(d), 2.6)[3] for d in ways[::1 if grow < 1 else 4]]
                near = np.array([0 if h is None else 1 - h / 2.6 for h in hit])
                part = power[::1 if grow < 1 else 4]
                dark[y, x] = 1 - (near * part).sum() / part.sum()
    full = lambda m: m.reshape(size, OVER, size, OVER, -1).sum((1, 3))
    rgb = full(colour) / np.maximum(1, full(weight))
    rgb *= (.30 + .70 * dark ** 1.2)[..., None]
    empty = full(weight)[..., 0] == 0
    rgb[empty] = rgb[~empty].mean(0)
    print("page %.0f%% in use, light kept %.2f" % (100 * (~empty).mean(), dark[~empty].mean()))
    return np.uint8(np.clip(rgb, 0, 255))


OUT.mkdir(parents=True, exist_ok=True)
for version in VERSIONS:
    corners, texels, kind = fine() if version == "fine" else read(SOURCE, version)
    if SHIP == "xwing":
        corners = opened(corners, kind)
    else:
        corners, texels, kind = windowed(corners, texels, kind)
    mesh = half(corners, texels, kind)
    v, f, _, _ = corners_of(mesh, "game")
    side = v[f]
    keep = seen(side, tree_of(np.concatenate([side, mirrored(side)])), sphere(300))
    print("%s %s: %d triangles, left half %d, seen %d" % (SHIP, version, len(corners), len(f), keep.sum()))
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.flatnonzero(~keep)], context="FACES")
    bm.to_mesh(mesh)
    v, f, game, k = corners_of(mesh, "game")
    source = v[f], game, k
    flattened(mesh)
    unwrap(mesh)
    v, f, page, _ = corners_of(mesh, "page")
    side = v[f]
    both = np.concatenate([side, mirrored(side)])
    Image.fromarray(bake(side, page, source, tree_of(both))).save(OUT / ("%s_%s.png" % (SHIP, version)))
    with open(OUT / ("%s_%s.obj" % (SHIP, version)), "w") as o:
        o.write("# tools/blender_film_ship.py\n")
        for p in both.reshape(-1, 3):
            o.write("v %.5f %.5f %.5f\n" % tuple(p + 0.))
        for p in np.concatenate([page, page[:, ::-1]]).reshape(-1, 2):
            o.write("vt %.6f %.6f\n" % tuple(p))
        for t in range(len(both)):
            o.write("f " + " ".join("%d/%d" % (3 * t + i, 3 * t + i) for i in (1, 2, 3)) + "\n")
    print("%s_%s: %d triangles, %d vertices" % (SHIP, version, len(both), len(np.unique(np.rint(both.reshape(-1, 3) * 1000), axis=0))))
