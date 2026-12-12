"""SDF -> triangle mesh: narrow-band sampling + naive surface nets + Newton projection onto the true surface.

Surface nets gives one vertex per surface cell (well-shaped quads, no MC ambiguity cases); projecting each vertex
onto f = 0 with the analytic gradient makes the mesh sit exactly on the surface, so normals from the SDF gradient
are exact too. Vertex count ~ area / h^2.
"""

from __future__ import annotations

import time

import numpy as np

# cell corner offsets and the 12 cell edges (corner index pairs)
_CORNERS = np.array([[i, j, k] for k in (0, 1) for j in (0, 1) for i in (0, 1)])
_EDGES = [(a, b) for a in range(8) for b in range(a + 1, 8) if np.abs(_CORNERS[a] - _CORNERS[b]).sum() == 1]


def _eval(f, P, chunk=600_000):
    out = np.empty(len(P), dtype=np.float32)
    for s in range(0, len(P), chunk):
        p = P[s:s + chunk]
        out[s:s + chunk] = f(p[:, 0], p[:, 1], p[:, 2])
    return out


def gradient(f, P, eps=0.01):
    g = np.empty_like(P)
    for a in range(3):
        d = np.zeros(3)
        d[a] = eps
        g[:, a] = (_eval(f, P + d) - _eval(f, P - d)) / (2 * eps)
    return g


def sample(f, lo, hi, h, block=8, verbose=True):
    """Sample f on a regular grid (spacing h) over [lo, hi], evaluating finely only near the surface."""
    lo = np.asarray(lo, dtype=np.float64)
    n = np.ceil((np.asarray(hi) - lo) / h).astype(int) + 1
    nb = np.ceil((n - 1) / block).astype(int)
    n = nb * block + 1
    t0 = time.time()
    # coarse pass at block corners
    H = h * block
    cg = np.stack(np.meshgrid(*[lo[a] + np.arange(nb[a] + 1) * H for a in range(3)], indexing="ij"), -1)
    cd = _eval(f, cg.reshape(-1, 3)).reshape(cg.shape[:3])
    reach = H * np.sqrt(3) * 1.15 + h
    corner = np.stack([cd[i:i + nb[0], j:j + nb[1], k:k + nb[2]] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    active = (np.abs(corner).min(axis=0) < reach) | ((corner.min(axis=0) < 0) & (corner.max(axis=0) > 0))
    # default value for inactive regions: sign of the nearest coarse sample, magnitude H
    D = np.empty(tuple(n), dtype=np.float32)
    ci = np.minimum((np.arange(n[0]) + block // 2) // block, nb[0])
    cj = np.minimum((np.arange(n[1]) + block // 2) // block, nb[1])
    ck = np.minimum((np.arange(n[2]) + block // 2) // block, nb[2])
    D[:] = np.sign(cd[np.ix_(ci, cj, ck)]) * H
    idx = np.argwhere(active)
    b = np.arange(block + 1)
    off = np.stack(np.meshgrid(b, b, b, indexing="ij"), -1).reshape(-1, 3)
    for s in range(0, len(idx), 2048):
        bi = idx[s:s + 2048]
        g = (bi[:, None, :] * block + off[None, :, :]).reshape(-1, 3)
        vals = _eval(f, lo + g * h)
        D[g[:, 0], g[:, 1], g[:, 2]] = vals
    if verbose:
        print(f"    grid {tuple(n)}  active blocks {len(idx)}/{active.size}  {time.time() - t0:.1f}s")
    return D, lo, h


def surface_nets(D, lo, h):
    """Return (vertices, quads) from a sampled field. Quads index vertices, wound outward (CCW from outside)."""
    s = D < 0
    nx, ny, nz = D.shape
    cs = (nx - 1, ny - 1, nz - 1)
    cnt = np.zeros(cs, dtype=np.int32)
    for a, b in ((0, 1), (0, 0)):
        pass
    corner_in = [s[c[0]:c[0] + cs[0], c[1]:c[1] + cs[1], c[2]:c[2] + cs[2]] for c in _CORNERS]
    cnt = sum(ci.astype(np.int8) for ci in corner_in)
    active = (cnt > 0) & (cnt < 8)
    ai = np.argwhere(active)
    vid = -np.ones(cs, dtype=np.int64)
    vid[active] = np.arange(len(ai))
    # vertex = mean of edge crossings
    acc = np.zeros((len(ai), 3))
    num = np.zeros(len(ai))
    corner_val = [D[c[0]:c[0] + cs[0], c[1]:c[1] + cs[1], c[2]:c[2] + cs[2]][active] for c in _CORNERS]
    for a, b in _EDGES:
        va, vb = corner_val[a], corner_val[b]
        m = (va < 0) != (vb < 0)
        t = np.where(m, va / np.where(m, va - vb, 1.0), 0.0)
        pa = _CORNERS[a]
        pb = _CORNERS[b]
        p = pa[None, :] + t[:, None] * (pb - pa)[None, :]
        acc += np.where(m[:, None], p, 0.0)
        num += m
    V = lo + (ai + acc / np.maximum(num, 1)[:, None]) * h
    quads = []
    # for each grid edge with a sign change, connect the 4 cells around it
    for axis in range(3):
        sl0 = [slice(None)] * 3
        sl1 = [slice(None)] * 3
        sl0[axis] = slice(0, -1)
        sl1[axis] = slice(1, None)
        e_in = s[tuple(sl0)]
        e_out = s[tuple(sl1)]
        change = e_in != e_out
        u, v = [a for a in range(3) if a != axis]
        e = np.argwhere(change)
        # keep edges whose 4 neighbour cells exist
        ok = (e[:, u] > 0) & (e[:, v] > 0) & (e[:, u] < D.shape[u] - 1) & (e[:, v] < D.shape[v] - 1)
        e = e[ok]
        inside_first = e_in[tuple(e.T)]
        c = []
        for du, dv in ((-1, -1), (0, -1), (0, 0), (-1, 0)):
            q = e.copy()
            q[:, u] += du
            q[:, v] += dv
            c.append(vid[tuple(q.T)])
        q = np.stack(c, axis=1)
        # orientation: normal along +axis when the first sample is inside
        flip = ~inside_first
        q[flip] = q[flip][:, ::-1]
        if (axis == 1):  # (u, v) = (0, 2) is left-handed w.r.t. +y
            q = q[:, ::-1]
        quads.append(q)
    Q = np.concatenate(quads)
    Q = Q[(Q >= 0).all(axis=1)]
    return V, Q


def project(f, V, iters=4, h=0.5):
    for _ in range(iters):
        d = _eval(f, V).astype(np.float64)
        g = gradient(f, V, eps=h * 0.05)
        gg = (g * g).sum(1) + 1e-12
        step = (d / gg)[:, None] * g
        # don't let a vertex leave its neighbourhood (thin features / steep fields)
        ln = np.linalg.norm(step, axis=1, keepdims=True)
        with np.errstate(divide='ignore', invalid='ignore'):
            step = np.where(ln > h, step * (h / np.maximum(ln, 1e-12)), step)
        V = V - step
    return V


def triangulate(V, Q):
    a, b, c, d = Q.T
    d1 = ((V[a] - V[c]) ** 2).sum(1)
    d2 = ((V[b] - V[d]) ** 2).sum(1)
    t1 = np.where(d1[:, None] <= d2[:, None], np.stack([a, b, c], 1), np.stack([a, b, d], 1))
    t2 = np.where(d1[:, None] <= d2[:, None], np.stack([a, c, d], 1), np.stack([b, c, d], 1))
    T = np.concatenate([t1, t2])
    # drop degenerate triangles
    area = np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1)
    return T[area > 1e-10]


def mesh(f, lo, hi, h, color_fn=None, verbose=True):
    """Full pipeline -> dict(positions, normals, indices, colors?)."""
    t0 = time.time()
    D, lo, h = sample(f, lo, hi, h, verbose=verbose)
    V, Q = surface_nets(D, lo, h)
    if len(V) == 0:
        raise ValueError("empty mesh")
    V = project(f, V, h=h)
    T = triangulate(V, Q)
    N = gradient(f, V, eps=h * 0.05)
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
    # make sure the winding agrees with the normals (CCW seen from outside)
    fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    avg = N[T[:, 0]] + N[T[:, 1]] + N[T[:, 2]]
    wrong = (fn * avg).sum(1) < 0
    T[wrong] = T[wrong][:, ::-1]
    # drop unreferenced vertices
    used = np.zeros(len(V), dtype=bool)
    used[T.ravel()] = True
    remap = -np.ones(len(V), dtype=np.int64)
    remap[used] = np.arange(used.sum())
    V, N, T = V[used], N[used], remap[T]
    out = {"positions": V.astype(np.float32), "normals": N.astype(np.float32), "indices": T.astype(np.uint32)}
    if color_fn is not None:
        out["colors"] = np.clip(color_fn(V[:, 0], V[:, 1], V[:, 2]), 0, 1).astype(np.float32)
    if verbose:
        print(f"    {len(V)} verts, {len(T)} tris, {time.time() - t0:.1f}s")
    return out
