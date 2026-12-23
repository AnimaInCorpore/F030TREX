"""Skin weights for the trail's walk, from Blender's automatic (bone heat) weighting.

Run: blender -b --factory-startup --python tools/blender_skin_weights.py -- [out file]
     (default TREX/model/trail/skin_weights.bin)

The PS1 walk is morph data: its leg flesh was sculpted for that walk's poses.
tools/make_backdrop_path.py re-poses the legs with a skeleton (OPTIMIZATION.md
6.6m) and needs to know which bone carries which vertex. This builds the rest
mesh and an armature at the generator's joints, lets Blender weight them, and
writes one float32 row per vertex:

  pelvis, rest of the body, then thigh, shank, metatarsus, toes for the left
  leg (model -X) and the same four for the right

Rows sum to 1, and the two sides are made mirror images of each other.
"""
import sys
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from blender_seed_data import read_tmd  # noqa: E402
from make_backdrop_path import LEG_JOINTS  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = Path(args[0]) if args else ROOT / "TREX/model/trail/skin_weights.bin"
UNIT = 1 / 2150.0
COLUMNS = ["pelvis", "body"] + [part + side for side in (".L", ".R")
                                for part in ("thigh", "shank", "metatarsus", "toes")]

base, _, triangles = read_tmd()
base = base.astype(float)
x, y, z = base.T
sole = y.max()


def spine(station):
    """Centre of the body's cross-section at one station along it."""
    near = np.argsort(np.abs(z - station) + 1e6 * ((y > 2600) & (z < -3000)))[:24]   # no legs
    return (0.0, (y[near].min() + y[near].max()) / 2, station)


BONES = {}
stations = [-22300, -17000, -12500, -8500, -4600, -1800, 1000, 3700]
names = ["tail 3", "tail 2", "tail 1", "pelvis", "chest", "neck", "head"]
for name, a, b in zip(names, stations, stations[1:]):
    BONES[name] = (spine(a), spine(b))
for side, tag in ((-1, ".L"), (1, ".R")):
    hip, knee, hock = (tuple(np.array(LEG_JOINTS[name]) * [side, 1, 1]) for name in ("haunch", "knee", "hock"))
    ball, tip = (side * 1041, sole - 250, -6692), (side * 1100, sole - 150, -5100)
    for name, a, b in (("thigh", hip, knee), ("shank", knee, hock), ("metatarsus", hock, ball),
                       ("toes", ball, tip)):
        BONES[name + tag] = (a, b)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
mesh = bpy.data.meshes.new("rest")
mesh.from_pydata((base * UNIT).tolist(), [], [list(t["vertices"]) for t in triangles])
mesh.update()
body = bpy.data.objects.new("rest", mesh)
scene.collection.objects.link(body)
# The PS1 mesh is mirrored against Blender's handedness: make the normals point out.
bpy.context.view_layer.objects.active = body
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.normals_make_consistent(inside=False)
bpy.ops.object.mode_set(mode="OBJECT")

data = bpy.data.armatures.new("skeleton")
rig = bpy.data.objects.new("skeleton", data)
scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for name, (head, tail) in BONES.items():
    bone = data.edit_bones.new(name)
    bone.head, bone.tail = [c * UNIT for c in head], [c * UNIT for c in tail]
bpy.ops.object.mode_set(mode="OBJECT")

bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
rig.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.parent_set(type="ARMATURE_AUTO")

groups = {g.index: g.name for g in body.vertex_groups}
if set(groups.values()) != set(BONES):
    sys.exit("automatic weighting made groups %s" % sorted(groups.values()))
raw = {name: np.zeros(len(base)) for name in BONES}
for vertex in mesh.vertices:
    for element in vertex.groups:
        raw[groups[element.group]][vertex.index] = element.weight
unweighted = int((sum(raw.values()) < 1e-6).sum())
if unweighted:
    sys.exit("automatic weighting left %d vertices without a bone" % unweighted)

weights = np.zeros((len(base), len(COLUMNS)))
for name, values in raw.items():
    weights[:, COLUMNS.index(name) if name in COLUMNS else 1] += values
weights /= weights.sum(axis=1, keepdims=True)
# Mirror images: average every vertex with its partner on the other side.
partner = np.array([np.argmin(((base * [-1, 1, 1] - v)**2).sum(axis=1)) for v in base])
swap = [0, 1, 6, 7, 8, 9, 2, 3, 4, 5]
weights = (weights + weights[partner][:, swap]) / 2
weights /= weights.sum(axis=1, keepdims=True)

OUT.parent.mkdir(parents=True, exist_ok=True)
weights.astype("<f4").tofile(OUT)
print("skin weights: %d vertices, %d columns -> %s" % (*weights.shape, OUT))
for index, name in enumerate(COLUMNS):
    print("  %-14s %4d vertices above 0.5, %4d above 0.05" % (
        name, (weights[:, index] > 0.5).sum(), (weights[:, index] > 0.05).sum()))
