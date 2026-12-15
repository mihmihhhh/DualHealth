"""Light profiles (src/dualsense_health/lights/profiles.py, PROJECT_NOTES §32.18): determinism, ranges, presets,
serialisation, Sony's player-LED masks, and parity with the playable demo's JS port (run under node)."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from dualsense_health.lights import profiles as lp
from dualsense_health.lights.profiles import (
    LIGHTBAR_MODES,
    PLAYER_MODES,
    PRESETS,
    LightDriver,
    LightProfile,
    evaluate,
    frame_rate_hint,
)
from dualsense_health.protocol.output_report import OutputState
from dualsense_health.ui.view3d.state import build_payload, rest_payload

JS_PORT = Path.home() / "side-projects/dualsense-3d-src/work/play_v10/js/lightprofiles.js"
TS = [i * 0.0173 for i in range(420)] + [0.0, 0.5, 1.0, 2.5, 10.0, 59.99, 123.456, 3600.25]


def _variants() -> dict[str, dict]:
    """Every preset, every lightbar mode (1 and 3 colours, several speeds/duties/floors), every player mode."""
    out = {f"preset:{k}": p.to_dict() for k, p in PRESETS.items()}
    base = LightProfile()
    for mode in LIGHTBAR_MODES:
        for i, (cols, speed, duty, floor, bright) in enumerate([
            ([[0, 0, 255]], 1.0, 0.5, 0.0, 1.0),
            ([[255, 96, 0]], 0.35, 0.3, 0.1, 0.6),
            ([[200, 40, 180], [10, 220, 90], [255, 255, 255]], 2.7, 0.8, 0.25, 0.9),
            ([[128, 128, 128]], 7.5, 0.05, 0.9, 0.33),
        ]):  # fmt: skip
            out[f"lb:{mode}:{i}"] = base.with_(lightbar={"mode": mode, "colours": cols, "speed": speed,
                                                         "duty": duty, "floor": floor, "brightness": bright}).to_dict()
    for mode in PLAYER_MODES:
        for i, (mask, player, speed, bright) in enumerate([(0b10011, 1, 1.0, "high"), (0b01110, 3, 3.3, "low"),
                                                           (31, 5, 0.2, "medium")]):
            out[f"pl:{mode}:{i}"] = base.with_(player_leds={"mode": mode, "mask": mask, "player": player,
                                                           "speed": speed, "brightness": bright}).to_dict()
    for m in ("off", "on", "pulse"):
        out[f"mute:{m}"] = base.with_(mute_led=m).to_dict()
    return out


def _py_frame(d: dict, t: float) -> list:
    f = evaluate(LightProfile.from_dict(d), t)
    return [list(f.lightbar_rgb), f.player_leds_mask, f.player_brightness_level, f.mute_led]


# ------------------------------------------------------------------------------------------------ engine
def test_player_masks_match_linux_hid_playstation():
    # drivers/hid/hid-playstation.c dualsense_set_player_leds(): BIT(2) / BIT(3)|BIT(1) / BIT(4)|BIT(2)|BIT(0) /
    # BIT(4)|BIT(3)|BIT(1)|BIT(0) / all five ("player 1 would be '--x--'")
    assert lp.PLAYER_MASKS == {1: 0b00100, 2: 0b01010, 3: 0b10101, 4: 0b11011, 5: 0b11111}
    for n, m in lp.PLAYER_MASKS.items():
        assert bin(m).count("1") == n
        assert int(f"{m:05b}"[::-1], 2) == m  # mirror-symmetric: independent of which end bit 0 is
        p = LightProfile().with_(player_leds={"mode": "player", "player": n})
        assert evaluate(p, 3.7).player_leds_mask == m


@pytest.mark.parametrize("name", list(PRESETS))
def test_presets_deterministic_and_in_range(name):
    p = PRESETS[name]
    for t in TS:
        a, b = evaluate(p, t), evaluate(p, t)
        assert a == b
        assert all(isinstance(v, int) and 0 <= v <= 255 for v in a.lightbar_rgb)
        assert 0 <= a.player_leds_mask <= 31 and a.player_brightness_level in (0, 1, 2) and a.mute_led in (0, 1, 2)
    assert LightProfile.from_dict(json.loads(json.dumps(p.to_dict()))) == p


def test_preset_behaviour():
    blue = (0, 0, 255)
    d = PRESETS["ps5_default"]
    assert evaluate(d, 0).lightbar_rgb == blue and evaluate(d, 0).player_leds_mask == 0b00100
    assert frame_rate_hint(d) == 0  # static: send once
    pair = [evaluate(PRESETS["pairing"], i / 60).lightbar_rgb for i in range(60)]
    assert set(pair) == {blue, (0, 0, 0)} and sum(c == blue for c in pair) in range(20, 29)  # 3 Hz, duty 0.4
    ch = [evaluate(PRESETS["charging"], i / 30).lightbar_rgb for i in range(90)]
    assert max(c[0] for c in ch) >= 250 and min(c[0] for c in ch) <= 20 and all(c[2] == 0 for c in ch)
    lb = [evaluate(PRESETS["low_battery"], i / 120).lightbar_rgb[0] for i in range(150)]
    peak = lb.index(max(lb))
    assert peak < 15 and lb[peak + 40] < 0.6 * lb[peak]  # sharp attack, slow decay
    rb = {evaluate(PRESETS["rainbow"], i / 10).lightbar_rgb for i in range(67)}
    assert len(rb) > 40
    s = evaluate(PRESETS["stealth"], 5.0)
    assert s.lightbar_rgb == (0, 0, 0) and s.player_leds_mask == 0 and s.mute_led == 0


def test_modes():
    base = LightProfile()
    br = base.with_(lightbar={"mode": "breathe", "speed": 1.0, "floor": 0.0})
    assert evaluate(br, 0).lightbar_rgb == (0, 0, 0) and evaluate(br, 0.5).lightbar_rgb == (0, 0, 255)
    fo = base.with_(lightbar={"mode": "fade_out", "speed": 0.5})
    assert evaluate(fo, 0).lightbar_rgb == (0, 0, 255) and evaluate(fo, 2.0).lightbar_rgb == (0, 0, 0)
    assert evaluate(fo, 99).lightbar_rgb == (0, 0, 0)
    alt = base.with_(lightbar={"mode": "blink", "colours": ["#ff0000", "#0000ff"], "duty": 0.5})
    assert evaluate(alt, 0.1).lightbar_rgb == (255, 0, 0) and evaluate(alt, 0.6).lightbar_rgb == (0, 0, 255)
    cyc = base.with_(lightbar={"mode": "cycle", "colours": [[255, 0, 0], [0, 255, 0]], "speed": 1.0})
    assert evaluate(cyc, 0).lightbar_rgb == (255, 0, 0) and evaluate(cyc, 0.5).lightbar_rgb == (0, 255, 0)
    sw = base.with_(player_leds={"mode": "sweep", "speed": 1.0})
    assert [evaluate(sw, i / 8 + 0.01).player_leds_mask for i in range(8)] == [1, 2, 4, 8, 16, 8, 4, 2]
    for lvl, name in enumerate(lp.BRIGHTNESS_LEVELS):
        f = evaluate(base.with_(player_leds={"brightness": name}), 0)
        assert f.player_brightness_level == lvl
        assert lp.player_brightness_level(f.output_fields()["player_brightness"]) == lvl
    dim = base.with_(lightbar={"brightness": 0.5})
    assert evaluate(dim, 0).lightbar_rgb == (0, 0, 128)
    assert evaluate(base, -5) == evaluate(base, 0)


def test_serialisation_and_validation():
    p = PRESETS["sunset"].with_(lightbar={"speed": 0.2}, mute_led="pulse", name="mine")
    assert LightProfile.from_dict(json.loads(json.dumps(p.to_dict()))) == p
    assert LightProfile.from_dict({"lightbar": {"colour": "#FF8000"}}).lightbar.colours == ((255, 128, 0),)
    bad = [
        {"lightbar": {"mode": "disco"}}, {"lightbar": {"colours": [[256, 0, 0]]}}, {"lightbar": {"colours": "red"}},
        {"lightbar": {"speed": 0}}, {"lightbar": {"speed": float("nan")}}, {"lightbar": {"brightness": 1.5}},
        {"lightbar": {"colours": []}}, {"player_leds": {"mask": 32}}, {"player_leds": {"player": 6}},
        {"player_leds": {"mode": "wave"}}, {"player_leds": {"brightness": "max"}}, {"mute_led": {"mode": "blink"}},
        {"version": 2}, {"name": ""}, [], {"player_leds": {"mask": True}},
    ]  # fmt: skip
    for d in bad:
        with pytest.raises(ValueError):
            LightProfile.from_dict(d)  # type: ignore[arg-type]


def test_output_fields_build_an_output_state():
    f = evaluate(PRESETS["ps5_player_3"], 0)
    out = OutputState().with_(**f.output_fields())
    assert out.lightbar == (0, 255, 0) and out.player_leds == 0b10101 and out.mute_led == 0
    assert out.player_brightness == lp.PLAYER_BRIGHTNESS_BYTES[2]


def test_driver_rate_and_dedup():
    st = LightDriver(PRESETS["ps5_default"], t0=0.0)
    assert st.tick(0.0) is not None and all(st.tick(i / 60) is None for i in range(1, 120))
    br = LightDriver(PRESETS["charging"], t0=0.0)  # 0.35 Hz breathe -> 30 Hz
    sent = sum(br.tick(i / 120) is not None for i in range(240))
    assert 50 <= sent <= 61
    bl = LightDriver(PRESETS["pairing"].with_(lightbar={"speed": 1.0}), t0=0.0)  # 1 Hz blink: only the edges
    assert sum(bl.tick(i / 60) is not None for i in range(240)) == 8


def test_payload_carries_player_brightness_and_anim():
    assert rest_payload()["player_brightness"] == 2 and rest_payload()["light_anim"] is False
    from tests.test_view3d_state import make_state

    out = OutputState().with_(**evaluate(PRESETS["focus"], 0).output_fields())
    p = build_payload(make_state(), out, light_anim=True)
    assert p["player_brightness"] == 0 and p["light_anim"] is True and p["lightbar"] == [89, 67, 42]
    assert build_payload(make_state(), OutputState())["player_brightness"] == 2


# ------------------------------------------------------------------------------------------------ JS parity
@pytest.mark.skipif(not JS_PORT.exists() or not shutil.which("node"), reason="needs node + the play_v10 demo")
def test_js_parity(tmp_path):
    variants = _variants()
    (tmp_path / "in.json").write_text(json.dumps({"profiles": variants, "ts": TS}))
    script = (
        f"const m = await import({json.dumps(JS_PORT.as_uri())});"
        "const fs = await import('node:fs');"
        f"const d = JSON.parse(fs.readFileSync({json.dumps(str(tmp_path / 'in.json'))}, 'utf8'));"
        "const out = {};"
        "for (const [k, p] of Object.entries(d.profiles)) out[k] = d.ts.map((t) => { const f = m.evaluate(p, t);"
        "  return [f.lightbar_rgb, f.player_leds_mask, f.player_brightness_level, f.mute_led]; });"
        "out.__presets = m.PRESETS;"
        "process.stdout.write(JSON.stringify(out));"
    )
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    js = json.loads(r.stdout)
    assert js.pop("__presets") == {k: p.to_dict() for k, p in PRESETS.items()}  # JS presets = Python presets
    checked = worst = 0
    for k, d in variants.items():
        for t, jf in zip(TS, js[k], strict=True):
            pf = _py_frame(d, t)
            assert pf[1:] == jf[1:], (k, t, pf, jf)
            diff = max(abs(a - b) for a, b in zip(pf[0], jf[0], strict=True))
            worst = max(worst, diff)
            assert diff <= 1, (k, t, pf, jf)
            checked += 1
    assert checked == len(variants) * len(TS) and checked > 20_000
    assert worst <= 1 and math.isfinite(worst)
