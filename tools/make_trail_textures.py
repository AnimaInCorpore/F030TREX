#!/usr/bin/env python3
"""Revised texture pages for the trail builds (OPTIMIZATION.md 6.6m).

Usage: make_trail_textures.py [output dir]     (default TREX/model/trail)

The PS1 pages stay as they are for every other build. The trail shows the
animal at 17-28 m, about one texel to a pixel, where the PS1 scale noise only
sparkles and the hide is one flat yellow. Written here, per page:

  * the speckle smoothed (a small blur that never crosses a transparent texel)
  * ambient occlusion baked from the rest mesh: creases, armpits, between the
    legs, under the belly; the Falcon's 16 light levels cannot show those
  * countershading: a darker, cooler back with faint bands, a paler belly
  * a little less saturation, so the animal sits in the forest's haze

UVs, transparency (palette word 0) and the TIM layout are unchanged; each page
gets a new 255-colour palette. Teeth, claws and the mouth keep their colours.
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from blender_seed_data import PAGES, read_tmd  # noqa: E402

SOURCE = ROOT / "TREX/textures"
BLUR = 0.75                 # texels
AO_RAYS, AO_REACH = 48, 4300    # per vertex; model units (2 m)
AO_FLOOR = 0.84             # brightness left in a fully occluded crease
BACK, BELLY = (0.80, 0.83, 0.88), (1.22, 1.20, 1.13)
BAND, BAND_PERIOD = 0.18, 2400  # depth of the dorsal bands, spacing along the body
SATURATION = 0.95


def smoothstep(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def occlusion(vertices, normals, triangles):
    """Share of the sky each vertex sees within AO_REACH, cosine weighted."""
    rng = np.random.default_rng(7)
    a, b, c = (vertices[triangles[:, k]].astype(float) for k in range(3))
    e1, e2 = b - a, c - a
    seen = np.zeros(len(vertices))
    for start in range(0, len(vertices), 24):
        idx = np.arange(start, min(start + 24, len(vertices)))
        n = normals[idx]
        # Cosine-weighted directions around each normal.
        u, v = rng.random((2, len(idx), AO_RAYS))
        r, phi = np.sqrt(u), math.tau * v
        t1 = np.cross(n, [0.3, 0.9, 0.1])
        t1 /= np.linalg.norm(t1, axis=1, keepdims=True)
        t2 = np.cross(n, t1)
        d = (r * np.cos(phi))[..., None] * t1[:, None] + (r * np.sin(phi))[..., None] * t2[:, None] \
            + np.sqrt(1 - u)[..., None] * n[:, None]
        o = np.repeat((vertices[idx] + 40 * n)[:, None], AO_RAYS, 1).reshape(-1, 3)
        d = d.reshape(-1, 3)
        # Moeller-Trumbore, every ray against every triangle.
        p = np.cross(d[:, None], e2[None])
        det = (e1[None] * p).sum(-1)
        ok = np.abs(det) > 1e-9
        inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
        s = o[:, None] - a[None]
        uu = (s * p).sum(-1) * inv
        q = np.cross(s, e1[None])
        vv = (d[:, None] * q).sum(-1) * inv
        t = (e2[None] * q).sum(-1) * inv
        hit = ok & (uu >= 0) & (vv >= 0) & (uu + vv <= 1) & (t > 1e-3) & (t < AO_REACH)
        nearest = np.where(hit, t, np.inf).min(axis=1)
        # A near blocker shades more than one at the end of the reach.
        shade = np.where(np.isfinite(nearest), 1 - 0.6 * nearest / AO_REACH, 0)
        seen[idx] = 1 - shade.reshape(len(idx), AO_RAYS).mean(axis=1)
    return seen


def blur(image, weight, sigma):
    """Gaussian blur of the valid texels only (normalised convolution)."""
    radius = max(1, int(3 * sigma + 0.5))
    kernel = np.exp(-0.5 * (np.arange(-radius, radius + 1) / sigma)**2)
    kernel /= kernel.sum()

    def conv(x):
        for axis in (0, 1):
            pad = [(radius, radius) if k == axis else (0, 0) for k in range(x.ndim)]
            y = np.pad(x, pad, mode="edge")
            x = sum(kernel[i] * np.take(y, np.arange(i, i + x.shape[axis]), axis=axis)
                    for i in range(2 * radius + 1))
        return x

    total = conv(weight)
    return conv(image * weight[..., None]) / np.maximum(total, 1e-6)[..., None], total


def rasterize(triangles, per_vertex):
    """Vertex attributes spread over each page's texels through the UVs."""
    channels = per_vertex.shape[1]
    sums = {page: np.zeros((256, 256, channels)) for page in PAGES}
    counts = {page: np.zeros((256, 256)) for page in PAGES}
    for tri in triangles:
        if tri["page"] is None:
            continue
        uv = np.array(tri["uv"], float)
        values = per_vertex[list(tri["vertices"])]
        x0, y0 = np.floor(uv.min(0) - 1).astype(int).clip(0, 255)
        x1, y1 = np.ceil(uv.max(0) + 1).astype(int).clip(0, 255)
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        m = np.array([[uv[1, 0] - uv[0, 0], uv[2, 0] - uv[0, 0]],
                      [uv[1, 1] - uv[0, 1], uv[2, 1] - uv[0, 1]]])
        if abs(np.linalg.det(m)) < 1e-6:
            continue
        w12 = np.linalg.solve(m, np.stack([xs.ravel() - uv[0, 0], ys.ravel() - uv[0, 1]]))
        w = np.vstack([1 - w12.sum(0), w12])
        inside = (w > -0.35).all(0)                 # a texel beyond the edge, for the seams
        w = np.clip(w[:, inside], 0, 1)
        w /= w.sum(0)
        yy, xx = ys.ravel()[inside], xs.ravel()[inside]
        np.add.at(sums[tri["page"]], (yy, xx), (w.T @ values))
        np.add.at(counts[tri["page"]], (yy, xx), 1)
    return sums, counts


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    vertices, normals, triangles = read_tmd()
    tris = np.array([t["vertices"] for t in triangles])
    vertex_normal = np.zeros((len(vertices), 3))
    for t in triangles:
        for corner, vertex in zip(t["normals"], t["vertices"]):
            vertex_normal[vertex] += normals[corner]
    vertex_normal /= np.maximum(np.linalg.norm(vertex_normal, axis=1, keepdims=True), 1e-9)
    ao = occlusion(vertices.astype(float), vertex_normal, tris)
    up = -vertex_normal[:, 1]                       # PS1 Y points down
    attributes = np.column_stack([ao, up, vertices[:, 2], np.abs(vertices[:, 0])])
    sums, counts = rasterize(triangles, attributes)
    print("ambient occlusion: mean %.2f, darkest vertex %.2f" % (ao.mean(), ao.min()))

    for page in PAGES:
        data = bytearray((SOURCE / f"trex_texture_page_{page}.tim").read_bytes())
        clut = np.frombuffer(data, "<u2", 256, 20).copy()
        index = np.frombuffer(data, np.uint8, 65536, 544).reshape(256, 256)
        word = clut[index]
        valid = word != 0
        rgb = np.stack([(word >> s) & 31 for s in (0, 5, 10)], -1) / 31.0

        # Attributes for every valid texel: covered ones, then their neighbours'.
        covered = counts[page] > 0
        attr = np.where(covered[..., None], sums[page] / np.maximum(counts[page], 1)[..., None], 0)
        filled = covered.astype(float)
        for _ in range(12):
            attr, filled = blur(attr, filled, 1.2)
            attr = np.where(covered[..., None], sums[page] / np.maximum(counts[page], 1)[..., None], attr)
            filled = np.maximum((filled > 0.02).astype(float), covered)
        attr, _ = blur(attr, (filled > 0).astype(float), 1.5)
        occl, upness, along, across = np.moveaxis(attr, -1, 0)

        soft, _ = blur(rgb, valid.astype(float), BLUR)
        lum = soft @ [0.299, 0.587, 0.114]
        chroma = soft.max(-1) - soft.min(-1)
        # Teeth, claws (bright or grey, unsaturated) and the mouth (red) keep their colour.
        hide = smoothstep((chroma / np.maximum(soft.max(-1), 1e-3) - 0.22) / 0.2) \
            * (1 - smoothstep((soft[..., 0] / np.maximum(soft[..., 1], 1e-3) - 1.55) / 0.3))

        back = smoothstep((upness + 0.05) / 0.75)
        belly = smoothstep((-upness - 0.25) / 0.6)
        band = 0.5 + 0.5 * np.sin(math.tau * (along + 0.25 * across) / BAND_PERIOD)
        band = BAND * back * smoothstep(band) * smoothstep((600 - along) / 2500)
        tone = (1 + back[..., None] * (np.array(BACK) - 1) + belly[..., None] * (np.array(BELLY) - 1)) \
            * (1 - band[..., None])
        graded = soft * (1 + hide[..., None] * (tone - 1))
        grey = (graded @ [0.299, 0.587, 0.114])[..., None]
        mix = 1 - hide[..., None] * (1 - SATURATION) - hide[..., None] * belly[..., None] * 0.18
        graded = grey + (graded - grey) * mix
        graded *= (AO_FLOOR + (1 - AO_FLOOR) * occl)[..., None]
        graded = np.clip(graded, 0, 1)

        # A new palette: 255 colours for the valid texels, word 0 stays transparent.
        picture = Image.fromarray(np.rint(graded * 255).astype(np.uint8), "RGB")
        quant = picture.quantize(255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        palette = np.array(quant.getpalette()[:765], float).reshape(255, 3)
        r5, g5, b5 = (np.rint(palette[:, k] * 31 / 255).astype(np.uint16) for k in range(3))
        words = r5 | (g5 << 5) | (b5 << 10)
        words[words == 0] = 1 << 10 | 1 << 5 | 1     # black hide is not transparency
        new_clut = np.zeros(256, np.uint16)
        new_clut[1:] = words
        new_index = np.where(valid, np.array(quant, np.uint8) + 1, 0).astype(np.uint8)
        data[20:532] = new_clut.astype("<u2").tobytes()
        data[544:544 + 65536] = new_index.tobytes()
        (out / f"trex_texture_page_{page}.tim").write_bytes(data)
        after = graded[valid] @ [0.299, 0.587, 0.114]
        print("page %d: luminance %.2f -> %.2f, texel-to-texel difference %.3f -> %.3f" % (
            page, lum[valid].mean(), after.mean(),
            np.abs(np.diff(rgb @ [0.299, 0.587, 0.114], axis=1))[valid[:, 1:] & valid[:, :-1]].mean(),
            np.abs(np.diff(graded @ [0.299, 0.587, 0.114], axis=1))[valid[:, 1:] & valid[:, :-1]].mean()))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "TREX/model/trail")
