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
import time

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
    """make the winding consistent per connected island (recalc), then flip every island whose faces, area-weighted,
    disagree with want_fn(centre) (a direction the face must look toward). v6 s14b: per-FACE flipping left 146
    inconsistent edges in the pockets (asset-QA error)."""
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    seen, flip = set(), []
    for f0 in bm.faces:
        if f0.index in seen:
            continue
        isl, stack = [], [f0]
        seen.add(f0.index)
        while stack:
            f = stack.pop()
            isl.append(f)
            for e in f.edges:
                for g in e.link_faces:
                    if g.index not in seen:
                        seen.add(g.index)
                        stack.append(g)
        vote = 0.0
        for f in isl:
            w = want_fn(np.array(f.calc_center_median()))
            if w is not None:
                vote += f.calc_area() * (1.0 if Vector(tuple(w)).dot(f.normal) >= 0 else -1.0)
        if vote < 0:
            flip += isl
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
    if cfg.get("mode") == "trim":
        return _step_bay_trim(ctx, B, cfg)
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
        info["pocket_decimate"] = _decimate(B, pk, cfg.get("pocket_decimate_ratio", 1.0), back)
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
            info["skin_decimate"] = _decimate(B, skin, cfg.get("skin_decimate_ratio", 1.0), back)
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
    out["rest_clear"] = _rest_clear(ctx, B, cfg.get("rest_clear_mm", 0.15))


# ------------------------------------------------------------------------------------------- v8: trim the TRIGGER
def _step_bay_trim(ctx, B, cfg):
    """v8 (owner, PROJECT_NOTES §32.13): the shells stay the ORIGINAL surfaces (no slot, no pocket, no skin). The trigger
    is trimmed instead: every part of it that a static shell surface would pass through during the 0..max_deg swing
    (+- pad) is removed by an exact boolean against the shell patches it crosses, thickened (margin in front, depth
    behind) and swept back about the hinge in fine steps; the opening is closed by the cutter's own (dark) faces."""
    out = {}
    statics = [ctx.parts[n] for n in ("back_shell", "body_shell_white", "body_core_black")]
    dark = _dark(B)
    for trig in ("trigger_l2", "trigger_r2"):
        tr = ctx.parts[trig]
        mo = B.C.expected_extras(trig, ctx.contract)["motion"]
        ax = (tr.matrix_world.to_3x3() @ Vector(B.C.gl_to_bl(mo["axis"]))).normalized()
        pol = Polar(tr.matrix_world.translation, ax)
        P0 = B.verts_world(tr)
        tip = P0[np.argmin(P0[:, 2])]
        info = {"tip_dy_mm_at_10deg": round(float(pol.rot(tip[None], math.radians(10))[0][1] - tip[1]) / MM, 2)}
        if cfg.get("web", True):
            web, winfo = _make_web(B, tr, pol, cfg.get("web_step_mm", 0.8))
            info["web"] = winfo
            if web is not None:
                tr = B.join([tr, web], trig)
                ctx.parts[trig] = tr
        hc = cfg.get("hidden_cut")
        if hc and hc.get("enabled", True):
            info["hidden_cut"] = _hidden_cut(B, tr, pol, hc, dark)
            B.log(f"bay trim {trig} hidden_cut {info['hidden_cut']}")
        pad = cfg.get("trim_pad_deg", 0.5)
        tmax = cfg.get("trim_max_deg", mo["max_deg"])   # s16b: trim swept to 23 (0/0/0 proven), motion 20 = margin
        sc = cfg.get("side_cut")
        if sc and sc.get("enabled", True):
            info["side_cut"] = _side_cut(B, tr, pol, sc, dark, max(sc.get("sweep_max_deg", tmax), tmax), pad)  # s28: own sweep (26) when the trim gate drops to 24
            B.log(f"bay trim {trig} side_cut {info['side_cut']}")
        fr = cfg.get("floor_relief")
        if fr and fr.get("enabled", True):
            info["floor_relief"] = _floor_relief(B, tr, pol, statics, fr, tmax, pad)
            B.log(f"bay trim {trig} floor_relief {info['floor_relief']}")
        prl = cfg.get("paddle_relief")
        if prl and prl.get("enabled", True):
            info["paddle_relief"] = _paddle_relief(B, tr, pol, statics, prl, tmax, pad)
            B.log(f"bay trim {trig} paddle_relief {info['paddle_relief']}")
        fine = np.radians(np.arange(-pad, tmax + pad + 1e-6, cfg.get("trim_step_deg", 0.5)))
        check = np.radians(np.arange(0.0, tmax + 1e-6, 1.0))
        passes = []
        for it in range(cfg.get("trim_passes", 3)):
            P, F = _tris_world(tr)
            cutters, pinfo = [], {}
            if it > 0 and not any(_overlap_faces(B.bvh_of([ob]), P, F, pol, check) for ob in statics):
                passes.append({"pass": it, "hits_0_to_max": 0})
                break
            for ob in statics:
                hit = _overlap_faces(B.bvh_of([ob]), P, F, pol, fine)
                if not hit:
                    continue
                pk, n = _trim_patch(B, ob, hit, pol, dict(cfg, _max_deg=tmax), dark)
                pks = pk if isinstance(pk, list) else ([pk] if pk is not None else [])
                pinfo[ob.name] = {"hit": len(hit), "patch_faces": n, "cutters": len(pks),
                                  "cutter_faces": sum(len(o.data.polygons) for o in pks)}
                cutters.extend(pks)
            if not cutters:
                passes.append({"pass": it, "hits": 0})
                break
            lb = cfg.get("trim_late_below_mm")       # s29: pass >= 1 may only cut the paddle's lower part (the top
            if it > 0 and lb is not None:            # strip is clean after pass 0; pass 1 gouged the L2 top 0.25 mm)
                zc = tr.matrix_world.translation.z + lb * MM
                cutters = [c for c in (_clip_cutter_below(pk, zc) for pk in cutters) if c is not None]
                pinfo["_clip_below_hinge_mm"] = lb
                if not cutters:
                    passes.append({"pass": it, "hits": 0, "clipped_all": True})
                    break
            B.log(f"bay trim {trig} pass {it} patches {pinfo}")
            if cfg.get("trim_dry"):
                for pk in cutters:
                    d = pk.data
                    bpy.data.objects.remove(pk)
                    bpy.data.meshes.remove(d)
                break
            t0 = time.time()
            r = _trim_boolean(B, tr, cutters, pol, None if cfg.get("trim_cutter", "spin") == "spin" else fine)
            r["patches"] = pinfo
            r["seconds"] = round(time.time() - t0, 1)
            passes.append(r)
            B.log(f"bay trim {trig} pass {it}: {r}")
        info["passes"] = passes
        P, F = _tris_world(tr)
        info["crossings_after"] = {ob.name: len(_overlap_faces(B.bvh_of([ob]), P, F, pol, check)) for ob in statics}
        info["tris"] = len(F)
        bs = ctx.parts["back_shell"]
        hb = sorted(_overlap_faces(B.bvh_of([bs]), P, F, pol, check))
        if hb:                                       # where the residual crossings are (trigger-local mm: x, -z_gl, y_gl)
            Wt = tr.matrix_world.inverted()
            info["residual_at"] = [tuple(round(c / MM, 1) for c in (Wt @ (bs.matrix_world @ bs.data.polygons[i].center)))
                                   for i in hb[:6]]
            info["residual_deg"] = [min(round(math.degrees(t)) for t in check
                                        if i in _overlap_faces(B.bvh_of([bs]), P, F, pol, [t])) for i in hb[:3]]
        out[trig] = info
        B.log(f"bay trim {trig}: crossings after {info['crossings_after']} tris {len(F)} residual {info.get('residual_at')} deg {info.get('residual_deg')}")
    ctx.info["bay"] = out


def _nd_filter(a, rad, fn, disk=True):
    """numpy-only (Blender has no scipy) min/max filter over a (disk) footprint, edge-padded."""
    p = np.pad(a, rad, mode="edge")
    out = a.copy()
    n0, n1 = a.shape
    for di in range(-rad, rad + 1):
        for dj in range(-rad, rad + 1):
            if disk and di * di + dj * dj > rad * rad:
                continue
            out = fn(out, p[rad + di:rad + di + n0, rad + dj:rad + dj + n1])
    return out


def _nd_gauss(a, sig):
    k = np.arange(-int(3 * sig + 1), int(3 * sig + 1) + 1)
    w = np.exp(-0.5 * (k / sig) ** 2)
    w /= w.sum()
    r = len(k) // 2
    for ax in (0, 1):
        p = np.pad(a, [(r, r) if i == ax else (0, 0) for i in (0, 1)], mode="edge")
        a = sum(w[t] * np.take(p, np.arange(t, t + a.shape[ax]), axis=ax) for t in range(len(k)))
    return a


def _nd_fill(a, ok):
    """fill cells where ~ok by repeated neighbour averaging of filled cells (nearest-ish extrapolation)."""
    a, ok = np.where(ok, a, 0.0), ok.copy()
    while not ok.all():
        s = np.zeros_like(a)
        c = np.zeros_like(a)
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            s += np.roll(np.where(ok, a, 0.0), (di, dj), (0, 1))
            c += np.roll(ok, (di, dj), (0, 1))
        new = (~ok) & (c > 0)
        if not new.any():
            break
        a[new] = s[new] / c[new]
        ok = ok | new
    return a


def _paddle_relief(B, tr, pol, statics, pr, tmax, pad):
    """v10 (s31, owner option a): the WHITE BACK PLATE stays 100 % original; the paddle's lower back gets ONE smooth
    relief instead of v9c's jagged swept-patch notch. In hinge polar coords (s, r, phi; a press increases phi) every
    (s, r) column of the paddle spans [pmin, pmax]; the first static sample ahead of it (phi_q >= pmin) bounds the
    paddle at lim = phi_q - (tmax + pad) - clear/r (= the static surfaces rotated back over the full sweep, offset by
    clear_mm; eroded by the clearance disk in (s, r)). Cutter top surface = smin(pmax' + e, lim, blend) (rounded rim,
    no cut where lim is far) minus a quarter-round dip of edge_round_mm at the paddle's side/bottom edges where the
    relief is active; Gaussian-smoothed and shifted so it never under-cuts. Exact boolean, cut faces take the paddle's
    own material (a visible, smooth paddle surface, not a dark cap)."""
    g = pr.get("grid_mm", 0.2) * MM
    clr, e = pr.get("clear_mm", 0.3) * MM, pr.get("e_mm", 0.25) * MM
    k, R = pr.get("blend_mm", 1.2) * MM, pr.get("edge_round_mm", 0.6) * MM
    T = math.radians(pr.get("sweep_max_deg", tmax) + pad)
    Pt, Ft = _tris_world(tr)
    S = _sample_tris(Pt, Ft, pr.get("sample_mm", 0.1) * MM)
    s, r, ph = pol.of(S)
    s0, r0 = s.min() - 3 * MM, max(r.min() - 3 * MM, 0.5 * MM)
    ni, nj = int((s.max() + 3 * MM - s0) / g) + 1, int((r.max() + 3 * MM - r0) / g) + 1
    ix = lambda ss, rr: (np.clip(((ss - s0) / g).astype(int), 0, ni - 1), np.clip(((rr - r0) / g).astype(int), 0, nj - 1))
    pmin, pmax = np.full((ni, nj), np.inf), np.full((ni, nj), -np.inf)
    I, J = ix(s, r)
    np.minimum.at(pmin, (I, J), ph)
    np.maximum.at(pmax, (I, J), ph)
    fp = np.isfinite(pmax)
    fpc = _nd_filter(_nd_filter(fp, 2, np.maximum), 2, np.minimum)
    pmin_f = _nd_fill(pmin, fp)
    pmax_f = _nd_filter(_nd_fill(pmax, fp), 1, np.maximum, disk=False)
    lo, hi = Pt.min(0) - 10 * MM, Pt.max(0) + 10 * MM
    Q = []
    for ob in statics:
        P2, F2 = _tris_world(ob)
        keep = np.all((P2[F2].min(1) < hi) & (P2[F2].max(1) > lo), 1)
        if keep.any():
            Q.append(_sample_tris(P2, F2[keep], pr.get("sample_mm", 0.1) * MM))
    Q = np.vstack(Q)
    qs, qr, qp = pol.of(Q)
    m = (qs > s0) & (qs < s0 + ni * g) & (qr > r0) & (qr < r0 + nj * g)
    qs, qr, qp = qs[m], qr[m], qp[m]
    QI, QJ = ix(qs, qr)
    ahead = qp >= pmax_f[QI, QJ] - math.radians(pr.get("ahead_tol_deg", 0.75))
    qmin = np.full((ni, nj), np.inf)
    np.minimum.at(qmin, (QI[ahead], QJ[ahead]), qp[ahead])
    rad = int(math.ceil((clr + pr.get("nbr_mm", 0.15) * MM) / g))
    qmin = _nd_filter(qmin, rad, np.minimum)
    rc = r0 + (np.arange(nj) + 0.5) * g
    sc = s0 + (np.arange(ni) + 0.5) * g
    RC = np.broadcast_to(rc[None, :], (ni, nj))
    rmin = pr.get("r_min_mm", 6.0) * MM                      # top edge of the relief = a cylinder about the hinge;
    lim = np.where(np.isfinite(qmin) & (RC >= rmin), qmin - T - clr / RC, pmax_f + 1.0)   # above it: the v9c trim
    a_, b_, kk = pmax_f + e / RC, lim, k / RC
    h = np.maximum(kk - np.abs(a_ - b_), 0.0)
    f = np.minimum(a_, b_) - h * h / (4 * kk)
    depth = (pmax_f - lim) * RC                                # > 0: relief needed (world units)
    act = _nd_gauss(np.clip(depth / (0.5 * MM), 0, 1), 2.0)
    nr = int(math.ceil(R / g)) + 1
    dist, cur = np.zeros(fpc.shape), fpc.copy()
    for it in range(nr):                              # distance inside the footprint (cells), capped at nr
        dist += cur
        cur = _nd_filter(cur, 1, np.minimum, disk=True)
    dist = dist * g
    dip = np.where(dist < R, R * (1 - dist / R) ** 2, 0.0)
    f = f - act * dip / RC
    fs = _nd_gauss(f, pr.get("smooth_cells", 1.5))
    wall = _nd_filter(np.abs(f - _nd_filter(f, 1, np.minimum, disk=False)) * RC > 0.4 * MM, 4, np.maximum)
    band = (act > 0.01) & ~wall                              # smooth interior: shift so it never under-cuts
    shift = float(max(0.0, np.max((fs - f)[band]))) if band.any() else 0.0
    fs = np.minimum(fs - shift, f)                           # near walls / plate edges: the exact field
    need = (depth > 0) & fp & (RC >= rmin)
    info = {"cells_cut": int(need.sum()), "shift_deg": round(math.degrees(shift), 3)}
    if not need.any():
        return info
    info["depth_mm_max"] = round(float(depth[need].max()) / MM, 2)
    thr = (fs < pmin_f) & fp & (RC >= rmin)
    info["through_cells"] = int(thr.sum())
    Wi = tr.matrix_world.inverted()
    ii, jj = np.nonzero(need)
    Lp = np.array([Wi @ Vector(p) for p in pol.to(sc[ii], rc[jj], pmax_f[ii, jj])]) / MM   # trigger-local (x, -z_gl, y_gl)
    info["region_local_mm"] = {"x": [round(float(Lp[:, 0].min()), 1), round(float(Lp[:, 0].max()), 1)],
                               "y_gl": [round(float(Lp[:, 2].min()), 1), round(float(Lp[:, 2].max()), 1)],
                               "z_gl": [round(float(-Lp[:, 1].max()), 1), round(float(-Lp[:, 1].min()), 1)],
                               "r": [round(float(rc[jj].min()) / MM, 1), round(float(rc[jj].max()) / MM, 1)]}
    if thr.any():
        ti, tj = np.nonzero(thr)
        Lt = np.array([Wi @ Vector(p) for p in pol.to(sc[ti], rc[tj], pmin_f[ti, tj])]) / MM
        info["through_y_gl"] = [round(float(Lt[:, 2].min()), 1), round(float(Lt[:, 2].max()), 1)]
    # cutter = closed slab over the active block: top = fs, bottom = fs + deep, side walls
    ab = _nd_filter(depth > -1.0 * MM, int(2.0 * MM / g), np.maximum) & np.isfinite(fs)
    ai, aj = np.nonzero(ab)
    i0, i1, j0, j1 = ai.min(), ai.max() + 1, aj.min(), aj.max() + 1
    top = fs[i0:i1, j0:j1]
    bot = np.minimum(top + pr.get("deep_rad", 1.0), math.pi - 0.01)
    nI, nJ = top.shape
    SS, RR = np.meshgrid(sc[i0:i1], rc[j0:j1], indexing="ij")
    V = np.vstack([pol.to(SS.ravel(), RR.ravel(), top.ravel()), pol.to(SS.ravel(), RR.ravel(), bot.ravel())])
    off = nI * nJ
    vid = lambda i, j: i * nJ + j
    faces = []
    for i in range(nI - 1):
        for j in range(nJ - 1):
            q = (vid(i, j), vid(i + 1, j), vid(i + 1, j + 1), vid(i, j + 1))
            faces.append(q)
            faces.append(tuple(off + v for v in reversed(q)))
    ring = ([vid(i, 0) for i in range(nI)] + [vid(nI - 1, j) for j in range(1, nJ)]
            + [vid(i, nJ - 1) for i in range(nI - 2, -1, -1)] + [vid(0, j) for j in range(nJ - 2, 0, -1)])
    for a, b in zip(ring, ring[1:] + ring[:1]):
        faces.append((b, a, off + a, off + b))
    mat_area = {}
    for p in tr.data.polygons:
        mat_area[p.material_index] = mat_area.get(p.material_index, 0.0) + p.area
    mi = max(mat_area, key=mat_area.get)
    mat = tr.material_slots[mi].material if tr.material_slots else None
    cut = _mesh_object(B, tr.name + "_relief", [tuple(v) for v in V], faces, mat)
    bm = bmesh.new()
    bm.from_mesh(cut.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(cut.data)
    bm.free()
    nb = len(tr.data.polygons)
    md = tr.modifiers.new("relief", "BOOLEAN")
    md.operation, md.object, md.solver = "DIFFERENCE", cut, "EXACT"
    md.use_hole_tolerant = True
    if hasattr(md, "material_mode"):
        md.material_mode = "TRANSFER"
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tr.evaluated_get(dg))
    tr.modifiers.remove(md)
    old, tr.data = tr.data, me
    if old.users == 0:
        bpy.data.meshes.remove(old)
    d = cut.data
    bpy.data.objects.remove(cut)
    bpy.data.meshes.remove(d)
    info.update({"faces_before": nb, "faces_after": len(tr.data.polygons), "cutter_grid": [int(nI), int(nJ)]})
    return info


def _hidden_cut(B, tr, pol, hc, dark):
    """v9 (s21): with the hinge at the paddle's top-front corner the paddle's HIDDEN upper-rear strip swings UP into
    body_core_black (dark faces are never trim patches, so the swept trim cannot remove it). Cut that strip off with a
    box in the trigger's local frame (glTF hinge-relative mm): keep gl y <= y_above_mm OR gl z <= z_behind_mm. The cap
    faces take the dark material (closed, flat). work/s21/locate.py located the crossings (y -3.5..0, z 6.7..8.7)."""
    V = np.array([tuple(v.co) for v in tr.data.vertices])
    lo, hi = V.min(0), V.max(0)
    m = hc.get("margin_mm", 3.0) * MM
    ya, zb = hc["y_above_mm"] * MM, hc["z_behind_mm"] * MM   # gl y -> bl z ; gl z -> bl -y
    x0, x1 = lo[0] - m, hi[0] + m
    y0, y1 = lo[1] - m, -zb                                    # bl y range (gl z >= zb)
    z0, z1 = ya, hi[2] + m                                     # bl z range (gl y >= ya)
    if y0 >= y1 or z0 >= z1:
        return {"skipped": "empty box"}
    corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    W = tr.matrix_world
    me = bpy.data.meshes.new(tr.name + "_hidcut")
    me.from_pydata([tuple(W @ Vector(c)) for c in corners], [],
                   [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
    me.materials.append(dark)
    me.validate()
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    box = bpy.data.objects.new(tr.name + "_hidcut", me)
    bpy.context.scene.collection.objects.link(box)
    f_before = len(tr.data.polygons)
    n_in = int(((V[:, 2] > ya) & (-V[:, 1] > zb)).sum())
    r = _trim_boolean(B, tr, [box], pol, None)
    return {"box_bl_m": [round(v, 4) for v in (x0, x1, y0, y1, z0, z1)], "verts_inside": n_in,
            "faces_before": f_before, "faces_after": len(tr.data.polygons), "bool": {k: r[k] for k in r if k != "patches"}}


def _side_cut(B, tr, pol, sc, dark, tmax, pad):
    """v9c (s23): with the hinge ~2 mm above the paddle top, the SOURCE paddle's outer top side pokes 0.2-0.6 mm into the
    bay's planar side wall at REST (work/s23/trimdiag.py; v8i/v9b hid this because their trims ran about other hinges).
    The swing is TANGENT to that wall and the radius is 2-6 mm, so the spin trim cannot remove it (its cutter is
    ~0.05 mm deep there) and its slivers poisoned the whole boolean (230 crossings left, rest included).
    Cut instead: remove |x| > min over the swing of the wall plane |x| = A + B*y + C*z (gl hinge-relative mm, fitted by
    work/s23/sidefit.py, resid <= 0.05) minus off_mm, for gl y >= y_min_mm (the strip inside the bay, behind the wall).
    Heightfield cutter in the trigger's local frame (gl y -> bl z, gl z -> bl -y); dark flat caps."""
    V = np.array([tuple(v.co) for v in tr.data.vertices]) / MM          # bl local mm
    gx, gy, gz = V[:, 0], V[:, 2], -V[:, 1]
    A_, B_, C_ = sc["plane_absx_mm"]
    off, m, st = sc.get("off_mm", 0.15), sc.get("margin_mm", 2.0), sc.get("step_mm", 0.25)
    sgn = 1.0 if tr.matrix_world.translation.x > 0 else -1.0
    ys = np.arange(sc["y_min_mm"], gy.max() + m + 1e-9, st)
    zs = np.arange(gz.min() - m, gz.max() + m + 1e-9, st)
    Y, Z = np.meshgrid(ys, zs, indexing="ij")
    xin = np.full(Y.shape, np.inf)
    for d in np.arange(-pad, tmax + pad + 1e-9, 0.5):           # a rest point at (y, z) sits at rot(-d) when pressed by d
        a = math.radians(-d)
        yy, zz = Y * math.cos(a) - Z * math.sin(a), Y * math.sin(a) + Z * math.cos(a)
        xin = np.minimum(xin, A_ + B_ * yy + C_ * zz)
    xout = np.abs(gx).max() + m
    xin = np.minimum(xin - off, xout - 0.5)
    n_in = int(((np.abs(gx) > np.interp(gy, ys, xin.min(1))) & (gy >= sc["y_min_mm"])).sum())
    ny, nz = Y.shape
    W = tr.matrix_world
    verts = []
    for X_ in (xin, np.full(Y.shape, xout)):
        for i in range(ny):
            for j in range(nz):
                verts.append(tuple(W @ Vector((sgn * X_[i, j] * MM, -Z[i, j] * MM, Y[i, j] * MM))))
    idx = lambda s_, i, j: s_ * ny * nz + i * nz + j
    faces = []
    for s_ in (0, 1):
        for i in range(ny - 1):
            for j in range(nz - 1):
                q = [idx(s_, i, j), idx(s_, i + 1, j), idx(s_, i + 1, j + 1), idx(s_, i, j + 1)]
                faces.append(q if s_ == 0 else q[::-1])
    ring = [(i, 0) for i in range(ny)] + [(ny - 1, j) for j in range(1, nz)] + \
           [(i, nz - 1) for i in range(ny - 2, -1, -1)] + [(0, j) for j in range(nz - 2, 0, -1)]
    for k in range(len(ring)):
        (i0, j0), (i1, j1) = ring[k], ring[(k + 1) % len(ring)]
        faces.append([idx(0, i0, j0), idx(1, i0, j0), idx(1, i1, j1), idx(0, i1, j1)])
    me = bpy.data.meshes.new(tr.name + "_sidecut")
    me.from_pydata(verts, [], faces)
    me.materials.append(dark)
    me.validate()
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    box = bpy.data.objects.new(tr.name + "_sidecut", me)
    bpy.context.scene.collection.objects.link(box)
    f_before = len(tr.data.polygons)
    r = _trim_boolean(B, tr, [box], pol, None)
    return {"sign": sgn, "grid": [ny, nz], "xin_mm": [round(float(xin.min()), 2), round(float(xin.max()), 2)],
            "verts_beyond": n_in, "faces_before": f_before, "faces_after": len(tr.data.polygons),
            "bool": {k: r[k] for k in r if k != "patches"}}


def _floor_relief(B, tr, pol, statics, fr, tmax, pad):
    """v9d (s26/s27, owner: 'the spike on the paddle's lower edge'): the swept trim cut the paddle's VISIBLE lower back
    corner (gl hinge-rel y < protect_y_mm) where it swings into the bay floor from ~4 deg, leaving a jagged notch/spike.
    Instead of cutting the paddle there, the hidden bay FLOOR (static shell faces below floor_y_mm, inside the paddle's
    box) is pushed out of the swept volume of that protected part: in hinge polar coords (s, r, phi) the part occupies
    phi <= pmax(s, r) at rest, so over -pad..sweep_max_deg it sweeps up to pmax + sweep; every floor face sample inside
    that band (+ clear_mm) gives its face's vertices a rotation dphi ABOUT THE HINGE (= along the paddle's own motion
    direction, never the surface normal) that puts it ahead of the paddle at full sweep. The per-vertex dphi is spread
    with a smooth (1-d/R)^2 bowl over the floor patch, so the relief is a shallow, smooth, dark bowl hidden in the bay."""
    from mathutils.kdtree import KDTree
    Wi = np.array(tr.matrix_world.inverted())
    py, fy = fr.get("protect_y_mm", -9.0), fr.get("floor_y_mm", -6.8)
    clr, cap = fr.get("clear_mm", 0.3) * MM, fr.get("max_mm", 3.0) * MM
    R, h = fr.get("radius_mm", 2.5) * MM, fr.get("nbr_mm", 0.45) * MM
    T = math.radians(max(fr.get("sweep_max_deg", 26.0), tmax) + pad)
    padr = math.radians(pad)

    def loc_y(P):                                    # bl local z of the trigger at rest = gl y, hinge-relative (mm)
        return (np.asarray(P) @ Wi[:3, :3].T + Wi[:3, 3])[:, 2] / MM

    Pt, Ft = _tris_world(tr)
    S = _sample_tris(Pt, Ft, fr.get("sample_mm", 0.3) * MM)
    S = S[loc_y(S) < py]
    if not len(S):
        return {"protected_samples": 0}
    ss, rr, ph = pol.of(S)
    kd = KDTree(len(S))
    for k in range(len(S)):
        kd.insert((float(ss[k]), float(rr[k]), 0.0), k)
    kd.balance()
    lo, hi = S.min(0) - 0.006, S.max(0) + 0.006
    out = {"protected_samples": int(len(S))}
    for ob in statics:
        if ob.name not in fr.get("meshes", ("back_shell", "body_core_black")):
            continue
        P, F = _tris_world(ob)
        inbox = np.all((P > lo) & (P < hi), axis=1) & (loc_y(P) < fy)
        fsel = np.nonzero(inbox[F].all(axis=1))[0]
        if not len(fsel):
            out[ob.name] = {"faces": 0}
            continue
        Q, fid = [], []
        for f in fsel:                               # per-face samples so a big floor triangle's interior counts too
            q = _sample_tris(P[F[f]], np.array([[0, 1, 2]]), fr.get("sample_mm", 0.3) * MM)   # this face only
            Q.append(q)
            fid.append(np.full(len(q), f))
        Q, fid = np.concatenate(Q), np.concatenate(fid)
        qs, qr, qp = pol.of(Q)
        dphi_v = np.zeros(len(P))
        inside = 0
        for k in range(len(Q)):
            nb = kd.find_range((float(qs[k]), float(qr[k]), 0.0), h)
            if not nb:
                continue
            pp = ph[[i for _, i, _ in nb]]
            pmin, pmax = float(pp.min()), float(pp.max())
            c = clr / max(float(qr[k]), 1e-4)
            if qp[k] < pmin - padr - c or qp[k] > pmax + T + c:
                continue                             # outside the swept band
            if qp[k] < pmax:
                inside += 1                          # inside the part's angular span (a concave ring): push past it too
            need = pmax + T + c - qp[k]
            for v in F[fid[k]]:
                dphi_v[v] = max(dphi_v[v], need)
        moved = np.nonzero(dphi_v > 0)[0]
        if not len(moved):
            out[ob.name] = {"faces": int(len(fsel)), "samples": int(len(Q)), "moved": 0, "inside": inside}
            continue
        _, rv, _ = pol.of(P)
        capv = cap / np.maximum(rv, 1e-4)
        capped = int((dphi_v[moved] > capv[moved] + 1e-9).sum())
        dphi_v = np.minimum(dphi_v, capv)
        me0, Mn = ob.data, ob.matrix_world.to_3x3()
        Nv = np.array([tuple((Mn @ vv.normal).normalized()) for vv in me0.vertices])
        Tg = np.cross(pol.a, P - pol.H)
        Tg /= np.maximum(np.linalg.norm(Tg, axis=1), 1e-12)[:, None]
        facing = (Nv * Tg).sum(1) < fr.get("facing_max", 0.2)   # floor faces the incoming paddle; outer walls do not
        outward = int((~facing[moved]).sum())
        cand = np.nonzero(inbox & facing)[0]         # the bounded floor patch the bowl may spread over
        kv = KDTree(len(cand))
        for k, v in enumerate(cand):
            kv.insert(Vector(tuple(P[v])), int(v))
        kv.balance()
        sm = dphi_v.copy()
        for j in moved:
            for _, v, dist in kv.find_range(Vector(tuple(P[j])), R):
                sm[v] = max(sm[v], dphi_v[j] * (1.0 - dist / R) ** 2)
        # fade to 0 at the patch edge (gl y = floor_y): the faces straddling it must not stretch into slivers
        ramp = fr.get("edge_ramp_mm", 0.0)
        if ramp > 0:
            sm *= np.clip((fy - loc_y(P)) / ramp, 0.0, 1.0)
        idx = np.nonzero(sm > 1e-7)[0]
        # pierce guard: a vertex moving along its arc must never pass through another face of the ORIGINAL shell (the
        # visible outer wall behind the floor); stop wall_mm short of the first hit (arc walked in 1 deg chords)
        mv = sm > 1e-7                                # faces that move with the relief are not walls
        bo = BVHTree.FromPolygons([tuple(q) for q in P], [tuple(pg.vertices) for pg in ob.data.polygons
                                                          if not mv[list(pg.vertices)].any()])
        wall, limited = fr.get("wall_mm", 0.6) * MM, 0
        for v in idx:
            n = max(2, int(math.ceil(math.degrees(sm[v]))))
            prev, lim = P[v], sm[v]
            for i in range(1, n + 1):
                cur = pol.rot(P[v][None], sm[v] * i / n)[0]
                d = cur - prev
                L = float(np.linalg.norm(d))
                if L < 1e-9:
                    continue
                o = Vector(tuple(prev))
                loc, nrm, fi, dist = bo.ray_cast(o, Vector(tuple(d / L)), L + wall)
                if loc is not None:
                    lim = max(0.0, sm[v] * (i - 1) / n + (min(dist, L) - wall) / max(float(rv[v]), 1e-4))
                    limited += 1
                    break
                prev = cur
            sm[v] = min(sm[v], max(lim, 0.0))
        idx = np.nonzero(sm > 1e-7)[0]
        # the same vertex index space as _tris_world: mesh vertices (world = M @ co)
        Minv = ob.matrix_world.inverted()
        me = ob.data
        dist_mm = []
        for v in idx:
            nv = pol.rot(P[v][None], float(sm[v]))[0]
            dist_mm.append(float(np.linalg.norm(nv - P[v])) / MM)
            me.vertices[int(v)].co = Minv @ Vector(tuple(nv))
        me.update()
        ym = loc_y(P[idx])
        fp = np.nonzero(loc_y(Pt[Ft].mean(axis=1)) < py)[0]       # the protected faces: still swept into this shell?
        th_chk = np.radians(np.arange(0.0, max(fr.get("sweep_max_deg", 26.0), tmax) + 1e-6, 1.0))
        prot_hits = len(_overlap_faces(B.bvh_of([ob]), Pt, Ft[fp], pol, th_chk))
        out[ob.name] = {"prot_hits_0_26": prot_hits, "pierce_limited": limited, "moved_outward_facing": outward, "faces": int(len(fsel)), "samples": int(len(Q)), "moved": int(len(moved)),
                        "spread": int(len(idx)), "inside": inside, "capped": capped,
                        "max_mm": round(max(dist_mm), 2), "p50_mm": round(float(np.median(dist_mm)), 2),
                        "max_deg": round(math.degrees(float(sm.max())), 1),
                        "gl_y": [round(float(ym.min()), 1), round(float(ym.max()), 1)]}
    return out


def _trim_patch(B, ob, hit, pol, cfg, dark):
    """the crossed faces of a static shell (+ rings; the dark liner excluded: it is a hidden helper and must not
    shave the trigger's visible top) as a closed slab: margin toward the approaching trigger, depth behind."""
    me = ob.data.copy()
    me.transform(ob.matrix_world)
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    mats = [m.name if m else "" for m in me.materials]
    seed = [bm.faces[i] for i in hit if i < len(bm.faces) and (not mats or mats[bm.faces[i].material_index] != dark.name)]
    if not seed:
        bm.free()
        bpy.data.meshes.remove(me)
        return None, 0
    keep = _region_faces(bm, seed, cfg.get("trim_rings", 2))
    keep = {f for f in keep if not mats or mats[f.material_index] != dark.name}
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f not in keep], context="FACES")
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=2e-6)
    for f in bm.faces:
        f.material_index = 0
    bm.to_mesh(me)
    bm.free()
    me.materials.clear()
    me.materials.append(dark)
    pk = bpy.data.objects.new(ob.name + "_trimpatch", me)
    bpy.context.scene.collection.objects.link(pk)
    # normals toward the side the trigger comes from: a trigger point moves along a x (p - H) when pressed, so the
    # shell (seen from the trigger) moves along -(a x (p - H)): the approach side is -(a x (c - H))
    _orient(pk, lambda c: -np.cross(pol.a, c - pol.H))
    if cfg.get("trim_cutter", "spin") == "spin":
        # split by the sign of n . v (v = the shell's motion relative to the trigger): a swept FOLD (the shell turning
        # so the motion crosses it from the other side) cancels the winding number of a single swept solid
        parts = []
        for sgn in (1, -1):
            m2 = pk.data.copy()
            bm = bmesh.new()
            bm.from_mesh(m2)
            bm.normal_update()
            drop, flip = [], []
            for f in bm.faces:
                c = np.array(f.calc_center_median())
                v = np.cross(pol.a, c - pol.H)
                side = 1 if Vector(tuple(-v)).dot(f.normal) >= 0 else -1
                if side != sgn:
                    drop.append(f)
            bmesh.ops.delete(bm, geom=drop, context="FACES")
            if sgn < 0:
                bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
            n_ = len(bm.faces)
            bm.to_mesh(m2)
            bm.free()
            if n_ == 0:
                bpy.data.meshes.remove(m2)
                continue
            o = bpy.data.objects.new(pk.name + ("_f" if sgn > 0 else "_b"), m2)
            bpy.context.scene.collection.objects.link(o)
            _spin_cutter(o, pol, cfg)
            parts.append(o)
        d = pk.data
        bpy.data.objects.remove(pk)
        bpy.data.meshes.remove(d)
        return parts, len(keep)
    depth, margin = cfg.get("trim_depth_mm", 1.5) * MM, cfg.get("trim_margin_mm", 0.12) * MM
    md = pk.modifiers.new("slab", "SOLIDIFY")
    md.thickness = depth + margin
    md.offset = 2.0 * margin / (depth + margin) - 1.0          # spans [-depth, +margin] along the normal
    md.use_rim = True
    md.use_even_offset = True
    md.use_quality_normals = True
    dg = bpy.context.evaluated_depsgraph_get()
    solid = bpy.data.meshes.new_from_object(pk.evaluated_get(dg))
    pk.modifiers.remove(md)
    old = pk.data
    pk.data = solid
    bpy.data.meshes.remove(old)
    return pk, len(keep)


def _spin_cutter(pk, pol, cfg):
    """replace the patch by the closed solid it sweeps RELATIVE to the trigger: the patch rotated by alpha in
    [-(max+pad), +deep] about the hinge (the shell seen from a trigger turned by +theta sits at -theta). Faces: the
    patch at both ends + its boundary edges spun in fine steps. One operand, no overlapping copies."""
    max_deg = cfg["_max_deg"]
    a0 = -math.radians(max_deg + cfg.get("trim_pad_deg", 0.5))
    a1 = math.radians(cfg.get("trim_deep_deg", 10.0))
    n = max(2, int(math.ceil((a1 - a0) / math.radians(cfg.get("trim_spin_step_deg", 0.5)))))
    me = pk.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=2e-6)
    # grow the patch past its boundary (in its own tangent plane) by trim_edge_mm: the walls are the boundary swept,
    # so without this the shell's open rim edge would lie exactly ON the trimmed trigger at every angle (contact)
    grow = cfg.get("trim_edge_mm", 0.2) * MM
    if grow > 0:
        bm.normal_update()
        be = [e for e in bm.edges if len(e.link_faces) == 1]
        outd = {}
        for e in be:
            f = e.link_faces[0]
            ev = e.verts[1].co - e.verts[0].co
            d = ev.cross(f.normal)
            if d.dot((e.verts[0].co + e.verts[1].co) / 2 - f.calc_center_median()) < 0:
                d = -d
            if d.length > 1e-12:
                d.normalize()
            for v in e.verts:
                outd[v] = outd.get(v, Vector((0, 0, 0))) + d
        ret = bmesh.ops.extrude_edge_only(bm, edges=be)
        newv = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMVert)]
        for v in newv:
            old = [e.other_vert(v) for e in v.link_edges if e.other_vert(v) in outd]
            if old:
                d = outd[old[0]]
                if d.length > 1e-12:
                    v.co += d.normalized() * grow
    P = np.array([tuple(v.co) for v in bm.verts])
    vid = {v: k for k, v in enumerate(bm.verts)}
    faces = [[vid[v] for v in f.verts] for f in bm.faces]
    bnd = [(vid[e.verts[0]], vid[e.verts[1]], e.link_faces[0]) for e in bm.edges if len(e.link_faces) == 1]
    # boundary edges in the winding of their face (so the walls' winding follows)
    bedges = []
    for i, j, f in bnd:
        vs = [vid[v] for v in f.verts]
        k = vs.index(i)
        bedges.append((i, j) if vs[(k + 1) % len(vs)] == j else (j, i))
    bm.free()
    nv = len(P)
    angles = np.linspace(a0, a1, n + 1)
    rings = [pol.rot(P, a) for a in angles]          # every vertex at every angle (only boundary ones are used inside)
    out = bmesh.new()
    vv = []
    for k, Q in enumerate(rings):
        if k in (0, n):
            vv.append([out.verts.new(tuple(q)) for q in Q])
        else:
            used = {i for e in bedges for i in e}
            vv.append({i: out.verts.new(tuple(Q[i])) for i in used})
    for f in faces:                                   # start cap: the patch's winding (normal toward the trigger)
        out.faces.new([vv[0][i] for i in f])
    for f in faces:                                   # end cap: reversed
        out.faces.new([vv[n][i] for i in reversed(f)])
    for i, j in bedges:                               # walls
        for k in range(n):
            out.faces.new([vv[k][j], vv[k][i], vv[k + 1][i], vv[k + 1][j]])
    out.normal_update()
    bmesh.ops.recalc_face_normals(out, faces=out.faces[:])
    out.to_mesh(me)
    out.free()
    me.update()
    _ = nv


def _clip_cutter_below(pk, zc):
    """s29: the trim cutter pk reduced to its part below world z = zc (exact INTERSECT with a box), in place; None
    (object removed) when nothing is left."""
    W = pk.matrix_world
    bb = [W @ Vector(c) for c in pk.bound_box]
    lo = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb))) - Vector((0.01, 0.01, 0.01))
    hi = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb))) + Vector((0.01, 0.01, 0.01))
    if lo.z + 0.01 >= zc:                              # wholly above: nothing left
        d = pk.data
        bpy.data.objects.remove(pk)
        bpy.data.meshes.remove(d)
        return None
    if hi.z - 0.01 <= zc:                              # wholly below already
        return pk
    tmp_link = not pk.users_collection
    if tmp_link:
        bpy.context.scene.collection.objects.link(pk)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    top = min(zc, hi.z)
    for v in bm.verts:
        v.co = Vector((lo.x if v.co.x < 0 else hi.x, lo.y if v.co.y < 0 else hi.y, lo.z if v.co.z < 0 else top))
    bme = bpy.data.meshes.new("clip_box")
    bm.to_mesh(bme)
    bm.free()
    box = bpy.data.objects.new("clip_box", bme)
    bpy.context.scene.collection.objects.link(box)
    md = pk.modifiers.new("clip", "BOOLEAN")
    md.operation = "INTERSECT"
    md.object = box
    md.solver = "EXACT"
    md.use_self = True
    md.use_hole_tolerant = True
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(pk.evaluated_get(dg))
    pk.modifiers.remove(md)
    if tmp_link:
        bpy.context.scene.collection.objects.unlink(pk)
    bpy.data.objects.remove(box)
    bpy.data.meshes.remove(bme)
    old = pk.data
    pk.data = me
    bpy.data.meshes.remove(old)
    if not me.polygons:
        bpy.data.objects.remove(pk)
        bpy.data.meshes.remove(me)
        return None
    return pk


def _trim_boolean(B, tr, cutters, pol, thetas):
    """tr minus the union of every cutter swept back about the hinge (linked copies at -theta); the trigger's own
    faces keep their original (custom) normals, the new cap faces are flat and dark; loose islands are dropped."""
    coll = bpy.data.collections.new("trim_cutters")
    bpy.context.scene.collection.children.link(coll)
    H = Vector(tuple(pol.H))
    objs = []
    for pk in cutters:
        if thetas is None:                            # already swept (spin cutter): the object itself
            o = bpy.data.objects.new(pk.name + "_op", pk.data)
            coll.objects.link(o)
            objs.append(o)
            continue
        for th in thetas:
            o = bpy.data.objects.new(pk.name + f"_{math.degrees(th):.2f}", pk.data)
            o.matrix_world = Matrix.Translation(H) @ Matrix.Rotation(-th, 4, Vector(tuple(pol.a))) @ Matrix.Translation(-H)
            coll.objects.link(o)
            objs.append(o)
    # the original surface, for the normals afterwards (trigger local space; its matrix does not change)
    me0 = tr.data
    me0.calc_loop_triangles()
    cn0 = [Vector(c.vector) for c in me0.corner_normals]
    tri_v = [tuple(me0.vertices[me0.loops[li].vertex_index].co.copy() for li in lt.loops) for lt in me0.loop_triangles]
    tri_n = [tuple(cn0[li] for li in lt.loops) for lt in me0.loop_triangles]
    bvh0 = BVHTree.FromPolygons([tuple(v) for t in tri_v for v in t], [(3 * k, 3 * k + 1, 3 * k + 2) for k in range(len(tri_v))])
    f0 = len(me0.polygons)
    md = tr.modifiers.new("trim", "BOOLEAN")
    md.operation = "DIFFERENCE"
    md.operand_type = "COLLECTION"
    md.collection = coll
    md.solver = "EXACT"
    md.use_hole_tolerant = True
    md.use_self = thetas is None
    if hasattr(md, "material_mode"):
        md.material_mode = "TRANSFER"
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tr.evaluated_get(dg))
    tr.modifiers.remove(md)
    for o in objs:
        bpy.data.objects.remove(o)
    bpy.data.collections.remove(coll)
    for pk in cutters:
        d = pk.data
        bpy.data.objects.remove(pk)
        bpy.data.meshes.remove(d)
    # loose islands: keep the biggest connected part (the paddle)
    bm = bmesh.new()
    bm.from_mesh(me)
    seen, comps = set(), []
    for f in bm.faces:
        if f in seen:
            continue
        stack, comp = [f], []
        seen.add(f)
        while stack:
            g = stack.pop()
            comp.append(g)
            for e in g.edges:
                for h in e.link_faces:
                    if h not in seen:
                        seen.add(h)
                        stack.append(h)
        comps.append(comp)
    comps.sort(key=lambda c: -sum(x.calc_area() for x in c))
    drop = [f for c in comps[1:] for f in c]
    dropped_area = sum(f.calc_area() for f in drop) / (MM * MM)
    if drop:
        bmesh.ops.delete(bm, geom=drop, context="FACES")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    ngons = [f for f in bm.faces if len(f.verts) > 4]      # the exporter makes no tangents for n-gons
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons, quad_method="BEAUTY", ngon_method="BEAUTY")
    bm.to_mesh(me)
    bm.free()
    darkname = _dark(B).name
    mats = [m.name if m else "" for m in me.materials]
    # normals: original faces -> the original corner normal interpolated at the corner (the face whose normal agrees
    # best among the triangles touching that point); cap faces -> flat
    me.calc_loop_triangles()
    cn, ncap = [], 0
    for p in me.polygons:
        cap = bool(mats) and mats[p.material_index] == darkname and p.index >= 0
        pn = Vector(p.normal)
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            hits = bvh0.find_nearest_range(co, 2e-5)
            if cap or not hits:
                cn.append(pn)
                continue
            best = max(hits, key=lambda h: h[1].dot(pn))
            k = best[2]
            a, b_, c = tri_v[k]
            w = _bary(co, a, b_, c)
            n = tri_n[k][0] * w[0] + tri_n[k][1] * w[1] + tri_n[k][2] * w[2]
            cn.append(n.normalized() if n.length > 1e-9 else pn)
        ncap += cap
    for p in me.polygons:
        p.use_smooth = True
    me.normals_split_custom_set(cn)
    old = tr.data
    tr.data = me
    bpy.data.meshes.remove(old)
    return {"cutter_copies": len(objs), "faces_before": f0, "faces_after": len(me.polygons), "cap_faces": ncap,
            "islands_dropped": len(comps) - 1, "dropped_area_mm2": round(dropped_area, 1)}


def _bary(p, a, b, c):
    v0, v1, v2 = b - a, c - a, p - a
    d00, d01, d11 = v0.dot(v0), v0.dot(v1), v1.dot(v1)
    d20, d21 = v2.dot(v0), v2.dot(v1)
    den = d00 * d11 - d01 * d01
    if abs(den) < 1e-30:
        return (1.0, 0.0, 0.0)
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    return (1.0 - v - w, v, w)


def _rest_clear(ctx, B, clear_mm):
    """the base model's L1/L2 separator plate (body_core_black, base_parts) is COPLANAR with the trigger's top at rest
    (both at y 0.4 mm): 16 edge/face crossings at 0 deg in v5 and v6. Lift every non-liner core vertex within
    clear_mm of the rest trigger (inside its box) straight up (toward L1, 0.7 mm above) to clear_mm."""
    core = ctx.parts["body_core_black"]
    dark = _dark(B).name
    mats = [m.name if m else "" for m in core.data.materials]
    darkv = set()
    for pg in core.data.polygons:
        if mats and mats[pg.material_index] == dark:
            darkv.update(pg.vertices)
    Mw = core.matrix_world
    Mi = Mw.inverted()
    moved = {}
    for trig in ("trigger_l2", "trigger_r2"):
        tr = ctx.parts[trig]
        bvh = B.bvh_of([tr])
        P = B.verts_world(tr)
        lo, hi = P.min(0) - 0.5 * MM, P.max(0) + 0.5 * MM
        n = 0
        for v in core.data.vertices:
            if v.index in darkv:
                continue
            w = Mw @ v.co
            if not all(lo[i] <= w[i] <= hi[i] for i in range(3)):
                continue
            hit = bvh.find_nearest(w)
            if hit[0] is None or hit[3] >= clear_mm * MM or w.z < hit[0].z - 1e-6:
                continue                                    # far enough, or below the trigger's surface point
            v.co = Mi @ (w + Vector((0, 0, clear_mm * MM - hit[3])))
            n += 1
        moved[trig] = n
    core.data.update()
    B.log(f"bay rest_clear: lifted {moved} core verts to {clear_mm} mm above the rest trigger")
    return moved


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


def _decimate(B, ob, ratio, shell=None, push_mm=0.0, planar_deg=None):
    """v7 (s15): a dark skin only needs a coarse cover: QEM collapse to `ratio` of its faces (triangulated). Returns
    (tris_before, tris_after, overlaps with `shell`): an overlap = the coarse skin pokes through its shell.
    v8 (s16, §32.13): planar_deg = PLANAR dissolve instead (faces within planar_deg merge, boundary kept, then
    triangulated): no vertex moves, so the skin stays exactly where it was built (QEM chords poked through the
    shells = visible 'teeth')."""
    n0 = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    ov0 = len(B.bvh_of([ob]).overlap(B.bvh_of([shell]))) if shell is not None else None
    if planar_deg is None and (ratio >= 1.0 or n0 < 64):
        return n0, n0, ov0, ov0
    md = ob.modifiers.new("v7_decimate", "DECIMATE")
    if planar_deg is not None:
        md.decimate_type = "DISSOLVE"
        md.angle_limit = math.radians(planar_deg)
        md.use_dissolve_boundaries = False
    else:
        md.decimate_type = "COLLAPSE"
        md.ratio = ratio
        md.use_collapse_triangulate = True
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    ob.modifiers.remove(md)
    old = ob.data
    ob.data = me
    bpy.data.meshes.remove(old)
    if planar_deg is not None:
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3], quad_method="BEAUTY",
                              ngon_method="BEAUTY")
        bm.to_mesh(me)
        bm.free()
        push_mm = 0.0
    if push_mm:
        # the coarse chords cut corners: push the cover deeper (along its own normal = into the body) by push_mm
        me.update()
        for v in me.vertices:
            v.co += v.normal * (push_mm * MM)
        me.update()
    # per-face box projection (dominant normal axis): collapse leaves UV slivers of zero area (asset-QA error,
    # degenerate tangents); the dark liner has no texture, so any non-degenerate UV will do
    if me.uv_layers:
        lay = me.uv_layers.active or me.uv_layers[0]
        for p in me.polygons:
            ax = int(np.argmax(np.abs(np.array(p.normal))))
            i, j = [k for k in range(3) if k != ax]
            for li in p.loop_indices:
                co = me.vertices[me.loops[li].vertex_index].co
                lay.data[li].uv = (co[i] * 5.0 + 0.5, co[j] * 5.0 + 0.5)
    n1 = sum(len(p.vertices) - 2 for p in me.polygons)
    ov = None
    if shell is not None:
        ov = len(B.bvh_of([ob]).overlap(B.bvh_of([shell])))
    return n0, n1, ov0, ov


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
    statics = [ctx.parts[n] for n in static]
    statics_bvh = B.bvh_of(statics)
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
    allV = np.concatenate([base[k][0] for k in base])
    bb0, bb1 = allV.min(0) - 5 * MM, allV.max(0) + 5 * MM      # ray origins must lie OUTSIDE the device's box

    def outside(p):
        return bool(np.any(p < bb0) or np.any(p > bb1))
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
                Vs.append(V)
                Fs.append(F + off)
                Ds.append(dk)
                owner += [o.name] * len(F)
                off += len(V)
            V = np.concatenate(Vs)
            F = np.concatenate(Fs)
            D = np.concatenate(Ds)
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
                    if not outside(cam):
                        continue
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

        def f(cen, fi, sel=sel):
            if fi not in sel:
                return -1.0
            for fld, fsk in fields:
                if fsk(cen) > 0 or fld(cen) > -keep:
                    return -1.0
            return 1.0
        skin, nf = _inner_skin(B, ob, f, cfg.get("offset_mm", 0.15), f"vis_skin_{sh}", with_index=True)
        info[sh] = {"hit": len(hit_faces[sh]), "grown": len(sel), "skin": nf}
        # v8i (s16h): static_depoke False = the static shells' skins are NOT depoked (it deleted the skin behind the
        # L1/R1 seam lips: 42 / 10 px of shell back face seen when pressed); visible_cull + identity catch specks
        sdep = cfg.get("depoke_rings") is not None and cfg.get("static_depoke", True)
        if skin is not None and sdep:
            info[sh]["depoked"] = _depoke(B, skin, statics_bvh, cfg["depoke_rings"])
        if skin is not None:
            info[sh]["decimate"] = _decimate(B, skin, cfg.get("decimate_ratio", 1.0), ob,
                                             cfg.get("decimate_push_mm", 0.0), cfg.get("planar_deg"))
            if sdep:
                info[sh]["depoked_after"] = _depoke(B, skin, statics_bvh, cfg["depoke_rings"])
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
        skin, nf = _inner_skin(B, ob, lambda cen, fi, sel=sel: 1.0 if fi in sel else -1.0, cfg.get("own_offset_mm", 0.1),
                               f"{n}_vis_skin", with_index=True)
        dec = None
        if skin is not None and cfg.get("depoke_rings") is not None:
            info.setdefault(n + "_depoked", _depoke(B, skin, B.bvh_of([ob] + statics), cfg["depoke_rings"]))
        if skin is not None:
            dec = _decimate(B, skin, cfg.get("own_decimate_ratio", 1.0), ob, cfg.get("own_decimate_push_mm", 0.0),
                            cfg.get("planar_deg"))
            if n.startswith("trigger"):
                # v8h (s16f): the trigger's own skin swings with it: drop faces a static shell would cross / graze
                # over the trimmed swing (v8g: L2 skin x back_shell 9-14 at 17-20 deg in the GLB)
                for trig, pol, th, _tmax in _trig_sweep(ctx, B):
                    if trig != n:
                        continue
                    s_, r_, _ = pol.of(B.verts_world(ob))
                    Ps, Fs = [], []
                    off = 0
                    for so in statics:
                        Pq, Fq = _tris_world(so)
                        Fq = _crop_tris(Pq, Fq, pol, r_.max() + 3 * MM, (s_.min() - 3 * MM, s_.max() + 3 * MM))
                        Ps.append(Pq)
                        Fs.append(Fq + off)
                        off += len(Pq)
                    Fall = np.concatenate(Fs)
                    info[n + "_sweep_depoked"] = _depoke_swept(B, skin, np.concatenate(Ps), Fall, pol, th, -1,
                                                               cfg.get("depoke_rings", 1) or 0,
                                                               cfg.get("own_sweep_clear_mm", 0.3))
            if len(skin.data.polygons):
                ctx.parts[n] = B.join([ob, skin], n)
            else:
                d_ = skin.data
                bpy.data.objects.remove(skin)
                bpy.data.meshes.remove(d_)
        info[n] = {"hit": len(own_faces[n]), "skin": nf, "decimate": dec}
    out["vis_skin"] = info
    B.log(f"wells vis_skin: {info}")
    return new


def _view_patch(ctx, B, cfg, helpers):
    """v8 final (s18): VIEW PATCH. The void test's own cameras (three.js: fov 32 deg, 640 x 420, glTF mm) look through
    the seams of the pressed parts (L1/R1 down, triggers at 50 % / 20 deg / 23 deg); every first-hit BACK face of a
    static shell (not the dark liner, not behind glass/glow) seen through those slits gets a dark inner skin
    (offset_mm inside, grow_rings rings): the far inner walls the vis_skin rays never reached (s16h: L1 42 px of
    body_shell_white, triggers 37 px of back_shell at x -66..-74 mm). The trigger sweep depoke runs on it after."""
    if not cfg or not cfg.get("enabled", True):
        return [], {}
    static = [n for n in ("body_shell_white", "back_shell", "body_core_black") if n in ctx.parts]
    skip = ("glow", "_arm")
    occl = [o for n, o in ctx.parts.items() if o is not None and o.type == "MESH" and not any(k in n for k in skip)]
    occl += [h for h in helpers if h is not None]
    W_, H_ = cfg.get("size", [640, 420])
    th = math.tan(math.radians(cfg.get("fov_deg", 32.0) / 2))
    asp = W_ / H_
    marg = cfg.get("margin_px", 30)
    cams = dict(cfg.get("cams", {}))
    for n in cfg.get("mirror", []):
        (p, t) = cams[n]
        cams[n + "_mirror"] = ([-p[0], p[1], p[2]], [-t[0], t[1], t[2]])
    g2b = lambda v: Vector(B.C.gl_to_bl(v)) * MM
    hit = {n: set() for n in static}
    stats = {}
    for ps in cfg.get("poses", []):
        saved = {}
        for n in ps["parts"]:
            ob = ctx.parts[n]
            saved[n] = ob.matrix_world.copy()
            mo = B.C.expected_extras(n, ctx.contract)["motion"]
            if ps.get("deg") is None:
                M, _ = _press_poses(B, ctx, n, ob)
                ob.matrix_world = M[-1]
            else:
                R0 = ob.matrix_world.to_3x3()
                piv = ob.matrix_world.translation.copy()
                ax = (R0 @ Vector(B.C.gl_to_bl(mo.get("axis", [1, 0, 0])))).normalized()
                ob.matrix_world = Matrix.Translation(piv) @ Matrix.Rotation(math.radians(ps["deg"]), 4, ax) @ \
                    Matrix.Translation(-piv) @ ob.matrix_world
        bpy.context.view_layer.update()
        V, F, own = [], [], []
        for o in occl:
            me = o.data
            me.calc_loop_triangles()
            Mw = o.matrix_world
            off = len(V)
            V += [Mw @ v.co for v in me.vertices]
            mats = [m.name if m else "" for m in me.materials]
            for t in me.loop_triangles:
                F.append(tuple(off + i for i in t.vertices))
                mn = mats[t.material_index] if mats else ""
                own.append((o.name, t.polygon_index, "glass" in mn or "glow" in mn, mn == "well_dark"))
        bvh = BVHTree.FromPolygons(V, F, all_triangles=True)
        mv = np.concatenate([np.array(B.verts_world(ctx.parts[n])) for n in ps["parts"]])
        for cn, (p, t) in cams.items():
            P = g2b(p)
            fw = (g2b(t) - P).normalized()
            rt = fw.cross(Vector((0, 0, 1))).normalized()
            up = rt.cross(fw)
            rel = mv - np.array(P)
            z = rel @ np.array(fw)
            if (z <= 0).any():
                continue
            xs = ((rel @ np.array(rt)) / z / (th * asp) + 1) / 2 * W_
            ys = (1 - (rel @ np.array(up)) / z / th) / 2 * H_
            x0, x1 = max(0, int(xs.min()) - marg), min(W_, int(xs.max()) + marg)
            y0, y1 = max(0, int(ys.min()) - marg), min(H_, int(ys.max()) + marg)
            nb = 0
            for y in range(y0, y1):
                ny = 1 - (y + 0.5) / H_ * 2
                for x in range(x0, x1):
                    nx = (x + 0.5) / W_ * 2 - 1
                    d = (fw + rt * (nx * th * asp) + up * (ny * th)).normalized()
                    o_ = P
                    for _ in range(6):
                        h = bvh.ray_cast(o_, d)
                        if h[0] is None:
                            break
                        name, pi, see_through, dk = own[h[2]]
                        if see_through:
                            o_ = h[0] + d * 1e-6
                            continue
                        if not dk and h[1].dot(d) > 0 and name in hit:
                            hit[name].add(pi)
                            nb += 1
                        break
            stats[f"{'+'.join(ps['parts'])}@{ps.get('deg')}:{cn}"] = nb
        for n, M in saved.items():
            ctx.parts[n].matrix_world = M
        bpy.context.view_layer.update()
    new, info = [], {"rays": {k: v for k, v in stats.items() if v}}
    dark = _dark(B)
    for sh in static:
        sel = set(hit[sh])
        if not sel:
            continue
        ob = ctx.parts[sh]
        me = ob.data
        vf = {}
        for pg in me.polygons:
            for vi in pg.vertices:
                vf.setdefault(vi, []).append(pg.index)
        for _ in range(cfg.get("grow_rings", 1)):
            sel |= {g for fi in list(sel) for vi in me.polygons[fi].vertices for g in vf[vi]}
        mats = [m.name if m else "" for m in me.materials]
        sel = {fi for fi in sel if not (mats and mats[me.polygons[fi].material_index] == dark.name)}
        skin, nf = _inner_skin(B, ob, lambda cen, fi, sel=sel: 1.0 if fi in sel else -1.0,
                               cfg.get("offset_mm", 0.3), f"view_patch_{sh}", with_index=True)
        info[sh] = {"hit": len(hit[sh]), "grown": len(sel), "skin": nf}
        if skin is not None:
            new.append(skin)
    B.log(f"wells view_patch: {info}")
    return new, info


def _gap_plug(ctx, B, cfg):
    """v8 final (s19): HAIRLINE PLUG. The void test's graze_left camera sees 4 rest px straight through a hairline gap
    at the core / L1 / L2 junction (glTF ~(-55, 0.8, -49) mm) opened by the v8 bay trim: those rays miss everything.
    For each listed pixel ray (and its mirror for the right side) a thin dark box (well_dark), perpendicular to the
    mean ray, is put on the rays BEYOND their closest approach to the anchor, at the first spot where every sample of
    the box is >= clear_sweep_mm from the triggers over the bay trim sweep (0..trim_max_deg), >= clear_travel_mm from
    L1/R1 at rest and pressed, and >= clear_shell_mm from every static mesh. Returns (objects, info)."""
    if not cfg or not cfg.get("enabled", True):
        return [], {}
    from mathutils.bvhtree import BVHTree
    W_, H_ = cfg.get("size", [640, 420])
    th = math.tan(math.radians(cfg.get("fov_deg", 32.0) / 2))
    asp = W_ / H_
    g2b = lambda v: Vector(B.C.gl_to_bl(v)) * MM
    dg = bpy.context.evaluated_depsgraph_get()
    moving = ("trigger_", "btn_", "stick_", "_arm", "glow", "dpad", "touchpad", "lightbar")
    static = [o for n, o in ctx.parts.items() if o is not None and o.type == "MESH" and not any(k in n for k in moving)]
    sbvh = [(o.matrix_world.inverted(), BVHTree.FromObject(o, dg), o.matrix_world.to_3x3()) for o in static]
    bcfg = ctx.cfg.get("polish", {}).get("bay", {})
    sweep = []                                               # (inverse world matrix per angle, bvh)
    for trig in ("trigger_l2", "trigger_r2"):
        tr = ctx.parts.get(trig)
        if tr is None:
            continue
        mo = B.C.expected_extras(trig, ctx.contract)["motion"]
        ax = (tr.matrix_world.to_3x3() @ Vector(B.C.gl_to_bl(mo["axis"]))).normalized()
        piv = tr.matrix_world.translation.copy()
        tb = BVHTree.FromObject(tr, dg)
        for d in np.arange(-0.5, bcfg.get("trim_max_deg", mo["max_deg"]) + 0.51, 0.5):
            Mw = Matrix.Translation(piv) @ Matrix.Rotation(math.radians(d), 4, ax) @ Matrix.Translation(-piv) @ tr.matrix_world
            sweep.append((Mw.inverted(), tb))
    travel = []
    for n in ("btn_l1", "btn_r1"):
        ob = ctx.parts.get(n)
        if ob is None:
            continue
        tb = BVHTree.FromObject(ob, dg)
        Ms, _ = _press_poses(B, ctx, n, ob)
        M0 = ob.matrix_world.copy()
        for Mp in [M0] + list(Ms):
            for a in np.linspace(0.0, 1.0, 6):              # interpolate the travel (translation part)
                M = Mp.copy()
                M.translation = M0.translation.lerp(Mp.translation, float(a))
                travel.append((M.inverted(), tb))
    def clear(pts):
        for q in pts:
            for Mi, bv, R in sbvh:
                r = bv.find_nearest(Mi @ q)
                if r[0] is not None and (R @ (r[0] - (Mi @ q))).length < cfg.get("clear_shell_mm", 0.2) * MM:
                    return False
            for lst, c in ((sweep, cfg.get("clear_sweep_mm", 0.3)), (travel, cfg.get("clear_travel_mm", 0.3))):
                for Mi, bv in lst:
                    r = bv.find_nearest(Mi @ q)
                    if r[0] is not None and (Mi.inverted().to_3x3() @ (r[0] - (Mi @ q))).length < c * MM:
                        return False
        return True
    hw, ht = cfg.get("half_mm", 0.8) * MM, cfg.get("half_thick_mm", 0.05) * MM
    objs, info = [], {}
    for side, sx in (("left", 1), ("right", -1)):
        if side == "right" and not cfg.get("mirror", True):
            continue
        p, t = cfg["cam"]
        P = g2b([sx * p[0], p[1], p[2]])
        fw = (g2b([sx * t[0], t[1], t[2]]) - P).normalized()
        up0 = g2b((0, 1, 0)) / MM
        rt = fw.cross(up0).normalized()
        up = rt.cross(fw)
        A = g2b([sx * cfg["anchor_gl"][0], cfg["anchor_gl"][1], cfg["anchor_gl"][2]])
        dirs = []
        for (x, y) in cfg["px"]:
            x = x if sx > 0 else W_ - 1 - x
            nx = (x + 0.5) / W_ * 2 - 1
            ny = 1 - (y + 0.5) / H_ * 2
            dirs.append((fw + rt * nx * th * asp + up * ny * th).normalized())
        dm = sum(dirs, Vector()).normalized()
        u = dm.cross(up).normalized()
        v = dm.cross(u).normalized()
        s0 = (A - P).dot(dm)
        found = None
        for k in range(int(cfg.get("search_mm", 12.0) / cfg.get("step_mm", 0.1))):
            c = P + dm * (s0 + k * cfg.get("step_mm", 0.1) * MM)
            pts = [c + dm * a * ht + u * i * hw + v * j * hw for a in (-1, 1)
                   for i in np.linspace(-1, 1, 7) for j in np.linspace(-1, 1, 7)]
            if clear(pts):
                found = (k * cfg.get("step_mm", 0.1), c)
                break
        if found is None:
            info[side] = {"placed": False}
            B.log(f"gap_plug {side}: no clear spot within {cfg.get('search_mm', 12.0)} mm")
            continue
        c = found[1]
        me = bpy.data.meshes.new(f"gap_plug_{side}")
        corners = [c + dm * a * ht + u * i * hw + v * j * hw for a in (-1, 1) for i in (-1, 1) for j in (-1, 1)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        me.from_pydata([tuple(q) for q in corners], [], faces)
        me.update()
        ob = bpy.data.objects.new(f"gap_plug_{side}", me)
        bpy.context.scene.collection.objects.link(ob)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(_dark(B))
        tb = BVHTree.FromPolygons([tuple(q) for q in corners], faces)
        caught = sum(1 for d in dirs if tb.ray_cast(P, d)[0] is not None)
        info[side] = {"placed": True, "beyond_anchor_mm": round(found[0], 2), "rays_caught": f"{caught}/{len(dirs)}",
                      "centre_gl_mm": [round(float(x), 2) for x in B.C.bl_to_gl([q / MM for q in c])]}
        B.log(f"gap_plug {side}: {info[side]}")
        objs.append(ob)
    return objs, info


def _trim_cap_liners(ctx, B, cfg):
    """v8 final (s18, PROJECT_NOTES §32.14): a face button's OWN dark liner (well_dark) faces lying INSIDE its cap
    (centroid within clear x the symbol core's radius about the press axis) showed through the clear rim (circle:
    67 tris). The viewer's trimCapLiners() does the same at load; here the GLB itself is clean."""
    if not cfg or not cfg.get("enabled", True):
        return {}
    clear = cfg.get("clear", 1.03)
    out = {}
    for n in cfg.get("parts", ["btn_cross", "btn_circle", "btn_square", "btn_triangle"]):
        ob = ctx.parts.get(n)
        if ob is None:
            continue
        mats = [m.name if m else "" for m in ob.data.materials]
        if "face_button_core" not in mats or "well_dark" not in mats:
            out[n] = "no core/liner"
            continue
        ci, li = mats.index("face_button_core"), mats.index("well_dark")
        mo = B.C.expected_extras(n, ctx.contract)["motion"]
        Mw = ob.matrix_world
        ax = np.array((Mw.to_3x3() @ Vector(B.C.gl_to_bl(mo["axis"]))).normalized())
        Vw = np.array([Mw @ v.co for v in ob.data.vertices])
        cv = sorted({vi for pg in ob.data.polygons if pg.material_index == ci for vi in pg.vertices})
        C = Vw[cv]
        c = (C.min(0) + C.max(0)) / 2

        def rad(P):
            q = P - c
            return np.linalg.norm(q - np.outer(q @ ax, ax), axis=1)
        R = rad(C).max()
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.faces.ensure_lookup_table()
        bad = [f for f in bm.faces if f.material_index == li and
               rad((np.array(Mw) @ np.append(np.array(f.calc_center_median()), 1.0))[None, :3])[0] < R * clear]
        if bad:
            bmesh.ops.delete(bm, geom=bad, context="FACES")
            loose = [v for v in bm.verts if not v.link_faces]
            bmesh.ops.delete(bm, geom=loose, context="VERTS")
        bm.to_mesh(ob.data)
        bm.free()
        out[n] = {"core_r_mm": round(float(R) / MM, 3), "liner_faces_cut": len(bad)}
    B.log(f"cap liner trim: {out}")
    return out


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
    if cfg.get("clean_helpers_only", False):
        # v8: clean the helpers on their own, then join: the core's own faces stay exactly the base model's
        helpers = B.join(new, "wells_helpers")
        _clean_helpers(helpers, out)
        # v8h (s16f): helpers a trigger crosses / grazes over its swing (v8g: well_dark x trigger at 0 deg)
        sc = cfg.get("trigger_sweep_clear", {})
        if sc.get("enabled", True):
            dep = {}
            for trig, pol, th, _tmax in _trig_sweep(ctx, B):
                P, F = _tris_world(ctx.parts[trig])
                dep[trig] = _depoke_swept(B, helpers, P, F, pol, th, +1, sc.get("rings", 0),
                                          sc.get("clear_mm", 0.3))
            out["helpers_trigger_depoke"] = dep
            B.log(f"wells helpers x trigger sweep: deleted {dep}")
        vc = cfg.get("visible_cull", {})
        if vc.get("enabled", False):
            out["visible_cull"] = _cull_visible(ctx, B, helpers, vc)
        # v8 final (s18): the view patch runs on the FINAL helpers (after the sweep depoke + cull, which re-open slits)
        vp, out["view_patch"] = _view_patch(ctx, B, cfg.get("view_patch", {}), [helpers])
        if vp:
            patch = B.join(vp, "view_patch")
            vdep = {}
            for trig, pol, th, _tmax in _trig_sweep(ctx, B):
                P, F = _tris_world(ctx.parts[trig])
                vdep[trig] = _depoke_swept(B, patch, P, F, pol, th, +1, 0, sc.get("clear_mm", 0.3))
            out["view_patch"]["trigger_depoke"] = vdep
            B.log(f"wells view_patch x trigger sweep: deleted {vdep}")
            helpers = B.join([helpers, patch], "wells_helpers")
        gp, out["gap_plug"] = _gap_plug(ctx, B, cfg.get("gap_plug", {}))
        if gp:
            helpers = B.join([helpers] + gp, "wells_helpers")
        ctx.parts["body_core_black"] = B.join([ctx.parts["body_core_black"], helpers], "body_core_black")
        out["cap_liner_trim"] = _trim_cap_liners(ctx, B, cfg.get("cap_liner_trim", {}))
        out["final_trigger_crossings"] = _final_trigger_check(ctx, B)
        ctx.info["wells"] = out
        return
    core = B.join([ctx.parts["body_core_black"]] + new, "body_core_black")
    ctx.parts["body_core_black"] = core
    bm = bmesh.new()                                         # sliver faces (< 1e-10 m2, asset-QA "degenerate")
    bm.from_mesh(core.data)
    slivers = [f for f in bm.faces if f.calc_area() < 1e-10]
    if slivers:
        bmesh.ops.delete(bm, geom=slivers, context="FACES")
    out["sliver_faces_removed"] = len(slivers)
    ngons = [f for f in bm.faces if len(f.verts) > 4]        # n-gons: the exporter cannot make tangents for them
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons)
    out["ngons_triangulated"] = len(ngons)
    loose = [v for v in bm.verts if not v.link_faces]       # loose verts (unused grid points of cups / sockets)
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(core.data)
    bm.free()
    out["loose_verts_removed"] = len(loose)
    ctx.info["wells"] = out


def _clean_helpers(ob, out):
    """v8: slivers (< 1e-10 m2), n-gons (exporter tangents) and loose verts, on the helper geometry only."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    slivers = [f for f in bm.faces if f.calc_area() < 1e-10]
    if slivers:
        bmesh.ops.delete(bm, geom=slivers, context="FACES")
    ngons = [f for f in bm.faces if len(f.verts) > 4]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons)
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(ob.data)
    bm.free()
    out["sliver_faces_removed"], out["ngons_triangulated"], out["loose_verts_removed"] = len(slivers), len(ngons), len(loose)


def _depoke(B, skin, bvh, rings):
    """v8 (s16): a dark skin face that intersects a shell (thin wall, tight concave corner: the 0.15-0.25 mm offset
    passes through the far side) can show from OUTSIDE as a dark speck / tooth: delete it (+ rings)."""
    pairs = B.bvh_of([skin]).overlap(bvh)
    if not pairs:
        return 0
    bm = bmesh.new()
    bm.from_mesh(skin.data)
    bm.faces.ensure_lookup_table()
    bad = {bm.faces[i] for i, _ in pairs if i < len(bm.faces)}
    bad = _region_faces(bm, list(bad), rings)
    n = len(bad)
    bmesh.ops.delete(bm, geom=list(bad), context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.to_mesh(skin.data)
    bm.free()
    skin.data.update()
    return n


def _trig_sweep(ctx, B):
    """v8h (s16f): (trigger, Polar, sweep thetas) for every trigger: the bay trim's range (-pad .. trim_max + pad, 0.5
    deg) -- the range the trimmed trigger is proven clear over."""
    bcfg = ctx.cfg.get("polish", {}).get("bay", {})
    out = []
    for trig in ("trigger_l2", "trigger_r2"):
        tr = ctx.parts.get(trig)
        if tr is None:
            continue
        mo = B.C.expected_extras(trig, ctx.contract)["motion"]
        ax = (tr.matrix_world.to_3x3() @ Vector(B.C.gl_to_bl(mo["axis"]))).normalized()
        pad = bcfg.get("trim_pad_deg", 0.5)
        tmax = bcfg.get("trim_max_deg", mo["max_deg"])
        th = np.radians(np.arange(-pad, tmax + pad + 1e-6, 0.5))
        out.append((trig, Polar(tr.matrix_world.translation, ax), th, tmax))
    return out


def _crop_tris(P, F, pol, rmax, srange):
    s, r, _ = pol.of(P)
    ok = (r <= rmax) & (s >= srange[0]) & (s <= srange[1])
    return F[ok[F].any(axis=1)]


def _depoke_swept(B, ob, P, F, pol, thetas, sign, rings, clear_mm=0.0):
    """v8h (s16f): delete faces of the helper `ob` (+ rings) that a moving trigger crosses -- or comes closer than
    clear_mm to -- anywhere over its swing. (P, F) = the OTHER side (world, at rest); sign +1 = (P, F) is the
    trigger (rotated by +theta), -1 = (P, F) are statics and `ob` is the trigger's own skin (statics rotated by
    -theta into the trigger's frame). The build-time trim check never saw these helpers: they are added in wells."""
    if ob is None or not len(F) or not len(ob.data.polygons):
        return 0
    me = ob.data
    M = ob.matrix_world
    Wv = [M @ v.co for v in me.vertices]
    hb = B.bvh_of([ob])
    polys = [tuple(map(int, f)) for f in F]
    bad = set()
    cl = clear_mm * MM
    cand = list(me.polygons)
    if sign > 0 and cl > 0:                       # only helper faces near the swept trigger need the distance test
        s0, r0, _ = pol.of(P)
        sh, rh, _ = pol.of(np.array([tuple(w) for w in Wv]))
        near = (rh <= r0.max() + 2 * cl) & (sh >= s0.min() - 2 * cl) & (sh <= s0.max() + 2 * cl)
        cand = [pg for pg in me.polygons if near[list(pg.vertices)].any()]
    for th in thetas:
        Q = pol.rot(P, sign * th)
        bt = BVHTree.FromPolygons([tuple(q) for q in Q], polys)
        bad |= {a_ for a_, _ in hb.overlap(bt)}
        if cl > 0:
            for pg in cand:
                if pg.index in bad:
                    continue
                pts = [Wv[i] for i in pg.vertices]
                pts.append(sum(pts, Vector((0, 0, 0))) / len(pts))
                for q in pts:
                    h = bt.find_nearest(q, cl)
                    if h[0] is not None:
                        bad.add(pg.index)
                        break
    if not bad:
        return 0
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    sel = _region_faces(bm, [bm.faces[i] for i in bad if i < len(bm.faces)], rings)
    n = len(sel)
    bmesh.ops.delete(bm, geom=list(sel), context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.to_mesh(me)
    bm.free()
    me.update()
    return n


def _final_trigger_check(ctx, B):
    """v8h (s16f): the trigger crossings of the FINISHED geometry (after wells: skins + helpers), 0..trim_max, 1 deg."""
    statics = ["back_shell", "body_shell_white", "body_core_black"]
    res = {}
    for trig, pol, _th, tmax in _trig_sweep(ctx, B):
        P, F = _tris_world(ctx.parts[trig])
        check = np.radians(np.arange(0.0, tmax + 1e-6, 1.0))
        res[trig] = {n: len(_overlap_faces(B.bvh_of([ctx.parts[n]]), P, F, pol, check)) for n in statics}
    B.log(f"wells final trigger crossings 0..max: {res}")
    return res


def _cull_visible(ctx, B, helpers, cfg):
    """v8 (owner: the visible outer surfaces are the base model's, untouched): delete every dark helper face (the wells
    object + the moving parts' own dark skins, never a trigger's cap) that can be SEEN FROM OUTSIDE AT REST IN FRONT
    OF A SHELL'S FRONT FACE: from its centre, for n_dirs view directions d, the ray back toward the viewer (-d)
    escapes the device and the ray onward (+d) first meets a shell face that faces the viewer. Helpers seen in front
    of a back face / the hollow inside / nothing (the gaps they close) stay. Repeats while anything was deleted."""
    dark = _dark(B).name
    shells = [ctx.parts[n] for n in ("body_shell_white", "back_shell", "body_core_black")]
    parts = [o for n, o in ctx.parts.items() if o.type == "MESH" and o not in shells and o is not helpers]
    movers = [o for o in parts if not o.name.startswith("trigger")]
    dirs = [Vector(tuple(d)) for d in _fib_dirs(cfg.get("n_dirs", 96))]
    eps = 1e-5
    rep = []
    for it in range(cfg.get("passes", 3)):
        objs = shells + parts + [helpers]
        verts, polys, owner = [], [], []
        for k, ob in enumerate(objs):
            M = ob.matrix_world
            base = len(verts)
            verts.extend(M @ v.co for v in ob.data.vertices)
            mats = [m.name if m else "" for m in ob.data.materials]
            for pg in ob.data.polygons:
                polys.append([base + i for i in pg.vertices])
                isdark = bool(mats) and mats[pg.material_index] == dark
                owner.append((k, pg.index, isdark))
        bvh = BVHTree.FromPolygons(verts, polys)
        nrm = []
        for pg in polys:
            a, b_, c = verts[pg[0]], verts[pg[1]], verts[pg[2]]
            nrm.append((b_ - a).cross(c - a).normalized())
        # v8h (s16f): the shells' own (non-dark) faces alone, for the z-fight test below
        sidx = [i for i, (k, fi, isdark) in enumerate(owner) if objs[k] in shells and not isdark]
        sbvh = BVHTree.FromPolygons(verts, [polys[i] for i in sidx])
        zf = cfg.get("zfight_mm", 0.0) * MM
        cand = [i for i, (k, fi, isdark) in enumerate(owner)
                if isdark and (objs[k] is helpers or objs[k] in movers
                               or (cfg.get("include_liner", False) and objs[k] is ctx.parts["body_core_black"]))]
        kill = {}
        step = cfg.get("sample_mm", 1.0) * MM
        for i in cand:
            pg = polys[i]
            V = [verts[j] for j in pg]
            cen = sum(V, Vector((0, 0, 0))) / len(V)
            pts = [cen]                                # + a barycentric grid (~sample_mm) on every fan triangle
            for t in range(1, len(V) - 1):
                a_, b_, c_ = V[0], V[t], V[t + 1]
                L = max((b_ - a_).length, (c_ - a_).length, (c_ - b_).length)
                m = int(L / step)
                for u in range(m + 1):
                    for w in range(m + 1 - u):
                        if m:
                            q = (u + 0.25) / (m + 0.75), (w + 0.25) / (m + 0.75)
                            pts.append(a_ + (b_ - a_) * q[0] + (c_ - a_) * q[1])
            bad = False
            for cpt in pts:
                for d in dirs:
                    if zf > 0:
                        # v8h (s16f): a helper face < zfight_mm BEHIND a shell front face that is itself seen from
                        # outside z-fights with it (v8g: well_dark 0.01 mm behind base_core, 3 identity px)
                        zh = sbvh.ray_cast(cpt + d * eps, -d, zf + 2 * eps)
                        if (zh[0] is not None and nrm[sidx[zh[2]]].dot(d) < 0
                                and bvh.ray_cast(zh[0] - d * eps, -d)[0] is None):
                            bad = True
                            break
                    if bvh.ray_cast(cpt - d * eps, -d)[0] is not None:
                        continue                       # hidden from this side
                    h = bvh.ray_cast(cpt + d * eps, d)
                    for _ in range(8):                 # march past dark helpers (a thin double-sided liner sheet
                        if h[0] is None or not owner[h[2]][2]:   # otherwise shields itself with its twin face)
                            break
                        h = bvh.ray_cast(h[0] + d * eps, d)
                    if h[0] is None:
                        continue                       # nothing behind it: a gap seen through (fine)
                    k, fi, isdark = owner[h[2]]
                    if objs[k] in shells and not isdark and nrm[h[2]].dot(d) < 0:
                        bad = True
                        break
                if bad:
                    break
            if bad:
                kill.setdefault(owner[i][0], set()).add(owner[i][1])
        n = sum(len(v) for v in kill.values())
        rep.append(n)
        if not n:
            break
        for k, fis in kill.items():
            ob = objs[k]
            bm = bmesh.new()
            bm.from_mesh(ob.data)
            bm.faces.ensure_lookup_table()
            bmesh.ops.delete(bm, geom=[bm.faces[f] for f in fis], context="FACES")
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
            bm.to_mesh(ob.data)
            bm.free()
            ob.data.update()
    B.log(f"wells visible_cull: deleted per pass {rep}")
    return {"deleted_per_pass": rep}
