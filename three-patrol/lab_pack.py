"""Pack walker variants for the mesh lab page (lab.html).

    python three-patrol/lab_pack.py <name> <model dir> "<label>"     a Falcon model directory
    (lab_reference.py writes the reference from a Blender scene with write_variant below)

A variant is what the Falcon draws: base vertices and the unique pose deltas
(model units), each sample's model -> camera matrix and pose, the corners'
vertices, normals (model space) and texture coordinates, and the texture
pages. The first packed Falcon directory also writes the scene: lens,
lights, shade ramp and the 256x224 backdrop. Everything goes to the ignored
blender/swbf/patrol/lab/ (game-derived).
"""
import json
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "blender/swbf/patrol/lab"


def write_variant(name, label, base, poses, sample_matrix, sample_translation, sample_pose,
                  corners, corner_normals, corner_uv, face_page, pages, stats, region=None):
    """base (V,3) and poses (P,V,3) in model units; sample_* per displayed sample;
    corners (T*3) vertex indices; corner_normals (T*3,3); corner_uv (T*3,2) with v
    from the top; face_page (T) an index into pages, a list of (H,W,3) uint8 images."""
    LAB.mkdir(parents=True, exist_ok=True)
    arrays, blob = {}, bytearray()

    def put(key, a, dtype):
        a = np.ascontiguousarray(a, dtype=dtype)
        while len(blob) % 8:
            blob.append(0)
        arrays[key] = dict(offset=len(blob), count=int(a.size), type=np.dtype(dtype).name)
        blob.extend(a.tobytes())

    put("base", base, "<i2")
    put("poses", poses, "<i2")
    put("matrix", sample_matrix, "<f4")
    put("translation", sample_translation, "<f4")
    put("pose", sample_pose, "<u2")
    put("corners", corners, "<u4")
    put("normals", corner_normals, "<f4")
    put("uv", corner_uv, "<f4")
    put("page", face_page, "<u1")
    if region is not None:
        put("region", region, "<u1")
    from PIL import Image
    page_files = []
    for k, image in enumerate(pages):
        path = "%s_page%d.png" % (name, k)
        Image.fromarray(np.asarray(image, np.uint8), "RGB").save(LAB / path)
        page_files.append(path)
    (LAB / (name + ".bin")).write_bytes(bytes(blob))
    meta = dict(name=name, label=label, vertices=int(len(base)), triangles=int(len(face_page)),
                poses=int(len(poses)), samples=int(len(sample_pose)), pages=page_files,
                bin=name + ".bin", arrays=arrays, stats=stats)
    index_path = LAB / "variants.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {"variants": []}
    index["variants"] = [v for v in index["variants"] if v["name"] != name] + [meta]
    index_path.write_text(json.dumps(index, indent=1))
    print("lab: %s, %d vertices, %d triangles, %d poses, %d samples, %d pages, %.1f MB"
          % (name, len(base), len(face_page), len(poses), len(sample_pose), len(pages), len(blob) / 1e6))


def tim_page(path):
    """A TIM page as the Falcon shows it: 8-bit indices through a 15-bit CLUT."""
    data = path.read_bytes()
    clut = np.frombuffer(data, "<u2", 256, 20).astype(int)
    index = np.frombuffer(data, np.uint8, 65536, len(data) - 65536).reshape(256, 256)
    rgb = np.stack([((clut >> s) & 31) * 255 // 31 for s in (0, 5, 10)], -1)
    return rgb[index].astype(np.uint8)


def write_scene(model):
    """Lens, lights, ramp and backdrop of a 256x224 Falcon model directory."""
    import re
    path = (model / "backdrop_path.bin").read_bytes()
    _, fx, fy, cy = struct.unpack_from(">4I", path)
    words = re.findall(r"\$([\da-fA-F]+)", (model / "backdrop_lights.inc").read_text())
    q23 = [((int(w, 16) + 0x800000) % 0x1000000 - 0x800000) / 2**23 for w in words]
    ramp = [list(map(int, row.split(","))) for row in
            re.findall(r"dc\.w\s+([\d,]+)", (model / "backdrop_ramp.inc").read_text())]
    plate = np.fromfile(model / "backdrop_256x224.bin", ">u2").reshape(224, 256).astype(int)
    rgb = np.stack([((plate >> s) & m) * 255 // m for s, m in ((11, 31), (5, 63), (0, 31))], -1)
    from PIL import Image
    LAB.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb.astype(np.uint8), "RGB").save(LAB / "plate.png")
    scene = dict(width=256, height=224, fx=fx, fy=fy, cy=cy, red_lights=q23[0:9],
                 green_lights=q23[9:18], ambient=q23[18:20], ramp=ramp, plate="plate.png",
                 units_per_metre=1650)
    (LAB / "scene.json").write_text(json.dumps(scene, indent=1))
    print("lab: scene, lens %d/%d" % (fx, fy))


def pack_falcon(name, model, label):
    sys.path.insert(0, str(ROOT / "tools"))
    from blender_seed_data import read_tmd
    base, normals, faces = read_tmd(model / "trex.tmd")
    path = (model / "backdrop_path.bin").read_bytes()
    count = (len(path) - 16) // 52
    pose_bank = (model / "backdrop_poses.bin").read_bytes()
    size = base.size * 2
    offsets = sorted({struct.unpack_from(">12iI", path, 16 + 52 * i)[-1] for i in range(count)})
    poses = np.stack([np.frombuffer(pose_bank, ">i2", base.size, o).reshape(base.shape) for o in offsets])
    matrices, translations, which = [], [], []
    for i in range(count):
        values = struct.unpack_from(">12iI", path, 16 + 52 * i)
        matrices.append(np.array(values[:9]) / (2**23 - 1))
        translations.append(values[9:12])
        which.append(offsets.index(values[-1]))
    pages_used = sorted({f["page"] for f in faces})
    pages = [tim_page(model / ("trex_texture_page_%d.tim" % p)) for p in pages_used]
    corners = np.array([f["vertices"] for f in faces]).ravel()
    corner_normals = normals[np.array([f["normals"] for f in faces]).ravel()]
    uv = (np.array([f["uv"] for f in faces], float).reshape(-1, 2) + 0.5) / 256
    page = np.array([pages_used.index(f["page"]) for f in faces])
    assert len(pose_bank) == len(offsets) * size
    write_variant(name, label, base, poses, matrices, translations, which, corners,
                  corner_normals, uv, page, pages,
                  dict(source="falcon", model=str(model.relative_to(ROOT)).replace("\\", "/"),
                       normals=int(len(normals)), pose_bytes=len(pose_bank)))
    if not (LAB / "scene.json").exists():
        write_scene(model)


if __name__ == "__main__":
    name, model, label = sys.argv[1], Path(sys.argv[2]).resolve(), sys.argv[3]
    pack_falcon(name, model, label)
