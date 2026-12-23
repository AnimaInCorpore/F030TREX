"""Bake the reference's look into a Falcon variant's texture pages, through the Falcon's own drawing.

    C:/Arbeit/triflow/.venv/Scripts/python.exe three-patrol/appearance_bake.py <candidate> [steps] [reference]

Reads the mesh lab's data (blender/swbf/patrol/lab, lab_pack.py / lab_reference.py)
and writes <candidate>_bake_page<k>.png beside it.

The candidate is drawn as the Falcon draws it and as lab.js draws it: the
fixed camera and each sample's model -> camera matrix, nearest texels,
5-bit texels times the per-corner shade gain (red lights through the shade
ramp), floored, clamped. The reference (the game's LOD2 with its 512x512
atlas) is drawn the same way without quantisation, 4x4 supersampled, and
both are composited over the backdrop plate. The candidate's geometry stays
fixed; only its page texels move, by Adam on the mean absolute colour error
over all samples, so detail the low-poly mesh lacks (recesses, small pieces,
panel lines, edges) is painted in where the camera sees it. Floors and
rounding pass gradients straight through.
"""
import json
import sys
from pathlib import Path

import numpy as np
import nvdiffrast.torch as dr
import torch
from PIL import Image

LAB = Path(__file__).resolve().parents[1] / "blender/swbf/patrol/lab"
DEV = "cuda"
SS = 4


def load(name):
    meta = next(v for v in json.loads((LAB / "variants.json").read_text())["variants"] if v["name"] == name)
    blob = (LAB / meta["bin"]).read_bytes()
    get = lambda k: np.frombuffer(blob, meta["arrays"][k]["type"], meta["arrays"][k]["count"], meta["arrays"][k]["offset"])
    V, T = meta["vertices"], meta["triangles"]
    v = dict(meta=meta, base=get("base").reshape(V, 3).astype(np.float32),
             poses=get("poses").reshape(-1, V, 3).astype(np.float32),
             matrix=get("matrix").reshape(-1, 3, 3).astype(np.float32),
             translation=get("translation").reshape(-1, 3).astype(np.float32),
             pose=get("pose").astype(np.int64), corners=get("corners").reshape(T, 3).astype(np.int32),
             normals=get("normals").reshape(T * 3, 3).astype(np.float32),
             uv=get("uv").reshape(T * 3, 2).astype(np.float32), page=get("page").astype(np.int64))
    v["pages"] = [np.asarray(Image.open(LAB / p).convert("RGB"), np.float32) / 255 for p in meta["pages"]]
    t = lambda a, dtype=None: torch.tensor(a, device=DEV, dtype=dtype)
    v["t"] = dict(base=t(v["base"]), poses=t(v["poses"]), matrix=t(v["matrix"]), translation=t(v["translation"]),
                  corners=t(v["corners"]), normals=t(v["normals"]), uv=t(v["uv"]), page=t(v["page"]),
                  tri_c=torch.arange(T * 3, device=DEV, dtype=torch.int32).reshape(T, 3))
    return v


def clip(v, s, scene):
    """Clip coordinates of sample s (nvdiffrast, rows bottom-up)."""
    tt = v["t"]
    p = tt["base"] + tt["poses"][int(v["pose"][s])]
    cam = p @ tt["matrix"][s].T + tt["translation"][s]          # PS1 camera: x right, y down, z ahead
    x, y, z = cam[:, 0], cam[:, 1], cam[:, 2]
    W, H, cy = scene["width"], scene["height"], scene["cy"]
    xc = 2 * scene["fx"] * x / W
    yc = (1 - 2 * cy / H) * z - 2 * scene["fy"] * y / H
    zc = z - 20.0                                               # depth increases with z (near = 10)
    return torch.stack([xc, yc, zc, z], 1)[None].contiguous()


def gains(v, s, scene, lights, ramp):
    n = v["t"]["normals"] @ v["t"]["matrix"][s].T
    shade = torch.clamp(torch.relu(n @ lights.T).sum(1), max=1)
    level = torch.clamp((shade * 16).floor().long(), max=15)
    return ramp[level]                                          # (corners, 3)


def straight(x, f):
    return x + (f(x) - x).detach()


def draw(ctx, v, s, scene, lights, ramp, pages, falcon, res):
    pos = clip(v, s, scene)
    rast, _ = dr.rasterize(ctx, pos, v["t"]["corners"], resolution=res)
    uv, _ = dr.interpolate(v["t"]["uv"][None], rast, v["t"]["tri_c"])
    gain, _ = dr.interpolate(gains(v, s, scene, lights, ramp)[None], rast, v["t"]["tri_c"])
    tid = rast[..., 3].long() - 1
    face_page = torch.where(tid >= 0, v["t"]["page"][tid.clamp(min=0)], torch.full_like(tid, -1))
    colour = torch.zeros(1, res[0], res[1], 3, device=DEV)
    for k, tex in enumerate(pages):
        texel = dr.texture(tex[None], uv, filter_mode="nearest" if falcon else "linear", boundary_mode="clamp")
        colour = torch.where((face_page == k)[..., None], texel, colour)
    texel = colour * 31
    if falcon:
        texel = straight(texel, lambda t: torch.floor(t + 0.5))
    shaded = texel * gain
    if falcon:
        shaded = straight(shaded, torch.floor)
    shaded = torch.maximum(torch.minimum(shaded, torch.full_like(shaded, 31.0)), torch.clamp(texel, max=1.0))
    scale = torch.tensor([1 / 31, 2 / 63, 1 / 31] if falcon else [1 / 31] * 3, device=DEV)
    rgb = shaded * scale
    alpha = (rast[..., 3:4] > 0).float()
    return torch.flip(torch.cat([rgb * alpha, alpha], -1), [1])[0]   # premultiplied, top row first


def main():
    name = sys.argv[1]
    steps = int(sys.argv[2]) if len(sys.argv) > 2 else 600
    ref_name = sys.argv[3] if len(sys.argv) > 3 else "reference"
    scene = json.loads((LAB / "scene.json").read_text())
    lights = torch.tensor(scene["red_lights"], device=DEV, dtype=torch.float32).reshape(3, 3)
    ramp = torch.tensor(np.array(scene["ramp"][:16], np.float32)[:, :3] / 64 * 1.5, device=DEV)
    plate = torch.tensor(np.asarray(Image.open(LAB / scene["plate"]).convert("RGB"), np.float32) / 255, device=DEV)
    W, H = scene["width"], scene["height"]
    ctx = dr.RasterizeCudaContext()
    ref, cand = load(ref_name), load(name)
    ref_pages = [torch.tensor(p, device=DEV) for p in ref["pages"]]
    samples = len(cand["pose"])

    with torch.no_grad():
        targets = []
        for s in range(samples):
            img = draw(ctx, ref, s, scene, lights, ramp, ref_pages, False, [H * SS, W * SS])
            img = torch.nn.functional.avg_pool2d(img.permute(2, 0, 1)[None], SS)[0].permute(1, 2, 0)
            targets.append(img[..., :3] + (1 - img[..., 3:]) * plate)
        targets = torch.stack(targets)

    params = [torch.tensor(p, device=DEV, requires_grad=True) for p in cand["pages"]]
    start = [p.detach().clone() for p in params]
    opt = torch.optim.Adam(params, lr=0.004)

    def error(pages, which):
        total = 0.0
        for s in which:
            img = draw(ctx, cand, s, scene, lights, ramp, pages, True, [H, W])
            total = total + (img[..., :3] + (1 - img[..., 3:]) * plate - targets[s]).abs().mean()
        return total / len(which)

    with torch.no_grad():
        before = float(error([p.clamp(0, 1) for p in params], range(samples)))
    rng = np.random.default_rng(0)
    for step in range(steps):
        batch = rng.choice(samples, 12, replace=False)
        opt.zero_grad()
        loss = error([p.clamp(0, 1) for p in params], batch)
        loss.backward()
        opt.step()
        if step % 100 == 0:
            print("step %4d  batch error %.5f" % (step, float(loss)), flush=True)
    with torch.no_grad():
        after = float(error([p.clamp(0, 1) for p in params], range(samples)))
        moved = [float((p.clamp(0, 1) - q).abs().gt(1 / 62).float().mean()) for p, q in zip(params, start)]
    for k, p in enumerate(params):
        out = LAB / ("%s_bake_page%d.png" % (name, k))
        Image.fromarray(np.clip(np.rint(p.detach().clamp(0, 1).cpu().numpy() * 255), 0, 255).astype(np.uint8)).save(out)
    print("BAKE %s: mean colour error %.5f -> %.5f over %d samples; texels changed: %s"
          % (name, before, after, samples, ", ".join("%.0f%%" % (m * 100) for m in moved)))


if __name__ == "__main__":
    main()
