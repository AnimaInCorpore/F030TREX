"""Package Three.js inputs directly from the exported Falcon model directory."""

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
from blender_seed_data import read_tmd

out = root / "blender/swbf/patrol"
model = out / "model"


def binary(a, dtype):
    return base64.b64encode(np.asarray(a, dtype=dtype).tobytes()).decode()


def png(rgb):
    f = io.BytesIO()
    Image.fromarray(rgb.astype("uint8")).save(f, "PNG")
    return "data:image/png;base64," + base64.b64encode(f.getvalue()).decode()


verts, normals, faces = read_tmd(model / "trex.tmd")
path = (model / "backdrop_path.bin").read_bytes()
_, fx, fy, cy = struct.unpack_from(">4I", path)
frames = (len(path) - 16) // 52
poses = (model / "backdrop_poses.bin").read_bytes()
packed = []
for i in range(frames):
    values = struct.unpack_from(">12iI", path, 16 + 52 * i)
    matrix = np.array(values[:9]).reshape(3, 3) / (2**23 - 1)
    delta = np.frombuffer(poses, ">i2", verts.size, values[-1]).reshape(verts.shape)
    view = (verts + delta) @ matrix.T + values[9:12]
    # Preserve 1/512 metre precision in WebGL camera coordinates.
    packed.append(np.rint(view * np.array([1, -1, -1]) * 512 / 1650))
assert np.max(np.abs(packed)) <= 32767
lights = (model / "backdrop_lights.inc").read_text()
q23 = [
    ((int(w, 16) + 0x800000) % 0x1000000 - 0x800000) / 2**23
    for w in re.findall(r"\$([\da-fA-F]+)", lights)
]
shade = np.clip(
    np.maximum(0, (normals @ matrix.T) @ np.array(q23[:9]).reshape(3, 3).T).sum(1), 0, 1
)
ramp = (
    np.array(
        [
            list(map(int, row.split(",")))
            for row in re.findall(
                r"dc\.w\s+([\d,]+)", (model / "backdrop_ramp.inc").read_text()
            )
        ][:16]
    )
    / 64
    * 1.5
)
cn = np.array([f["normals"] for f in faces]).ravel()
gain = ramp[np.minimum(15, (shade[cn] * 16).astype(int))]
tim = (model / "trex_texture_page_10.tim").read_bytes()
clut = np.frombuffer(tim, "<u2", 256, 20).astype(int)
tex = clut[np.frombuffer(tim, "u1", 65536, len(tim) - 65536).reshape(256, 256)]
atlas = np.stack([((tex >> shift) & 31) * 255 / 31 for shift in (0, 5, 10)], -1)
words = np.fromfile(model / "backdrop_640x400.bin", ">u2").reshape(400, 640).astype(int)
plate = np.stack(
    [
        ((words >> shift) & mask) * 255 / mask
        for shift, mask in ((11, 31), (5, 63), (0, 31))
    ],
    -1,
)
shadow = (model / "backdrop_shadow.bin").read_bytes()
pos = struct.unpack_from(">I", shadow)[0] + 8
for ring in range(3):
    row, count = struct.unpack_from(">Hh", shadow, pos)
    pos += 4
    for j in range(count + 1):
        offset, width = struct.unpack_from(">HH", shadow, pos)
        pos += 4
        x = offset // 2
        region = words[row + j, x : x + 2 * (width + 1)]
        channels = [(region >> s) & m for s, m in ((11, 31), (5, 63), (0, 31))]
        shift = 4 if ring == 0 else 3
        region[:] = (
            ((channels[0] - (channels[0] >> shift)) << 11)
            | ((channels[1] - (channels[1] >> shift)) << 5)
            | (channels[2] - (channels[2] >> shift))
        )
plate = np.stack(
    [((words >> s) & m) * 255 / m for s, m in ((11, 31), (5, 63), (0, 31))], -1
)
data = dict(
    frames=frames,
    # The scene walks several strides; each stride is the clip's duration.
    duration=float(np.load(out / "walk.npz")["duration"])
    * frames
    / len(np.load(out / "walk.npz")["poses"]),
    fx=fx,
    fy=fy,
    verts=len(verts),
    positions=binary(packed, "<i2"),
    corners=binary([f["vertices"] for f in faces], "<u2"),
    uv=binary([f["uv"] for f in faces], "u1"),
    gain=binary(gain, "<f4"),
    atlas=png(atlas),
    plate=png(plate),
)
(out / "web.json").write_text(json.dumps(data, separators=(",", ":")))
