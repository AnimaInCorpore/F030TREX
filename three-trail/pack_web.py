"""Package exported Falcon trail directories for the three.js viewer.

Run: python three-trail/pack_web.py <out.json> <label>=<model dir> [<label>=<model dir> ...]

Each directory holds what tools/blender_export_falcon.py writes (path, poses,
shadow, targets, gestures, lights, ramp) plus trex.tmd. Nothing is recomputed:
the viewer plays the bytes the Falcon plays.
"""
import base64
import io
import json
import re
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
from blender_seed_data import PAGES, UNITS_PER_METRE, page_file, read_tmd  # noqa: E402


def b64(a, dtype):
    return base64.b64encode(np.asarray(a).astype(dtype).tobytes()).decode()


def png(array):
    f = io.BytesIO()
    Image.fromarray(array.astype(np.uint8)).save(f, "PNG")
    return "data:image/png;base64," + base64.b64encode(f.getvalue()).decode()


def clip(label, model):
    path = (model / "backdrop_path.bin").read_bytes()
    lap, fx, fy, cy = struct.unpack_from(">4I", path)
    count = (len(path) - 16) // 52
    records = np.array([struct.unpack_from(">12iI", path, 16 + 52 * i) for i in range(count)])
    bank = np.frombuffer((model / "backdrop_poses.bin").read_bytes(), ">i2")
    # Shadow spans per sample: ellipses of three rings of [y, x0, x1).
    blob = (model / "backdrop_shadow.bin").read_bytes()
    shadow = []
    for i in range(count):
        word, = struct.unpack_from(">I", blob, 4 * i)
        at = (word & 0xFFFFFF) + 8
        rings = []
        for _ in range(3 * ((word >> 24) + 1)):
            y0, last = struct.unpack_from(">Hh", blob, at)
            at += 4
            rows = []
            for j in range(last + 1):
                offset, pairs = struct.unpack_from(">HH", blob, at)
                at += 4
                rows.append([y0 + j, offset // 2, offset // 2 + 2 * (pairs + 1)])
            rings.append(rows)
        shadow.append(rings)
    # DSP targets (run-time gestures), as dense deltas.
    raw = (model / "backdrop_targets.bin").read_bytes()
    n, _ = struct.unpack_from(">HH", raw)
    targets = []
    for k in range(n):
        at, = struct.unpack_from(">I", raw, 4 + 4 * k)
        delta = np.zeros((len(vertices), 3), int)
        while True:
            first, length = struct.unpack_from(">HH", raw, at)
            at += 4
            if not length:
                break
            delta[first:first + length] = np.frombuffer(raw, ">i2", length * 3, at).reshape(-1, 3)
            at += length * 6
        targets.append(b64(delta.ravel(), "<i2"))
    rows = re.findall(r"dc\.w\s+([-\d,]+)\s*; (.*)", (model / "backdrop_gestures.inc").read_text())
    rows = [list(map(int, r.split(","))) + [name] for r, name in rows]
    gestures = [r for r in rows if len(r) > 4]
    cues = [r for r in rows if len(r) == 4]         # sample, row, hold, name
    lights = (model / "backdrop_lights.inc").read_text()
    q23 = [((int(w, 16) + 0x800000) % 0x1000000 - 0x800000) / 2**23
           for w in re.findall(r"\$([\da-fA-F]+)", lights)]
    ramp = [list(map(int, r.split(","))) for r in
            re.findall(r"dc\.w\s+([\d,]+)", (model / "backdrop_ramp.inc").read_text())]
    return dict(label=label, lights=q23[:18], ambient=q23[18:20], ramp=ramp,
                # Exports from before the eased ramps have none this long.
                eased=any(r[3] > 2 for r in gestures), lap=lap, count=count, fx=fx, fy=fy, cy=cy,
                matrices=b64(records[:, :12].ravel(), "<i4"),
                offsets=(records[:, 12] // 2).tolist(), poses=b64(bank, "<i2"),
                shadow=shadow, targets=targets, gestures=gestures, cues=cues)


out = Path(sys.argv[1])
entries = [a.split("=", 1) for a in sys.argv[2:]]
model = Path(entries[-1][1])
vertices, normals, faces = read_tmd(model / "trex.tmd")
clips = [clip(label, Path(directory)) for label, directory in entries]

def atlas_for(model):
    """The pages side by side; the last tile holds the flat TMD colours. Alpha 0
    is palette word 0, which the rasterizer never draws."""
    atlas = np.zeros((256, 256 * 7, 4), int)
    for k, page in enumerate(PAGES):
        tim = page_file(page, model).read_bytes()
        clut = np.frombuffer(tim, "<u2", 256, 20).astype(int)
        tex = clut[np.frombuffer(tim, "u1", 65536, 544).reshape(256, 256)]
        tile = np.stack([(tex >> s) & 31 for s in (0, 5, 10)] + [np.where(tex == 0, 0, 255)], -1)
        tile[..., :3] = (tile[..., :3] * 255 + 15) // 31
        atlas[:, 256 * k:256 * k + 256] = tile
    for k, colour in enumerate(flat):
        atlas[16 * k:16 * k + 16, 256 * 6:] = [*colour, 255]
    return png(atlas)


flat = sorted({f["colour"] for f in faces if f["page"] is None})
uv = []
for f in faces:
    if f["page"] is None:
        uv += [[256 * 6 + 8, 16 * flat.index(f["colour"]) + 8]] * 3
    else:
        uv += [[256 * PAGES.index(f["page"]) + u, v] for u, v in f["uv"]]

words = np.fromfile(root / "TREX/textures/backdrop_640x400.bin", ">u2").reshape(400, 640)
corner_normals = normals[np.array([f["normals"] for f in faces]).ravel()]
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(dict(
    units=UNITS_PER_METRE, pitch=-3.4, eye=3545,
    base=b64(vertices.ravel(), "<i2"), corners=b64([f["vertices"] for f in faces], "<u2"),
    normals=b64(corner_normals.ravel(), "<f4"), uv=b64(uv, "<u2"), atlases=[atlas_for(Path(directory)) for _, directory in entries],
    plate=b64(words, "<u2"), clips=clips),
    separators=(",", ":")))
print(out, out.stat().st_size, "bytes", [c["label"] for c in clips])
