"""Player-LED glow for the Qt Quick 3D viewer (round 2): the master's `player_led_N_glow` shells (conformal gaussian, sigma x 1.6 / z 0.6 mm,
GLOW_GAIN.led 0.42, additive) re-created like the light-bar halo: the slot's OWN surfaces within reach of the LED row are re-drawn
(halo_patches_led.glb) with a per-fragment gaussian per LED (shaders/ledhalo.frag, intensity per LED = a material property), no floating quad.
Also bakes led_pill.png: the soft-edged pill the master multiplies into the LED emission (lights.js PILL.led lo 0.28 from 0.15).

    ../../.venv/bin/python gen_ledhalo.py
"""
from __future__ import annotations

import json
import struct

import numpy as np
from PySide6.QtGui import QImage

import gen_lbhalo as g

LED_SIGMA_X, LED_SIGMA_Z = 1.6, 0.6       # mm (the glow mesh's COLOR_0 gaussian)
LED_PILL = dict(lo=0.28, start=0.15)      # lights.js PILL.led
LED_HALF_MM = (1.1, 0.265)                # the pill: 2.2 x 0.53 mm
REACH_MM = 4.0
RECEIVERS = {"body_core_black", "touchpad", "btn_mute"} | {f"player_led_{i}" for i in range(5)}   # the LED pills take the glow too (the master's shell sits over them: no hard-edged inner rectangle)


MUTE_SIGMA_MM, MUTE_HALF_MM, MUTE_GLOW = 1.3, (4.0, 0.89), 0.9   # glow mesh COLOR_0: 0.9 over the pill, gaussian sigma 1.3 mm outside


def mute_centre() -> np.ndarray:
    ni = next(k for k, n in enumerate(g.J["nodes"]) if n["name"] == "mute_led")
    return g.W(ni)[:3, 3]


def led_centres() -> list[np.ndarray]:
    out = []
    for i in range(5):
        ni = next(k for k, n in enumerate(g.J["nodes"]) if n["name"] == f"player_led_{i}")
        out.append(g.W(ni)[:3, 3])
    return out


def main() -> None:
    cs = led_centres()
    C = np.array(cs)
    reach = REACH_MM / 1000
    tris_p, tris_n = [], []
    for ni in range(len(g.J["nodes"])):
        if not (set(g.chain(ni)) & RECEIVERS):
            continue
        for p in g.prims(ni):
            mat = g.J["materials"][p["material"]] if "material" in p else {}
            if mat.get("alphaMode", "OPAQUE") != "OPAQUE" or mat.get("extras", {}).get("glow"):
                continue
            if "NORMAL" not in p["attributes"] or "indices" not in p:
                continue
            P = g.acc(p["attributes"]["POSITION"]); Nn = g.acc(p["attributes"]["NORMAL"]); I = g.acc(p["indices"]).astype(np.int64).ravel()
            M = g.W(ni); Pw = (M @ np.c_[P, np.ones(len(P))].T).T[:, :3]
            Nw = (np.linalg.inv(M).T[:3, :3] @ Nn.T).T
            Nw /= np.maximum(np.linalg.norm(Nw, axis=1, keepdims=True), 1e-9)
            T = I.reshape(-1, 3); A, B, Cc = Pw[T[:, 0]], Pw[T[:, 1]], Pw[T[:, 2]]
            e = np.maximum.reduce([np.linalg.norm(A - B, axis=1), np.linalg.norm(B - Cc, axis=1), np.linalg.norm(Cc - A, axis=1)])
            lim = reach + 0.5 * e

            def dist(Q):  # distance to the LED row segment (x from the first to the last LED)
                a = C[0]; b = C[-1]; ab = b - a
                t = np.clip(((Q - a) @ ab) / (ab @ ab), 0, 1)
                return np.linalg.norm(Q - (a + t[:, None] * ab), axis=1)

            mc = mute_centre(); half = MUTE_HALF_MM[0] / 1000

            def dist_m(Q):  # distance to the mute pill's centre line (x along)
                t = np.clip(Q[:, 0] - mc[0], -half, half)
                return np.linalg.norm(Q - (mc + np.stack([t, 0 * t, 0 * t], 1)), axis=1)

            keep = ((dist(A) <= lim) | (dist(B) <= lim) | (dist(Cc) <= lim) | (dist((A + B + Cc) / 3) <= lim)
                    | (dist_m(A) <= lim) | (dist_m(B) <= lim) | (dist_m(Cc) <= lim) | (dist_m((A + B + Cc) / 3) <= lim))
            for t in T[keep]:
                tris_p.append(Pw[t]); tris_n.append(Nw[t])
    P = np.concatenate(tris_p).astype(np.float32); Nn = np.concatenate(tris_n).astype(np.float32)
    print("led patch triangles", len(P) // 3)
    idx = np.arange(len(P), dtype=np.uint32)
    blob = P.tobytes() + Nn.tobytes() + idx.tobytes()
    gj = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "halo_patches_led", "mesh": 0}],
          "meshes": [{"name": "halo_patches_led", "primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2, "material": 0}]}],
          "materials": [{"name": "halo_patch_led", "doubleSided": True}],
          "buffers": [{"byteLength": len(blob)}],
          "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": P.nbytes}, {"buffer": 0, "byteOffset": P.nbytes, "byteLength": Nn.nbytes},
                          {"buffer": 0, "byteOffset": P.nbytes + Nn.nbytes, "byteLength": idx.nbytes}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3", "min": P.min(0).tolist(), "max": P.max(0).tolist()},
                        {"bufferView": 1, "componentType": 5126, "count": len(P), "type": "VEC3"},
                        {"bufferView": 2, "componentType": 5125, "count": len(idx), "type": "SCALAR"}]}
    js = json.dumps(gj).encode(); js += b" " * (-len(js) % 4); blob += b"\0" * (-len(blob) % 4)
    out = b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob)) + struct.pack("<I", len(js)) + b"JSON" + js + struct.pack("<I", len(blob)) + b"BIN\0" + blob
    (g.HERE / "halo_patches_led.glb").write_bytes(out)

    q = g.qt_world(C)   # scene cm
    mq = g.qt_world(mute_centre()[None])[0]
    pts = ",\n    ".join(f"vec3({x:.5f}, {y:.5f}, {z:.5f})" for x, y, z in q)
    frag = f"""// GENERATED by gen_ledhalo.py: the player LEDs' glow (lights.js glow shells: gaussian sigma x {LED_SIGMA_X} / z {LED_SIGMA_Z} mm, GLOW_GAIN.led) drawn on the
// slot's own surfaces (halo_patches_led.glb). Per LED a gaussian in the row frame (x along the row, the other two axes together = the short
// axis). The intensity per LED (k0..k4 = colour-free level x fade) is a material property; `tint` the light colour. The master adds the glow in
// DISPLAY space (sRGB-encoded colour x intensity after tone mapping); these LEDs sit on the dark core, where a linear add of the decoded value
// is the same thing, so it is written as linear RGB (alpha 0: the tone-map effect's lightbar scalar is untouched).
const vec3 C[5] = vec3[5](
    {pts});
const float SX = {LED_SIGMA_X / 10:.5f}; const float SZ = {LED_SIGMA_Z / 10:.5f};
const vec3 MC = vec3({mq[0]:.5f}, {mq[1]:.5f}, {mq[2]:.5f});   // mute pill centre (scene cm); capsule half length / radius, sigma
const float MHL = {MUTE_HALF_MM[0] / 10 - MUTE_HALF_MM[1] / 10:.5f}; const float MR = {MUTE_HALF_MM[1] / 10:.5f}; const float MS = {MUTE_SIGMA_MM / 10:.5f}; const float MG = {MUTE_GLOW};
void MAIN() {{
    BASE_COLOR = vec4(0.0); METALNESS = 0.0; ROUGHNESS = 1.0; SPECULAR_AMOUNT = 0.0;
}}
void POST_PROCESS() {{
    vec3 vW = VAR_WORLD_POSITION;
    float ks[5] = float[5](k0, k1, k2, k3, k4);
    float s = 0.0;
    for (int i = 0; i < 5; i++) {{
        if (ks[i] <= 0.0) continue;
        vec3 d = vW - C[i];
        float a = d.x / SX;
        float b = length(d.yz) / SZ;
        s += ks[i] * exp(-0.5 * (a * a + b * b));
    }}
    // mute: 0.9 over the pill (capsule of half length 4 mm, radius 0.89), gaussian sigma 1.3 mm outside
    float sm = 0.0;
    if (km > 0.0) {{
        vec3 dm = vW - MC;
        float tx = clamp(dm.x, -MHL, MHL);
        float dd = max(length(vec3(dm.x - tx, dm.y, dm.z)) - MR, 0.0) / MS;
        sm = km * MG * exp(-0.5 * dd * dd);
    }}
    float v = clamp(s * gain, 0.0, 1.0);
    // display-space add (master) emulated for the dark core / lip these LEDs sit on: encode(base ~0.015) + v, decoded, minus the base
    const float B0 = 0.015;
    float eb = 1.055 * pow(B0, 1.0 / 2.4) - 0.055;
    float ev = v <= 0.0031308 ? v * 12.92 : 1.055 * pow(v, 1.0 / 2.4) - 0.055;   // glow shader: colorspace_fragment encodes the linear intensity
    float ed = min(1.0, eb + ev);
    float lin1 = ed <= 0.04045 ? ed / 12.92 : pow((ed + 0.055) / 1.055, 2.4);
    vec3 lin = vec3(max(lin1 - B0, 0.0)) * tint;
    // the mute glow: its own (orange) colour, same display-space add
    vec3 vm = clamp(sm * mgain * muteCol, 0.0, 1.0);
    vec3 evm = mix(vm * 12.92, 1.055 * pow(vm, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, vm));
    vec3 edm = min(vec3(1.0), vec3(eb) + evm);
    vec3 linm = mix(edm / 12.92, pow((edm + 0.055) / 1.055, vec3(2.4)), step(0.04045, edm)) - vec3(B0);
    lin += max(linm, vec3(0.0)) * step(0.0001, sm);
    COLOR_SUM = vec4(lin, 0.0);
}}
"""
    (g.HERE / "shaders/ledhalo.frag").write_text(frag)

    # ---- led_pill.png: lights.js PILL.led x the LED's UV (u along the 2.2 mm length, v across 0.53 mm), as an emissive map (sRGB encoded)
    W_, H_ = 128, 32
    k = LED_HALF_MM[1] / LED_HALF_MM[0]
    img = QImage(W_, H_, QImage.Format.Format_RGB888)
    for y in range(H_):
        for x in range(W_):
            sx = (x + 0.5) / W_ * 2 - 1; sy = (y + 0.5) / H_ * 2 - 1
            d = float(np.hypot(max(abs(sx) - (1 - k), 0) / k, sy))
            t = np.clip((d - LED_PILL["start"]) / (1.05 - LED_PILL["start"]), 0, 1); t = t * t * (3 - 2 * t)
            lum = 1 + (LED_PILL["lo"] - 1) * t
            e = 12.92 * lum if lum <= 0.0031308 else 1.055 * lum ** (1 / 2.4) - 0.055
            v = int(round(float(np.clip(e, 0, 1)) * 255))
            img.setPixel(x, y, 0xFF000000 | (v << 16) | (v << 8) | v)
    img.save(str(g.HERE / "led_pill.png"))
    print("led_pill.png, ledhalo.frag, halo_patches_led.glb written; LED centres (scene cm):", np.round(q, 3).tolist())


if __name__ == "__main__":
    main()
