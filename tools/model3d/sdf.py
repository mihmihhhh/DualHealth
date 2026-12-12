"""Tiny vectorised signed-distance-field toolkit (numpy only).

Every function takes coordinate arrays (any shape, float32/float64) and returns distances in mm, negative inside.
Boolean helpers follow Inigo Quilez's formulas; `smin`/`smax` are polynomial smooth blends.
"""

from __future__ import annotations

import numpy as np

# ---------------------------------------------------------------- booleans


def smin(a, b, k):
    """Smooth union (polynomial). k = blend radius in mm."""
    if k <= 0:
        return np.minimum(a, b)
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b + (a - b) * h - k * h * (1.0 - h)


def smax(a, b, k):
    """Smooth intersection."""
    return -smin(-a, -b, k)


def round_intersect(a, b, r):
    """Intersection whose convex edge is rounded with radius r (exact-ish, no bulging)."""
    if np.isscalar(r) and r <= 0:
        return np.maximum(a, b)
    qa = a + r
    qb = b + r
    out = np.sqrt(np.maximum(qa, 0) ** 2 + np.maximum(qb, 0) ** 2) + np.minimum(np.maximum(qa, qb), 0)
    return out - r


def round_subtract(a, b, r):
    """a minus b, with the cut edge rounded by r."""
    return round_intersect(a, -b, r)


# ---------------------------------------------------------------- 2D


def seg2(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy + 1e-12), 0, 1)
    return np.hypot(px - ax - t * dx, py - ay - t * dy)


def rbox2(px, py, hx, hy, r=0.0):
    """Rounded rectangle centred at the origin, half sizes hx, hy (outer), corner radius r."""
    qx = np.abs(px) - hx + r
    qy = np.abs(py) - hy + r
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r


def capsule2(px, py, ax, ay, bx, by, r):
    return seg2(px, py, ax, ay, bx, by) - r


def circle2(px, py, r):
    return np.hypot(px, py) - r


def poly2(px, py, pts):
    """Exact signed distance to a closed polygon (list of (x, y)); fine for < ~100 vertices."""
    pts = np.asarray(pts, dtype=np.float64)
    d = np.full(np.shape(px), np.inf)
    inside = np.zeros(np.shape(px), dtype=bool)
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        d = np.minimum(d, seg2(px, py, ax, ay, bx, by))
        cond = ((ay > py) != (by > py)) & (px < (bx - ax) * (py - ay) / (by - ay + 1e-12) + ax)
        inside ^= cond
    return np.where(inside, -d, d)


def tri_outline2(px, py, r_circ, w, rot=0.0):
    """Outline (stroke width w) of an equilateral triangle with circumradius r_circ, apex up (-y)."""
    pts = [(r_circ * np.sin(rot + a), -r_circ * np.cos(rot + a)) for a in (0, 2 * np.pi / 3, 4 * np.pi / 3)]
    return np.abs(poly2(px, py, pts)) - w / 2


class Field2D:
    """A 2D signed distance field sampled on a fine grid (for long smooth outlines), bilinear lookup."""

    def __init__(self, poly, x0, x1, y0, y1, h=0.2):
        self.x0, self.y0, self.h = x0, y0, h
        nx = int(np.ceil((x1 - x0) / h)) + 1
        ny = int(np.ceil((y1 - y0) / h)) + 1
        gx = x0 + np.arange(nx) * h
        gy = y0 + np.arange(ny) * h
        X, Y = np.meshgrid(gx, gy, indexing="ij")
        pts = np.asarray(poly, dtype=np.float64)
        d = np.full(X.shape, np.inf)
        inside = np.zeros(X.shape, dtype=bool)
        n = len(pts)
        for i in range(n):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % n]
            d = np.minimum(d, seg2(X, Y, ax, ay, bx, by))
            if ay != by:
                cond = ((ay > Y) != (by > Y)) & (X < (bx - ax) * (Y - ay) / (by - ay) + ax)
                inside ^= cond
        self.grid = np.where(inside, -d, d).astype(np.float32)
        self.nx, self.ny = nx, ny

    def __call__(self, px, py):
        fx = (np.asarray(px) - self.x0) / self.h
        fy = (np.asarray(py) - self.y0) / self.h
        # outside the grid: clamp, then add the euclidean overshoot (keeps it a valid bound)
        cx = np.clip(fx, 0, self.nx - 1.001)
        cy = np.clip(fy, 0, self.ny - 1.001)
        over = np.hypot(fx - cx, fy - cy) * self.h
        ix = cx.astype(np.int64)
        iy = cy.astype(np.int64)
        tx = cx - ix
        ty = cy - iy
        g = self.grid
        v = (g[ix, iy] * (1 - tx) * (1 - ty) + g[ix + 1, iy] * tx * (1 - ty)
             + g[ix, iy + 1] * (1 - tx) * ty + g[ix + 1, iy + 1] * tx * ty)
        return v + over


def catmull_rom(points, samples_per_seg=12, closed=True):
    """Centripetal Catmull-Rom through the control points -> dense polyline."""
    p = np.asarray(points, dtype=np.float64)
    n = len(p)
    out = []
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        p0 = p[(i - 1) % n] if closed or i > 0 else p[0]
        p1 = p[i]
        p2 = p[(i + 1) % n]
        p3 = p[(i + 2) % n] if closed or i + 2 < n else p[-1]
        t0 = 0.0
        t1 = t0 + np.linalg.norm(p1 - p0) ** 0.5 + 1e-9
        t2 = t1 + np.linalg.norm(p2 - p1) ** 0.5 + 1e-9
        t3 = t2 + np.linalg.norm(p3 - p2) ** 0.5 + 1e-9
        for t in np.linspace(t1, t2, samples_per_seg, endpoint=False):
            a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
            b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
            out.append((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2)
    if not closed:
        out.append(p[-1])
    return np.array(out)


# ---------------------------------------------------------------- 3D


def sphere(x, y, z, r):
    return np.sqrt(x * x + y * y + z * z) - r


def rbox(x, y, z, hx, hy, hz, r=0.0):
    qx = np.abs(x) - hx + r
    qy = np.abs(y) - hy + r
    qz = np.abs(z) - hz + r
    out = np.sqrt(np.maximum(qx, 0) ** 2 + np.maximum(qy, 0) ** 2 + np.maximum(qz, 0) ** 2)
    return out + np.minimum(np.maximum(qx, np.maximum(qy, qz)), 0) - r


def extrude(d2, y, y0, y1, r=0.0):
    """Extrude a 2D field (already evaluated, in the XZ plane) between heights y0..y1, rounding edges by r.
    d2 must be the *outer* outline; r is taken out of it so the silhouette stays put."""
    qx = d2 + r
    qy = np.maximum(y0 - y, y - y1) + r
    return np.sqrt(np.maximum(qx, 0) ** 2 + np.maximum(qy, 0) ** 2) + np.minimum(np.maximum(qx, qy), 0) - r


def cyl_y(x, y, z, r, y0, y1, er=0.0):
    """Capped cylinder along Y from y0 to y1, radius r, edge radius er."""
    return extrude(np.hypot(x, z) - r, y, y0, y1, er)


def capsule(x, y, z, a, b, r):
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    ba = b - a
    px, py, pz = x - a[0], y - a[1], z - a[2]
    t = np.clip((px * ba[0] + py * ba[1] + pz * ba[2]) / ba.dot(ba), 0, 1)
    return np.sqrt((px - t * ba[0]) ** 2 + (py - t * ba[1]) ** 2 + (pz - t * ba[2]) ** 2) - r


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------- frames


class Frame:
    """Rigid frame: origin + rotation matrix (columns = local X, Y, Z axes in the parent frame)."""

    def __init__(self, origin, R=None):
        self.o = np.asarray(origin, dtype=np.float64)
        self.R = np.eye(3) if R is None else np.asarray(R, dtype=np.float64)

    @staticmethod
    def from_up(origin, up, forward_hint=(0.0, 0.0, -1.0), spin_deg=0.0):
        up = np.asarray(up, dtype=np.float64)
        up = up / np.linalg.norm(up)
        f = np.asarray(forward_hint, dtype=np.float64)
        x = np.cross(up, -f)  # local X = right
        if np.linalg.norm(x) < 1e-6:
            x = np.array([1.0, 0, 0])
        x /= np.linalg.norm(x)
        z = np.cross(x, up)
        R = np.stack([x, up, z], axis=1)
        if spin_deg:
            a = np.radians(spin_deg)
            c, s = np.cos(a), np.sin(a)
            spin = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])  # about local Y
            R = R @ spin
        return Frame(origin, R)

    def to_local(self, x, y, z):
        dx, dy, dz = x - self.o[0], y - self.o[1], z - self.o[2]
        R = self.R
        return (dx * R[0, 0] + dy * R[1, 0] + dz * R[2, 0],
                dx * R[0, 1] + dy * R[1, 1] + dz * R[2, 1],
                dx * R[0, 2] + dy * R[1, 2] + dz * R[2, 2])

    def to_parent(self, P):
        return P @ self.R.T + self.o

    def quat(self):
        """xyzw quaternion of R."""
        m = self.R
        t = np.trace(m)
        if t > 0:
            s = np.sqrt(t + 1.0) * 2
            w = 0.25 * s
            x = (m[2, 1] - m[1, 2]) / s
            y = (m[0, 2] - m[2, 0]) / s
            z = (m[1, 0] - m[0, 1]) / s
        elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
            s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
            w = (m[2, 1] - m[1, 2]) / s
            x = 0.25 * s
            y = (m[0, 1] + m[1, 0]) / s
            z = (m[0, 2] + m[2, 0]) / s
        elif m[1, 1] > m[2, 2]:
            s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
            w = (m[0, 2] - m[2, 0]) / s
            x = (m[0, 1] + m[1, 0]) / s
            y = 0.25 * s
            z = (m[1, 2] + m[2, 1]) / s
        else:
            s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
            w = (m[1, 0] - m[0, 1]) / s
            x = (m[0, 2] + m[2, 0]) / s
            y = (m[1, 2] + m[2, 1]) / s
            z = 0.25 * s
        q = np.array([x, y, z, w])
        return q / np.linalg.norm(q)
