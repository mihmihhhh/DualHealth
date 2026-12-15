"""Colourway presets (PROJECT_NOTES §32.8): every shipped preset validates against the 19 groups, the generator and the
files agree, the widget lists them in order, and the real colourway.js switches through all of them (run under node
with the vendored three.js) and comes back to the exact white look."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src/dualsense_health/ui/view3d/web"
CW = WEB / "colourways"
OFFICIAL = ("white", "midnight_black", "cosmic_red", "starlight_blue", "galactic_purple", "nova_pink",
            "sterling_silver", "volcanic_red", "cobalt_blue", "anniversary_30th")  # fmt: skip
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
UNIT_KEYS = ("roughness", "metalness", "clearcoat", "clearcoat_roughness", "opacity")
SPEC_KEYS = {"color", "texture", *UNIT_KEYS, "metal_map", "ink", "ink_by_node", "logo", "_target"}


def _groups() -> dict[str, tuple[list[str], list[str]]]:
    js = (WEB / "js/colourway.js").read_text(encoding="utf-8")
    consts = {k: re.findall(r'"(\w+)"', v) for k, v in re.findall(r"^const (FACE|DPAD) = \[([^\]]*)\];", js, re.M)}
    block = js[js.index("export const GROUPS = {"): js.index("};", js.index("export const GROUPS = {"))]
    return {name: (consts.get(nodes) or re.findall(r'"(\w+)"', nodes), re.findall(r'"(\w+)"', mats))
            for name, nodes, mats in re.findall(r"^\s+(\w+): \[(\[[^\]]*\]|FACE|DPAD), \[([^\]]*)\]\]", block, re.M)}


def _presets() -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(CW.glob("*.json"))}


def test_every_official_colourway_ships():
    assert set(OFFICIAL) <= set(_presets())


@pytest.mark.parametrize("name", OFFICIAL)
def test_preset_validates_against_the_19_groups(name):
    groups = _groups()
    assert len(groups) == 19
    p = _presets()[name]
    assert p["name"] == name and p["label"]
    assert set(p["groups"]) == set(groups), set(p["groups"]) ^ set(groups)
    assert p.get("symbol_tint") is None or HEX.match(p["symbol_tint"])
    for g, spec in p["groups"].items():
        assert set(spec) <= SPEC_KEYS, (g, set(spec) - SPEC_KEYS)
        assert HEX.match(spec["color"]), (g, spec["color"])
        tex = spec.get("texture", "model")
        assert tex in ("model", "none") or (tex.endswith(".png") and (CW / tex).is_file()), (g, tex)
        for k in UNIT_KEYS:
            assert spec.get(k) is None or 0 <= spec[k] <= 1, (g, k, spec[k])
        assert spec.get("metal_map", "model") in ("model", "none")
        if "ink" in spec or "ink_by_node" in spec:
            assert g in ("face_symbols", "dpad_symbols"), g  # ink lives on the printed symbol cores
            assert HEX.match(spec.get("ink", "#000000"))
            for node, c in spec.get("ink_by_node", {}).items():
                assert node in groups[g][0] and HEX.match(c), (g, node)
        if "logo" in spec:
            assert g == "small_buttons" and len(spec["logo"]) == 4 and all(HEX.match(c) for c in spec["logo"])
        if spec.get("metal_map") == "none":
            assert spec["metalness"] > 0  # dropping the map only makes sense for a metallic part


def test_white_is_still_the_model_and_metallics_are_metallic():
    ps = _presets()
    white = ps["white"]["groups"]
    assert all("ink" not in s and "logo" not in s and "metal_map" not in s for s in white.values())
    for name in ("sterling_silver", "volcanic_red", "cobalt_blue"):
        shell = ps[name]["groups"]["shell_front"]
        assert shell["metal_map"] == "none" and shell["metalness"] >= 0.5 and shell["clearcoat"] > 0
    anniv = ps["anniversary_30th"]["groups"]
    inks = anniv["face_symbols"]["ink_by_node"]
    assert set(inks) == {"btn_triangle", "btn_circle", "btn_cross", "btn_square"} and len(set(inks.values())) == 4
    assert len(set(anniv["small_buttons"]["logo"])) == 4


def test_generator_and_preset_files_agree():
    spec = importlib.util.spec_from_file_location("build_colourways", ROOT / "tools/build_colourways.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    white = json.loads((CW / "white.json").read_text(encoding="utf-8"))
    for name, s in mod.PRESETS.items():
        assert json.loads((CW / f"{name}.json").read_text(encoding="utf-8")) == mod.build(name, s, white), name
    assert tuple(mod.ORDER) == OFFICIAL
    # factor maths: a target equal to the albedo is a white factor; a factor never exceeds 1
    assert mod.factor("#E7E7E7", 231) == "#FFFFFF"
    assert mod.factor("#FFFFFF", 203) == "#FFFFFF"


def test_widget_lists_the_colourways_white_first_in_release_order():
    pytest.importorskip("PySide6.QtWebEngineCore")
    from dualsense_health.ui.view3d import widget

    assert tuple(widget.colourways()) == OFFICIAL == widget.COLOURWAY_ORDER
    assert widget.DEFAULT_COLOURWAY == "white"
    for n in OFFICIAL:
        assert widget.resolve(f"/colourways/{n}.json") == CW / f"{n}.json"


def test_demo_cycles_colourways():
    pytest.importorskip("PySide6.QtWebEngineCore")
    src = (ROOT / "src/dualsense_health_dev/view3d/demo.py").read_text(encoding="utf-8")
    assert '"--cycle-colourways"' in src and '"--colourway-shots"' in src and 'k == "w"' in src


@pytest.fixture(scope="module")
def switch_report(tmp_path_factory) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    tmp = tmp_path_factory.mktemp("cw")
    (tmp / "js").mkdir()
    for f in ("colourway.js", "glass.js", "ink.js"):
        shutil.copy(WEB / "js" / f, tmp / "js" / f)
    three = tmp / "node_modules/three"
    three.mkdir(parents=True)
    shutil.copy(WEB / "vendor/three/three.module.min.js", three / "three.module.min.js")
    (three / "package.json").write_text(json.dumps({"name": "three", "type": "module", "main": "three.module.min.js"}))
    shutil.copy(ROOT / "tests/js/colourway_switch.mjs", tmp / "run.mjs")
    r = subprocess.run([node, str(tmp / "run.mjs"), str(CW)], capture_output=True, text=True, timeout=120, cwd=tmp)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def test_colourway_js_switches_through_every_preset(switch_report):
    rep = switch_report
    assert not rep["errors"], rep["errors"]
    assert all(n > 0 for n in rep["groups"].values()), rep["groups"]  # every group found its meshes
    assert rep["logo"] is True  # the PS logo's three pieces were found
    assert set(OFFICIAL) <= set(rep["presets"])
    for s in rep["switches"]:
        assert s["ok"] and s["current"] == s["to"], s
        assert s["shellColorOk"], s
        assert s["easeFrames"] <= 20  # eased over ~0.25 s at 60 fps, then still
    by = {s["to"]: s for s in rep["switches"]}
    assert by["white"]["triangleInkOn"] == 0 and by["white"]["shellMetalMap"] and by["white"]["psLogoOn"] == 0
    assert by["midnight_black"]["triangleInkOn"] == 1
    assert by["anniversary_30th"]["triangleInk"].upper() == "#35D29E" and by["anniversary_30th"]["psLogoOn"] == 1
    for n in ("sterling_silver", "volcanic_red", "cobalt_blue"):
        assert not by[n]["shellMetalMap"] and by[n]["shellMetalness"] >= 0.5 and by[n]["shellCoat"] > 0.3, by[n]


def test_white_round_trip_is_exact_and_variants_are_reused(switch_report):
    rep = switch_report
    w = rep["whiteRestored"]
    assert w["same"] == w["total"] and not w["diff"], w["diff"]
    assert rep["secondRoundCompiled"] == 0
    assert rep["interrupted"] == [False, True, "white"]
    assert rep["easeS"] == 0.25


def test_create_options_follow_the_shell():
    """v8 (PROJECT_NOTES §32.13): Create/Options take the shell plate's colour on every official colourway
    (playstation.com product photos, docs/3d/COLOURWAYS.md): white on White, black on Midnight Black, ..."""
    groups = _groups()
    assert groups["create_options"][0] == ["btn_create", "btn_options"]
    assert groups["small_buttons"][0] == ["btn_ps"]
    for name, p in _presets().items():
        g = p["groups"]
        if name == "white":
            assert g["create_options"]["color"] == "#FFFFFF" and g["create_options"]["texture"] == "model"
            continue
        assert g["create_options"]["_target"] == g["shell_front"]["_target"], name
        if g["shell_front"].get("metal_map") == "none":  # the Deep Earth metallics: same paint as the shell
            assert g["create_options"]["metalness"] == g["shell_front"]["metalness"], name
