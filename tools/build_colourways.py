"""Write the official DualSense colourway presets (web/colourways/*.json) from target colours (PROJECT_NOTES §32.8).

A preset's `color` MULTIPLIES the model's albedo texture on textured groups, so a target "the shell should look
#A8142A" becomes factor = target / albedo (linear light). The white parts of the atlases are sRGB 231 (1011 shell /
touchpad, 1002 back shell) and 203 (1001 triggers / bumpers); a factor can't exceed 1, so a target lighter than the
albedo clamps (only the pastel triggers come near it). Symbol cores in ink mode and `texture: "none"` groups take the
target as is. Sources and the part-by-part reasoning: docs/3d/COLOURWAYS.md.

    uv run python tools/build_colourways.py          # rewrites every preset except white.json
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "src/dualsense_health/ui/view3d/web/colourways"
ALBEDO = {"1011": 231, "1002": 231, "1001": 203}  # sRGB of the white areas each atlas holds
GROUP_ATLAS = {"shell_front": "1011", "touchpad": "1011", "face_buttons": "1011", "dpad": "1011", "create_options": "1011",
               "shell_back": "1002", "triggers": "1001", "bumpers": "1001", "mute_button": "1011"}  # fmt: skip
ORDER = ["white", "midnight_black", "cosmic_red", "starlight_blue", "galactic_purple", "nova_pink", "sterling_silver",
         "volcanic_red", "cobalt_blue", "anniversary_30th"]  # fmt: skip


def lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(c: float) -> float:
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def factor(target: str, albedo: int) -> str:
    """The colour factor that makes an sRGB-`albedo` texel read as `target`."""
    t = [int(target[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    a = lin(albedo / 255)
    return "#" + "".join(f"{round(srgb(min(1.0, lin(c) / a)) * 255):02X}" for c in t)


# PlayStation 30th Anniversary tones (round 2; see the "anniversary_30th" preset)
SHELL_30, PAD_30, CORE_30, STICK_30, BUMPER_30, BTN_30, MUTE_30 = "#A3AAB4", "#9FA6B0", "#76808B", "#484E52", "#4A4F54", "#2B2E31", "#40454A"

# Shared looks -------------------------------------------------------------------------------------------------------
BLACK = "#1B1C20"  # the colour parts' black (shells/touchpads/triggers on the dark colourways)
SMOKE_CAP = {"color": "#2C2E35", "opacity": 0.14}  # clear caps over a dark button: a smoked veil, highlights unchanged
CLEAR_CAP: dict = {}  # as modelled (#F7F8FA, 10 %)


def dark_buttons(ink: str = "#B4B8C1", body: str = "#1E1F24") -> dict:
    """Black face buttons + D-pad with light-grey printed symbols (the dark colourways)."""
    return {
        "face_buttons": {"target": body},
        "face_symbols": {"color": body, "ink": ink, "roughness": 0.38},
        "face_caps": SMOKE_CAP,
        "dpad": {"target": body},
        "dpad_symbols": {"color": body, "ink": ink, "roughness": 0.38},
        "dpad_caps": SMOKE_CAP,
    }


def colour_buttons(body: str, ink: str) -> dict:
    """v8 (§32.13): face buttons + D-pad in the shell's colour with a lighter (dark shells) or darker (pastels) printed
    symbol, under the clear cap: what the playstation.com product photos show on every coloured colourway
    (docs/3d/COLOURWAYS.md). The ink tones are read off lit studio photos: approximate."""
    return {
        "face_buttons": {"target": body},
        "face_symbols": {"color": body, "ink": ink, "roughness": 0.38},
        "face_caps": CLEAR_CAP,
        "dpad": {"target": body},
        "dpad_symbols": {"color": body, "ink": ink, "roughness": 0.38},
        "dpad_caps": CLEAR_CAP,
    }


def metal(target: str, metalness: float = 0.7, rough: float = 0.9, coat: float = 0.6) -> dict:
    """A metallic paint: metalness map dropped (the model's maps hold metalness 0), roughness factor x the model's
    roughness map (~0.4 on the shell: ~0.36 effective, a satin metal that still shows its colour on a dark stage),
    clear coat on top."""
    return {"target": target, "metal_map": "none", "metalness": metalness, "roughness": rough, "clearcoat": coat,
            "clearcoat_roughness": 0.08}


# ruff: noqa: E501  (the preset table reads best one part per line)
PRESETS: dict[str, dict] = {  # fmt: skip
    "midnight_black": {
        "label": "Midnight Black",
        "groups": {
            "shell_front": {"target": "#17181C"}, "shell_back": {"target": "#17181C"}, "touchpad": {"target": "#1A1B1F"},
            "triggers": {"target": "#1E1F23"}, "bumpers": {"target": "#1E1F23"},
            "create_options": {"target": "#17181C"},  # v8: black like the shell (playstation.com photos P3/P4)
            **dark_buttons(),
        },
    },
    "cosmic_red": {
        "label": "Cosmic Red",
        "groups": {
            # v8: touchpad, Create/Options and the face buttons are red too (playstation.com photos P2/P5)
            "shell_front": {"target": "#A8142A"}, "shell_back": {"target": "#A8142A"}, "touchpad": {"target": "#A8142A"},
            "create_options": {"target": "#A8142A"},
            "triggers": {"target": BLACK}, "bumpers": {"target": BLACK}, **colour_buttons("#A8142A", "#F0A6BC"),
        },
    },
    "starlight_blue": {
        "label": "Starlight Blue",
        "groups": {
            "shell_front": {"target": "#6E9FD8"}, "shell_back": {"target": "#6E9FD8"}, "touchpad": {"target": "#79A8DD"},
            "triggers": {"target": "#6E9FD8"}, "bumpers": {"target": "#6E9FD8"},
            "create_options": {"target": "#6E9FD8"},  # v8: shell colour (playstation.com photo P6)
            **colour_buttons("#6E9FD8", "#3F6E95"),
        },
    },
    "galactic_purple": {
        "label": "Galactic Purple",
        "groups": {
            # v8: touchpad, Create/Options and the face buttons are purple (playstation.com photo P7)
            "shell_front": {"target": "#4A2A86"}, "shell_back": {"target": "#4A2A86"}, "touchpad": {"target": "#4A2A86"},
            "create_options": {"target": "#4A2A86"},
            "triggers": {"target": BLACK}, "bumpers": {"target": BLACK}, **colour_buttons("#4A2A86", "#B9A8E6"),
        },
    },
    "nova_pink": {
        "label": "Nova Pink",
        "groups": {
            "shell_front": {"target": "#EFA3C2"}, "shell_back": {"target": "#EFA3C2"}, "touchpad": {"target": "#F1ABC7"},
            "triggers": {"target": "#EFA3C2"}, "bumpers": {"target": "#EFA3C2"},
            "create_options": {"target": "#EFA3C2"},  # v8: shell colour (playstation.com photo P8)
            **colour_buttons("#EFA3C2", "#9A3E67"),
        },
    },
    "sterling_silver": {
        "label": "Sterling Silver (Deep Earth)",
        "groups": {
            "shell_front": metal("#C9CED6", 0.6, 1.0), "shell_back": metal("#C9CED6", 0.6, 1.0), "touchpad": metal("#CDD2DA", 0.6, 1.0),
            "triggers": metal("#C0C6CF", 0.6, 1.0), "bumpers": metal("#C0C6CF", 0.6, 1.0),
            "create_options": metal("#C9CED6", 0.6, 1.0),  # v8: shell colour (playstation.com photo P9)
            **colour_buttons("#B8BEC8", "#F2F4F8"),
        },
    },
    "volcanic_red": {
        "label": "Volcanic Red (Deep Earth)",
        "groups": {
            "shell_front": metal("#9A1A1F"), "shell_back": metal("#9A1A1F"), "touchpad": metal("#9A1A1F"),
            "create_options": metal("#9A1A1F"),  # v8: shell colour, face buttons red (playstation.com photo P10)
            "triggers": {"target": BLACK}, "bumpers": {"target": BLACK}, **colour_buttons("#9A1A1F", "#F2C3C8"),
        },
    },
    "cobalt_blue": {
        "label": "Cobalt Blue (Deep Earth)",
        "groups": {
            "shell_front": metal("#2A3590"), "shell_back": metal("#2A3590"), "touchpad": metal("#2A3590"),
            "create_options": metal("#2A3590"),  # v8: shell colour, face buttons blue (playstation.com photo P11)
            "triggers": {"target": BLACK}, "bumpers": {"target": BLACK}, **colour_buttons("#2A3590", "#D6DEF7"),
        },
    },
    "anniversary_30th": {
        "label": "PlayStation 30th Anniversary",
        "groups": {
            # Round 2 (owner's reference photos of the real controller, studio white background): one cool PS1 grey family.
            # Wings, back, touchpad and Create/Options are the SAME light cool grey (the touchpad is not dark); the core between the grips
            # is a darker slate; sticks and L1/R1 are charcoal; the face buttons are dark charcoal caps with coloured printed symbols,
            # the D-pad a dark pad with LIGHT arrows; the mute button is dark. Photo tones (lit, so relative; wings ~#8E959F, touchpad
            # ~#9BA2AA, core ~#4C5258..#5C646C, sticks ~#3B4043, bumpers ~#43474B) are the render targets: these flat albedos are the
            # photo tones scaled by the studio light's response, tuned by rendering both viewers against the photo.
            "shell_front": {"target": SHELL_30}, "shell_back": {"target": SHELL_30}, "touchpad": {"target": PAD_30},
            "create_options": {"target": SHELL_30},
            "core": {"color": CORE_30, "texture": "none"},
            # v7 (§32.12): the unlit diffuser takes the slot's tone: here the flat core
            "lightbar_diffuser": {"color": CORE_30},
            "core_wells": {"color": "#2A2E32"},
            "sticks": {"color": STICK_30, "texture": "none"},
            "triggers": {"target": BUMPER_30}, "bumpers": {"target": BUMPER_30},
            "mute_button": {"target": MUTE_30},
            **dark_buttons(ink="#C9CDD2", body=BTN_30),
            # the printed face symbols keep their PS1 colours (triangle green, circle red, cross blue, square pink)
            "face_symbols": {"color": BTN_30, "ink": "#D0D2D6", "roughness": 0.38,
                             "ink_by_node": {"btn_triangle": "#35D29E", "btn_circle": "#FF3D4C",
                                             "btn_cross": "#3F7BFF", "btn_square": "#FF9BD8"}},   # cross: the photo's deeper blue (the pale #7FA0FF washed out to silver under the cap highlight)
            # the PS1 logo: red P; the S yellow (left half) -> green -> blue (right half, inner / outer)
            "small_buttons": {"logo": ["#E5202E", "#F5B800", "#14A55A", "#1E6FD0"]},
        },
    },
}


def build(name: str, spec: dict, white: dict) -> dict:
    out = {"name": name, "label": spec["label"], "_doc": white["_doc"], "symbol_tint": None, "groups": {}}
    for g, base in white["groups"].items():
        over = spec["groups"].get(g)
        v = copy.deepcopy(base)
        if over:
            over = dict(over)
            if "target" in over:
                t = over.pop("target")
                v["color"] = factor(t, ALBEDO[GROUP_ATLAS[g]]) if v.get("texture") == "model" else t
                v["_target"] = t
            v.update(over)
        out["groups"][g] = v
    return out


def main() -> None:
    white = json.loads((DIR / "white.json").read_text())
    for name, spec in PRESETS.items():
        (DIR / f"{name}.json").write_text(json.dumps(build(name, spec, white), indent=1) + "\n")
        print("wrote", name)


if __name__ == "__main__":
    main()
