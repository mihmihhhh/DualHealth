"""Studio light (PROJECT_NOTES §32.9): the Python API (presets, validation, normalising), the widget command, the
Python/JS preset parity, the demo flags, and the REAL web/js/studio.js run under node with a stub renderer
(tests/js/studio_light.mjs): presets land, values ease and come to rest with no further env bake, shortest way
round, clamps, intensity 0 keeps the lights in the scene (no recompiles), the orb fades."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from dualsense_health.ui.view3d.state import (
    DEFAULT_STUDIO_LIGHT,
    STUDIO_LIGHT_PRESETS,
    studio_light_settings,
)

ROOT = Path(__file__).resolve().parents[1]
VIEW3D = ROOT / "src/dualsense_health/ui/view3d"
WEB = VIEW3D / "web"
STUDIO_JS = WEB / "js/studio.js"


def _js_presets() -> dict[str, dict[str, float]]:
    src = STUDIO_JS.read_text(encoding="utf-8")
    block = src.split("export const STUDIO_PRESETS = {", 1)[1].split("\n};", 1)[0]
    out = {}
    for name, body in re.findall(r"^\s+(\w+):\s*\{([^}]*)\}", block, re.M):
        out[name] = {k: float(v) for k, v in re.findall(r"(\w+):\s*(-?[\d.]+)", body)}
    return out


def test_presets_match_the_viewer():
    js = _js_presets()
    assert set(js) == set(STUDIO_LIGHT_PRESETS) == {"studio", "dramatic", "soft", "top", "low"}
    for name, p in STUDIO_LIGHT_PRESETS.items():
        for k, v in p.items():
            assert js[name][k] == pytest.approx(v), (name, k)
    assert DEFAULT_STUDIO_LIGHT == "studio"
    assert "export const DEFAULT_STUDIO = \"studio\"" in STUDIO_JS.read_text(encoding="utf-8")


def test_settings_default_and_preset_values():
    s = studio_light_settings()
    assert s == {"preset": "studio", **STUDIO_LIGHT_PRESETS["studio"]}
    d = studio_light_settings(preset="dramatic", intensity=0.5)
    assert d["preset"] == "dramatic" and d["intensity"] == 0.5
    assert d["azimuth"] == STUDIO_LIGHT_PRESETS["dramatic"]["azimuth"]
    json.dumps(d)  # what the app stores


@pytest.mark.parametrize(("kw", "key", "want"), [
    ({"azimuth": 190}, "azimuth", -170.0),
    ({"azimuth": -180}, "azimuth", -180.0),
    ({"azimuth": 540}, "azimuth", -180.0),
    ({"azimuth": 12.34}, "azimuth", 12.3),
    ({"elevation": 0}, "elevation", 5.0),
    ({"elevation": 120}, "elevation", 90.0),
    ({"intensity": -1}, "intensity", 0.0),
    ({"intensity": 5}, "intensity", 2.0),
    ({"warmth": 3}, "warmth", 1.0),
    ({"warmth": -3}, "warmth", -1.0),
])
def test_settings_wrap_and_clamp(kw, key, want):
    assert studio_light_settings(**kw)[key] == pytest.approx(want)


@pytest.mark.parametrize("kw", [{"preset": "disco"}, {"azimuth": float("nan")}, {"elevation": "high"},
                                {"intensity": True}, {"warmth": float("inf")}])
def test_settings_reject_bad_values(kw):
    with pytest.raises(ValueError):
        studio_light_settings(**kw)


def test_widget_sends_and_remembers_the_studio_light():
    pytest.importorskip("PySide6.QtWebEngineCore")
    from dualsense_health.ui.view3d import widget

    sent: list[tuple[str, dict]] = []

    class Fake:
        _studio = studio_light_settings()
        _settings: dict = {}

        def _cmd(self, cmd, remember=True, **kw):
            sent.append((cmd, kw))
            if remember:
                self._settings[cmd] = kw

    f = Fake()
    s = widget.DualSenseView3D.set_studio_light(f, preset="soft")
    assert s["preset"] == "soft" and sent[-1][0] == "studioLight" and sent[-1][1]["elevation"] == 62.0
    # explicit values keep the current preset and the other values
    s = widget.DualSenseView3D.set_studio_light(f, azimuth=-45)
    assert s["preset"] == "soft" and s["azimuth"] == -45.0 and s["elevation"] == 62.0
    assert f._settings["studioLight"]["azimuth"] == -45.0  # replayed after a page reload
    assert widget.DualSenseView3D.studio_light(f) == f._studio
    with pytest.raises(ValueError):
        widget.DualSenseView3D.set_studio_light(f, preset="disco")
    src = (VIEW3D / "widget.py").read_text(encoding="utf-8")
    assert 'kind == "studioLight"' in src and "studioLightChanged" in src


def test_demo_has_the_studio_light_key_and_flags():
    src = (VIEW3D.parents[2] / "dualsense_health_dev/view3d/demo.py").read_text(encoding="utf-8")
    assert 'k == "l"' in src and '"--studio-light"' in src and '"--cycle-lights"' in src and '"--lights-shots"' in src


def test_main_wires_the_drag_and_the_command():
    src = (WEB / "js/main.js").read_text(encoding="utf-8")
    assert 'case "studioLight"' in src and "studio.update(dt)" in src
    assert "e.altKey" in src and "capture: true" in src  # Option/Alt-drag, ahead of OrbitControls
    assert "buildEnvironment(" not in src  # the env is the studio's now (baked on change only)


@pytest.fixture(scope="module")
def studio_report(tmp_path_factory) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    tmp = tmp_path_factory.mktemp("studio")
    (tmp / "js").mkdir()
    for f in ("studio.js", "lights.js"):
        shutil.copy(WEB / "js" / f, tmp / "js" / f)
    three = tmp / "node_modules/three"
    three.mkdir(parents=True)
    shutil.copy(WEB / "vendor/three/three.module.min.js", three / "three.module.min.js")
    (three / "package.json").write_text(json.dumps({"name": "three", "type": "module", "main": "three.module.min.js"}))
    shutil.copy(ROOT / "tests/js/studio_light.mjs", tmp / "run.mjs")
    r = subprocess.run([node, str(tmp / "run.mjs")], capture_output=True, text=True, timeout=120, cwd=tmp)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def test_js_presets_land_and_aim_the_key(studio_report):
    rep = studio_report
    for name, p in STUDIO_LIGHT_PRESETS.items():
        got = rep[name]["value"]
        assert got["preset"] == name
        for k, v in p.items():
            assert got[k] == pytest.approx(v, abs=0.05), (name, k)
        assert rep[name]["keyDir"] == pytest.approx(rep[name]["expectDir"], abs=1e-3)
        assert rep[name]["keyIntensity"] > 0 and rep[name]["rimIntensity"] > 0 and rep[name]["keyPanelVisible"]
        assert 0 < rep["steps"][name] < 400  # eases (not a snap), then rests


def test_js_rest_costs_nothing(studio_report):
    assert studio_report["restUpdate"] is False and studio_report["restBakes"] == 0


def test_js_clamps_wraps_and_takes_the_short_way(studio_report):
    rep = studio_report
    c = rep["clamped"]
    assert (c["azimuth"], c["elevation"], c["intensity"], c["warmth"]) == (-90, 90, 2, -1)
    w = rep["wrap"]  # 170 -> -170 through 180, never back through 0
    assert w["maxAz"] - w["minAz"] <= 20.1 and w["final"] == pytest.approx(-170, abs=0.1)
    assert rep["dragVsPreset"]["drag"] > rep["dragVsPreset"]["preset"] > 0
    assert rep["normalise"] == {"azimuth": 170, "elevation": 5, "intensity": 0, "warmth": 0.5}


def test_js_off_keeps_the_lights_and_rejects_unknown_presets(studio_report):
    rep = studio_report
    assert rep["off"] == {"key": 0, "panel": False, "inScene": True}
    assert rep["lightsInScene"] == 2
    assert rep["unknownPreset"] == "threw"


def test_js_orb_fades_in_and_out(studio_report):
    rep = studio_report
    assert rep["orbVisible"] and rep["orbHidden"]
    assert 3 < rep["orbIn"] < 30 and 10 < rep["orbOut"] < 60
