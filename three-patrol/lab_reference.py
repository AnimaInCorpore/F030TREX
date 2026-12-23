"""Write a Blender walker scene to the mesh lab without the Falcon's limits.

Run: blender -b <afterglow..._lo.blend> --python three-patrol/lab_reference.py -- <name> "<label>" [object]

The transform is blender_export_falcon.py's: model units are the mesh over
the scene's falcon_units_per_metre in PS1 axes, and each sample has the
model -> PS1 camera matrix and translation of the fixed camera. Unlike the
Falcon export nothing is limited or quantised except the 16-bit model
units: the corners keep Blender's own normals, the texture coordinates are
floats and each material's first image is the page at full resolution.
"""
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab_pack import write_variant  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
NAME, LABEL = args[0], args[1]
OBJECT = args[2] if len(args) > 2 else "ATAT"
TO_BLENDER = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)
LOCAL = np.diag([1.0, -1.0, 1.0]) @ TO_BLENDER
CAMERA_AXES = np.diag([1.0, -1.0, -1.0])

scene = bpy.context.scene
scale = 1.0 / scene["falcon_units_per_metre"]
obj, camera = bpy.data.objects[OBJECT], scene.camera
assert (scene.render.resolution_x, scene.render.resolution_y) == (256, 224), "a 256x224 scene"
first, last = scene.frame_start, scene.frame_end
scene.frame_set(first)
cam = np.array(camera.matrix_world)
to_camera = CAMERA_AXES @ cam[:3, :3].T

# Rest mesh: the basis shape.
obj.show_only_shape_key, obj.active_shape_key_index = True, 0
depsgraph = bpy.context.evaluated_depsgraph_get()
rest = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph))
obj.show_only_shape_key = False
rest.calc_loop_triangles()
base = np.rint(np.array([v.co[:] for v in rest.vertices]) / scale @ LOCAL)
assert np.abs(base).max() < 32767
tris = rest.loop_triangles
loops = np.array([t.loops[:] for t in tris]).ravel()
corners = np.array([t.vertices[:] for t in tris]).ravel()
normals = np.array([n.vector[:] for n in rest.corner_normals])[loops] @ LOCAL
uv_data = rest.uv_layers.active.data
uv = np.array([uv_data[l].uv[:] for l in loops])
uv[:, 1] = 1 - uv[:, 1]                      # v from the top, as on the TIM pages
pages, page_of_material = [], []
for material in rest.materials:
    image = next(n.image for n in material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image)
    w, h = image.size
    pixels = np.array(image.pixels[:], np.float32).reshape(h, w, -1)[::-1, :, :3]
    page_of_material.append(len(pages))
    pages.append(np.clip(np.rint(pixels * 255), 0, 255).astype(np.uint8))
face_page = np.array([page_of_material[t.material_index] for t in tris])
# Regions for the per-part scores: 1 head, 2 body, 0 the rest (by each vertex's joint).
region = np.zeros(len(corners), np.uint8)
if "rig_part" in rest.attributes and "rig_joints" in obj:
    import json
    joints = {int(k): v for k, v in json.loads(obj["rig_joints"]).items()}
    part = np.zeros(len(rest.vertices), int)
    rest.attributes["rig_part"].data.foreach_get("value", part)
    name = np.array([joints[p] for p in part], dtype=object)[corners]
    region[name == "Head"] = 1
    region[name == "Spine"] = 2

pose_index, poses, matrices, translations, which = {}, [], [], [], []
for frame in range(first, last + 1):
    scene.frame_set(frame)
    world = np.array(obj.matrix_world)
    matrices.append((to_camera @ world[:3, :3] @ LOCAL).ravel())
    translations.append(to_camera @ (world[:3, 3] - cam[:3, 3]) / scale)
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    shaped = evaluated.to_mesh()
    model = np.rint(np.array([v.co[:] for v in shaped.vertices]) / scale @ LOCAL)
    evaluated.to_mesh_clear()
    delta = (model - base).astype(np.int16)
    key = delta.tobytes()
    if key not in pose_index:
        pose_index[key] = len(poses)
        poses.append(delta)
    which.append(pose_index[key])

write_variant(NAME, LABEL, base, np.stack(poses), matrices, translations, which, corners,
              normals, uv, face_page, pages,
              dict(source="blender", blend=Path(bpy.data.filepath).name), region=region)
