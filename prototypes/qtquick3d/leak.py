"""Light-leak audit of the Qt Quick 3D viewer.   leak.py bar|key OUTDIR [colourways]   (exit 1 on any leak)

bar: render each pose with the light bar ON and OFF (viewer prop lbLevel 1 / 0: strip emissive + halo), diff the images and take
     every changed pixel to its 3D surface point with View3D.pick (scene position, cm). A changed pixel whose surface point is farther
     than LIMIT_CM from the strip's centreline polyline is a LEAK (glow on the far side, through the shell, on a neighbouring part,
     on the floor/background ...). Poses: yaw every 30 deg x pitch -60..60 step 30, plus close-ups at both strip ends, the PS button and
     the mute button / mic LED, each also from behind.
key: render each pose x light position with the key + rim directional lights ON and OFF (prop keyOn), diff, pick the normal of every changed
     pixel: a surface facing away from BOTH lights (N.L < -MARGIN) that still changes is a LEAK (shadow-map / light bleed).
Outputs OUTDIR/summary.json and OUTDIR/leaks/<n>-*.png (on | off | changed mask) for every leaking pose."""
from __future__ import annotations

import json
import math
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

import bench  # noqa: E402
import gen_lbhalo as G  # noqa: E402  (only its helpers; main() is guarded below)

from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

qapp = QGuiApplication.instance() or QGuiApplication(["leak", "-platform", "offscreen"])
CMD, WORK = bench.CMD, bench.WORK
LIMIT_CM = 1.0      # reach 4 mm + strip half width + the glass caps / silhouette picks next to the strip
MIN_DELTA = 9       # a changed cluster smaller than 3 px with every delta below this (2.3 %) is sub-visible noise, logged not counted
CELL = 10
THRESH = 3          # max channel difference (0..255) that counts as "changed"
KEY_MARGIN = 0.25


def img(path):
    im = QImage(str(path)).convertToFormat(QImage.Format.Format_RGBA8888)
    return np.frombuffer(im.constBits(), dtype=np.uint8).reshape(im.height(), im.width(), 4)[..., :3].astype(np.int16)


def send(s, t=0.35):
    CMD.write_text(s)
    time.sleep(t)


def wait_file(p, t=20):
    t0 = time.time()
    while time.time() - t0 < t:
        if p.exists() and p.stat().st_size > 0:
            return True
        time.sleep(0.1)
    return False


def pick(points):
    inp, out = WORK / "leak_in.json", WORK / "leak_out.json"
    out.unlink(missing_ok=True)
    inp.write_text(json.dumps(points))
    send(f"leakpick {inp}", 0.2)
    if not wait_file(out, 60):
        raise RuntimeError("pick timeout")
    time.sleep(0.1)
    return json.loads(out.read_text())


def strip_line():
    """both strips' centrelines in scene cm (viewer frame)."""
    lines = []
    for side in ("left", "right"):
        ni = next(i for i, n in enumerate(G.J["nodes"]) if n["name"] == f"lightbar_{side}")
        pts, _ = G.centreline(ni, G.LB_HALO["points"])
        lines.append(G.qt_world(pts))
    return lines


_VN = {}


def vertex_normals():
    """KD-tree over every mesh vertex of the GLB in scene cm, with its smooth vertex normal (what the lighting interpolates): View3D.pick's
    own sceneNormal is NaN for most hits."""
    if _VN:
        return _VN["t"], _VN["n"]
    P, N, NM = [], [], []
    for ni, node in enumerate(G.J["nodes"]):
        if "mesh" not in node:
            continue
        M = G.W(ni)
        Mn = np.linalg.inv(M).T[:3, :3]
        for pr in G.J["meshes"][node["mesh"]]["primitives"]:
            if "NORMAL" not in pr["attributes"]:
                continue
            p = G.acc(pr["attributes"]["POSITION"]); n = G.acc(pr["attributes"]["NORMAL"])
            pw = (M @ np.c_[p, np.ones(len(p))].T).T[:, :3]
            nw = (Mn @ n.T).T
            nw /= np.maximum(np.linalg.norm(nw, axis=1, keepdims=True), 1e-9)
            P.append(G.qt_world(pw)); N.append(np.stack([nw[:, 0], -nw[:, 2], nw[:, 1]], 1))
            names = [node.get("name", "")]
            q = ni
            while q in G.parent:  # every ancestor name too (the viewer reports the model node; Qt may name it after a parent)
                q = G.parent[q]; names.append(G.J["nodes"][q].get("name", ""))
            NM.append(np.array(["|".join(names)] * len(p)))
    P = np.concatenate(P); N = np.concatenate(N); NM = np.concatenate(NM)
    class Tree:
        def query(self, q, node=None):
            d = ((P - np.asarray(q)) ** 2).sum(1)
            if node:  # only the vertices of the part the pick hit (layered parts at the strip slot would otherwise mix their normals)
                m = np.array([("|" + s + "|").find("|" + node + "|") >= 0 for s in set(NM.tolist())]) if False else None
                sel = np.char.find(np.char.add(np.char.add("|", NM), "|"), "|" + node + "|") >= 0
                if sel.sum() >= 3:
                    d = np.where(sel, d, 1e9)
            i = np.argpartition(d, 3)[:3]   # the 3 nearest vertices ~ the pixel's triangle: the interpolated normal the lighting uses
            w = 1.0 / np.maximum(d[i] ** 0.5, 1e-4)
            n = (N[i] * w[:, None]).sum(0)
            return float(d[i].min() ** 0.5), n / max(np.linalg.norm(n), 1e-9)
    _VN["t"], _VN["n"] = Tree(), N
    return _VN["t"], N


def dist_to_line(p, lines):
    best = 1e9
    p = np.asarray(p)
    for L in lines:
        a, b = L[:-1], L[1:]
        ab = b - a
        t = np.clip(((p - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
        best = min(best, float(np.linalg.norm(p - (a + ab * t[:, None]), axis=1).min()))
    return best


def changed_cells(a, b, cap=260):
    dm = np.abs(a - b).max(-1)
    d = dm > THRESH
    if not d.any():
        return d, []
    ys, xs = np.nonzero(d)
    cells = {}
    for y, x in zip(ys, xs):
        cells.setdefault((x // CELL, y // CELL), []).append((x, y))
    pts = []
    for (cx, cy), px in cells.items():
        mx = max(int(dm[y, x]) for x, y in px)
        if len(px) < 3 and mx < MIN_DELTA:
            continue  # sub-visible noise
        x, y = px[len(px) // 2]
        pts.append((int(x), int(y), len(px)))
    if len(pts) > cap:
        pts = pts[:: math.ceil(len(pts) / cap)]
    return d, pts


def poses_bar():
    P = []
    for pitch in (-60, -30, 0, 30, 60):
        for yaw in range(0, 360, 30):
            P.append((f"orbit y{yaw} p{pitch}", f"cam {yaw} {pitch} 40 0 -1.5 0"))
    # strip ends (master-frame camera spec -> viewer frame, same as fidshots), each also from behind (mirror in the face plane)
    top_t = (-1.2, -4.8, 1.8)          # strip top end / corner (viewer cm)
    bot_t = (-2.8, -2.4, 2.2)          # side leg bottom end
    ps_t = (0.0, -1.2, 0.5)
    mute_t = (0.0, -3.3, 0.5)
    for nm, t in (("lb_top", top_t), ("lb_bottom", bot_t), ("ps_button", ps_t), ("mute_led", mute_t)):
        for tag, off in (("face", (0, -3, 7)), ("oblique", (6, -6, 4)), ("grazing", (9, 0, 1.2)), ("behind", (0, -3, -8)), ("under", (0, 8, -2)), ("side-behind", (-8, -2, -3))):
            p = tuple(t[i] + off[i] for i in range(3))
            P.append((f"{nm} {tag}", f"look {p[0]} {p[1]} {p[2]} {t[0]} {t[1]} {t[2]} 0 1 0" if tag != "under" else f"look {p[0]} {p[1]} {p[2]} {t[0]} {t[1]} {t[2]} 0 0 1"))
    return P


def run(mode, out, cws):
    out = Path(out).expanduser()
    (out / "leaks").mkdir(parents=True, exist_ok=True)
    lines = strip_line()
    os.environ["Q3D_POS"] = "1500,100"
    proc = bench.start_child("proto", ["--host", "window"])
    summary = {"mode": mode, "limit_cm": LIMIT_CM, "runs": [], "leaks": 0, "poses": 0}
    nleak = 0
    try:
        time.sleep(9)
        for cw in cws:
            send(f"cw {cw}", 1.2)
            for kv in os.environ.get("LEAK_PROPS", "").split():
                send("prop " + kv.replace("=", " "), 0.3)
            if mode == "bar":
                jobs = [(n, c, None) for n, c in poses_bar()]
            else:
                jobs = []
                for yaw in (0, 90, 180, 270):
                    for pitch in (-45, 45):
                        for az, el in ((-134, 52), (0, -40), (90, -60), (180, 10), (180, -60), (-90, 5)):
                            jobs.append((f"y{yaw} p{pitch} light {az},{el}", f"cam {yaw} {pitch} 40 0 -1.5 0", (az, el)))
            only = os.environ.get("LEAK_ONLY")
            if only:
                jobs = [j for j in jobs if any(o in j[0] for o in only.split("|"))]
            for name, cam, light in jobs:
                send("prop lbLevel 1 ", 0.05)
                send(cam, 0.45)
                if light:
                    send(f"light {light[0]},{light[1]}", 0.3)
                on, off = out / "on.png", out / "off.png"
                prop, on_v, off_v = ("lbLevel", 1, 0) if mode == "bar" else ("keyOn", 1, 0)
                on2 = out / "on2.png"
                for attempt in range(4):  # the first frame after a pose / colourway change can still be settling: ON must reproduce itself
                    send(f"prop {prop} {on_v}", 0.4); send(f"shot {on}", 0.5)
                    send(f"prop {prop} {off_v}", 0.4); send(f"shot {off}", 0.5)
                    send(f"prop {prop} {on_v}", 0.4); send(f"shot {on2}", 0.5)
                    if int((np.abs(img(on) - img(on2)).max(-1) > 0).sum()) == 0:
                        break
                    print("  unstable render, retry", name, flush=True)
                a, b = img(on), img(off)
                d, pts = changed_cells(a, b)
                er = d.copy(); er[1:] &= d[:-1]; er[:-1] &= d[1:]; er[:, 1:] &= d[:, :-1]; er[:, :-1] &= d[:, 1:]
                bad = []
                if pts:
                    # bar mode: also probe 4 neighbours (antialiasing at silhouettes) before calling a cell a leak
                    probe = []
                    for x, y, n in pts:
                        probe += [[x, y], [x + 7, y], [x - 7, y], [x, y + 7], [x, y - 7], [x + 7, y + 7], [x - 7, y - 7], [x + 7, y - 7], [x - 7, y + 7]]
                    res = pick(probe)
                    for i, (x, y, n) in enumerate(pts):
                        r5 = res[9 * i:9 * i + 9]
                        if mode == "bar":
                            ds = [dist_to_line(r["p"], lines) for r in r5 if r["hit"]]
                            if not ds:
                                bad.append((x, y, n, "no surface (background/floor)", None))
                            elif min(ds) > LIMIT_CM:
                                r = [r for r in r5 if r["hit"]][0]
                                bad.append((x, y, n, f"{r['node']} {min(ds):.2f} cm from the strip", r["p"]))
                        else:
                            # thin lines (1 px: silhouette anti-aliasing against the lit floor, the hair-thin seam between the shell halves) are not
                            # light leaking onto a surface: only a region at least 3 px thick (4-neighbour erosion of the changed mask) can be a leak
                            if not er[max(0, y - CELL // 2):y + CELL // 2 + 1, max(0, x - CELL // 2):x + CELL // 2 + 1].any():
                                continue
                            if not all(r["hit"] for r in r5):
                                continue  # silhouette / floor / background: a rim legitimately catches the key from the other side
                            tree, VN = vertex_normals()
                            az, el = light
                            def tl(a_, e_):
                                a_, e_ = math.radians(a_), math.radians(e_)
                                return np.array([math.sin(a_) * math.cos(e_), -math.cos(a_) * math.cos(e_), math.sin(e_)])
                            Lk, Lr = tl(az, el), tl(az + 342, 22)
                            away = 0
                            for r in r5:  # ALL nine probes must sit on surfaces facing away from BOTH lights
                                _, nv = tree.query(r["p"], r["node"])
                                if max(float(nv @ Lk), float(nv @ Lr)) < -KEY_MARGIN:
                                    away += 1
                            if away == len(r5):
                                r0 = r5[0]; _, nv = tree.query(r0["p"], r0["node"])
                                bad.append((x, y, n, f"{r0['node']} N.Lkey {float(nv @ Lk):.2f} N.Lrim {float(nv @ Lr):.2f}", r0["p"]))
                summary["poses"] += 1
                rec = {"cw": cw, "pose": name, "changed_px": int(d.sum()), "cells": len(pts), "leak_cells": len(bad)}
                if bad:
                    nleak += len(bad)
                    rec["worst"] = [list(map(lambda v: v if isinstance(v, (int, float, str)) or v is None else [round(q, 2) for q in v], bb)) for bb in bad[:4]]
                    k = len(list((out / "leaks").glob("*-on.png")))
                    stem = out / "leaks" / f"{k:03d}-{cw}-{name.replace(' ', '_').replace(',', '_')}"
                    Path(str(stem) + "-on.png").write_bytes(on.read_bytes())
                    Path(str(stem) + "-off.png").write_bytes(off.read_bytes())
                    rec["files"] = stem.name
                summary["runs"].append(rec)
                if bad:
                    print("LEAK", cw, name, len(bad), bad[0][3], flush=True)
            print("done", cw, "leak cells so far", nleak, flush=True)
    finally:
        send("quit", 0.5)
        proc.kill()
    summary["leaks"] = nleak
    (out / f"summary-{mode}.json").write_text(json.dumps(summary, indent=1))
    print(f"SUMMARY {mode}: poses={summary['poses']} leak_cells={nleak}")
    sys.exit(1 if nleak else 0)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], (sys.argv[3] if len(sys.argv) > 3 else "white,midnight_black,volcanic_red").split(","))
