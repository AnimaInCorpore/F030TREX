"""Check the trail's baked walk as a rigid skeleton, with Blender's own tools.

Run: blender -b TREX/scene/trex_trail.blend --python tools/blender_check_rig.py

The walk is baked vertex poses (OPTIMIZATION.md 6.6m); nothing in the scene is
rigged. This reads every frame's evaluated mesh and reports:

  * how rigid each body part stays (RMS distance from its best rigid fit)
  * bone lengths over the walk: hip to knee, knee to hock
  * the knee against Blender's IK solver: an armature with the same hip, bone
    lengths and hock target, solved by Blender, compared with the baked knee
  * planted feet: slip of sole vertices that stay on the ground

It changes nothing and saves nothing.
"""
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from blender_seed_data import read_tmd  # noqa: E402
from make_backdrop_path import LEG_JOINTS  # noqa: E402

LOCAL = np.diag([1.0, -1.0, 1.0]) @ np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)
scene = bpy.context.scene
unit = scene["falcon_units_per_metre"]
trex = bpy.data.objects["T-Rex"]
base = read_tmd()[0].astype(float)
x, y, z = base.T


def fit(part, posed):
    """Best rigid transform of a part's rest vertices onto the pose, and its RMS error."""
    flat, now = base[part], posed[part]
    a, _, b = np.linalg.svd((flat - flat.mean(0)).T @ (now - now.mean(0)))
    turn = b.T @ np.diag([1, 1, np.linalg.det(b.T @ a.T)]) @ a.T
    shift = now.mean(0) - turn @ flat.mean(0)
    return turn, shift, np.sqrt((((flat @ turn.T + shift) - now)**2).sum(1).mean())


def limb(side):
    return (side * x > 150) & (z < -3500) & (z > -9500)


PARTS = {"skull": z > 1200, "pelvis": (z < -5500) & (z > -8700) & (y < 1200)}
JOINTS = {}
for side, name in ((-1, "left"), (1, "right")):
    PARTS[name + " shank"] = limb(side) & (y >= 3300) & (y < 5200) & (z < -4400)
    PARTS[name + " metatarsus"] = limb(side) & (y >= 5700) & (y < 6500) & (z < -6600)
    PARTS[name + " toes"] = limb(side) & (y > 6600) & (z > -6300)
    JOINTS[name] = tuple(np.array(LEG_JOINTS[joint]) * [side, 1, 1] for joint in ("hip", "knee", "hock"))

# One armature per leg, in model units: Blender solves the knee.
rigs = {}
for name, (hip, knee, hock) in JOINTS.items():
    data = bpy.data.armatures.new("check " + name)
    rig = bpy.data.objects.new("check " + name, data)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    root = data.edit_bones.new("root")
    root.head, root.tail = (0, 0, 0), (0, 0, 100)
    thigh = data.edit_bones.new("thigh")
    thigh.head, thigh.tail, thigh.parent = Vector(hip), Vector(knee), root
    shank = data.edit_bones.new("shank")
    shank.head, shank.tail, shank.parent, shank.use_connect = Vector(knee), Vector(hock), thigh, True
    bpy.ops.object.mode_set(mode="OBJECT")
    target = bpy.data.objects.new("check target " + name, None)
    scene.collection.objects.link(target)
    ik = rig.pose.bones["shank"].constraints.new("IK")
    ik.target, ik.chain_count, ik.iterations = target, 2, 500
    rigs[name] = (rig, target, Matrix(rig.data.bones["root"].matrix_local))

first, last = scene.frame_start, scene.frame_end
errors = {name: [] for name in PARTS}
lengths = {name: ([], []) for name in JOINTS}
knee_gap = {name: [] for name in JOINTS}
soles = {name: [] for name in JOINTS}
for frame in range(first, last + 1):
    scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    body = trex.evaluated_get(graph)
    mesh = body.to_mesh()
    local = np.array([v.co[:] for v in mesh.vertices])
    world = local @ np.array(body.matrix_world)[:3, :3].T + np.array(body.matrix_world)[:3, 3]
    body.to_mesh_clear()
    posed = local * unit @ LOCAL
    fits = {name: fit(part, posed) for name, part in PARTS.items()}
    for name in PARTS:
        errors[name].append(fits[name][2])
    for name, (hip0, knee0, hock0) in JOINTS.items():
        pr, pd, _ = fits["pelvis"]
        sr, sd, _ = fits[name + " shank"]
        mr, md, _ = fits[name + " metatarsus"]
        hip, knee, hock = pr @ hip0 + pd, sr @ knee0 + sd, mr @ hock0 + md
        lengths[name][0].append(np.linalg.norm(knee - hip))
        lengths[name][1].append(np.linalg.norm(hock - knee))
        rig, target, rest = rigs[name]
        moved = np.eye(4)
        moved[:3, :3], moved[:3, 3] = pr, pd
        rig.pose.bones["root"].matrix = Matrix(moved) @ rest
        target.location = hock
        bpy.context.view_layer.update()
        solved = rig.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones["shank"].head
        knee_gap[name].append(np.linalg.norm(np.array(solved) - knee))
        soles[name].append(world[PARTS[name + " toes"]])

print("\nRigid body check, %d frames (centimetres)" % (last - first + 1))
for name, values in errors.items():
    print("  %-18s %3d vertices, off rigid: mean %.1f, worst %.1f" % (
        name, PARTS[name].sum(), np.mean(values) / unit * 100, np.max(values) / unit * 100))
for name, (thigh, shank) in lengths.items():
    print("  %-5s thigh %.1f to %.1f, shank %.1f to %.1f" % (
        name, min(thigh) / unit * 100, max(thigh) / unit * 100, min(shank) / unit * 100, max(shank) / unit * 100))
    print("  %-5s knee against Blender's IK: mean %.1f, worst %.1f" % (
        name, np.mean(knee_gap[name]) / unit * 100, np.max(knee_gap[name]) / unit * 100))
    path = np.array(soles[name])
    down = (path[:-1, :, 2] < 0.005) & (path[1:, :, 2] < 0.005)
    slip = np.linalg.norm(np.diff(path[:, :, :2], axis=0), axis=2)[down]
    print("  %-5s planted sole vertices: slip mean %.2f, worst %.2f (%d cases)" % (
        name, slip.mean() * 100, slip.max() * 100, len(slip)))
