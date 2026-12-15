"""v6 lightbar glow + fade (PROJECT_NOTES §32.11): the strip and its halo share ONE smooth fade along u, the halo is a
line light on the slot's real surfaces (no floating glow shell, no per-vertex falloff), and it never reaches a button.

The numeric checks run a Python twin of the viewer's fade (`lightbarFade` / DS_FADE_GLSL) and of the halo shader
(LB_HALO_FS) on the strip centreline taken from the shipped GLB (works on the v5 and v6 models)."""

from __future__ import annotations

import json
import math
import re
import struct
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src/dualsense_health/ui/view3d/web"
GLB = ROOT / "src/dualsense_health/ui/assets/model/dualsense.glb"
LIGHTS = (WEB / "js/lights.js").read_text(encoding="utf-8")
CT = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def _obj(name: str) -> dict:
    m = re.search(rf"export const {name} = (\{{[^}}]*\}});", LIGHTS)
    assert m, name
    return json.loads(re.sub(r"(\w+):", r'"\1":', m.group(1)))


FADE = _obj("LIGHTBAR_FADE")
HALO = _obj("LB_HALO")


def _glb() -> tuple[dict, bytes]:
    b = GLB.read_bytes()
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
    o = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    arr = np.frombuffer(bin_, CT[a["componentType"]], a["count"] * n, o).reshape(a["count"], n).astype(np.float64)
    if a.get("normalized"):
        arr /= {5121: 255.0, 5123: 65535.0}[a["componentType"]]
    return arr


def _world(js: dict) -> dict[str, np.ndarray]:
    """node name -> 4x4 world matrix"""
    parent = {c: i for i, n in enumerate(js["nodes"]) for c in n.get("children", [])}

    def local(n: dict) -> np.ndarray:
        if "matrix" in n:
            return np.array(n["matrix"], float).reshape(4, 4).T
        x, y, z, w = n.get("rotation", [0, 0, 0, 1])
        r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        m = np.eye(4)
        m[:3, :3] = r * np.array(n.get("scale", [1, 1, 1]))
        m[:3, 3] = n.get("translation", [0, 0, 0])
        return m

    out = {}
    for i, n in enumerate(js["nodes"]):
        m, j = local(n), i
        while j in parent:
            j = parent[j]
            m = local(js["nodes"][j]) @ m
        out[n.get("name", str(i))] = m
    return out


def _mesh(js, bin_, world, name, uv=False):
    n = next(x for x in js["nodes"] if x.get("name") == name)
    ps, us = [], []
    for p in js["meshes"][n["mesh"]]["primitives"]:
        ps.append(_acc(js, bin_, p["attributes"]["POSITION"]))
        if uv:
            us.append(_acc(js, bin_, p["attributes"]["TEXCOORD_0"]))
    P = np.concatenate(ps)
    P = P @ world[name][:3, :3].T + world[name][:3, 3]
    return (P, np.concatenate(us)) if uv else P


def _ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _fade_params(node_extras: dict) -> list[float]:
    """twin of lightbarFadeParams"""
    uv, fd = node_extras.get("uv", {}), node_extras.get("fade", {})
    uc = uv.get("u_corner", fd.get("u_corner", 0.562))
    length = uv.get("length_mm", 57.5)
    dark, full = fd.get("top_dark_mm", FADE["topDarkMm"]), fd.get("top_full_mm", FADE["topFullMm"])
    return [uc - dark / length, uc - full / length, uc + FADE["tailFrom"] * (FADE["tailEnd"] - uc), FADE["tailEnd"]]


def _fade(u, p):
    """twin of lightbarFade / dsFade: linear multiplier at u"""
    return np.power(np.clip(_ss(p[0], p[1], u) * (1 - _ss(p[2], p[3], u)), 0, None), FADE["gamma"])


@pytest.fixture(scope="module")
def strips():
    js, bin_ = _glb()
    world = _world(js)
    out = {}
    for side in ("left", "right"):
        node = next(x for x in js["nodes"] if x.get("name") == f"lightbar_{side}")
        P, uv = _mesh(js, bin_, world, f"lightbar_{side}", uv=True)
        # twin of stripCentreline: v 0.25-0.75 binned by u (48), resampled evenly in u, [1 2 1] smoothed twice
        nb, n = 48, HALO["points"]
        k = (uv[:, 1] >= 0.25) & (uv[:, 1] <= 0.75)
        b = np.minimum(nb - 1, np.floor(uv[k, 0] * nb)).astype(int)
        bins = [(P[k][b == i].mean(0), uv[k, 0][b == i].mean()) for i in range(nb) if (b == i).any()]
        bu = np.array([x[1] for x in bins])
        bp = np.array([x[0] for x in bins])
        u = np.linspace(bu[0], bu[-1], n)
        line = np.stack([np.interp(u, bu, bp[:, c]) for c in range(3)], 1)
        for _ in range(2):
            q = line.copy()
            line[1:-1] = (q[:-2] + q[2:] + 2 * q[1:-1]) / 4
        p = _fade_params(node.get("extras", {}))
        out[side] = {"line": line, "u": u, "fade": _fade(u, p), "params": p, "P": P, "uv": uv,
                     "length_mm": node.get("extras", {}).get("uv", {}).get("length_mm", 57.5)}
    out["_js"], out["_bin"], out["_world"] = js, bin_, world
    return out


def _halo(w: np.ndarray, s: dict) -> np.ndarray:
    """twin of LB_HALO_FS for one strip (no facing term): light per point w (N x 3, metres), colour = 1"""
    hw, sa, sl = HALO["halfWidthMm"] / 1000, HALO["sigmaMm"] / 1000, HALO["alongSigmaMm"] / 1000
    reach = HALO["reachMm"] / 1000
    acc = np.zeros(len(w))
    erf = np.vectorize(math.erf)
    for i in range(len(s["line"]) - 1):
        a, b = s["line"][i], s["line"][i + 1]
        f = 0.5 * (s["fade"][i] + s["fade"][i + 1])
        if f <= 1e-4:
            continue
        L = max(np.linalg.norm(b - a), 1e-6)
        d = (b - a) / L
        live = np.linalg.norm(w - 0.5 * (a + b), axis=1) <= 0.5 * L + reach
        t = (w - a) @ d
        dp = np.linalg.norm(w - (a + np.outer(t, d)), axis=1)
        x = np.maximum(0, dp - hw) / sa
        along = 0.5 * (erf((L - t) / sl) - erf(-t / sl))
        acc += np.where(live, f * np.exp(-x * x) * along, 0)
    return acc


def test_fade_is_one_smooth_monotone_gradient_to_zero_at_the_end(strips):
    p = strips["left"]["params"]
    u = np.linspace(0, 1, 4001)
    f = _fade(u, p)
    tf = FADE["tailFrom"]
    uc = (p[2] - tf * FADE["tailEnd"]) / (1 - tf)  # the corner (p[2] = uc + tailFrom x the side leg)
    assert f[np.searchsorted(u, uc)] == pytest.approx(1.0, abs=1e-6)  # full at the corner
    after = f[u >= uc]
    assert np.all(np.diff(after) <= 1e-12), "not monotone after the corner"
    assert f[-1] == pytest.approx(0, abs=1e-12)  # dark exactly at the strip's end: no cut
    # no hard edge: the perceptual slope stays a ramp (< 0.6 per mm; a cut would be a jump between 0.014 mm samples)
    perc = np.power(after, 1 / 2.2)
    du_mm = (u[1] - u[0]) * strips["left"]["length_mm"]
    assert np.abs(np.diff(perc)).max() / du_mm < 0.6
    # v7 (owner: "a longer line of light", photos 16/18/12/11): full brightness down to 85 % of the side leg, still
    # >= 80 % at 88 %, and the light dies only in the last 15 % (~3.8 mm), reaching 0 exactly at the end
    leg = lambda k: np.array([uc + k * (1 - uc)])  # noqa: E731
    assert _fade(leg(0.84), p)[0] == pytest.approx(1.0, abs=1e-9)
    assert _fade(leg(0.88), p)[0] >= 0.8
    # v8 (C): dark BEFORE the end: 0 from ~0.95 of the leg on (the bare slot meets the slot, no lit edge at the cut)
    assert _fade(leg(0.91), p)[0] > 0.25 and _fade(leg(0.96), p)[0] == pytest.approx(0, abs=1e-9)
    # v8 (C): the emission is 0 BEFORE the strip's end (the last ~1-2 mm is the bare slot, the halo carries on)
    assert 0.8 <= tf <= 0.93 and 0.0 < FADE["gamma"] <= 2.2 and 0.95 <= FADE["tailEnd"] < 0.99


def test_glsl_fade_is_the_js_fade():
    glsl = LIGHTS[LIGHTS.index("const DS_FADE_GLSL"):]
    glsl = glsl[: glsl.index("`;")]
    assert "smoothstep(uDsFade.x, uDsFade.y, u)" in glsl and "1.0 - smoothstep(uDsFade.z, uDsFade.w, u)" in glsl
    assert "pow(dsFadeP(u), ${LIGHTBAR_FADE.gamma.toFixed(2)})" in glsl
    # the strip's emission and its unlit plastic both follow it; the halo carries the same per-point values
    assert "totalEmissiveRadiance *= dsFade(vEmissiveMapUv.x)" in LIGHTS
    assert "lightbarFade(x.u, fadeP)" in LIGHTS


def test_halo_is_a_smooth_line_light_that_dies_with_the_strip(strips):
    for side in ("left", "right"):
        s = strips[side]
        line, u = s["line"], s["u"]
        # a path 1.5 mm off the centreline (in the plane of the strip's spread), sampled every 0.05 mm along u
        uu = np.linspace(0.45, 1.06, 2400)
        c = np.stack([np.interp(uu, u, line[:, k]) for k in range(3)], 1)
        # the path is smoothed over ~2.5 mm: the polyline's knots must not kink it (a kinked path, not the light,
        # would show as a jump in the second difference)
        sm = lambda a: np.stack([np.convolve(np.pad(a[:, k], 100, mode="edge"), np.ones(201) / 201, "valid")  # noqa: E731
                                 for k in range(3)], 1)
        c = sm(sm(c))
        tang = sm(np.gradient(c, axis=0))
        tang /= np.linalg.norm(tang, axis=1, keepdims=True) + 1e-12
        off = np.cross(tang, [0, 1, 0])
        off /= np.linalg.norm(off, axis=1, keepdims=True) + 1e-12
        end = uu > u[-1]  # past the strip's end: keep going straight, continuing the (smoothed) path without a jump
        i0 = int(np.nonzero(~end)[0][-1])
        c[end] = c[i0] + np.outer((uu[end] - uu[i0]) / (uu[i0] - uu[i0 - 1]), c[i0] - c[i0 - 1])
        h = _halo(c + 0.0015 * off, s)
        peak = h.max()
        assert peak > 0.2, side
        # no step anywhere along the path: the slope stays a ramp (< 0.5 x peak per mm; the steepest is the v4 top-edge
        # onset under the lip, 7.5 mm from dark to full) and never jumps (a
        # hard edge = a spike in the second difference between 0.05 mm neighbours)
        assert np.abs(np.diff(h)).max() / peak < 0.025, side
        assert np.abs(np.diff(h, 2)).max() / peak < 1e-3, side
        # v7: the strip is lit almost to its end (fade 0 exactly at u = 1), so its glow spills a little past the end
        # (along-sigma 1.6 mm, like the real photos' bottom curve), only decays there and is ~gone 3 mm further
        past = h[uu >= 1.0]
        assert past.max() / peak < 0.2 and np.all(np.diff(past) <= 1e-6 * peak), side
        assert h[uu >= 1.0 + 3.0 / s["length_mm"]].max() / peak < 0.04, side  # 0.18 at the end, 0.03 at +3 mm
        # the light along the side leg follows the strip's fade: monotone from just past the corner
        k = (uu > s["params"][2] + 0.06) & (uu < 1.0)
        assert np.all(np.diff(h[k]) <= 1e-6 * peak), side


def test_halo_never_reaches_a_button(strips):
    js, bin_, world = strips["_js"], strips["_bin"], strips["_world"]
    peak = max(_halo(strips[sd]["line"], strips[sd]).max() for sd in ("left", "right"))
    names = [n["name"] for n in js["nodes"] if "mesh" in n and re.match(r"^(btn_|dpad|stick)", n.get("name", ""))]
    assert "btn_create" in names and "btn_options" in names
    for nm in names:
        P = _mesh(js, bin_, world, nm)
        worst = max(_halo(P, strips[sd]).max() for sd in ("left", "right"))
        assert worst / peak < 0.02, nm


def test_halo_config_draws_on_the_real_surfaces_and_keeps_v5_levels():
    assert "LIGHT_STRENGTH = { lightbar: 1.25," in LIGHTS and "GLOW_GAIN = { lightbar: 0.4," in LIGHTS
    rx = re.search(r"const LB_HALO_RECEIVERS = /(.+)/;", LIGHTS).group(1)
    for good in ("body_core_black", "body_shell_white", "back_shell", "touchpad"):
        assert re.match(rx, good)
    for bad in ("btn_create", "btn_options", "btn_ps", "dpad_up", "stick_l", "mute_led", "lightbar_left_glow"):
        assert not re.match(rx, bad)
    cls = LIGHTS[LIGHTS.index("export class LightbarHalo"):]
    cls = cls[: cls.index("\n}\n")]
    for needle in ("depthTest: true", "depthWrite: false", "depthFunc: THREE.LessEqualDepth", "polygonOffset: true",
                   "blendSrc: THREE.OneFactor", "blendDst: THREE.OneFactor", "o.add(mesh)", "mesh.layers.set(FX_LAYER)",
                   "mesh.userData.glowMesh = true"):  # fmt: skip
        assert needle in cls, needle
    fs = LIGHTS[LIGHTS.index("const LB_HALO_FS"):]
    fs = fs[: fs.index("}`;")]
    assert "dsErf(" in fs and "exp(-x * x)" in fs  # analytic per fragment ...
    assert "attribute vec3 color" not in fs and "vI" not in fs  # ... never a per-vertex (COLOR_0) falloff
    # the v2-v5 lightbar glow shell stays hidden when the halo is on
    assert "shell.traverse((o) => { o.userData.glowMesh = true; o.visible = false; })" in LIGHTS
    assert 0.5 <= HALO["sigmaMm"] <= 2.0 and 2.5 <= HALO["reachMm"] <= 6 and HALO["points"] >= 24


SLOT_TONE = "#32333E"  # v8: base_core_1011 texels within 1.5 mm of the strip's last 10 % (s16; s15: #30323D, lower leg)


def test_unlit_diffuser_is_the_slot_tone_in_every_colourway():
    """v7 (§32.12, owner: "it shouldn't even be a different colour, it's a continuous line"): the unlit strip takes
    the colour and finish of the slot around it (the black core's atlas, or a flat core colour), so the unlit end
    of the strip and the lightbar when OFF never read as a grey insert with a hard edge."""
    presets = sorted((WEB / "colourways").glob("*.json"))
    assert len(presets) == 10
    for f in presets:
        g = json.loads(f.read_text(encoding="utf-8"))["groups"]
        core, lb = g["core"], g["lightbar_diffuser"]
        want = core["color"] if core.get("texture") == "none" else SLOT_TONE
        assert lb["color"].upper() == want.upper(), f.name
        assert lb["roughness"] == pytest.approx(0.47) and lb["metalness"] == 0 and lb.get("texture") == "none", f.name


def test_unlit_strip_takes_the_slot_normals_and_tone():
    """v8 (§32.13, owner: "a harsh cut instead of fading out smoothly; not just the light"): the strip is cut out of
    the slot surface and its end vertices sit ON the slot's boundary; its normals now blend into the slot's (k nearest
    slot vertices, fully within 1.5 mm) and its unlit tone = the slot's, the same value as white.json."""
    assert "export function matchSlot(model, node)" in LIGHTS and "const slot = matchSlot(model, node);" in LIGHTS
    m = re.search(r'export const SLOT_TONE = \{ color: "(#[0-9A-F]{6})", roughness: ([0-9.]+), '
                  r'metalness: ([0-9.]+) \}', LIGHTS)
    assert m, "SLOT_TONE"
    white = json.loads((WEB / "colourways" / "white.json").read_text(encoding="utf-8"))["groups"]["lightbar_diffuser"]
    assert white["color"].upper() == m.group(1) == SLOT_TONE
    assert white["roughness"] == pytest.approx(float(m.group(2))) and float(m.group(3)) == white["metalness"] == 0
    nrm = re.search(r"export const SLOT_NRM = \{ k: (\d+), full: ([0-9.e-]+), reach: ([0-9.e-]+)", LIGHTS)
    assert nrm and int(nrm.group(1)) >= 3 and float(nrm.group(2)) < float(nrm.group(3)) <= 5e-3  # v8


def test_strip_follows_the_live_slot_material():
    """v8 (B): unlit, the strip's albedo / roughness / metalness / AO come from the core's LIVE material sampled at the
    slot texels under the strip's seam (SlotLink -> uniforms), so every colourway matches; normals come only from the
    same slot surface (normal filter) so the floor next to the strip can't darken the end."""
    assert "export class SlotLink" in LIGHTS and "this.slotLink.update()" in LIGHTS
    for frag in ("diffuseColor.rgb = mix(diffuseColor.rgb, mix(uDsSlot.rgb, uDsSlotEnd.rgb * vDsEnd.rgb, dsEndK), "
                 "uDsSlot.w)",
                 "roughnessFactor = mix(roughnessFactor, mix(uDsSlotRM.x, uDsSlotEnd.w * vDsEnd.w, dsEndK), "
                 "uDsSlot.w)",
                 "metalnessFactor = mix(metalnessFactor, uDsSlotRM.y, uDsSlot.w)"):
        assert frag in LIGHTS, frag
    m = re.search(r"export const SLOT_NRM = \{[^}]*cos: ([0-9.]+) \}", LIGHTS)
    assert m and 0.94 <= float(m.group(1)) <= 0.99  # s16e: 15 deg (cos 0.8 let the floor/walls tilt the end 34 deg)
    assert 'mat.customProgramCacheKey = () => "dsFade8g"' in LIGHTS


def test_strip_normals_follow_the_band_along_the_whole_leg():
    """s16e (§32.13 B): the seam's mean rotation (own -> band normal, ~3 deg) is ramped over the whole leg, the end
    closes exactly on the band's boundary normal (a coincident slot vertex, up to 30 deg), and the tone/roughness come
    from the band proper (0.4-3 mm past the seam) with the end ramping to the band's boundary row."""
    m = re.search(r"export const SLOT_NRM = \{([^}]*)\}", LIGHTS)
    kv = dict((a.strip(), float(b)) for a, b in (x.split(":") for x in m.group(1).split(",")))
    assert kv["legFrom"] <= 0.1 and kv["legTo"] >= 0.8 and 0.8 <= kv["cosSeam"] < kv["cos"]
    assert kv["full"] < kv["reach"] <= 5e-3 and kv["seam"] <= 0.5e-3
    assert "I.clone().slerp(Q, _ss(SLOT_NRM.legFrom, SLOT_NRM.legTo, u))" in LIGHTS
    t = re.search(r"export const SLOT_TEX_MM = \[([0-9.]+), ([0-9.]+)\]", LIGHTS)
    assert t and 0.2 <= float(t.group(1)) < float(t.group(2)) <= 4.0
    e = re.search(r"export const SLOT_END_U = \[([0-9.]+), ([0-9.]+)\]", LIGHTS)
    assert e and 0.85 <= float(e.group(1)) < float(e.group(2)) <= 1.0
    for frag in ("mix(uDsSlot.rgb, uDsSlotEnd.rgb * vDsEnd.rgb, dsEndK)",
                 "mix(uDsSlotRM.x, uDsSlotEnd.w * vDsEnd.w, dsEndK)",
                 "this.slotLink.uvsEnd.push(...slot.texUvEnd)"):
        assert frag in LIGHTS, frag


def test_strip_end_samples_the_band_texels_per_lane():
    """s16g (§32.13 B): the band past the end has a lighter, rougher texture region (not geometry: uniform without
    textures, diag.py) that covers only part of the strip's width, so the end ramps into the core's texels sampled
    just past it PER LATERAL LANE (dsEnd vertex attribute x the core's live colour/roughness factors)."""
    t = re.search(r"export const END_TEX = \{ mm: \[([0-9., ]+)\], n: (\d+), uMin: ([0-9.]+) \}", LIGHTS)
    assert t and max(float(x) for x in t.group(1).split(",")) <= 3.0 and int(t.group(2)) >= 3
    assert float(t.group(3)) <= float(re.search(r"export const SLOT_END_U = \[([0-9.]+)", LIGHTS).group(1))
    for frag in ("attribute vec4 dsEnd;", "vDsEnd = dsEnd;", "varying vec4 vDsEnd;",
                 "E.set(m.color.r, m.color.g, m.color.b, m.roughness)", "this.slotLink.ends.push(...slot.ends)",
                 'g.setAttribute("dsEnd"'):
        assert frag in LIGHTS, frag


def test_strip_fade_reaches_zero_before_the_end():
    """s16c/e (C): the emission is 0 about 1 mm before the strip's end (tailEnd < 1), so the lit end never cuts."""
    m = re.search(r"tailFrom: ([0-9.]+), tailEnd: ([0-9.]+)", LIGHTS)
    assert m and 0.8 <= float(m.group(1)) < float(m.group(2)) <= 0.985
