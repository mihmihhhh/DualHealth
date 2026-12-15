"""3D view release checks (PROJECT_NOTES §32.10, docs/3d/RELEASE_AUDIT.md): the lightbar strip is continuous,
the page reports a missing WebGL / a lost context to Python, nothing loads from the network, licences ship."""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
VIEW3D = ROOT / "src/dualsense_health/ui/view3d"
WEB = VIEW3D / "web"
GLB = ROOT / "src/dualsense_health/ui/assets/model/dualsense.glb"
CT = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def _glb(path: Path) -> tuple[dict, bytes]:
    b = path.read_bytes()
    off, js, bin_ = 12, None, b""
    while off < len(b):
        ln, typ = struct.unpack_from("<II", b, off)
        if typ == 0x4E4F534A:
            js = json.loads(b[off + 8: off + 8 + ln])
        else:
            bin_ = b[off + 8: off + 8 + ln]
        off += 8 + ln
    return js, bin_


def _acc(js: dict, bin_: bytes, i: int) -> np.ndarray:
    a = js["accessors"][i]
    bv = js["bufferViews"][a["bufferView"]]
    n = NC[a["type"]]
    assert not bv.get("byteStride") or bv["byteStride"] == np.dtype(CT[a["componentType"]]).itemsize * n
    o = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.frombuffer(bin_, CT[a["componentType"]], a["count"] * n, o).reshape(a["count"], n)


def _covered(p: np.ndarray, tri: np.ndarray) -> bool:
    """2D point p inside any triangle (tri: n x 3 x 2), with a 0.05 mm tolerance."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    v0, v1, v2 = c - a, b - a, p - a
    d00, d01, d02 = (v0 * v0).sum(1), (v0 * v1).sum(1), (v0 * v2).sum(1)
    d11, d12 = (v1 * v1).sum(1), (v1 * v2).sum(1)
    den = d00 * d11 - d01 * d01
    ok = np.abs(den) > 1e-12
    u = np.where(ok, (d11 * d02 - d01 * d12) / np.where(ok, den, 1), -1)
    v = np.where(ok, (d00 * d12 - d01 * d02) / np.where(ok, den, 1), -1)
    eps = 0.05 / np.maximum(np.sqrt(np.maximum(d00, d11)), 1e-6)
    return bool(np.any(ok & (u >= -eps) & (v >= -eps) & (u + v <= 1 + eps)))


def test_lightbar_strip_has_no_notch_from_the_corner_to_its_end():
    """v4 had a V notch in the strip's top face at its lower end (u 0.95-1.0): the black core showed through and
    'stopped the light'. Every point on the strip's centreline past the corner must lie on an up-facing strip face."""
    js, bin_ = _glb(GLB)
    for name in ("lightbar_left", "lightbar_right"):
        node = next(n for n in js["nodes"] if n.get("name") == name)
        prim = js["meshes"][node["mesh"]]["primitives"][0]
        P = _acc(js, bin_, prim["attributes"]["POSITION"]).astype(float) * 1000  # node-local = world (no transform)
        uv = _acc(js, bin_, prim["attributes"]["TEXCOORD_0"]).astype(float)
        T = _acc(js, bin_, prim["indices"]).reshape(-1, 3).astype(int)
        fn = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
        uf = uv[T].mean(1)[:, 0]
        up = np.abs(fn[:, 1]) > 0.05  # every face that is not a vertical side wall (the corner is steep)
        tri = P[T[up & (uf > 0.5)]][:, :, [0, 2]]  # x/z plane: the strip's top face seen from above
        scan = P[T[up & (uf > 0.62)]][:, :, [0, 2]].reshape(-1, 2)  # the side leg, past the corner
        lo, hi = scan.min(0), scan.max(0)
        holes = []
        # scan rows across the strip (x) every 0.1 mm along z: an uncovered point with strip on BOTH sides within
        # 1 mm in the same row is a notch (the outer edges of the strip are not holes)
        for z in np.arange(lo[1], hi[1], 0.1):
            xs = np.arange(lo[0], hi[0], 0.1)
            cov = np.array([_covered(np.array([x, z]), tri) for x in xs])
            for k in np.where(~cov)[0]:
                left, right = cov[max(0, k - 10):k], cov[k + 1:k + 11]
                if left.any() and right.any():
                    holes.append((round(float(xs[k]), 1), round(float(z), 1)))
        # v4: 31 points (the notch, ~0.3 mm^2); v5: 2 on the diagonal end edge (a 0.02 mm^2 concavity, not visible)
        assert len(holes) <= 3, f"{name}: {len(holes)} uncovered points inside the strip (local mm x/z): {holes[:4]}"


def test_model_v5_ships_the_notch_fix():
    js, _ = _glb(GLB)
    root = next(n for n in js["nodes"] if n.get("name") == "dualsense")
    assert root["extras"]["model_version"] >= 5


def test_main_js_reports_a_missing_webgl_to_python():
    """fail("webgl") runs where the renderer is created; the bridge it emits through must already exist there
    (a later `let bridge` threw a ReferenceError and the app waited on a blank view: no view.failed)."""
    src = (WEB / "js/main.js").read_text(encoding="utf-8")
    i_bridge = src.index("let bridge")
    i_channel = src.index("new QWebChannel(")
    i_renderer = src.index("new THREE.WebGLRenderer(")
    assert i_bridge < i_renderer and i_channel < i_renderer
    assert 'fail("webgl"' in src


def test_main_js_handles_a_lost_webgl_context():
    src = (WEB / "js/main.js").read_text(encoding="utf-8")
    assert '"webglcontextlost"' in src and '"webglcontextrestored"' in src
    assert 'fail("context"' in src


def test_viewer_loads_nothing_from_the_network():
    html = (WEB / "viewer.html").read_text(encoding="utf-8")
    imap = json.loads(re.search(r'<script type="importmap">\s*(\{.*?\})\s*</script>', html, re.S).group(1))
    assert all(v.startswith("./") for v in imap["imports"].values())
    for f in [*WEB.glob("js/*.js"), WEB / "viewer.html"]:
        code = f.read_text(encoding="utf-8")
        assert not re.search(r"""(import\s[^;]*from\s*|import\(\s*|src\s*=\s*|fetch\(\s*)["']https?://""", code), f.name


def test_every_viewer_module_is_used():
    used = (WEB / "viewer.html").read_text(encoding="utf-8")
    used += "".join(f.read_text(encoding="utf-8") for f in WEB.glob("js/*.js"))
    for f in WEB.glob("js/*.js"):
        if f.name == "main.js":
            assert "./js/main.js" in used
        else:
            assert f"./{f.name}" in used, f"{f.name} is not imported by anything"


def test_licences_ship_with_the_viewer():
    lic = (WEB / "vendor/three/LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in lic and "three.js authors" in lic
    credits = (ROOT / "src/dualsense_health/ui/assets/model/CREDITS.md").read_text(encoding="utf-8")
    assert "CC-BY-4.0" in credits or "CC BY 4.0" in credits
    assert "AHarmlessPotato" in credits


def test_package_ships_only_what_the_3d_view_needs():
    """Package clean-up (§32.19): the model folder holds the installed GLB + its credit only (backups live in
    dualsense-3d-src/archive/model_backups), and the dev demo/bench tools live outside the shipped package."""
    model_dir = GLB.parent
    shipped = {p.name for p in model_dir.iterdir() if not p.name.startswith(".")}
    assert shipped == {"dualsense.glb", "CREDITS.md"}, f"unexpected files in {model_dir}: {sorted(shipped)}"
    assert not list(VIEW3D.glob("demo*.py")), "dev demo modules belong in src/dualsense_health_dev/view3d/"
    pkg = ROOT / "src/dualsense_health"
    imp = re.compile(r"^\s*(from|import)\s+dualsense_health_dev\b", re.M)
    offenders = [str(p.relative_to(pkg)) for p in pkg.rglob("*.py") if imp.search(p.read_text(encoding="utf-8"))]
    assert not offenders, f"the app must never import the dev package: {offenders}"
    assert (ROOT / "src/dualsense_health_dev/view3d/demo.py").is_file()
