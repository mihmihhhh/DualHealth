"""Face-button caps: no dark liner inside a cap (session 17, PROJECT_NOTES §32.14).

The circle (○) ghosting: btn_circle's own well_dark liner had fragments INSIDE the cap footprint (r 3.46-4.80 mm about
the press axis, core r <= 4.78), ~50 of them lying on the symbol core's side wall; 67 tris were visible from above at
rest (△ □ ✕: 0). The viewer drops any face-button liner triangle within CAP_CLEAR x the core radius (main.js
trimCapLiners). These tests pin the rule in main.js and check, on the shipped GLB, that it removes the circle's
in-cap liner while every remaining skirt triangle sits clearly outside the cap.
"""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1] / "src" / "dualsense_health" / "ui"
MAIN = (ROOT / "view3d" / "web" / "js" / "main.js").read_text(encoding="utf-8")
GLB = ROOT / "assets" / "model" / "dualsense.glb"
FACE = ("btn_circle", "btn_triangle", "btn_square", "btn_cross")


def _glb(path: Path):
    raw = path.read_bytes()
    jl = struct.unpack("<I", raw[12:16])[0]
    js = json.loads(raw[20 : 20 + jl])
    bl = struct.unpack("<I", raw[20 + jl : 24 + jl])[0]
    return js, raw[28 + jl : 28 + jl + bl]


def _acc(js, b, i):
    a = js["accessors"][i]
    bv = js["bufferViews"][a["bufferView"]]
    n = {"SCALAR": 1, "VEC3": 3}[a["type"]]
    dt = {5126: np.float32, 5125: np.uint32, 5123: np.uint16}[a["componentType"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.frombuffer(b, dt, a["count"] * n, off).reshape(-1, n)


def _trs(nd):
    m = np.eye(4)
    if "matrix" in nd:
        return np.array(nd["matrix"]).reshape(4, 4).T
    x, y, z, w = nd.get("rotation", [0, 0, 0, 1])
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])  # fmt: skip
    m[:3, :3] = r * np.array(nd.get("scale", [1, 1, 1]))
    m[:3, 3] = nd.get("translation", [0, 0, 0])
    return m


@pytest.fixture(scope="module")
def buttons():
    if not GLB.exists():
        pytest.skip("no shipped GLB")
    js, b = _glb(GLB)
    nodes = js["nodes"]
    world, todo = {}, [(i, np.eye(4)) for i in js["scenes"][js.get("scene", 0)]["nodes"]]
    while todo:
        i, pm = todo.pop()
        world[i] = pm @ _trs(nodes[i])
        todo += [(c, world[i]) for c in nodes[i].get("children", [])]
    out = {}
    for i, nd in enumerate(nodes):
        if nd.get("name") not in FACE:
            continue
        axis = world[i][:3, :3] @ np.array(nd["extras"]["motion"]["axis"], float)
        parts = {"face_button_core": [], "well_dark": []}
        stack = [i]
        while stack:
            k = stack.pop()
            stack += nodes[k].get("children", [])
            if "mesh" not in nodes[k]:
                continue
            for pr in js["meshes"][nodes[k]["mesh"]]["primitives"]:
                name = js["materials"][pr["material"]]["name"]
                if name in parts:
                    p = _acc(js, b, pr["attributes"]["POSITION"]).astype(float)
                    p = p @ world[k][:3, :3].T + world[k][:3, 3]
                    parts[name].append(p[_acc(js, b, pr["indices"]).reshape(-1, 3).astype(np.int64)])
        out[nd["name"]] = (
            axis / np.linalg.norm(axis),
            np.concatenate(parts["face_button_core"]),
            np.concatenate(parts["well_dark"]),
        )
    return out


def _radius(pts, centre, axis):
    d = pts - centre
    return np.linalg.norm(d - np.outer(d @ axis, axis), axis=1)


def test_main_trims_the_liner_inside_every_face_cap():
    assert "S.capLinerTrim = trimCapLiners(model);" in MAIN
    rx = re.search(r"const SKIRT_NODES = /(.+)/;", MAIN).group(1)
    for n in FACE:
        assert re.match(rx, n), n
    assert re.search(r"const CAP_CLEAR = 1\.0\d;", MAIN)
    fn = MAIN[MAIN.index("function trimCapLiners") :]
    fn = fn[: fn.index("\n}\n")]
    for needle in (
        '"face_button_core"',
        '"well_dark"',
        "R * CAP_CLEAR",
        "g.setIndex(keep)",
        "transformDirection(b.matrixWorld)",
    ):
        assert needle in fn, needle
    assert "capLinerTrim: S.capLinerTrim" in MAIN


def test_circle_liner_inside_its_cap_is_what_the_rule_removes(buttons):
    clear = float(re.search(r"const CAP_CLEAR = ([\d.]+);", MAIN).group(1))
    for name, (axis, core, liner) in buttons.items():
        cv = core.reshape(-1, 3)
        centre = (cv.min(0) + cv.max(0)) / 2
        R = _radius(cv, centre, axis).max()
        r = _radius(liner.mean(1), centre, axis)
        inside, kept = r < R * clear, r[r >= R * clear]
        # every skirt triangle that survives sits clearly outside the cap (the rule has margin both ways)
        assert kept.size and kept.min() > R * 1.08, (name, round(R * 1e3, 2), round(kept.min() * 1e3, 2))
        # nothing in the cap's outer band (where the circle's liner lay ON the core's side wall) is kept
        assert not ((r > R * 0.9) & (r < R * 1.08) & ~inside).any(), name
    axis, core, liner = buttons["btn_circle"]
    cv = core.reshape(-1, 3)
    r = _radius(liner.mean(1), (cv.min(0) + cv.max(0)) / 2, axis)
    R = _radius(cv, (cv.min(0) + cv.max(0)) / 2, axis).max()
    # the cause was liner on the circle core's side wall. A GLB either still carries it (>= 20 tris, v7f/v8h: the
    # viewer rule removes them) or the model already trimmed it on export (0, v8 final: closure._trim_cap_liners).
    # Either way NO cap-interior liner may stay visible after load (= after trimCapLiners keeps r >= R * clear).
    in_cap = (r > R * 0.9) & (r < R * clear)
    assert in_cap.sum() == 0 or in_cap.sum() >= 20, int(in_cap.sum())
    after_load = r[r >= R * clear]
    assert not (after_load < R * 1.03).any()
