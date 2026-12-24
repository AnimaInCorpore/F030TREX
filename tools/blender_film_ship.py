"""The ships of tools/make_chase_film.py: symmetric, the X-wing's wings open.

  blender -b --factory-startup --python-exit-code 1 --python tools/blender_film_ship.py -- LODBENCH OUT SHIP TRIANGLES...

LODBENCH is the local blender/swbf/lodbench (docs/asset-conversion.md), SHIP one of
xwing (the game's LOD4, its folded upper and lower wings turned apart about the
ship's axis) and tiefighter (F030MeshLab's mesh, for smaller ones than that).  Only
the left half goes on: what no direction sees is dropped, the rest collapsed to half
of TRIANGLES and unwrapped onto one page; the right half is its mirror image, texels
included, so the ship cannot come out lopsided and a texel serves twice.
Writes OUT/SHIP_<triangles>.obj and .png (256 x 256, with the light that the ship's
own parts keep off each other, if they are not in it already), for every number.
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
BENCH, OUT, SHIP, BUDGETS = Path(args[0]), Path(args[1]), args[2], [int(a) for a in args[3:]]
OPEN = math.radians(13)             # each wing's way from the folded position
# mesh, its LOD, textures of its groups or materials, and whether to darken them
SOURCE, LOD, TEXTURES, SHADED = dict(
    xwing=("export/xwing_mesh.obj", "lod4", dict(
        FuselageShader="T_Fuselage_01_C", Wings="T_Wings_01_C", Astrodroid_mat="T_AstroDroid_02_C",
        pilot="T_XWingCockpit_01_CS"), True),
    tiefighter=("tiefighter/gap/best.obj", "", dict(page="best"), False))[SHIP]
FOLDER = (BENCH / SOURCE).parent
OVER = 4                            # samples per texel and direction


def read(path, lod):
    """Corner places, texels and texture number of a LOD's triangles."""
    v, vt, parts, names, name = [], [], [], list(TEXTURES), None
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


def sphere(count):
    k = np.arange(count) + .5
    z, a = 1 - 2 * k / count, math.pi * (1 + 5 ** .5) * k
    r = np.sqrt(1 - z * z)
    return np.stack([r * np.cos(a), r * np.sin(a), z], 1)


def tree_of(corners):
    return BVHTree.FromPolygons(corners.reshape(-1, 3).tolist(), np.arange(3 * len(corners)).reshape(-1, 3).tolist(),
                                all_triangles=True)


def seen(corners, tree, directions, share=.03):
    """Triangles that more than a few directions see from their front."""
    a, b, c = corners.transpose(1, 0, 2)
    normal = np.cross(b - a, c - a)
    normal /= np.linalg.norm(normal, axis=1)[:, None] + 1e-12
    keep = np.zeros(len(corners), bool)
    for t in range(len(corners)):
        ways = directions[directions @ normal[t] > .08]
        free = 0
        for w in ((1 / 3, 1 / 3, 1 / 3), (.8, .1, .1), (.1, .8, .1), (.1, .1, .8)):
            p = Vector(w @ corners[t] + normal[t] * .004)
            free += sum(tree.ray_cast(p, Vector(d), 30.)[0] is None for d in ways)
        keep[t] = free > share * 4 * max(1, len(ways))
    return keep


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


def corners_of(mesh, layer):
    v = np.array([p.co[:] for p in mesh.vertices])
    f = np.array([p.vertices[:] for p in mesh.polygons])
    uv = np.array([d.uv[:] for d in mesh.uv_layers[layer].data]).reshape(-1, 3, 2)
    return v, f, uv, np.array([p.material_index for p in mesh.polygons])


def reduced(mesh, target):
    """Collapsed to the target; what lay on the cut stays there."""
    o = bpy.data.objects.new("half", mesh.copy())
    bpy.context.scene.collection.objects.link(o)
    low, high, best = 0., 1., None
    for _ in range(12):                 # the modifier's ratio counts what it can collapse only
        mid = (low + high) / 2
        o.modifiers.clear()
        m = o.modifiers.new("collapse", "DECIMATE")
        m.ratio, m.use_collapse_triangulate = mid, True
        got = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        if len(got.polygons) <= target:
            low, best = mid, bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        else:
            high = mid
    bpy.data.objects.remove(o)
    bm = bmesh.new()
    bm.from_mesh(best)
    for v in bm.verts:
        if v.co.x < .004 or v.co.x < .05 and v.is_boundary:
            v.co.x = 0
    bmesh.ops.dissolve_degenerate(bm, dist=1e-4, edges=list(bm.edges))
    bmesh.ops.triangulate(bm, faces=list(bm.faces))
    # nothing stands on the cut itself
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if all(v.co.x < 1e-6 for v in f.verts)], context="FACES")
    bm.to_mesh(best)
    return best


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


def bake(corners, page, game, kind, tree, size=256):
    """The page: the game's texels, darkened where the ship keeps the sky away."""
    images = []
    for name in TEXTURES.values():
        im = Image.open(FOLDER / (name + ".png")).convert("RGB")
        if im.width > 256:
            im = im.resize((im.width // 2, im.height // 2), Image.Resampling.BOX)
        images.append(np.asarray(im, float))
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
            uv = w @ game[t]
            im = images[kind[t]]
            h, wide = im.shape[:2]
            if grow:
                w = np.clip(w, 0, None)
                uv = w / w.sum(1, keepdims=True) @ game[t]
                free = weight[y, x] == 0
                x, y, uv = x[free], y[free], uv[free]
            colour[y, x] = im[((1 - uv[:, 1]) % 1 * h).astype(int), (uv[:, 0] % 1 * wide).astype(int)]
            weight[y, x] = 1
    for grow in (2.2, .5) if SHADED else ():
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
corners, texels, kind = read(BENCH / SOURCE, LOD)
if SHIP == "xwing":
    corners = opened(corners, kind)
whole = half(corners, texels, kind)
v, f, uv, k = corners_of(whole, "game")
side = v[f]
keep = seen(side, tree_of(np.concatenate([side, mirrored(side)])), sphere(300))
print("%d triangles, left half %d, seen %d" % (len(corners), len(f), keep.sum()))
bm = bmesh.new()
bm.from_mesh(whole)
bm.faces.ensure_lookup_table()
bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.flatnonzero(~keep)], context="FACES")
bm.to_mesh(whole)
for budget in BUDGETS:
    low = reduced(whole, budget // 2)
    unwrap(low)
    v, f, game, k = corners_of(low, "game")
    page = corners_of(low, "page")[2]
    side = v[f]
    both = np.concatenate([side, mirrored(side)])
    Image.fromarray(bake(side, page, game, k, tree_of(both))).save(OUT / ("%s_%d.png" % (SHIP, budget)))
    with open(OUT / ("%s_%d.obj" % (SHIP, budget)), "w") as o:
        o.write("# tools/blender_film_ship.py\n")
        for p in both.reshape(-1, 3):
            o.write("v %.5f %.5f %.5f\n" % tuple(p + 0.))
        for p in np.concatenate([page, page[:, ::-1]]).reshape(-1, 2):
            o.write("vt %.6f %.6f\n" % tuple(p))
        for t in range(len(both)):
            o.write("f " + " ".join("%d/%d" % (3 * t + i, 3 * t + i) for i in (1, 2, 3)) + "\n")
    print("%s_%d: %d triangles, %d vertices" % (SHIP, budget, len(both), len(np.unique(np.rint(both.reshape(-1, 3) * 1000), axis=0))))
