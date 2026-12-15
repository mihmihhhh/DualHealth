"""Registered controllers (PROJECT_NOTES §23 onboarding): what the owner told us about each controller, keyed by its
MAC address. Everything is optional; nothing here is required to use the app. Stored next to the history, local only.
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass

from ..i18n import mark
from .jsonfile import read_dict, write_dict
from .paths import data_dir

MODEL_RE = re.compile(r"^CFI-[A-Z0-9]{3,8}$")
KNOWN_MODELS = {"CFI-ZCT1W": mark("DualSense (original)"), "CFI-ZCT2W": mark("DualSense (newer, longer battery)"),
                "CFI-ZCP1": mark("DualSense Edge")}  # shown through tr(KNOWN_MODELS[code])
HW_INFO_MODELS = {0x514: "CFI-ZCT1W"}  # firmware hw_info → model; one confirmed data point so far (owner's V1)


@dataclass
class Registration:
    model_code: str = ""  # as the owner typed it (normalised to upper case), or detected
    model_source: str = "unknown"  # user | detected | unknown
    detected_model: str = ""  # what the firmware suggested, kept even when the owner typed something else
    nickname: str = ""
    purchase: str = ""  # "YYYY-MM" (month precision is enough for a warranty)
    registered: float = 0.0
    skipped: bool = False  # the owner chose "Skip": don't ask again on connect


def _file():
    return data_dir() / "controllers.json"


def _load() -> dict:
    return read_dict(_file())  # a torn file is kept aside, so the next save can't wipe the other controllers


def get(mac: str) -> Registration | None:
    raw = _load().get(mac)
    if not isinstance(raw, dict):
        return None
    known = {k: v for k, v in raw.items() if k in Registration.__dataclass_fields__}
    try:
        return Registration(**known)
    except TypeError:
        return None


def save(mac: str, reg: Registration) -> None:
    data = _load()
    data[mac] = asdict(reg)
    write_dict(_file(), data)


def needs_asking(mac: str) -> bool:
    reg = get(mac)
    return reg is None or not (reg.registered or reg.skipped)


def detect_model(hw_info: int | None) -> str:
    return HW_INFO_MODELS.get(hw_info or -1, "")


def normalise_model(text: str) -> str:
    """' cfi zct1w ' → 'CFI-ZCT1W'; 'ZCT2W' → 'CFI-ZCT2W'. Anything else is kept as typed (upper case)."""
    t = re.sub(r"[\s_]+", "", text or "").upper()
    if t.startswith("CFI") and not t.startswith("CFI-"):
        t = "CFI-" + t[3:]
    elif t and not t.startswith("CFI-") and re.fullmatch(r"Z[A-Z0-9]{3,7}", t):
        t = "CFI-" + t
    return t


def model_looks_valid(code: str) -> bool:
    """Unknown codes are accepted as typed (§23); this only decides whether to show a gentle hint."""
    return bool(MODEL_RE.match(code))


def parse_purchase(text: str) -> str | None:
    """'03/2025', '3/25', '2025-03', 'March 2025' → '2025-03'. '' → ''. None when it can't be read."""
    t = (text or "").strip().lower()
    if not t:
        return ""
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    m = re.fullmatch(r"(\d{1,2})\s*[/.\-]\s*(\d{2}|\d{4})", t)
    if m:
        month, year = int(m.group(1)), int(m.group(2))
    elif m := re.fullmatch(r"(\d{4})\s*[/.\-]\s*(\d{1,2})", t):
        year, month = int(m.group(1)), int(m.group(2))
    elif m := re.fullmatch(r"([a-z]+)\.?\s+(\d{2}|\d{4})", t):
        if m.group(1)[:3] not in months:
            return None
        month, year = months.index(m.group(1)[:3]) + 1, int(m.group(2))
    else:
        return None
    if year < 100:
        year += 2000
    this_year = time.localtime().tm_year
    if not (1 <= month <= 12 and 2020 <= year <= this_year):  # the DualSense launched in 2020
        return None
    return f"{year:04d}-{month:02d}"


def display_name(mac: str, fallback: str = "DualSense") -> str:
    reg = get(mac)
    return reg.nickname if reg and reg.nickname else fallback
