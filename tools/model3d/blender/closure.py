"""v6 (session 14, PROJECT_NOTES §32.11): a CLOSED device.

step_bay(ctx, B)    L2/R2: the trigger's open back gets a dark web (moves with it), the recess wall gets a real SLOT
                    exactly where the closed trigger's 0-36 deg sweep crosses it, and a dark POCKET (static, joined
                    into body_core_black) lines the inside behind the slot, built from the dilated swept volume in the
                    hinge's polar frame and sealed against the shell. Result: the trigger never crosses the outer
                    shell, it swings into the body through the opening, and the opening shows a dark cavity.
step_wells(ctx, B)  every pressed part (face buttons, D-pad arms, PS / Create / Options / mute, touchpad) gets a dark
                    CUP under its opening: floor below the pressed travel, wall just outside the swept outline, and a
                    flange under the shell lip (limited so it never reaches a neighbouring part). Sticks: a static dark
                    SOCKET sphere centred on the tilt pivot (just outside the dome, so a tilt or a press never meets
                    it) from the well wall down to the equator + a floor disc, and a collar that closes the band between
                    the old well wall and the socket.
B = the build module (helpers: log, verts_world, bvh_of, join, C, ...). Blender units = metres; mm in the config.
"""

from __future__ import annotations

import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt

MM = 0.001


# ================================================================================================ shared helpers
def _tris_world(ob):
    me = ob.data
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    idx = np.empty(n * 3, np.int64)
    me.loop_triangles.foreach_get("vertices", idx)
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    M = np.array(ob.matrix_world)
    P = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    return P, idx.reshape(-1, 3)


def _sample_tris(P, F, step):
    """surface samples: every vertex + a barycentric grid on each triangle with spacing <= step."""
    out = [P]
    A, Bv, Cc = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    L = np.maximum.reduce([np.linalg.norm(A - Bv, axis=1), np.linalg.norm(Bv - Cc, axis=1),
                           np.linalg.norm(Cc - A, axis=1)])
    n = np.clip(np.ceil(L / step).astype(int), 1, 40)
    for k in np.unique(n):
        sel = n == k
        uu, vv = np.meshgrid(np.arange(k + 1), np.arange(k + 1))
        m = (uu + vv) <= k
        u, v = uu[m] / k, vv[m] / k
        w = 1 - u - v
        pts = (A[sel, None] * w[None, :, None] + Bv[sel, None] * u[None, :, None] + Cc[sel, None] * v[None, :, None])
        out.append(pts.reshape(-1, 3))
    return np.concatenate(out)


def _mesh_object(B, name, verts, faces, mat, uv_name="UVMap", smooth=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, v)) for v in verts], [], [tuple(int(i) for i in f) for f in faces])
    me.update()
    me.materials.append(mat)
    me.uv_layers.new(name=uv_name)
    for p in me.polygons:
        p.use_smooth = smooth
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _orient(ob, want_fn):
    """flip every face whose normal disagrees with want_fn(centre) (a direction the face must look toward)."""
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    flip = []
    for f in bm.faces:
        c = f.calc_center_median()
        w = want_fn(np.array(c))
        if w is not None and Vector(tuple(w)).dot(f.normal) < 0:
            flip.append(f)
    if flip:
        bmesh.ops.reverse_faces(bm, faces=flip)
    bm.to_mesh(me)
    bm.free()
    me.update()
    return len(flip)


def _weld(ob, dist=1e-6):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=dist)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=dist)
    bm.to_mesh(ob.data)
    bm.free()


def _uv_name(ob):
    return ob.data.uv_layers[0].name if ob.data.uv_layers else "UVMap"


def _dark(B):
    m = bpy.data.materials.get("well_dark")
    assert m is not None, "well_dark material missing (step cap)"
    return m


# ================================================================================================ L2 / R2 bay
class Polar:
    """hinge frame: s along the hinge axis, r from the axis, phi from 'down' toward the direction a press moves."""

    def __init__(self, H, a):
        self.H = np.array(H, float)
        self.a = np.array(a, float) / np.linalg.norm(a)
        d = np.array((0.0, 0.0, -1.0))
        d = d - self.a * d.dot(self.a)
        self.ed = d / np.linalg.norm(d)
        self.eb = np.cross(self.a, self.ed)      # R(+theta) e_down = e_down cos + (a x e_down) sin

    def of(self, P):
        D = np.asarray(P) - self.H
        s = D @ self.a
        y = D @ self.ed
        z = D @ self.eb
        return s, np.hypot(y, z), np.arctan2(z, y)

    def to(self, s, r, phi):
        s, r, phi = (np.asarray(v, float) for v in (s, r, phi))
        return (self.H + s[..., None] * self.a + (r * np.cos(phi))[..., None] * self.ed
                + (r * np.sin(phi))[..., None] * self.eb)

    def rot(self, P, th):
        R = np.array(Matrix.Rotation(th, 3, Vector(tuple(self.a))))
        return (np.asarray(P) - self.H) @ R.T + self.H


def _boundary_loop(ob):
    """largest open boundary loop of ob (world coords, vertices welded), ordered."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.transform(ob.matrix_world)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=2e-6)
    bnd = [e for e in bm.edges if len(e.link_faces) == 1]
    adj = {}
    for e in bnd:
        a, b = e.verts
        adj.setdefault(a.index, []).append(b.index)
        adj.setdefault(b.index, []).append(a.index)
    co = {v.index: np.array(v.co) for v in bm.verts}
    bm.free()
    seen, loops = set(), []
    for start in adj:
        if start in seen:
            continue
        loop, prev, cur = [start], None, start
        seen.add(start)
        while True:
            nxt = [n for n in adj[cur] if n != prev and (n not in seen or (n == start and len(loop) > 2))]
            if not nxt:
                break
            n = nxt[0]
            if n == start:
                break
            loop.append(n)
            seen.add(n)
            prev, cur = cur, n
        loops.append(loop)
    loops.sort(key=len, reverse=True)
    return np.array([co[i] for i in loops[0]]) if loops else None, [len(lp) for lp in loops]


def _inside_poly(pts, poly):
    x, y = pts[:, 0], pts[:, 1]
    inside = np.zeros(len(pts), bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        c = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-30) + x1)
        inside ^= c
    return inside


def _make_web(B, ob, pol, step_mm):
    """fill the trigger's open back (its largest boundary loop) with a dark surface, interpolated in (s, r, phi)."""
    loop, sizes = _boundary_loop(ob)
    if loop is None or len(loop) < 6:
        return None, {"loops": sizes}
    s, r, ph = pol.of(loop)
    ph = np.unwrap(ph)
    poly = np.c_[s, r] / MM                                # mm
    lo, hi = poly.min(0), poly.max(0)
    gx, gy = np.meshgrid(np.arange(lo[0], hi[0], step_mm), np.arange(lo[1], hi[1], step_mm))
    G = np.c_[gx.ravel(), gy.ravel()]
    G = G[_inside_poly(G, poly)]
    # keep interior points away from the loop (no slivers)
    if len(G):
        d = np.min(np.linalg.norm(G[:, None] - poly[None], axis=2), axis=1)
        G = G[d > 0.45 * step_mm]
    pts2 = [tuple(p) for p in poly] + [tuple(p) for p in G]
    n = len(poly)
    edges = [(i, (i + 1) % n) for i in range(n)]
    V, E, Fc, ov, oe, of = delaunay_2d_cdt(pts2, edges, [list(range(n))], 1, 1e-6)
    V = np.array([tuple(v) for v in V])
    # phi: loop points exact, the rest by inverse-distance weighting from the loop
    phv = np.empty(len(V))
    for k, v in enumerate(V):
        d = np.linalg.norm(poly - v, axis=1)
        j = int(np.argmin(d))
        if d[j] < 1e-5:
            phv[k] = ph[j]
        else:
            w = 1.0 / d ** 2
            phv[k] = (w * ph).sum() / w.sum()
    P = pol.to(V[:, 0] * MM, V[:, 1] * MM, phv)
    for k, v in enumerate(V):                              # snap loop vertices to the exact loop positions
        d = np.linalg.norm(poly - v, axis=1)
        j = int(np.argmin(d))
        if d[j] < 1e-5:
            P[k] = loop[j]
    faces = [tuple(f) for f in Fc if len(f) >= 3]
    web = _mesh_object(B, ob.name + "_web", P, faces, _dark(B), _uv_name(ob))
    # outward = toward +phi (the side a press moves to): e_phi = a x radial
    def want(c):
        Dv = c - pol.H
        rad = Dv - pol.a * Dv.dot(pol.a)
        return np.cross(pol.a, rad / (np.linalg.norm(rad) + 1e-12))
    _orient(web, want)
    # world -> trigger local happens in join (objs[0] keeps its transform)
    return web, {"loops": sizes, "loop_n": int(n), "faces": len(faces),
                 "phi_deg": [round(float(np.degrees(ph.min())), 1), round(float(np.degrees(ph.max())), 1)]}


def _overlap_faces(bvh_shell, P, F, pol, thetas):
    """indices of shell polygons the (rotated) trigger triangles cross, union over thetas."""
    hit = set()
    polys = [tuple(map(int, f)) for f in F]
    for th in thetas:
        Q = pol.rot(P, th)
        bt = BVHTree.FromPolygons([tuple(q) for q in Q], polys)
        for a_, b_ in bvh_shell.overlap(bt):
            hit.add(a_)
    return hit


def _region_faces(bm, faces, rings):
    sel = set(faces)
    for _ in range(rings):
        new = set()
        for f in sel:
            for e in f.edges:
                for g in e.link_faces:
                    if g not in sel:
                        new.add(g)
        sel |= new
    return sel


def _cut_slot(B, ob, pol, P, F, thetas, cfg, log_name):
    """subdivide the shell where the sweep crosses it, then delete the crossed faces (+ rings) = the slot."""
    info = {}
    for it in range(2):
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.transform(ob.matrix_world)
        bm.faces.ensure_lookup_table()
        bvh = BVHTree.FromBMesh(bm)
        crossed = _overlap_faces(bvh, P, F, pol, thetas)
        if not crossed:
            bm.free()
            info["crossed"] = 0
            return info
        faces = [bm.faces[i] for i in crossed]
        if it == 0:
            region = _region_faces(bm, faces, int(cfg.get("subdiv_rings", 2)))
            edges = list({e for f in region for e in f.edges})
            info["subdiv_faces"] = len(region)
            bmesh.ops.subdivide_edges(bm, edges=edges, cuts=int(cfg.get("subdiv_cuts", 2)), use_grid_fill=True)
            bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
            bm.transform(ob.matrix_world.inverted())
            bm.to_mesh(ob.data)
            bm.free()
            ob.data.update()
            continue
        dele = _region_faces(bm, faces, int(cfg.get("slot_rings", 1)))
        # fill pockets of kept faces fully enclosed by the slot (no islands of shell floating in the opening)
        for _ in range(3):
            add = {g for f in dele for e in f.edges for g in e.link_faces if g not in dele
                   and all(any(h in dele for h in e2.link_faces if h is not g) for e2 in g.edges)}
            if not add:
                break
            dele |= add
        info.update(crossed=len(crossed), deleted=len(dele))
        bmesh.ops.delete(bm, geom=list(dele), context="FACES")
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context="VERTS")
        bm.transform(ob.matrix_world.inverted())
        bm.to_mesh(ob.data)
        bm.free()
        ob.data.update()
    B.log(f"bay {log_name}: slot {info}")
    return info


def _swept_field(pol, S, sweep, margin_mm, step_mm=0.5):
    """signed field over the shell (mm, > 0 inside) of the trigger's swept solid (closed trigger, 0..sweep), dilated
    by margin_mm: phi window per (s, r) cell, bilinear, so the iso-line (the slot rim) is smooth."""
    s, r, ph = pol.of(S)
    s, r = s / MM, r / MM
    s0, s1 = s.min() - margin_mm - 1, s.max() + margin_mm + 1
    r0, r1 = max(0.5, r.min() - margin_mm - 1), r.max() + margin_mm + 1
    ns, nr = int(math.ceil((s1 - s0) / step_mm)) + 1, int(math.ceil((r1 - r0) / step_mm)) + 1
    si = np.clip(((s - s0) / step_mm).round().astype(int), 0, ns - 1)
    ri = np.clip(((r - r0) / step_mm).round().astype(int), 0, nr - 1)
    hi = np.full((ns, nr), -np.inf)
    lo = np.full((ns, nr), np.inf)
    np.maximum.at(hi, (si, ri), ph)
    np.minimum.at(lo, (si, ri), ph)
    k = int(math.ceil(margin_mm / step_mm))
    H2, L2 = hi.copy(), lo.copy()
    for di in range(-k, k + 1):
        for dj in range(-k, k + 1):
            if di * di + dj * dj > k * k:
                continue
            H2 = np.maximum(H2, np.roll(hi, (di, dj), (0, 1)))
            L2 = np.minimum(L2, np.roll(lo, (di, dj), (0, 1)))
    rr = r0 + np.arange(nr) * step_mm
    marg = np.minimum(np.radians(10.0), margin_mm / np.maximum(rr, 1.0))[None, :]
    H2 = np.where(np.isfinite(H2), H2 + sweep + marg, -10.0)
    L2 = np.where(np.isfinite(L2), L2 - marg, 10.0)

    def bil(G, fs, fr):
        i = int(np.clip(math.floor(fs), 0, ns - 2))
        j = int(np.clip(math.floor(fr), 0, nr - 2))
        a_, b_ = min(max(fs - i, 0.0), 1.0), min(max(fr - j, 0.0), 1.0)
        return ((1 - a_) * (1 - b_) * G[i, j] + a_ * (1 - b_) * G[i + 1, j] + (1 - a_) * b_ * G[i, j + 1]
                + a_ * b_ * G[i + 1, j + 1])

    def f(p):
        sv, rv, pv = pol.of(np.asarray(p, float)[None])
        sv, rv, pv = float(sv[0]) / MM, float(rv[0]) / MM, float(pv[0])
        fs, fr = (sv - s0) / step_mm, (rv - r0) / step_mm
        if fs < 0 or fs > ns - 1 or fr < 0 or fr > nr - 1:
            return -1.0
        ph_hi, ph_lo = bil(H2, fs, fr), bil(L2, fs, fr)
        return min((ph_hi - pv) * rv, (pv - ph_lo) * rv, sv - (s.min() - margin_mm), (s.max() + margin_mm) - sv)
    return f


def _cut_field(B, ob, f, name):
    """cut ob along the iso-line f = 0 (edge splits at the zero crossing, faces split), delete the inside (f > 0)."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    M = ob.matrix_world.copy()
    bm.transform(M)
    fv = {v: f(np.array(v.co)) for v in bm.verts}
    pct = {}
    for e in bm.edges:
        a_, b_ = fv[e.verts[0]], fv[e.verts[1]]
        if (a_ > 0) != (b_ > 0) and abs(a_ - b_) > 1e-12:
            t = a_ / (a_ - b_)
            if 0.02 < t < 0.98:
                pct[e] = t
    if pct:
        bmesh.ops.subdivide_edges(bm, edges=list(pct), cuts=1, edge_percents=pct, use_grid_fill=False,
                                  use_single_edge=False, use_only_quads=False)
        bmesh.ops.triangulate(bm, faces=[g for g in bm.faces if len(g.verts) > 3])
    dele = [g for g in bm.faces if f(np.array(g.calc_center_median())) > 0]
    n_del = len(dele)
    bmesh.ops.delete(bm, geom=dele, context="FACES")
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.transform(M.inverted())
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    info = {"split_edges": len(pct), "deleted": n_del}
    B.log(f"bay {name}: slot {info}")
    return info


def _pocket(B, pol, S, cfg, shells_bvh, name, slot_f=None):
    """dark pocket = boundary of the dilated swept volume, clipped to the inside of the shell (radial rays from
    the hinge; a ray that escapes through the bay front uses the edge radius of its column)."""
    step = cfg.get("grid_mm", 0.5)
    m = cfg.get("clear_mm", 0.6) + cfg.get("wall_extra_mm", 0.6)
    sweep = math.radians(cfg["sweep_deg"])
    s, r, ph = pol.of(S)
    s, r = s / MM, r / MM
    s0, s1 = s.min() - m, s.max() + m
    r0, r1 = max(1.0, r.min() - m), r.max() + m
    ns, nr = int(math.ceil((s1 - s0) / step)) + 1, int(math.ceil((r1 - r0) / step)) + 1
    si = np.clip(((s - s0) / step).round().astype(int), 0, ns - 1)
    ri = np.clip(((r - r0) / step).round().astype(int), 0, nr - 1)
    pmax = np.full((ns, nr), -np.inf)
    np.maximum.at(pmax, (si, ri), ph)
    valid = np.isfinite(pmax)
    # nearest fill (iterative) then dilation by m (max filter) + an angular margin m / r
    filled = pmax.copy()
    for _ in range(ns + nr):
        if np.isfinite(filled).all():
            break
        nb = np.full_like(filled, -np.inf)
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            sh = np.roll(filled, (di, dj), (0, 1))
            if di == 1:
                sh[0] = -np.inf
            if di == -1:
                sh[-1] = -np.inf
            if dj == 1:
                sh[:, 0] = -np.inf
            if dj == -1:
                sh[:, -1] = -np.inf
            nb = np.maximum(nb, sh)
        filled = np.where(np.isfinite(filled), filled, nb)
    k = int(math.ceil(m / step))
    dil = filled.copy()
    for di in range(-k, k + 1):
        for dj in range(-k, k + 1):
            if di * di + dj * dj > k * k:
                continue
            sh = np.roll(filled, (di, dj), (0, 1))
            dil = np.maximum(dil, sh)
    rr = r0 + np.arange(nr) * step
    phi_hi = dil + sweep + np.minimum(np.radians(cfg.get("max_margin_deg", 8.0)), m / np.maximum(rr, 1.0))[None, :]
    phi_lo_wall = math.radians(cfg.get("wall_phi_from_deg", -60.0))
    ss = s0 + np.arange(ns) * step
    # radial wall distance table r_w(s, phi) (mm); escapes -> the edge radius of that column (first hit at larger phi)
    phis = np.radians(np.arange(-90.0, 120.0, 1.0))
    RW = np.full((ns, len(phis)), np.nan)
    for i, sv in enumerate(ss):
        for j, pv in enumerate(phis):
            o = pol.to(sv * MM, 0.0, pv)
            d = pol.to(sv * MM, 1.0, pv) - o
            hit = shells_bvh.ray_cast(Vector(tuple(o)), Vector(tuple(d)), 0.08)
            if hit[0] is not None:
                RW[i, j] = hit[3] / MM
        row = RW[i]
        for j in range(len(phis) - 2, -1, -1):
            if np.isnan(row[j]) and not np.isnan(row[j + 1]):
                row[j] = row[j + 1]
    ext = cfg.get("inside_mm", 0.05)

    def rwall(sv, pv):
        i = int(np.clip(round((sv - s0) / step), 0, ns - 1))
        f = (pv - phis[0]) / (phis[1] - phis[0])
        j = int(np.clip(math.floor(f), 0, len(phis) - 2))
        t = f - j
        a_, b_ = RW[i, j], RW[i, j + 1]
        if np.isnan(a_) or np.isnan(b_):
            return np.nan
        return a_ + (b_ - a_) * t

    verts, faces = [], []
    stats = {"dropped": 0, "kept": 0}

    def surface(grid_s, grid_r, grid_p):
        """grid (nu, nv) of s/r/phi -> clipped verts + faces (drop faces outside or fully on the wall)."""
        nu, nv = grid_s.shape
        base = len(verts)
        ok = np.zeros((nu, nv), bool)
        clip = np.zeros((nu, nv), bool)
        for i in range(nu):
            for j in range(nv):
                rw = rwall(grid_s[i, j], grid_p[i, j])
                rv = grid_r[i, j]
                if np.isnan(rw):
                    ok[i, j] = False
                elif slot_f is not None and slot_f(pol.to(grid_s[i, j] * MM, min(rv, rw - ext) * MM,
                                                          grid_p[i, j])) > -cfg.get("slot_keepout_mm", 0.3):
                    ok[i, j] = False                         # would lie in the slot opening: drop its faces
                else:
                    ok[i, j] = True
                    if rv > rw - ext:                       # stop just INSIDE the shell (ext < 0 = beyond it)
                        rv, clip[i, j] = rw - ext, True
                verts.append(pol.to(grid_s[i, j] * MM, rv * MM, grid_p[i, j]))
        for i in range(nu - 1):
            for j in range(nv - 1):
                q = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
                if all(ok[a] for a in q) and not all(clip[a] for a in q):
                    faces.append(tuple(base + a * nv + b for a, b in q))
                    stats["kept"] += 1
                else:
                    stats["dropped"] += 1

    # 1. the back wall (phi_hi over s x r)
    S_, R_ = np.meshgrid(ss, rr, indexing="ij")
    surface(S_, R_, phi_hi)
    # 2. side walls (s = s0, s1) over r x phi in [phi_lo_wall, phi_hi(col)]
    nk = int(cfg.get("wall_steps", 28))
    t = np.linspace(0.0, 1.0, nk)
    for i in (0, ns - 1):
        P_ = phi_lo_wall + (phi_hi[i][:, None] - phi_lo_wall) * t[None, :]
        surface(np.full_like(P_, ss[i]), np.repeat(rr[:, None], nk, 1), P_)
    # 3. inner / outer rims (r = r0, r1) over s x phi
    for j in (0, nr - 1):
        P_ = phi_lo_wall + (phi_hi[:, j][:, None] - phi_lo_wall) * t[None, :]
        surface(np.repeat(ss[:, None], nk, 1), np.full_like(P_, rr[j]), P_)
    ob = _mesh_object(B, name, np.array(verts), faces, _dark(B))
    _weld(ob, 2e-6)
    # drop unused verts
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(ob.data)
    bm.free()
    # normals: into the swept volume. Back wall -> -e_phi; side walls -> toward the s centre; rims -> toward r mid.
    smid = (s0 + s1) / 2 * MM
    rmid = (r0 + r1) / 2

    def want(c):
        sv, rv, pv = pol.of(c[None])
        sv, rv, pv = float(sv[0]), float(rv[0]) / MM, float(pv[0])
        if abs(sv / MM - s0) < 0.3 or abs(sv / MM - s1) < 0.3:
            return pol.a * (1 if sv < smid else -1)
        rad = pol.ed * math.cos(pv) + pol.eb * math.sin(pv)
        if abs(rv - r0) < 0.3:
            return rad
        ephi = np.cross(pol.a, rad)
        return -ephi
    _orient(ob, want)
    stats.update(grid=[ns, nr], s_mm=[round(s0, 2), round(s1, 2)], r_mm=[round(r0, 2), round(r1, 2)],
                 faces=len(ob.data.polygons), escaped_cols=int(np.isnan(RW).all(1).sum()), valid_cells=int(valid.sum()))
    return ob, stats


def _inner_skin(B, ob, f, offset_mm, name, skip_mat=None, with_index=False):
    """dark copy of ob's faces where f(centroid) > 0, moved offset_mm along -normal (inside the body), winding
    flipped so it faces the inside: what a view through the opening meets instead of the shell's inner side."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.transform(ob.matrix_world)
    bm.normal_update()
    bm.faces.ensure_lookup_table()
    keep = [g for g in bm.faces if (skip_mat is None or not skip_mat(g.material_index))
            and (f(np.array(g.calc_center_median()), g.index) if with_index else f(np.array(g.calc_center_median()))) > 0]
    verts, faces, vmap = [], [], {}
    for g in keep:
        idx = []
        for v in g.verts:
            if v.index not in vmap:
                vmap[v.index] = len(verts)
                verts.append(np.array(v.co) - np.array(v.normal) * offset_mm * MM)
            idx.append(vmap[v.index])
        faces.append(tuple(reversed(idx)))
    bm.free()
    if not faces:
        return None, 0
    return _mesh_object(B, name, np.array(verts), faces, _dark(B)), len(faces)


def step_bay(ctx, B):
    cfg = ctx.cfg.get("polish", {}).get("bay", {})
    if not cfg or not cfg.get("enabled", True):
        B.log("bay: off")
        return
    out = {}
    back = ctx.parts["back_shell"]
    white = ctx.parts["body_shell_white"]
    new_core = []
    for trig in ("trigger_l2", "trigger_r2"):
        tr = ctx.parts[trig]
        mo = B.C.expected_extras(trig, ctx.contract)["motion"]
        ax = (tr.matrix_world.to_3x3() @ Vector(B.C.gl_to_bl(mo["axis"]))).normalized()
        pol = Polar(tr.matrix_world.translation, ax)
        # sanity: +theta must move the paddle tip toward the player (Blender -Y); else flip the frame's sense
        P0 = B.verts_world(tr)
        tip = P0[np.argmin(P0[:, 2])]
        moved = pol.rot(tip[None], math.radians(10))[0] - tip
        info = {"tip_dy_mm_at_10deg": round(float(moved[1]) / MM, 2)}
        web, winfo = _make_web(B, tr, pol, cfg.get("web_step_mm", 0.8))
        info["web"] = winfo
        if web is not None:
            tr = B.join([tr, web], trig)
            ctx.parts[trig] = tr
        sweep = math.radians(mo["max_deg"])
        cfg_t = dict(cfg, sweep_deg=mo["max_deg"])
        P, F = _tris_world(tr)
        thetas = np.radians(np.arange(0.0, mo["max_deg"] + 0.01, cfg.get("theta_step_deg", 1.0)))
        S = _sample_tris(P, F, cfg.get("sample_mm", 0.35) * MM)
        shells = B.bvh_of([back, white])                    # BEFORE the slot: the pocket seals against the shell
        fld = _swept_field(pol, S, sweep, cfg.get("clear_mm", 0.6))
        pk, pinfo = _pocket(B, pol, S, cfg_t, shells, trig + "_pocket", slot_f=fld)
        info["pocket"] = pinfo
        new_core.append(pk)
        info["slot_back"] = _cut_field(B, back, fld, f"{trig} back_shell")
        info["slot_white"] = _cut_field(B, white, fld, f"{trig} white")
        # the shell's inner side around the opening, within the pocket band + skin_extra_mm: a dark skin
        fsk = _swept_field(pol, S, sweep, cfg.get("clear_mm", 0.6) + cfg.get("wall_extra_mm", 1.0)
                           + cfg.get("skin_extra_mm", 2.0))
        skin, nsk = _inner_skin(B, back, fsk, cfg.get("skin_offset_mm", 0.15), trig + "_skin")
        ctx.__dict__.setdefault("bay_fields", []).append((fld, fsk))     # wells.bumpers keeps clear of these
        info["skin_faces"] = nsk
        if skin is not None:
            new_core.append(skin)
        # verify: the closed trigger crosses neither shell at any angle now
        rest = []
        for ob in (back, white):
            bvh = B.bvh_of([ob])
            rest.append(len(_overlap_faces(bvh, P, F, pol, thetas)))
        info["crossings_after"] = rest
        info["sweep_deg"] = round(math.degrees(sweep), 1)
        out[trig] = info
        B.log(f"bay {trig}: web {winfo} pocket {pinfo} crossings after {rest}")
    ctx.parts["body_core_black"] = B.join([ctx.parts["body_core_black"]] + new_core, "body_core_black")
    ctx.info["bay"] = out


# ================================================================================================ wells (cups) + sticks
def _press_poses(B, ctx, node, ob):
    """world 4x4 matrices of the part's extreme poses (rest excluded) from the contract motion."""
    mo = B.C.expected_extras(node, ctx.contract)["motion"]
    M0 = ob.matrix_world.copy()
    R0 = M0.to_3x3()
    piv = M0.translation.copy()
    out = []
    t = mo["type"]
    if t == "translate":
        d = (R0 @ Vector(B.C.gl_to_bl(mo["axis"]))).normalized() * (mo["mm"] * MM)
        out.append(Matrix.Translation(d) @ M0)
    elif t in ("rotate", "rocker"):
        ax = (R0 @ Vector(B.C.gl_to_bl(mo.get("axis", [1, 0, 0])))).normalized()
        for frac in (0.5, 1.0):
            Rm = Matrix.Translation(piv) @ Matrix.Rotation(math.radians(mo["max_deg"] * frac), 4, ax) @ \
                Matrix.Translation(-piv)
            if t == "rocker":
                down = (R0 @ Vector((0, 0, -1))).normalized() * (mo["mm"] * MM * frac)
                Rm = Matrix.Translation(down) @ Rm
            out.append(Rm @ M0)
    return out, mo


def _swept_local(B, ctx, node, ob, frame):
    """the part's vertices at rest and at its extremes, in `frame` (4x4 world->frame inverse applied)."""
    me = ob.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    L = co.reshape(-1, 3)
    poses, mo = _press_poses(B, ctx, node, ob)
    Fi = np.array(frame.inverted())
    out = []
    for M in [ob.matrix_world] + poses:
        W = L @ np.array(M)[:3, :3].T + np.array(M)[:3, 3]
        out.append(W @ Fi[:3, :3].T + Fi[:3, 3])
    return np.concatenate(out), out[0]


def _polar_hull(P2, nseg):
    """convex hull radius per angle around the hull centroid (P2 = Nx2, mm). -> centre, angles, radii."""
    from mathutils.geometry import convex_hull_2d
    idx = convex_hull_2d([tuple(p) for p in P2])
    H = P2[idx]
    c = H.mean(0)
    ang = np.linspace(0, 2 * np.pi, nseg, endpoint=False)
    rad = np.empty(nseg)
    for k, a in enumerate(ang):
        d = np.array((math.cos(a), math.sin(a)))
        best = 0.0
        for i in range(len(H)):
            p, q = H[i] - c, H[(i + 1) % len(H)] - c
            e = q - p
            den = d[0] * (-e[1]) - d[1] * (-e[0])
            if abs(den) < 1e-12:
                continue
            tt = (p[0] * (-e[1]) - p[1] * (-e[0])) / den
            u = (d[0] * p[1] - d[1] * p[0]) / den
            if tt > 0 and -1e-9 <= u <= 1 + 1e-9:
                best = max(best, tt)
        rad[k] = best
    return c, ang, rad


def _cup(B, ctx, node, ob, others, shells_bvh, cfg):
    """dark cup under a pressed part, in the part's frame (local +Z = the press axis 'up')."""
    frame = ob.matrix_world.copy()
    frame = Matrix.Translation(frame.translation) @ frame.to_3x3().normalized().to_4x4()
    Lall, Lrest = _swept_local(B, ctx, node, ob, frame)
    Lall, Lrest = Lall / MM, Lrest / MM
    nseg = int(cfg.get("segments", 64))
    c, ang, rad = _polar_hull(Lall[:, :2], nseg)
    gap = cfg.get("gap_mm", 0.3)
    flange = cfg.get("flange_mm", 2.0)
    z_floor = Lall[:, 2].min() - cfg.get("floor_below_mm", 0.6)
    z_top_part = Lrest[:, 2].max()
    rw = rad + gap
    # flange radius limited by other parts (their swept verts in this frame)
    rf = rad + gap + flange
    Fi = np.array(frame.inverted())
    for Q in others:
        Qf = (Q @ Fi[:3, :3].T + Fi[:3, 3]) / MM
        Qf = Qf[(Qf[:, 2] > z_floor - 1) & (Qf[:, 2] < z_top_part + 2)]
        if not len(Qf):
            continue
        d2 = Qf[:, :2] - c
        qa = np.arctan2(d2[:, 1], d2[:, 0])
        qr = np.hypot(d2[:, 0], d2[:, 1])
        for k, a in enumerate(ang):
            da = np.abs((qa - a + np.pi) % (2 * np.pi) - np.pi)
            near = da < (2 * np.pi / nseg) * 1.5
            if near.any():
                rf[k] = min(rf[k], max(rw[k] + 0.05, qr[near].min() - cfg.get("other_clear_mm", 0.35)))
    up_w = (frame.to_3x3() @ Vector((0, 0, 1))).normalized()

    down_w = -up_w
    lip_window = cfg.get("lip_window_mm", 4.0)

    def shell_above(x, y, z0):
        """the topmost static surface over (x, y) (a ray down from just above the part's top), if it lies within
        lip_window_mm of the part's top (= the shell lip around the opening); else None (open gap)."""
        o = frame @ Vector((x * MM, y * MM, (z_top_part + 1.0) * MM))
        hit = shells_bvh.ray_cast(o, down_w, (lip_window + 1.0) * MM)
        if hit[0] is None:
            return None
        z = (frame.inverted() @ hit[0]).z / MM
        return z if z > z_top_part - lip_window else None

    lift = cfg.get("under_shell_mm", 0.2)
    # wall top per segment: just under the shell above the wall point; in the open gap -> the lowest lip found
    nan_if_none = lambda v: np.nan if v is None else v
    tops_w = np.array([nan_if_none(shell_above(c[0] + rw[k] * math.cos(a), c[1] + rw[k] * math.sin(a), z_floor))
                       for k, a in enumerate(ang)], float)
    tops_f = np.array([nan_if_none(shell_above(c[0] + rf[k] * math.cos(a), c[1] + rf[k] * math.sin(a), z_floor))
                       for k, a in enumerate(ang)], float)
    # hits above the part's top are not the lip (e.g. a neighbour's shell far above): ignore
    tops_w[tops_w > z_top_part + 1.0] = np.nan
    tops_f[tops_f > z_top_part + 1.0] = np.nan
    lip = np.nanmin(np.r_[tops_w, tops_f]) if np.isfinite(np.r_[tops_w, tops_f]).any() else z_top_part - 1.0
    zt_w = np.where(np.isfinite(tops_w), tops_w - lift, lip - lift)
    zt_f = np.where(np.isfinite(tops_f), tops_f - lift, zt_w)
    zt_f = np.minimum(zt_f, np.maximum(zt_w, zt_f))
    # a segment whose wall point sees open space both straight up and straight outward lies OUTSIDE the body (e.g.
    # the touchpad's front edge is the controller's front face): no wall face and no flange there
    outside = np.zeros(nseg, bool)
    # (only for parts listed in outside_test_parts: the shells are not watertight, so a ray from inside the body can
    # leave through a seam; the touchpad is the one part whose edge is the controller's own front face)
    for k, a in enumerate(ang if node in cfg.get("outside_test_parts", ["touchpad"]) else []):
        for rr_ in (rw[k], rf[k]):
            pl = frame @ Vector(((c[0] + rr_ * math.cos(a)) * MM, (c[1] + rr_ * math.sin(a)) * MM,
                                 (zt_w[k] if np.isfinite(zt_w[k]) else lip) * MM))
            dir_out = (frame.to_3x3() @ Vector((math.cos(a), math.sin(a), 0.0))).normalized()
            up_hit = shells_bvh.ray_cast(pl, up_w, 0.25)[0]
            out_hit = shells_bvh.ray_cast(pl, dir_out, 0.25)[0]
            if up_hit is None and out_hit is None:
                outside[k] = True
    rf = np.where(outside | ~np.isfinite(tops_f), rw + 0.05, rf)
    zt_w = np.maximum(zt_w, z_floor + 0.3)
    zt_f = np.maximum(zt_f, z_floor + 0.3)
    verts, faces = [], []
    ctr = len(verts)
    verts.append((c[0], c[1], z_floor))
    ring = lambda rr_, zz: [(c[0] + rr_[k] * math.cos(a), c[1] + rr_[k] * math.sin(a), zz[k]) for k, a in enumerate(ang)]
    fl = np.full(nseg, z_floor)
    b0 = len(verts)
    verts += ring(rw, fl)                   # floor rim
    b1 = len(verts)
    verts += ring(rw, zt_w)                 # wall top
    b2 = len(verts)
    verts += ring(rf, zt_f)                 # flange rim
    for k in range(nseg):
        k2 = (k + 1) % nseg
        faces.append((ctr, b0 + k, b0 + k2))
        if outside[k] and outside[k2]:
            continue
        faces.append((b0 + k, b1 + k, b1 + k2, b0 + k2))
        if rf[k] > rw[k] + 0.1 or rf[k2] > rw[k2] + 0.1:
            faces.append((b1 + k, b2 + k, b2 + k2, b1 + k2))
    W = np.array(verts) * MM
    Wf = W @ np.array(frame)[:3, :3].T + np.array(frame)[:3, 3]
    cup = _mesh_object(B, node + "_cup", Wf, faces, _dark(B))
    axis_c = np.array(frame @ Vector((c[0] * MM, c[1] * MM, 0.0)))
    upn = np.array(up_w)

    def want(cc):
        # floor and flange look up; walls look toward the axis
        v = cc - axis_c
        v = v - upn * v.dot(upn)
        return -v / (np.linalg.norm(v) + 1e-12) * 0.7 + upn * 0.7
    _orient(cup, want)
    return cup, {"r_hull_mm": [round(float(rad.min()), 2), round(float(rad.max()), 2)],
                 "flange_limited": int((rf < rad + gap + flange - 1e-6).sum()), "floor_mm": round(float(z_floor), 2),
                 "lip_mm": round(float(lip), 2), "wall_top_open": int(np.isnan(tops_w).sum()),
                 "outside_segments": int(outside.sum())}


def _socket(B, ctx, node, ob, shells_bvh, cfg):
    """stick: static dark sphere zone centred on the tilt pivot (dome radius + clearance), from the well wall down to
    the equator, a floor disc, and a collar cylinder from the socket up to just under the well rim."""
    st = ob
    c, r, resid, low = B.dome_sphere(st, ctx.cfg.get("stick_dome_below_top_mm", 6.9))
    piv = np.array(st.matrix_world.translation)
    upw = np.array(st.matrix_world.to_3x3() @ Vector((0, 0, 1)))
    upw /= np.linalg.norm(upw)
    me = st.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    Lw = co.reshape(-1, 3) @ np.array(st.matrix_world)[:3, :3].T + np.array(st.matrix_world)[:3, 3]
    # socket radius: the dome sphere fit, grown until it clears every stick vertex that a full tilt can carry into
    # the socket zone (polar angle >= theta_wall - max tilt - 2 deg), + clearance
    D = Lw - piv
    dist = np.linalg.norm(D, axis=1)
    pol_ang = np.arccos(np.clip((D @ upw) / np.maximum(dist, 1e-9), -1, 1))
    tilt = math.radians(B.C.expected_extras(node, ctx.contract)["motion"]["max_deg"] + 2.0)
    clear = cfg.get("socket_clear_mm", 0.35) * MM
    R = r + clear
    rd = r
    # well wall radius: the smallest radial distance (from the stick axis) of static shell verts around the dome rim
    ex = np.cross(upw, (1, 0, 0))
    if np.linalg.norm(ex) < 0.1:
        ex = np.cross(upw, (0, 1, 0))
    ex /= np.linalg.norm(ex)
    ey = np.cross(upw, ex)
    nseg = int(cfg.get("segments", 64))
    R = r + cfg.get("socket_clear_mm", 0.35) * MM
    # radial probe for the well wall: rays from OUTSIDE (r_xy = R + 3 mm) toward the axis, at heights around the
    # dome rim; a hit counts only if its surface is a wall (normal ~horizontal); others are passed through (the old
    # backing sphere, internal floors). wall radius = the innermost wall; wall top = the highest probe meeting it.
    ang = np.linspace(0, 2 * np.pi, nseg, endpoint=False)
    rim_h = r * math.cos(math.radians(ctx.info.get(node + "_dome", {}).get("rim_deg", 40.0)))
    hs = np.linspace(rim_h - 2.5 * MM, rim_h + 4.5 * MM, 36)
    up_v = Vector(tuple(upw))
    wall_r, wall_top = [], []
    for a in ang:
        d = ex * math.cos(a) + ey * math.sin(a)
        hits = []
        for hz in hs:
            o = Vector(tuple(piv + upw * hz + d * (R + 3 * MM)))
            dv = Vector(tuple(-d))
            for _ in range(6):
                hit = shells_bvh.ray_cast(o, dv, R + 3 * MM)
                if hit[0] is None:
                    break
                rr_ = float(np.linalg.norm(np.array(hit[0]) - (piv + upw * hz)))
                if abs(up_v.dot(hit[1])) < 0.5 and rr_ < R:
                    hits.append((rr_, hz))
                o = hit[0] + dv * 1e-5
        if hits:
            rmin = min(h_[0] for h_ in hits)
            wall_r.append(rmin)
            wall_top.append(max(h_[1] for h_ in hits if h_[0] < rmin + 0.8 * MM))
    if not wall_r:
        return None, {"error": "no well wall"}
    rw = float(np.median(wall_r)) - cfg.get("collar_inset_mm", 0.12) * MM
    for _ in range(4):
        th_w = math.asin(min(rw / R, 0.999))
        reach = (pol_ang >= th_w - tilt) & ((D @ upw) <= rim_h + 1.0 * MM)     # the skirt, not the shaft / cap
        rd = max(r, float(dist[reach].max())) if reach.any() else r
        R = rd + clear
    rw = min(rw, R * 0.995)
    th_w = math.asin(rw / R)                               # polar angle where the socket meets the collar radius
    z_w = R * math.cos(th_w)                               # height (above the pivot) of that ring
    z_top = float(np.min(wall_top)) - cfg.get("collar_under_mm", 0.25) * MM
    z_top = max(z_top, z_w + 0.3 * MM)
    rings = int(cfg.get("rings", 12))
    verts, faces = [], []

    def P(rr_, zz, a):
        return piv + upw * zz + (ex * math.cos(a) + ey * math.sin(a)) * rr_

    # collar (2 rings), socket zone (rings), equator disc
    rows = [[P(rw, z_top, a) for a in ang], [P(rw, z_w, a) for a in ang]]
    for i in range(1, rings + 1):
        th = th_w + (math.pi / 2 - th_w) * i / rings
        rows.append([P(R * math.sin(th), R * math.cos(th), a) for a in ang])
    base = []
    for row in rows:
        base.append(len(verts))
        verts += row
    ctr = len(verts)
    verts.append(piv)
    for i in range(len(rows) - 1):
        for k in range(nseg):
            k2 = (k + 1) % nseg
            faces.append((base[i] + k, base[i + 1] + k, base[i + 1] + k2, base[i] + k2))
    last = base[-1]
    for k in range(nseg):
        faces.append((ctr, last + (k + 1) % nseg, last + k))
    sock = _mesh_object(B, node + "_socket", np.array(verts), faces, _dark(B))

    def want(cc):
        v = cc - piv
        hz = v @ upw
        if abs(hz) < 0.05 * MM:
            return upw                                     # the floor disc looks up
        return -v / (np.linalg.norm(v) + 1e-12)            # the zone + collar look at the pivot
    _orient(sock, want)
    return sock, {"R_mm": round(R / MM, 2), "dome_mm": round(rd / MM, 2), "collar_r_mm": round(rw / MM, 2),
                  "wall_r_mm": [round(min(wall_r) / MM, 2), round(max(wall_r) / MM, 2)],
                  "collar_mm": [round(z_w / MM, 2), round(z_top / MM, 2)], "theta_wall_deg": round(math.degrees(th_w), 1)}


WELL_PARTS = (["btn_cross", "btn_circle", "btn_square", "btn_triangle", "dpad_up", "dpad_down", "dpad_left",
               "dpad_right", "btn_ps", "btn_create", "btn_options", "btn_mute", "touchpad"])


def _fib_dirs(n):
    k = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * k / n)
    th = math.pi * (1 + 5 ** 0.5) * k
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], 1)


def _vis_skins(ctx, B, cfg, out):
    """v6 (s14b): VISIBILITY skin. Pressing a part opens a slit at its seam; a view through it can cross the hollow
    body and meet the inner side of a shell far away (L1/R1: ~50 mm). For every moving part at 0 / 50 / 100 % of
    its press, rays from n_dirs directions (radius_mm away, aimed at the part's vertices +-jitter_mm) are cast at
    the whole device (one BVH); every static shell face hit from BEHIND (a back face, not the dark liner) is
    collected, grown by grow_rings face rings, and gets a dark inner skin (offset_mm inside, facing the inside: the
    bay's trick). Faces already under a bay skin or within trigger_keep_mm of a trigger's sweep are left alone."""
    if not cfg or not cfg.get("enabled", True):
        return []
    rng = np.random.default_rng(14)
    dark = _dark(B)
    static = [n for n in cfg.get("shells", ["body_shell_white", "back_shell", "body_core_black"]) if n in ctx.parts]
    skip = ("glow", "_arm", "lightbar", "player_led", "mute_led")
    occl = [o for n, o in ctx.parts.items() if o is not None and o.type == "MESH" and not any(k in n for k in skip)]
    moving = [n for n in cfg.get("parts", []) if n in ctx.parts]
    dirs = _fib_dirs(cfg.get("n_dirs", 96))
    radii = [r * MM for r in cfg.get("radii_mm", [260.0])]
    jit = cfg.get("jitter_mm", 2.0) * MM
    ntar = cfg.get("targets", 500)
    # static geometry once (world), with face -> (object, local face, dark?)
    def tris(ob, M=None):
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.transform(M if M is not None else ob.matrix_world)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.faces.ensure_lookup_table()
        V = np.array([v.co for v in bm.verts])
        F = np.array([[v.index for v in f.verts] for f in bm.faces])
        mats = [m.name if m else "" for m in ob.data.materials]
        dk = np.array([bool(mats) and mats[f.material_index] == dark.name for f in bm.faces])
        bm.free()
        return V, F, dk
    # map a triangle back to its source polygon: triangulate keeps polygon order? no -> use centroid lookup
    base = {o.name: tris(o) for o in occl}
    poly_bvh = {n: B.bvh_of([ctx.parts[n]]) for n in static}
    hit_faces = {n: set() for n in static}
    own_faces = {n: set() for n in moving}                   # a part's OWN back faces (open underside)
    stats = {}
    for n in moving:
        ob = ctx.parts[n]
        poses, _ = _press_poses(B, ctx, n, ob)
        L = np.array([v.co for v in ob.data.vertices])
        for M in [ob.matrix_world] + poses:
            Vs, Fs, Ds, owner = [], [], [], []
            off = 0
            for o in occl:
                V, F, dk = tris(o, M if o is ob else None) if o is ob else base[o.name]
                Vs.append(V); Fs.append(F + off); Ds.append(dk); owner += [o.name] * len(F)
                off += len(V)
            V = np.concatenate(Vs); F = np.concatenate(Fs); D = np.concatenate(Ds)
            bvh = BVHTree.FromPolygons([tuple(v) for v in V], [tuple(f) for f in F], all_triangles=True)
            W = L @ np.array(M)[:3, :3].T + np.array(M)[:3, 3]
            T = W[rng.choice(len(W), min(ntar, len(W)), replace=False)]
            T = T + rng.uniform(-jit, jit, T.shape)
            c = W.mean(0)
            Mi = np.array(M.inverted())
            own_bvh = BVHTree.FromPolygons([tuple(x) for x in L], [tuple(pg.vertices) for pg in ob.data.polygons])
            nb = 0
            for d in dirs:
                for R in radii:
                    cam = c + d * R
                    for t in T:
                        v = t - cam
                        dist = float(np.linalg.norm(v))
                        h = bvh.ray_cast(Vector(cam), Vector(v / dist), dist + 0.1)
                        if h[0] is None or D[h[2]] or h[1].dot(Vector(v)) <= 0:
                            continue                          # nothing, the dark liner, or a front face: fine
                        if owner[h[2]] == n:                  # its own inside: map to the part's local polygon
                            q = Mi[:3, :3] @ np.array(h[0]) + Mi[:3, 3]
                            co, _, fi, dd = own_bvh.find_nearest(Vector(q))
                            if fi is not None and dd < 2e-4:
                                own_faces[n].add(fi)
                                nb += 1
                            continue
                        if owner[h[2]] not in hit_faces:
                            continue
                        co, _, fi, dd = poly_bvh[owner[h[2]]].find_nearest(h[0])
                        if fi is not None and dd < 2e-4:
                            hit_faces[owner[h[2]]].add(fi)
                            nb += 1
            stats.setdefault(n, []).append(nb)
    fields = getattr(ctx, "bay_fields", [])
    keep = cfg.get("trigger_keep_mm", 1.0)
    new, info = [], {"rays_backface": stats}
    for sh in static:
        ob = ctx.parts[sh]
        sel = set(hit_faces[sh])
        if not sel:
            continue
        me = ob.data
        # grow by face rings (shared vertices)
        vf = {}
        for pg in me.polygons:
            for vi in pg.vertices:
                vf.setdefault(vi, []).append(pg.index)
        for _ in range(cfg.get("grow_rings", 2)):
            sel |= {g for fi in list(sel) for vi in me.polygons[fi].vertices for g in vf[vi]}
        mats = [m.name if m else "" for m in me.materials]
        sel = {fi for fi in sel if not (mats and mats[me.polygons[fi].material_index] == dark.name)}

        def f(cen, fi):
            if fi not in sel:
                return -1.0
            for fld, fsk in fields:
                if fsk(cen) > 0 or fld(cen) > -keep:
                    return -1.0
            return 1.0
        skin, nf = _inner_skin(B, ob, f, cfg.get("offset_mm", 0.15), f"vis_skin_{sh}", with_index=True)
        info[sh] = {"hit": len(hit_faces[sh]), "grown": len(sel), "skin": nf}
        if skin is not None:
            new.append(skin)
    # a moving part's own open underside: a dark inner skin JOINED to the part (it moves with it)
    for n in moving:
        sel = set(own_faces[n])
        if not sel:
            continue
        ob = ctx.parts[n]
        me = ob.data
        vf = {}
        for pg in me.polygons:
            for vi in pg.vertices:
                vf.setdefault(vi, []).append(pg.index)
        for _ in range(cfg.get("grow_rings", 2)):
            sel |= {g for fi in list(sel) for vi in me.polygons[fi].vertices for g in vf[vi]}
        mats = [m.name if m else "" for m in me.materials]
        sel = {fi for fi in sel if not (mats and mats[me.polygons[fi].material_index] == dark.name)}
        skin, nf = _inner_skin(B, ob, lambda cen, fi: 1.0 if fi in sel else -1.0, cfg.get("own_offset_mm", 0.1),
                               f"{n}_vis_skin", with_index=True)
        if skin is not None:
            ctx.parts[n] = B.join([ob, skin], n)
        info[n] = {"hit": len(own_faces[n]), "skin": nf}
    out["vis_skin"] = info
    B.log(f"wells vis_skin: {info}")
    return new


def step_wells(ctx, B):
    cfg = ctx.cfg.get("polish", {}).get("wells", {})
    if not cfg or not cfg.get("enabled", True):
        B.log("wells: off")
        return
    shells = [ctx.parts[n] for n in ("body_shell_white", "body_core_black", "back_shell")]
    lights = [ctx.parts[n] for n in ("lightbar_left", "lightbar_right") + tuple(f"player_led_{i}" for i in range(5))
              if n in ctx.parts]
    bvh = B.bvh_of(shells + lights)
    # swept verts (world) of every pressed part, for the flange limits
    swept = {}
    for n in WELL_PARTS + ["stick_left", "stick_right", "btn_l1", "btn_r1"]:
        ob = ctx.parts.get(n)
        if ob is None:
            continue
        if n.startswith("stick"):
            swept[n] = B.verts_world(ob)
            continue
        W, _ = _swept_local(B, ctx, n, ob, Matrix.Identity(4))
        swept[n] = W
    new, out = [], {}
    for n in cfg.get("parts", WELL_PARTS):
        ob = ctx.parts.get(n)
        if ob is None:
            continue
        others = [swept[k] for k in swept if k != n] + [B.verts_world(o) for o in lights]
        cup, info = _cup(B, ctx, n, ob, others, bvh, cfg)
        new.append(cup)
        out[n] = info
        B.log(f"wells {n}: {info}")
    scfg = cfg.get("sticks", {})
    for n in ("stick_left", "stick_right"):
        sock, info = _socket(B, ctx, n, ctx.parts[n], bvh, scfg)
        if sock is not None:
            new.append(sock)
        out[n] = info
        B.log(f"wells {n}: {info}")
    new += _vis_skins(ctx, B, cfg.get("vis_skin", {}), out)
    ctx.parts["body_core_black"] = B.join([ctx.parts["body_core_black"]] + new, "body_core_black")
    ctx.info["wells"] = out
