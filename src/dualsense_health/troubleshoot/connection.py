"""'My controller won't connect' diagnosis: a list of checks with plain-language results and advice."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass

import hid

from ..device import DeviceError, DualSense, discover
from ..protocol.constants import OTHER_SONY_PADS, SONY_VID, SUPPORTED_PIDS, Transport
from .conflicts import running_conflicts


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    status: str  # good | watch | bad | info
    detail: str


def pairing_steps() -> str:
    if sys.platform == "darwin":
        where = "System Settings → Bluetooth"
    elif sys.platform == "win32" and sys.getwindowsversion().build < 22000:  # Windows 10 names it differently
        where = "Settings → Devices → Bluetooth & other devices → Add Bluetooth or other device → Bluetooth"
    else:
        where = "Settings → Bluetooth & devices → Add device → Bluetooth"
    # one step per line so it reads as steps, not a paragraph (UX audit N-13 / owner readability request)
    return ("To pair over Bluetooth:\n\n"
            "1. Turn the controller off: hold PS for 10 seconds.\n"
            "2. Hold PS and Create together until the lightbar flashes quickly.\n"
            f"3. Open {where} and pick 'DualSense Wireless Controller'.\n"
            "4. Turn it off once (hold PS 10 seconds), then press PS. Now it remembers this computer.\n\n"
            # §78: a pairing is only stored by a normal power-off; a restart before that sent it back to the Mac
            "The controller reconnects only to the last computer it was paired with. To switch computers, pair "
            "again.")


def reset_steps() -> str:
    # short steps that fit on one line each, so a wrapped line is never mistaken for a new step
    return ("Still stuck? Do a hard reset. The small hole is on the back, next to the SONY logo.\n\n"
            "1. Turn the controller off.\n"
            "2. Push a pin into the hole and hold it for 5 seconds.\n"
            "3. Reconnect it with the USB cable and press PS.")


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
        # pairing steps are shown once, by the page, under the checks (UX audit N-13)
        detail = ("The computer can't see a DualSense.\n\n"
                  "Over a cable, try this:\n"
                  "1. Use a cable that carries data. Many phone cables only charge.\n"
                  "2. Plug it straight into the computer, not into a hub.\n"
                  "3. Press PS to turn the controller on.")
        other = [OTHER_SONY_PADS[d["product_id"]] for d in sony if d["product_id"] in OTHER_SONY_PADS]
        if other:
            family, name = other[0]
            detail = (f"A {name} ({family} controller) is connected.\n\n"
                      "DualHealth works with the DualSense and DualSense Edge for now. PS4 and PS3 controllers are "
                      "planned. Connect a DualSense to use the app.")
        elif sony:
            detail = "A Sony device is connected, but it isn't a DualSense this app supports.\n\n" + detail
        checks.append(Check("Controller detected", "bad", detail))
    else:
        t = "Bluetooth" if found and found[0].transport is Transport.BLUETOOTH else "USB"
        checks.append(Check("Controller detected", "good", f"{SUPPORTED_PIDS[pads[0]['product_id']]} found over {t}."))

    conflicts = running_conflicts()
    if conflicts:
        names = ", ".join(a.name for a in conflicts)
        checks.append(Check("Other controller apps", "info",
                            f"Running: {names}. That's fine: DualHealth works alongside them.\n\n"
                            + "\n".join(a.advice for a in conflicts)))
    else:
        checks.append(Check("Other controller apps", "good", "Nothing is running that could block the controller."))

    if not found:
        return checks

    ds = None
    if live is None:
        try:
            ds = DualSense(found[0])
        except DeviceError as exc:
            hint = " ".join(a.advice for a in conflicts) or "Close other controller apps or browser tabs using it."
            checks.append(Check("Can open the controller", "bad", f"{exc}\n\n{hint}"))
            return checks
    checks.append(Check("Can open the controller", "good", "DualHealth can read the controller."))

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
                                "The controller is connected but sends nothing.\n\n"
                                "Restart it (Help ▸ Frozen, or not responding), then reconnect it. "
                                "If that doesn't help, hard-reset it (steps below)."))
        elif rate < 100:
            checks.append(Check("Data arriving", "watch",
                                f"Only about {rate:.0f} updates a second (a cable gives about 250).\n\n"
                                "Over Bluetooth, move closer to the computer and away from Wi-Fi routers and "
                                "USB 3 hubs."))
        else:
            checks.append(Check("Data arriving", "good", f"About {rate:.0f} updates a second, as expected."))
        if last is not None:
            if last.charging.is_error:
                checks.append(Check("Charging", "bad",
                                    "The controller reports a charging error "
                                    f"({last.charging.name.lower().replace('_', ' ')}).\n\n"
                                    "Try another cable and port. If it keeps happening, the battery may be "
                                    "failing."))
            year = fw.build_date.strip()[-4:]
            if year in ("2020", "2021"):
                checks.append(Check("Firmware", "watch",
                                    f"The firmware is from {year}.\n\n"
                                    "Update it with Sony's PlayStation Accessories app (Windows), or by connecting "
                                    "the controller to a PS5."))
            else:
                checks.append(Check("Firmware", "good", f"Firmware {fw.fw_version_str} ({fw.build_date.strip()})."))
    finally:
        if ds is not None:
            ds._dev.close()  # don't reset outputs: this was only a check
    return checks
