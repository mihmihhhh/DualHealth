"""view3d/state.py: ControllerState/OutputState -> the 3D viewer's payload (PROJECT_NOTES §32.3, HANDOFF_3D §5)."""

from __future__ import annotations

import json
import re
import struct
from dataclasses import replace
from pathlib import Path

import pytest

from dualsense_health.protocol import trigger_effects as te
from dualsense_health.protocol.constants import ChargingState, Hat, Transport
from dualsense_health.protocol.feature import AxisCalibration, MotionCalibration
from dualsense_health.protocol.input_report import Buttons, ControllerState, TouchPoint, TriggerFeedback
from dualsense_health.protocol.output_report import OutputState
from dualsense_health.ui import view3d
from dualsense_health.ui.view3d import state as v3

ROOT = Path(__file__).resolve().parents[1]
GLB = ROOT / "src/dualsense_health/ui/assets/model/dualsense.glb"
CREDITS = ROOT / "src/dualsense_health/ui/assets/model/CREDITS.md"
WEB = ROOT / "src/dualsense_health/ui/view3d/web"

HANDOFF_KEYS = {"buttons", "left_x", "left_y", "right_x", "right_y", "l2", "r2", "l2_zone", "r2_zone", "touch",
                "lightbar", "player_leds", "mute_led", "tilt", "rumble", "theme"}  # fmt: skip
TRIGGER_KEYS = {"l2_status", "r2_status", "l2_effect", "r2_effect", "l2_fx", "r2_fx"}
FX_KEYS = {"mode", "start", "end", "strength", "frequency", "zones"}


def make_state(**kw) -> ControllerState:
    base = dict(
        transport=Transport.USB, left_x=128, left_y=128, right_x=128, right_y=128, l2=0, r2=0, seq=0,
        buttons=Buttons(), gyro_raw=(0, 0, 0), accel_raw=(0, 8192, 0), sensor_timestamp=0,
        touch=(TouchPoint(False, 0, 0, 0), TouchPoint(False, 1, 0, 0)), battery_level=5,
        charging=ChargingState.DISCHARGING, headphones=False, mic_plugged=False, mic_muted=False,
        right_trigger_fb=TriggerFeedback(9, 0, 0), left_trigger_fb=TriggerFeedback(9, 0, 0), raw=b"",
    )  # fmt: skip
    base.update(kw)
    return ControllerState(**base)


def glb_json() -> dict:
    data = GLB.read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20 : 20 + n])


# ------------------------------------------------------------------------------------------------ schema
def test_payload_has_every_handoff_key_and_is_json():
    p = v3.build_payload(make_state())
    assert HANDOFF_KEYS | TRIGGER_KEYS <= set(p)
    assert p["live"] is True
    assert set(p["buttons"]) == set(v3.BUTTON_KEYS)
    assert len(v3.BUTTON_KEYS) == 19
    assert set(p["l2_fx"]) == set(p["r2_fx"]) == FX_KEYS
    s = v3.encode(p)
    assert json.loads(s) == p
    assert len(s) < 1000  # compact: sent up to 60 times a second


def test_payload_with_every_field_busy_stays_compact():
    s = make_state(left_trigger_fb=TriggerFeedback(3, 1, 1), right_trigger_fb=TriggerFeedback(4, 2, 2),
                   touch=(TouchPoint(True, 1, 1919, 1079), TouchPoint(True, 2, 1000, 500)),
                   accel_raw=(-1234, 8000, 999))
    out = OutputState(lightbar=(255, 255, 255), player_leds=31, mute_led=2, rumble_left=255, rumble_right=255,
                      left_trigger=te.slope_feedback(0, 9, 1, 8), right_trigger=te.machine(1, 8, 3, 6, 30, 5))
    assert len(v3.encode(v3.build_payload(s, out))) < 1000


def test_rest_payload_is_at_rest_with_lights_off():
    p = v3.build_payload(None, theme="light")
    assert p == v3.rest_payload("light")
    assert p["live"] is False and p["tilt"] is None and p["lightbar"] == [0, 0, 0]
    assert not any(p["buttons"].values())
    assert (p["left_x"], p["left_y"], p["right_x"], p["right_y"]) == (128, 128, 128, 128)
    assert (p["l2_zone"], p["l2_status"], p["l2_effect"], p["l2_fx"]["mode"]) == (9, 0, 0, "off")
    assert set(p) == set(v3.build_payload(make_state()))  # same schema, live or not


# ------------------------------------------------------------------------------------------------ inputs
@pytest.mark.parametrize(
    ("hat", "expect"),
    [
        (Hat.N, {"dpad_up"}),
        (Hat.NE, {"dpad_up", "dpad_right"}),
        (Hat.E, {"dpad_right"}),
        (Hat.SE, {"dpad_down", "dpad_right"}),
        (Hat.S, {"dpad_down"}),
        (Hat.SW, {"dpad_down", "dpad_left"}),
        (Hat.W, {"dpad_left"}),
        (Hat.NW, {"dpad_up", "dpad_left"}),
        (Hat.RELEASED, set()),
    ],
)
def test_dpad_from_hat_including_diagonals(hat, expect):
    p = v3.build_payload(make_state(buttons=Buttons(hat=hat)))
    assert {k for k in ("dpad_up", "dpad_down", "dpad_left", "dpad_right") if p["buttons"][k]} == expect


def test_every_button_maps_to_its_own_key():
    for name in ("cross", "circle", "square", "triangle", "l1", "r1", "l2", "r2", "l3", "r3", "create", "options",
                 "ps", "touchpad", "mute"):  # fmt: skip
        p = v3.build_payload(make_state(buttons=Buttons(**{name: True})))
        assert [k for k, v in p["buttons"].items() if v] == [name]


def test_edge_only_buttons_are_not_in_the_payload():
    p = v3.build_payload(make_state(buttons=Buttons(fn1=True, paddle_left=True)))
    assert not any(p["buttons"].values())


def test_sticks_triggers_and_zones_pass_through():
    s = make_state(left_x=0, left_y=255, right_x=200, right_y=3, l2=17, r2=255,
                   left_trigger_fb=TriggerFeedback(4, 1, 1), right_trigger_fb=TriggerFeedback(0, 0, 2))
    p = v3.build_payload(s)
    assert (p["left_x"], p["left_y"], p["right_x"], p["right_y"]) == (0, 255, 200, 3)
    assert (p["l2"], p["r2"]) == (17, 255)
    assert (p["l2_zone"], p["r2_zone"]) == (4, 0)


def test_touch_points():
    s = make_state(touch=(TouchPoint(True, 7, 1919, 0), TouchPoint(False, 8, 33, 44)))
    p = v3.build_payload(s)
    assert p["touch"] == [{"active": True, "x": 1919, "y": 0}, {"active": False, "x": 33, "y": 44}]


# ------------------------------------------------------------------------------------------------ outputs
def test_lights_default_to_firmware_blue_when_the_app_never_sent_any():
    p = v3.build_payload(make_state(), OutputState())
    assert p["lightbar"] == list(v3.DEFAULT_LIGHTBAR)
    assert p["player_leds"] == 0 and p["mute_led"] == 0
    assert p["rumble"] == {"left": 0, "right": 0}


def test_lights_and_rumble_from_output_state():
    out = OutputState(lightbar=(300, -5, 128), player_leds=0b1110101, mute_led=2, rumble_left=200, rumble_right=999)
    p = v3.build_payload(make_state(), out)
    assert p["lightbar"] == [255, 0, 128]  # clamped
    assert p["player_leds"] == 0b10101  # 5 bits
    assert p["mute_led"] == 2
    assert p["rumble"] == {"left": 200, "right": 255}


def test_mute_led_mirrors_the_mic_mute_status_unless_the_app_set_it():
    assert v3.build_payload(make_state(mic_muted=True))["mute_led"] == 1
    assert v3.build_payload(make_state(mic_muted=True), OutputState(mute_led=0))["mute_led"] == 0
    assert v3.build_payload(make_state(), OutputState(mute_led=7))["mute_led"] == 0  # invalid -> off


# ------------------------------------------------------------------------------------------------ adaptive triggers
def test_trigger_readback_passes_through():
    s = make_state(left_trigger_fb=TriggerFeedback(4, 1, 1), right_trigger_fb=TriggerFeedback(7, 2, 2))
    p = v3.build_payload(s)
    assert (p["l2_zone"], p["l2_status"], p["l2_effect"]) == (4, 1, 1)
    assert (p["r2_zone"], p["r2_status"], p["r2_effect"]) == (7, 2, 2)


def test_trigger_effects_from_output_state_are_decoded_per_side():
    out = OutputState(left_trigger=te.feedback(3, 6), right_trigger=te.weapon(4, 7, 7))
    p = v3.build_payload(make_state(), out)
    assert p["l2_fx"] == {"mode": "feedback", "start": 3, "end": 9, "strength": 6, "frequency": 0,
                          "zones": [0, 0, 0, 6, 6, 6, 6, 6, 6, 6]}  # fmt: skip
    assert p["r2_fx"] == {"mode": "weapon", "start": 4, "end": 7, "strength": 7, "frequency": 0,
                          "zones": [0, 0, 0, 0, 7, 7, 7, 0, 0, 0]}  # fmt: skip
    assert v3.build_payload(make_state())["l2_fx"]["mode"] == "off"  # OutputState() default = off on both


@pytest.mark.parametrize(
    ("block", "expect"),
    [
        # the three encodings confirmed live on the owner's controller (PROJECT_NOTES §25.6)
        (bytes.fromhex("21f80300dab62d00000000"), {"mode": "feedback", "start": 3, "end": 9, "strength": 6}),
        (bytes.fromhex("2590000600000000000000"), {"mode": "weapon", "start": 4, "end": 7, "strength": 7}),
        (bytes.fromhex("26fc0340dbb62d00001900"), {"mode": "vibration", "start": 2, "end": 9, "strength": 6,
                                                   "frequency": 25}),
        (te.off(), {"mode": "off", "strength": 0}),
        (te.bow(1, 7, 7, 6), {"mode": "bow", "start": 1, "end": 7, "strength": 7}),
        (te.galloping(0, 9, 3, 6, 4), {"mode": "galloping", "start": 0, "end": 9, "frequency": 4}),
        (te.machine(1, 8, 3, 6, 30, 5), {"mode": "machine", "start": 1, "end": 8, "strength": 7, "frequency": 30}),
    ],
)
def test_decode_trigger_effect(block, expect):
    fx = v3.decode_trigger_effect(block)
    assert set(fx) == FX_KEYS and len(fx["zones"]) == 10
    for k, v in expect.items():
        assert fx[k] == v, k


def test_decode_keeps_the_shape_of_multi_zone_effects():
    assert v3.decode_trigger_effect(te.slope_feedback(0, 9, 1, 8))["zones"] == [1, 2, 3, 3, 4, 5, 6, 6, 7, 8]
    two = v3.decode_trigger_effect(te.multiple_position_feedback([0, 0, 2, 2, 2, 8, 8, 8, 8, 8]))
    assert two["zones"] == [0, 0, 2, 2, 2, 8, 8, 8, 8, 8] and two["start"] == 2 and two["strength"] == 8
    vib = v3.decode_trigger_effect(te.multiple_position_vibration(40, [0, 1, 2, 3, 4, 5, 6, 7, 8, 0]))
    assert vib["zones"] == [0, 1, 2, 3, 4, 5, 6, 7, 8, 0] and vib["frequency"] == 40


def test_every_preset_decodes_to_a_drawable_effect():
    for name, (_desc, block) in te.PRESETS.items():
        fx = v3.decode_trigger_effect(block)
        assert fx["mode"] in v3.FX_MODES.values(), name
        assert all(0 <= z <= 8 for z in fx["zones"]) and 0 <= fx["start"] <= fx["end"] <= 9, name
        assert (fx["mode"] == "off") == (name == "Off"), name


@pytest.mark.parametrize("bad", [None, b"", b"\x21" * 5, bytes(11), "21f80300dab62d00000000", bytes(12)])
def test_decode_is_safe_on_bad_blocks(bad):
    assert v3.decode_trigger_effect(bad)["mode"] == "off"


def test_decode_unknown_mode_byte_stays_quiet():
    fx = v3.decode_trigger_effect(bytes([0x01, 9, 1]) + bytes(8))  # a legacy "simple" mode we don't draw
    assert fx["mode"] == "unknown" and fx["strength"] == 0 and not any(fx["zones"])


def test_adapter_sends_trigger_changes():
    a = v3.StateAdapter()
    s = make_state()
    assert a.feed(s) is not None
    assert a.feed(s, OutputState()) is None
    p = a.feed(s, OutputState(right_trigger=te.weapon(4, 7, 7)))
    assert p is not None and p["r2_fx"]["mode"] == "weapon"
    p = a.feed(replace(s, right_trigger_fb=TriggerFeedback(4, 2, 2)), OutputState(right_trigger=te.weapon(4, 7, 7)))
    assert p is not None and p["r2_status"] == 2  # the "fired" edge reaches the view


# ------------------------------------------------------------------------------------------------ tilt
def test_tilt_from_raw_counts_in_model_axes():
    # the owner's held pose (recordings/corners-and-circles.dsr): sensor +Z = toward the TV = model -Z
    p = v3.build_payload(make_state(accel_raw=(0, 8192, 1310)))
    assert p["tilt"]["ay"] == pytest.approx(1.0)
    assert p["tilt"]["az"] == pytest.approx(-0.16, abs=1e-3)
    assert p["tilt"]["ax"] == 0.0


def test_tilt_uses_the_motion_calibration_when_given():
    ax = AxisCalibration(bias=100, numer=2 * 8192, denom=2 * 8192)  # just a bias
    cal = MotionCalibration(gyro=(ax, ax, ax), accel=(ax, ax, ax))
    p = v3.build_payload(make_state(accel_raw=(100, 8292, 100)), calibration=cal)
    assert p["tilt"] == {"ax": 0.0, "ay": 1.0, "az": -0.0}


def test_explicit_accel_wins_and_tilt_can_be_off():
    s = make_state(accel_raw=(8192, 0, 0))
    assert v3.build_payload(s, accel_g=(0.0, 0.5, 0.5))["tilt"] == {"ax": 0.0, "ay": 0.5, "az": -0.5}
    assert v3.build_payload(s, tilt=False)["tilt"] is None


def test_a_broken_calibration_falls_back_to_raw_counts():
    class Broken:
        def accel_g(self, raw):
            raise ZeroDivisionError

    assert v3.build_payload(make_state(accel_raw=(0, 4096, 0)), calibration=Broken())["tilt"]["ay"] == 0.5


# ------------------------------------------------------------------------------------------------ adapter
def test_adapter_sends_only_changes():
    a = v3.StateAdapter()
    s = make_state()
    assert a.feed(s) is not None
    assert a.feed(s) is None  # identical frame -> nothing to send
    assert a.feed(replace(s, l2=5)) is not None
    assert a.feed(replace(s, l2=5)) is None
    assert a.feed(replace(s, l2=5, buttons=Buttons(cross=True)))["buttons"]["cross"] is True


def test_adapter_analog_deadband_skips_jitter_but_not_creep_and_keeps_exact_values():
    a = v3.StateAdapter()
    s = make_state(left_x=127, left_y=134)
    assert a.feed(s) is not None
    assert a.feed(replace(s, left_x=128)) is None  # ±1 count of rest jitter: invisible, not sent
    assert a.feed(replace(s, left_x=126)) is None
    p = a.feed(replace(s, left_x=129))  # creeping: 2 counts from what was SENT -> goes through
    assert p is not None and p["left_x"] == 129
    # anything else that changes is sent at once, with the exact analog counts of that moment
    p = a.feed(replace(s, left_x=130, buttons=Buttons(l3=True)))
    assert p is not None and p["left_x"] == 130 and p["buttons"]["l3"]


def test_adapter_tilt_deadband_ignores_sensor_noise():
    a = v3.StateAdapter()
    s = make_state(accel_raw=(0, 8192, 0))
    first = a.feed(s)
    assert first is not None
    # ~4 mg of noise on a desk: below the deadband -> no new payload
    for dx in (20, -30, 33, -12):
        assert a.feed(replace(s, accel_raw=(dx, 8192 + dx, -dx))) is None
    # a real tilt (0.1 g) goes through
    moved = a.feed(replace(s, accel_raw=(820, 8150, 0)))
    assert moved is not None and moved["tilt"]["ax"] == pytest.approx(0.1, abs=1e-3)


def test_adapter_reset_and_theme():
    a = v3.StateAdapter(theme="light", tilt_enabled=False)
    p = a.feed(make_state())
    assert p["theme"] == "light" and p["tilt"] is None
    assert a.feed(make_state()) is None
    a.reset()
    assert a.feed(make_state()) is not None
    assert a.feed(None)["live"] is False


def test_adapter_cost_is_tiny():
    import time

    a = v3.StateAdapter()
    states = [make_state(left_x=i % 256, l2=(i * 7) % 256) for i in range(2000)]
    t0 = time.perf_counter()
    for s in states:
        a.feed(s, OutputState(lightbar=(1, 2, 3)))
    per = (time.perf_counter() - t0) / len(states)
    assert per < 0.5e-3  # 60 Hz needs < 16 ms; this is ~30 µs


# ------------------------------------------------------------------------------------------------ model contract
def test_every_motion_field_in_the_glb_exists_in_the_payload():
    """The viewer drives each node only from extras.motion; every field it names must be in the payload."""
    p = v3.build_payload(make_state())
    seen = set()
    for node in glb_json()["nodes"]:
        m = (node.get("extras") or {}).get("motion")
        if not m or m.get("type") == "root":
            continue
        for f in [m["field"]] if "field" in m else m["fields"]:
            seen.add(f)
            v = p
            for k in f.split("."):
                assert isinstance(v, dict) and k in v, f"{node['name']}: payload has no {f!r}"
                v = v[k]
    expected = {f"buttons.{b}" for b in ("cross", "circle", "square", "triangle", "dpad_up", "dpad_down", "dpad_left",
                                          "dpad_right", "l1", "r1", "l3", "r3", "create", "options", "ps",
                                          "touchpad", "mute")}  # fmt: skip
    expected |= {"l2", "r2", "left_x", "left_y", "right_x", "right_y"}
    expected |= {"l2_zone", "r2_zone"}  # model v2: trigger_l2_arm / trigger_r2_arm (adaptive-trigger motor arms)
    # newer models add the adaptive-trigger motor arms (trigger_l2_arm / trigger_r2_arm), driven by the zone readback
    names = {n.get("name") for n in glb_json()["nodes"]}
    expected |= {f"{t}_zone" for t in ("l2", "r2") if f"trigger_{t}_arm" in names}
    assert seen == expected  # every moving part is driven, nothing is left without a field


def test_light_nodes_and_touch_points_exist_in_the_glb():
    names = {n.get("name") for n in glb_json()["nodes"]}
    for n in ("lightbar_left", "lightbar_right", "mute_led", "touch_point_0", "touch_point_1", "actuator_left",
              "actuator_right", *(f"player_led_{i}" for i in range(5))):  # fmt: skip
        assert n in names


# ------------------------------------------------------------------------------------------------ assets
def test_viewer_assets_are_local_and_complete():
    html = (WEB / "viewer.html").read_text(encoding="utf-8")
    assert "https://" not in html and "http://" not in html  # offline: no CDN
    for rel in ("vendor/three/three.module.min.js", "vendor/three/addons/loaders/GLTFLoader.js",
                "vendor/three/addons/controls/OrbitControls.js", "vendor/three/addons/utils/BufferGeometryUtils.js",
                "vendor/three/LICENSE", "js/main.js", "js/rig.js", "js/lights.js", "js/stage.js",
                "js/camera.js", "js/triggers.js", "js/credit.js", "js/colourway.js", "js/ink.js",
                "colourways/white.json"):  # fmt: skip
        assert (WEB / rel).is_file(), rel
    assert "MIT" in (WEB / "vendor/three/LICENSE").read_text(encoding="utf-8")
    for js in (WEB / "js").glob("*.js"):
        text = js.read_text(encoding="utf-8")
        for url in view3d.MODEL_CREDIT_LINKS.values():  # the credit's links are text, never loaded
            text = text.replace(url, "")
        assert "https://" not in text and "http://" not in text, js.name


# ------------------------------------------------------------------------------------------------ credit
def test_model_credit_is_verbatim_from_credits_md():
    credits = CREDITS.read_text(encoding="utf-8")
    assert view3d.MODEL_CREDIT in credits
    assert view3d.MODEL_CREDIT_MODIFIED in credits
    for url in view3d.MODEL_CREDIT_LINKS.values():
        assert url in view3d.MODEL_CREDIT
    assert "AHarmlessPotato" in view3d.MODEL_CREDIT_SHORT and "CC BY 4.0" in view3d.MODEL_CREDIT_SHORT


def test_the_viewer_shows_the_same_credit():
    js = (WEB / "js/credit.js").read_text(encoding="utf-8")
    for url in view3d.MODEL_CREDIT_LINKS.values():
        assert url in js
    assert "AHarmlessPotato" in js and "CC BY 4.0" in js and "CC-BY-4.0" in js
    assert view3d.MODEL_CREDIT_MODIFIED in js
    assert 'id="credit"' in (WEB / "viewer.html").read_text(encoding="utf-8")
    assert "credit.js" in (WEB / "js/main.js").read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------------ demo simulation
def test_demo_simulates_the_trigger_readback_like_the_controller():
    pytest.importorskip("PySide6.QtWebEngineCore")
    from dualsense_health_dev.view3d import demo

    def payload(t):
        return v3.build_payload(*demo.simulate(t))

    # Weapon on R2 (29.6-33.6 s): 0 before the wall, 1 inside, 2 after the break, 0 again once released
    statuses = [payload(29.6 + k * 0.02)["r2_status"] for k in range(0, 200)]
    seq = [s for i, s in enumerate(statuses) if i == 0 or s != statuses[i - 1]]
    assert seq[:4] == [0, 1, 2, 0]
    assert all(payload(30.0 + k * 0.1)["r2_fx"]["mode"] == "weapon" for k in range(30))
    assert payload(30.8)["r2_effect"] == 2
    # the arm steps 9 -> start at ~12 ms per zone after the effect is set
    assert payload(26.0)["l2_zone"] == 9 and payload(26.03)["l2_zone"] == 7 and payload(26.3)["l2_zone"] == 3
    # unofficial modes (Galloping) report no status/effect; Vibration does
    p = payload(35.0)
    assert p["l2_fx"]["mode"] == "vibration" and p["l2_effect"] == 3 and p["l2_status"] == 1
    assert p["r2_fx"]["mode"] == "galloping" and p["r2_effect"] == 0
    # rumble ramps at the end of the loop, left first
    assert payload(37.8)["rumble"]["left"] > 150 and payload(37.8)["rumble"]["right"] == 0
    assert payload(39.2)["rumble"]["right"] > 120


def test_demo_trigger_poses_cover_every_mode():
    pytest.importorskip("PySide6.QtWebEngineCore")
    from dualsense_health_dev.view3d import demo

    modes = {m: demo.trigger_pose(m) for m in ("feedback", "weapon", "vibration", "machine")}
    assert modes["weapon"]["r2_status"] == 2 and modes["weapon"]["r2_fx"]["mode"] == "weapon"
    assert {modes[m]["l2_fx"]["mode"] for m in modes} == {"feedback", "weapon", "vibration", "machine"}
    assert modes["machine"]["r2_fx"]["mode"] == "bow"


def test_scheme_resolver_stays_inside_the_web_folder():
    pytest.importorskip("PySide6.QtWebEngineCore")
    from dualsense_health.ui.view3d import widget

    assert widget.resolve("/viewer.html") == WEB / "viewer.html"
    assert widget.resolve("/model/dualsense.glb") == GLB
    assert widget.resolve("/../state.py") is None
    assert widget.resolve("/js/../../widget.py") is None
    assert widget.resolve("/nope.js") is None


# ------------------------------------------------------------------------------------------------ session 8 (polish)
def _glb_nodes() -> dict:
    return {n.get("name"): n for n in glb_json()["nodes"]}


def test_v2_glow_meshes_carry_color0_and_render_additively():
    j, nodes = glb_json(), _glb_nodes()
    glows = j["nodes"][[n.get("name") for n in j["nodes"]].index("dualsense")]["extras"]["glow_nodes"]
    assert len(glows) == 8
    for g, light in glows.items():
        assert light in nodes and g in nodes
        prims = j["meshes"][nodes[g]["mesh"]]["primitives"]
        assert all("COLOR_0" in p["attributes"] and "TEXCOORD_0" in p["attributes"] for p in prims), g
    js = (WEB / "js/lights.js").read_text(encoding="utf-8")
    block = js[js.index("function glowMeshFor"):]
    block = block[: block.index("\n}\n")]
    for needle in ("blendSrc: THREE.OneFactor", "blendDst: THREE.OneFactor", "depthWrite: false", "depthTest: true",
                   "toneMapped: false", "geometry.attributes.color"):  # fmt: skip
        assert needle in block, needle
    assert "uColor * vI" in js  # live colour x COLOR_0
    assert "FADE_S = 0.15" in js  # colour changes ease over ~150 ms


def test_arms_step_through_zones_deg_and_start_hidden():
    nodes = _glb_nodes()
    for side in ("l2", "r2"):
        arm = nodes[f"trigger_{side}_arm"]["extras"]
        m = arm["motion"]
        assert arm["visible_default"] is False
        assert m["field"] == f"{side}_zone" and len(m["zones_deg"]) == 10 and m["ms_per_zone"] == 12
        assert m["zones_deg"][9] == 0.0 and m["zones_deg"][0] == pytest.approx(m["max_deg"])  # zone 9 = parked = rest
        z = nodes[f"trigger_{side}"]["extras"]["zones"]
        assert z["count"] == 10 and len(z["zone_deg"]) == 10 and len(z["band_edges_deg"]) == 11
    rig = (WEB / "js/rig.js").read_text(encoding="utf-8")
    assert "zones_deg" in rig and "ms_per_zone" in rig and "visible_default" in rig
    assert "zone_deg" in (WEB / "js/triggers.js").read_text(encoding="utf-8")


def test_contract_overrides_and_white_balance_flag_are_honoured():
    root = _glb_nodes()["dualsense"]["extras"]
    assert root["white_balanced"] is True
    for node, o in root["contract_overrides"].items():
        m = _glb_nodes()[node]["extras"]["motion"]
        if node in ("btn_l1", "btn_r1"):  # v9 (owner): a plain press button, no hinge tilt
            assert m["type"] == o["type"] == "translate" and "max_deg" not in m
            assert 1.0 <= m["mm"] == o["mm"] <= 1.5 and m["field"] == f"buttons.{node[4:]}"
            assert m["axis"][2] > 0.5 and m["axis"][1] < 0  # inward: back (+Z) and down into the body
            continue
        # v9c 23 (owner: more travel); v8: the real full pull 20.1 deg (trigger_video_result.md)
        want = 15 if node.startswith("stick") else 23
        assert m["max_deg"] == o["max_deg"] == want
    assert set(root["contract_overrides"]) >= {"btn_l1", "btn_r1", "trigger_l2", "trigger_r2"}
    assert "contract_overrides" in (WEB / "js/rig.js").read_text(encoding="utf-8")
    main = (WEB / "js/main.js").read_text(encoding="utf-8")
    assert "white_balanced === true" in main  # the viewer's white-balance hack only runs for older models


def _colourway_groups() -> dict[str, tuple[list[str], list[str]]]:
    import re

    js = (WEB / "js/colourway.js").read_text(encoding="utf-8")
    consts = {k: re.findall(r'"(\w+)"', v) for k, v in re.findall(r"^const (FACE|DPAD) = \[([^\]]*)\];", js, re.M)}
    block = js[js.index("export const GROUPS = {"): js.index("};", js.index("export const GROUPS = {"))]
    out = {}
    for name, nodes, mats in re.findall(r"^\s+(\w+): \[(\[[^\]]*\]|FACE|DPAD), \[([^\]]*)\]\]", block, re.M):
        out[name] = (consts.get(nodes) or re.findall(r'"(\w+)"', nodes), re.findall(r'"(\w+)"', mats))
    return out


def test_colourway_groups_exist_in_the_glb_and_white_restates_every_group():
    groups = _colourway_groups()
    assert len(groups) >= 15
    j = glb_json()
    node_names = {n.get("name") for n in j["nodes"]}
    mat_names = {m["name"] for m in j["materials"]}
    for g, (nodes, mats) in groups.items():
        assert nodes and set(nodes) <= node_names, g
        assert mats and set(mats) <= mat_names, g
    white = json.loads((WEB / "colourways/white.json").read_text(encoding="utf-8"))
    assert white["name"] == "white" and set(white["groups"]) == set(groups)
    for spec in white["groups"].values():
        assert {"color", "texture", "roughness", "clearcoat"} <= set(spec)
        assert spec["color"].startswith("#") and len(spec["color"]) == 7


def test_widget_lists_the_shipped_colourways():
    pytest.importorskip("PySide6.QtWebEngineCore")
    from dualsense_health.ui.view3d import widget

    assert widget.colourways()[0] == "white" and widget.DEFAULT_COLOURWAY == "white"  # §32.8: + the official ones
    assert widget.resolve("/colourways/white.json") == WEB / "colourways/white.json"
    assert widget._aa_param(True) == "1" and widget._aa_param("rt") == "rt"
    with pytest.raises(ValueError):
        widget._aa_param("msaa8")


def test_stress_scenarios_press_several_buttons_and_drive_every_effect():
    pytest.importorskip("PySide6.QtWebEngineCore")
    from dualsense_health_dev.view3d import demo

    chords = [demo.mash_buttons(k * 0.045) for k in range(200)]
    sizes = [sum(c[k] for k in demo.MASH_KEYS) for c in chords]
    assert min(sizes) >= 1 and max(sizes) >= 3 and sum(s >= 2 for s in sizes) > 150
    modes, rumble = set(), 0
    for k in range(60):
        p = v3.build_payload(*demo._stress_state(k * 0.1, mash=True, analog=True, lights=True, fx=True))
        modes |= {p["l2_fx"]["mode"], p["r2_fx"]["mode"]}
        rumble = max(rumble, p["rumble"]["left"], p["rumble"]["right"])
    assert {"feedback", "weapon", "vibration", "galloping", "machine", "bow"} <= modes
    assert rumble > 100
    lights = {tuple(v3.build_payload(*demo._stress_state(k / 60, lights=True))["lightbar"]) for k in range(30)}
    assert len(lights) > 20  # a new lightbar colour (nearly) every tick


# ------------------------------------------------------------------------------------------------ v4 owner feedback
def test_v4_trigger_travel_is_the_full_bottom_out_and_tables_match():
    """255 = the trigger's FIRST STOP (v8: 20 deg = the video-measured full pull; v7 23, was 36): motion, zone table
    and the arm's zone-0 contact share one travel."""
    nodes = _glb_nodes()
    assert nodes["dualsense"]["extras"]["model_version"] >= 4
    for side in ("l2", "r2"):
        t = nodes[f"trigger_{side}"]["extras"]
        assert t["motion"]["max_deg"] == 23.0 and t["motion"]["range"] == [0, 255]
        assert t["zones"]["zone_deg"][9] == pytest.approx(23.0)
        assert t["zones"]["deg_per_zone"] == pytest.approx(23.0 / 9, abs=1e-3)
        assert t["zones"]["band_edges_deg"][-1] == pytest.approx(23.0)
        arm = nodes[f"trigger_{side}_arm"]["extras"]
        assert arm["mechanism"]["tip_follow_err_mm"] < 0.6  # the lever still meets the trigger along the longer arc


def test_v4_lightbar_fades_out_after_the_top_corner():
    """The rear/top edge is dark: the fade starts top_dark_mm before the corner; the glow keeps no dark rows."""
    nodes = _glb_nodes()
    for side in ("left", "right"):
        fade = nodes[f"lightbar_{side}"]["extras"]["fade"]
        assert fade["top_dark_mm"] > fade["top_full_mm"] > 0
        u_dark = fade["u_corner"] - fade["top_dark_mm"] / 57.5
        assert 0.3 < u_dark < fade["u_corner"]  # the centre part of the top edge (u < u_dark) is unlit


def test_v4_viewer_quiet_triggers_glass_caps_mute_and_led_fades():
    trig = (WEB / "js/triggers.js").read_text(encoding="utf-8")
    # the hanging fan (v2/v3) and the open-air track are gone: a slim bar ON the paddle, a child of the trigger node
    assert "FAN_INNER" not in trig and "TRACK_IN_M" not in trig and "BAR_FROM" in trig
    assert "node.add(this.band)" in trig
    # the wall = one pulse when the trigger reaches the start zone; the drawn trigger is never stopped by an effect
    assert "uWall.value" in trig and "this.wall = 1" in trig
    assert "stop" not in trig.split("class TriggerSide")[1].split("update(dt")[0].lower()
    assert "this.band.visible = false" in trig  # nothing drawn until an effect is on
    main = (WEB / "js/main.js").read_text(encoding="utf-8")
    assert "glassifyModel(model)" in main and "const AMBIENT_FPS = 15;" in main
    assert "slowMotion" in main  # slow motion frames skip the settle-AA pass
    glass = (WEB / "js/glass.js").read_text(encoding="utf-8")
    assert "premultipliedAlpha = true" in glass and "clearcoatSpecularDirect" in glass
    lights = (WEB / "js/lights.js").read_text(encoding="utf-8")
    assert "LED_FADE_S = 0.22" in lights and "perceptual: true" in lights
    # v5 (owner, §32.9): the v4 mute boost + blooms are gone; every light's peak channel sits at ~1 (no white core)
    assert "MUTE_EMISSION_BOOST" not in lights and "MUTE_BLOOM" not in lights
    m = re.search(r"LIGHT_STRENGTH = \{ lightbar: ([\d.]+), led: ([\d.]+), mute: ([\d.]+) \}", lights)
    assert m and all(0.5 <= float(x) <= 1.5 for x in m.groups()), "lights must stay under the tone mapper's knee"
    g = re.search(r"GLOW_GAIN = \{ lightbar: ([\d.]+), led: ([\d.]+), mute: ([\d.]+) \}", lights)
    assert g and float(g.group(3)) <= 0.1 and float(g.group(1)) <= 0.5  # faint mute halo, soft lightbar spill
