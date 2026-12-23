"""Pack the local Battlefront LOD0 mesh and walk as a rigid animated glTF."""
import json
import os
from pathlib import Path
import struct
from io import BytesIO

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
PATROL = ROOT / "blender/swbf/patrol"
OUT = PATROL.parent / "whiteout"
OUT.mkdir(exist_ok=True)
TEXTURES = Path(os.getenv("ATAT_TEXTURES", "C:/Arbeit/FrostyToolsuite/headless/out/atat"))
walk = np.load(PATROL / "walk.npz")
names = list(walk["names"])
bind = walk["bind"]
poses = walk["poses"].copy()
count = len(poses)
poses[:, :, 2, 3] -= np.arange(count)[:, None] * 8.5 / count

# FBX rigid part IDs. Most are in model space. The head attachments and
# flexible collar have local origins, even though their FBX binds are identity.
parts = {0: "Head", 1: "Spine", 22: "LeftGun", 45: "RightGun",
         23: "LeftSecGun", 46: "RightSecGun", 47: "Hips"}
for first, limb in [(2, "LeftBack"), (12, "LeftFront"), (25, "RightBack"), (35, "RightFront")]:
    for k, suffix in enumerate(["Foot", "Foot2", "FootDamp", "FootHyd1", "FootHyd2",
                                "Hip", "Leg", "LowLeg", "UpLeg", "UpLegHinge"]):
        parts[first + k] = limb + suffix
parts.update({k: "Neck1" for k in [24, *range(49, 61)]})

bpy.ops.import_scene.fbx(filepath=str(PATROL / "motion/at-at_mesh.fbx"))
pieces, vertices, normals, triangles = [], [], [], []
offset = 0
for obj in bpy.data.objects:
    if not obj.name.startswith("ATAT_") or not obj.name.endswith(":lod0") or "scorch" in obj.name:
        continue
    label = obj.name[5:].split("_")[0]
    page = {"HeadBlaster": "HeadBlasters", "Upperleg": "UpperLeg"}.get(label, label)
    m = obj.data
    m.calc_loop_triangles()
    uv = m.uv_layers[1 if label in ("Body", "Chassi") else 0].data
    # In this export the object-local axes already match the Y-up walk.
    pos = np.array([v.co[:] for v in m.vertices])
    group = np.array([int(obj.vertex_groups[max(v.groups, key=lambda a: a.weight).group]
                         .name.split("_")[-1]) for v in m.vertices])
    loops = np.array([t.loops[:] for t in m.loop_triangles])
    indices = np.array([l.vertex_index for l in m.loops])[loops]
    assert (group[indices] == group[indices[:, :1]]).all()
    cn = np.array([n.vector[:] for n in m.corner_normals])
    tex = np.array([l.uv[:] for l in uv]) * [1, -1] + [0, 1]
    for gid in np.unique(group):
        joint = parts[gid]
        mask = group[indices[:, 0]] == gid
        corner = loops[mask].ravel()
        p = pos[indices[mask].ravel()].copy()
        if gid in (22, 23, 45, 46, 47):
            p += bind[names.index(joint), :3, 3]
        elif joint == "Neck1":
            # Fit the collar between the back plate of the head and the hull.
            p[:, 2] *= 1.53
            p += [0, 16.53, 9.18]
        else:
            p -= [0, .16, 1.34]
        data, ix = np.unique(np.column_stack([p, cn[corner], tex[corner]]), axis=0, return_inverse=True)
        ix = ix.reshape(-1, 3)
        pieces.append((joint, page, data, ix))
        vertices.append(data[:, :3])
        normals.append(data[:, 3:6])
        triangles.append(ix + offset)
        offset += len(data)

# Short-range occlusion in bind space. Retain the FBX split normals at seams.
points, faces = np.vstack(vertices), np.vstack(triangles)
print("LOD0", len(points), "vertices", len(faces), "triangles", points.min(0), points.max(0), flush=True)
tree = BVHTree.FromPolygons(points.tolist(), faces.tolist(), all_triangles=True)
samples = 32
z = np.linspace(-1 + 1/samples, 1 - 1/samples, samples)
phi = np.arange(samples) * 2.39996323
r = np.sqrt(1 - z*z)
dirs = [Vector(v) for v in np.column_stack([r*np.cos(phi), r*np.sin(phi), z])]
def ambient(p, n):
    start = Vector(p) + n * .023
    weighted = total = 0
    for d in dirs:
        w = n.dot(d)
        if w < .05:
            continue
        total += w
        hit = tree.ray_cast(start, d, 2.8)[3]
        if hit is not None:
            weighted += w * (1 - hit / 2.8)
    return 1 - .78 * weighted / max(total, .01)

ao = np.array([ambient(p, Vector(n)) for p, n in zip(points, np.vstack(normals))])
print("Occlusion", np.percentile(ao, [5, 50, 95]), flush=True)

# Standard glTF, with one rigid node per animated joint. Splitting on material
# does not duplicate animation channels. A last key repeats the first exactly.
binary = bytearray()
anim = dict(name="Advance", samplers=[], channels=[])
doc = dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[])], animations=[anim],
           nodes=[], meshes=[], materials=[], textures=[], images=[], accessors=[], bufferViews=[])
def view(raw):
    binary.extend(bytes(-len(binary) % 4))
    doc["bufferViews"].append(dict(buffer=0, byteOffset=len(binary), byteLength=len(raw)))
    binary.extend(raw)
    return len(doc["bufferViews"]) - 1

def accessor(array, kind="f", bounds=False):
    a = np.asarray(array, dtype=kind).reshape(len(array), -1)
    data = dict(bufferView=view(a.tobytes()), count=len(a),
                componentType={"f":5126, "H":5123}[kind], type=["", "SCALAR", "VEC2", "VEC3", "VEC4"][a.shape[1]])
    if bounds:
        data.update(min=a.min(0).tolist(), max=a.max(0).tolist())
    doc["accessors"].append(data)
    return len(doc["accessors"]) - 1

def material(name):
    if name not in pages:
        idx = pages[name] = len(pages)
        with Image.open(TEXTURES / f"T_ATAT{name}_01_CW.png") as source:
            image = source.convert("RGB")
            image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
            jpeg = BytesIO()
            image.save(jpeg, "JPEG", quality=94, optimize=True)
        doc["images"].append(dict(bufferView=view(jpeg.getvalue()), mimeType="image/jpeg"))
        doc["textures"].append(dict(source=idx))
        pbr = dict(baseColorTexture=dict(index=idx), metallicFactor=.26, roughnessFactor=.65)
        doc["materials"].append(dict(name=name, pbrMetallicRoughness=pbr))
    return pages[name]

pages, nodes = {}, {}
time = accessor(np.linspace(0, float(walk["duration"]), count+1), bounds=True)
start = 0
for joint, page, data, ix in pieces:
    if joint not in nodes:
        node = nodes[joint] = len(nodes)
        doc["scenes"][0]["nodes"].append(node)
        doc["meshes"].append(dict(name=joint, primitives=[]))
        j = names.index(joint)
        matrices = poses[:, j] @ np.linalg.inv(bind[j])
        trans = matrices[:, :3, 3]
        rot = np.array([Matrix(m.tolist()).to_quaternion()[:] for m in matrices])[:, [1, 2, 3, 0]]
        for k in range(1, count):
            if rot[k] @ rot[k-1] < 0:
                rot[k] *= -1
        doc["nodes"].append(dict(name=joint, mesh=node, translation=trans[0].tolist(), rotation=rot[0].tolist()))
        for path, values in [("translation", trans), ("rotation", rot)]:
            anim["channels"].append(dict(sampler=len(anim["samplers"]), target=dict(node=node, path=path)))
            anim["samplers"].append(dict(input=time, output=accessor(np.vstack([values, values[:1]]))))
    a = ao[start:start+len(data)]
    start += len(data)
    assert len(data) < 65536
    attrs = dict(POSITION=accessor(data[:, :3], bounds=True), NORMAL=accessor(data[:, 3:6]),
                 TEXCOORD_0=accessor(data[:, 6:]), COLOR_0=accessor(np.repeat(a[:, None], 3, axis=1)))
    doc["meshes"][nodes[joint]]["primitives"].append(
        dict(attributes=attrs, material=material(page), indices=accessor(ix.ravel(), "H")))
binary.extend(bytes(-len(binary) % 4))
doc["buffers"] = [dict(byteLength=len(binary))]
header = json.dumps(doc, separators=(",", ":")).encode()
header += b" " * (-len(header) % 4)
with (OUT / "walker.glb").open("wb") as file:
    file.write(struct.pack("<4sIII4s", b"glTF", 2, 28+len(header)+len(binary), len(header), b"JSON"))
    file.write(header)
    file.write(struct.pack("<I4s", len(binary), b"BIN\0"))
    file.write(binary)
print("Animated nodes", len(nodes), "textures", len(pages))
