"""Fit a low-poly shell's vertices onto a detailed target surface, keeping its topology.

    python three-patrol/fit_shell.py <low.obj> <target.obj> <out.obj> [steps]
    (needs PyTorch: C:/Arbeit/triflow/.venv/Scripts/python.exe)

The low-poly mesh (an artist LOD collapsed to budget) gives the topology and
edge flow; the target (a higher LOD of the same part) gives the surface.
Only vertex positions move. Loss, per step:
  - two-sided squared distance between area-weighted samples of both
    surfaces (nearest neighbour, the target sampled densely);
  - Laplacian coordinates kept close to the start: local shape is kept;
  - triangle pairs that start out coplanar (a box side split in two) stay
    coplanar: the box keeps its flat sides;
  - X mirror symmetry is enforced exactly by averaging mirror partners.
Prints the mean surface distance both ways (percent of the target's
longest side) before and after.
"""
import sys

import numpy as np
import torch

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"


def load(path):
    V, F = [], []
    for line in open(path):
        if line.startswith("v "):
            V.append([float(c) for c in line.split()[1:4]])
        elif line.startswith("f "):
            idx = [int(c.split("/")[0]) - 1 for c in line.split()[1:]]
            F.extend([idx[0], idx[k], idx[k + 1]] for k in range(1, len(idx) - 1))
    return np.array(V, float), np.array(F, int)


def sample(V, F, n, rng):
    """Area-weighted points on a triangle mesh: face indices and barycentrics."""
    a = V[F[:, 1]] - V[F[:, 0]]
    b = V[F[:, 2]] - V[F[:, 0]]
    area = np.linalg.norm(np.cross(a, b), axis=1) / 2
    faces = rng.choice(len(F), n, p=area / area.sum())
    r1, r2 = rng.random(n), rng.random(n)
    s = np.sqrt(r1)
    bary = np.stack([1 - s, s * (1 - r2), s * r2], 1)
    return faces, bary


def nearest(a, b, chunk=4096):
    """Squared distance from each row of a to its nearest row of b."""
    out = []
    for i in range(0, len(a), chunk):
        out.append(torch.cdist(a[i:i + chunk], b).min(1).values ** 2)
    return torch.cat(out)


def surface_distance(V, F, T, TF, n=20000, seed=1):
    """Mean surface distance both ways, as the OPTIMIZATION.md shape error."""
    rng = np.random.default_rng(seed)
    f, w = sample(V, F, n, rng)
    p = (V[F[f]] * w[..., None]).sum(1)
    f, w = sample(T, TF, n, rng)
    q = (T[TF[f]] * w[..., None]).sum(1)
    P, Q = torch.tensor(p, device=DEVICE), torch.tensor(q, device=DEVICE)
    d = (nearest(P, Q).sqrt().mean() + nearest(Q, P).sqrt().mean()) / 2
    return float(d) / float(np.ptp(T, 0).max()) * 100



def main():
    low, target, out = sys.argv[1:4]
    steps = int(sys.argv[4]) if len(sys.argv) > 4 else 1500
    V0, F = load(low)
    T, TF = load(target)
    extent = float(np.ptp(T, 0).max())
    # Onto the target's box (centre and longest side), as the scene build
    # places a remeshed shell; a learned tool's output is normalised.
    lo, hi, vlo, vhi = T.min(0), T.max(0), V0.min(0), V0.max(0)
    V0 = (V0 - (vlo + vhi) / 2) * ((hi - lo).max() / (vhi - vlo).max()) + (lo + hi) / 2
    V0[:, 0] -= (V0[:, 0].min() + V0[:, 0].max()) / 2 - (lo[0] + hi[0]) / 2
    rng = np.random.default_rng(0)

    # Mirror partners of the start mesh (x -> -x about the target's plane):
    # mutual nearest mirror images within 2% of the size. A symmetric
    # collapse leaves a few vertices without one; they move freely (the
    # scene build bisects and mirrors every shell again).
    plane = (lo[0] + hi[0]) / 2
    m = V0 * [-1, 1, 1] + [2 * plane, 0, 0]
    partner = torch.cdist(torch.tensor(m), torch.tensor(V0)).argmin(1).numpy()
    gap = np.linalg.norm(V0[partner] - m, axis=1) / extent
    paired = (gap < 2e-2) & (partner[partner] == np.arange(len(V0)))
    partner = np.where(paired, partner, np.arange(len(V0)))
    print("mirror pairs: %d of %d vertices paired" % (paired.sum(), len(V0)))
    V0 = np.where(paired[:, None], (V0 + V0[partner] * [-1, 1, 1] + [2 * plane, 0, 0]) / 2, V0)
    before = surface_distance(V0, F, T, TF)

    # Uniform Laplacian and the coplanar triangle pairs.
    n = len(V0)
    edges = {}
    for t, (a, b, c) in enumerate(F):
        for u, v in ((a, b), (b, c), (c, a)):
            edges.setdefault((min(u, v), max(u, v)), []).append(t)
    nbr = [set() for _ in range(n)]
    for u, v in edges:
        nbr[u].add(v)
        nbr[v].add(u)
    rows, cols, vals = [], [], []
    for i in range(n):
        rows.append(i); cols.append(i); vals.append(1.0)
        for j in nbr[i]:
            rows.append(i); cols.append(j); vals.append(-1.0 / len(nbr[i]))
    L = torch.sparse_coo_tensor([rows, cols], torch.tensor(vals, dtype=torch.float64), (n, n)).coalesce().to(DEVICE)

    def normals(V):
        nrm = torch.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]], dim=1)
        return nrm / nrm.norm(dim=1, keepdim=True).clamp_min(1e-12)

    Vt0 = torch.tensor(V0, device=DEVICE)
    N0 = normals(Vt0)
    pairs = np.array([ts for ts in edges.values() if len(ts) == 2])
    flat = pairs[(N0[pairs[:, 0]] * N0[pairs[:, 1]]).sum(1).cpu().numpy() > np.cos(np.radians(2))]

    tf, tw = sample(T, TF, 30000, rng)
    target_pts = torch.tensor((T[TF[tf]] * tw[..., None]).sum(1), device=DEVICE)
    faces, bary = sample(V0, F, 8000, rng)
    faces_t, bary_t = torch.tensor(F[faces], device=DEVICE), torch.tensor(bary, device=DEVICE)
    lap0 = torch.sparse.mm(L, Vt0)
    V = Vt0.clone().requires_grad_(True)
    opt = torch.optim.Adam([V], lr=0.002 * extent)
    partner_t = torch.tensor(partner, device=DEVICE)
    paired_t = torch.tensor(paired, device=DEVICE)
    flip = torch.tensor([-1.0, 1.0, 1.0], dtype=V.dtype, device=DEVICE)
    shift = torch.tensor([2 * plane, 0.0, 0.0], dtype=V.dtype, device=DEVICE)
    for step in range(steps):
        opt.zero_grad()
        S = (V[faces_t] * bary_t[..., None]).sum(1)
        data = (nearest(S, target_pts).mean() + nearest(target_pts, S).mean()) / extent ** 2
        lap = ((torch.sparse.mm(L, V) - lap0) ** 2).sum(1).mean() / extent ** 2
        N = normals(V)
        planar = (1 - (N[flat[:, 0]] * N[flat[:, 1]]).sum(1)).mean() if len(flat) else 0
        loss = data + 0.5 * lap + 0.002 * planar
        loss.backward()
        opt.step()
        with torch.no_grad():                      # exact mirror symmetry
            V.copy_(torch.where(paired_t[:, None], (V + V[partner_t] * flip + shift) / 2, V))
        if step % 300 == 0 or step == steps - 1:
            print("step %4d  data %.3e  laplacian %.3e  planar %.3e" % (step, float(data), float(lap), float(planar)))
    V1 = V.detach().cpu().numpy()
    after = surface_distance(V1, F, T, TF)
    with open(out, "w") as f:
        for v in V1:
            f.write("v %.6f %.6f %.6f\n" % tuple(v))
        for t in F:
            f.write("f %d %d %d\n" % tuple(t + 1))
    print("FIT %s: %d vertices, %d triangles, %d coplanar pairs; surface distance %.2f%% -> %.2f%% of the longest side"
          % (out, len(V0), len(F), len(flat), before, after))


if __name__ == "__main__":
    main()
