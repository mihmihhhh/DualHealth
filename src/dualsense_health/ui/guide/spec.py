"""Where the guide's screenshots and their annotation spec live, and how they are read.

    ui/assets/guide/<edition>/<theme>/<shot>.webp   the real page: 1280 x 820 from the simulator, saved ~960 px wide
    ui/assets/guide/<edition>/spec.json             the annotations, as relative coordinates per shot
                                                    (tools/guide_shots.py writes it from the real widgets)

The pictures carry no drawing at all. The circles, arrows and numbers are painted at run time (art.paint_marks), in
the app's own colours for the theme showing, so they stay sharp at any size and one spec serves both themes.

A shot's entry in spec.json is {"image": "<name>"?, "marks": [...]} ("image" lets two topics share one picture):
    {"kind": "ring", "n": 1, "rect": [x, y, w, h]}
        a rounded ring round something to click; its number sits on the ring's upper corner unless "badge": [x, y]
    {"kind": "arrow", "from": [x, y], "to": [x, y], "bend": 0.25}
        a curved arrow (bend: its sideways pull, as a share of its length)
    {"kind": "badge", "n": 2, "at": [x, y]}
        a number on its own
All coordinates are shares (0..1) of the picture's width and height, as the picture was taken (left to right).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ... import edition

ROOT = Path(__file__).resolve().parent.parent / "assets" / "guide"
SHOT_W = 960  # the stored width in px (the window is 1280 x 820 when shot)
EXT = ".webp"


def edition_dir(ed: str | None = None) -> Path:
    return ROOT / (ed or edition.name())


def image_path(shot: str, theme_mode: str, ed: str | None = None) -> Path:
    return edition_dir(ed) / theme_mode / f"{shot}{EXT}"


@lru_cache(maxsize=4)
def _spec(ed: str) -> dict:
    try:
        return json.loads((edition_dir(ed) / "spec.json").read_text(encoding="utf-8")).get("shots", {})
    except (OSError, ValueError):
        return {}


def load(ed: str | None = None) -> dict:
    return _spec(ed or edition.name())


def reload() -> None:
    _spec.cache_clear()


def entry(shot: str, ed: str | None = None) -> dict:
    return load(ed).get(shot, {})


def marks(shot: str, ed: str | None = None) -> list[dict]:
    return list(entry(shot, ed).get("marks", []))


def image_name(shot: str, ed: str | None = None) -> str:
    """The picture a shot is drawn on: its own name, unless the spec says it shares another's."""
    return entry(shot, ed).get("image", shot)


def points(mark: dict) -> list[tuple[float, float]]:
    """Every coordinate a mark uses, as (x, y) shares: what must lie inside the picture."""
    kind = mark.get("kind")
    if kind == "ring":
        x, y, w, h = mark["rect"]
        pts = [(x, y), (x + w, y + h)]
        if "badge" in mark:
            pts.append(tuple(mark["badge"]))
        return pts
    if kind == "arrow":
        return [tuple(mark["from"]), tuple(mark["to"])]
    if kind == "badge":
        return [tuple(mark["at"])]
    return []
