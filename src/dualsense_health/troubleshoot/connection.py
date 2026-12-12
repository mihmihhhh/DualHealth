"""'My controller won't connect' diagnosis: a list of checks with plain-language results and advice."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass

import hid

from ..device import DeviceError, DualSense, discover
from ..protocol.constants import SONY_VID, SUPPORTED_PIDS, Transport
from .conflicts import running_conflicts


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    status: str  # good | watch | bad | info
    detail: str


def pairing_steps() -> str:
    where = ("System Settings → Bluetooth" if sys.platform == "darwin"
             else "Settings → Bluetooth & devices → Add device → Bluetooth")
    return ("To pair over Bluetooth: turn the controller off (hold PS for 10 s), then hold PS + Create together until "
            f"the lightbar flashes quickly. Then open {where} and pick 'DualSense Wireless Controller'.")


def reset_steps() -> str:
    return ("Hard reset: with the controller off, push a pin into the small hole on the back (next to the SONY logo) "
            "for 5 seconds. Then reconnect with the USB cable and press PS.")


@dataclass(frozen=True, slots=True)
class LiveInfo:
    """What the app already knows when it holds the controller open (avoids a second reader)."""

    rate_hz: float
    last: object | None  # ControllerState
    firmware: object  # FirmwareInfo


def diagnose(live: LiveInfo | None = None, sample_seconds: float = 1.0) -> list[Check]:
    """Run all connection checks. Pass `live` when the app already has the controller open."""
    checks: list[Check] = []
    sony = [d for d in hid.enumerate(SONY_VID)]
    pads = [d for d in sony if d["product_id"] in SUPPORTED_PIDS]
    found = discover()

    if not pads:
        detail = ("No DualSense is visible to the computer. Check: 1) the cable carries data, since many phone "
                  "cables only charge (try another cable); 2) a different USB port, directly on the computer, not "
                  "a hub; 3) the controller is on (press PS). For Bluetooth: " + pairing_steps())
        if sony:
            detail = "A Sony device is connected, but it isn't a DualSense this app supports. " + detail
        checks.append(Check("Controller detected", "bad", detail))
    else:
        t = "Bluetooth" if found and found[0].transport is Transport.BLUETOOTH else "USB"
        checks.append(Check("Controller detected", "good", f"{SUPPORTED_PIDS[pads[0]['product_id']]} found over {t}."))

    conflicts = running_conflicts()
    if conflicts:
        names = ", ".join(a.name for a in conflicts)
        checks.append(Check("Other controller apps", "info",
                            f"Running: {names}. That's fine; we work alongside them. "
                            + " ".join(a.advice for a in conflicts)))
    else:
        checks.append(Check("Other controller apps", "good", "None running that could block the controller."))

    if not found:
        return checks

    ds = None
    if live is None:
        try:
            ds = DualSense(found[0])
        except DeviceError as exc:
            hint = " ".join(a.advice for a in conflicts) or "Close other controller apps or browser tabs using it."
            checks.append(Check("Can open the controller", "bad", f"{exc} {hint}"))
            return checks
    checks.append(Check("Can open the controller", "good", "This app can read the controller."))

    try:
        if live is not None:
            rate, last, fw = live.rate_hz, live.last, live.firmware
            count = 1 if last is not None else 0
        else:
            count, start, last = 0, time.monotonic(), None
            while time.monotonic() - start < sample_seconds:
                s = ds.read_state(200)
                if s is not None:
                    count += 1
                    last = s
            rate = count / sample_seconds
            fw = ds.firmware()
        if count == 0:
            checks.append(Check("Data arriving", "bad",
                                "The controller is connected but sends nothing. Restart it (button below), then "
                                "reconnect. If that fails: " + reset_steps()))
        elif rate < 100:
            checks.append(Check("Data arriving", "watch",
                                f"Only ~{rate:.0f} updates/s (normal ≈ 250). Over Bluetooth, move closer to the "
                                "computer and away from Wi-Fi routers or USB 3 hubs."))
        else:
            checks.append(Check("Data arriving", "good", f"~{rate:.0f} updates per second, as expected."))
        if last is not None:
            if last.charging.is_error:
                checks.append(Check("Charging", "bad",
                                    f"The controller reports a charging error ({last.charging.name.lower()}). "
                                    "Try another cable and port; if it persists the battery may be failing."))
            year = fw.build_date.strip()[-4:]
            if year in ("2020", "2021"):
                checks.append(Check("Firmware", "watch",
                                    f"Firmware is from {year}. Update it with Sony's PlayStation Accessories app "
                                    "(Windows) or by connecting the controller to a PS5."))
            else:
                checks.append(Check("Firmware", "good", f"Firmware {fw.fw_version_str} ({fw.build_date.strip()})."))
    finally:
        if ds is not None:
            ds._dev.close()  # don't reset outputs: this was only a check
    return checks
