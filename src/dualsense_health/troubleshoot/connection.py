"""'My controller won't connect' diagnosis: a list of checks with plain-language results and advice."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass

import hid

from ..device import DeviceError, DualSense, discover
from ..i18n import tr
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
    return (tr("To pair over Bluetooth:") + "\n\n"
            + tr("1. Turn the controller off: hold PS for 10 seconds.") + "\n"
            + tr("2. Hold PS and Create (the small button left of the touchpad) together until the light bar flashes "
                 "quickly.") + "\n"
            + tr("3. Open {where} and pick 'DualSense Wireless Controller'.", where=where) + "\n"
            + tr("4. Turn it off once (hold PS 10 seconds), then press PS. Now it remembers this computer.") + "\n\n"
            # §81: a pairing is only stored by a normal power-off; a restart before that sent it back to the Mac
            + tr("The controller reconnects only to the last computer it was paired with. To switch computers, pair "
                 "again."))


def reset_steps() -> str:
    # short steps that fit on one line each, so a wrapped line is never mistaken for a new step
    return (tr("Still stuck? Do a hard reset. The small hole is on the back, next to the SONY logo.") + "\n\n"
            + tr("1. Turn the controller off.") + "\n"
            + tr("2. Push a pin into the hole and hold it for 5 seconds.") + "\n"
            + tr("3. Reconnect it with the USB cable and press PS."))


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
        detail = (tr("The computer can't see a DualSense.") + "\n\n"
                  + tr("Over a cable, try this:") + "\n"
                  + tr("1. Use a cable that carries data. Many phone cables only charge.") + "\n"
                  + tr("2. Plug it straight into the computer, not into a hub.") + "\n"
                  + tr("3. Press PS to turn the controller on."))
        other = [OTHER_SONY_PADS[d["product_id"]] for d in sony if d["product_id"] in OTHER_SONY_PADS]
        if other:
            family, name = other[0]
            detail = (tr("A {name} ({family} controller) is connected.", name=name, family=family) + "\n\n"
                      + tr("DualHealth works with the DualSense. The DualSense Edge is recognised but not tested, and "
                           "PS4 and PS3 controllers aren't supported yet. Connect a DualSense to use the app."))
        elif sony:
            detail = (tr("A Sony device is connected, but it isn't a DualSense this app supports.") + "\n\n"
                      + detail)
        checks.append(Check(tr("Controller detected"), "bad", detail))
    else:
        t = "Bluetooth" if found and found[0].transport is Transport.BLUETOOTH else "USB"
        checks.append(Check(tr("Controller detected"), "good",
                            tr("{model} found over {transport}.", model=SUPPORTED_PIDS[pads[0]["product_id"]],
                               transport=t)))

    conflicts = running_conflicts()
    if conflicts:
        names = ", ".join(a.name for a in conflicts)
        checks.append(Check(tr("Other controller apps"), "info",
                            tr("Running: {names}. That's fine: DualHealth works alongside them.", names=names)
                            + "\n\n" + "\n".join(a.advice for a in conflicts)))
    else:
        checks.append(Check(tr("Other controller apps"), "good",
                            tr("Nothing is running that could block the controller.")))

    if not found:
        return checks

    ds = None
    if live is None:
        try:
            ds = DualSense(found[0])
        except DeviceError as exc:
            hint = " ".join(a.advice for a in conflicts) or tr("Close other controller apps or browser tabs using it.")
            checks.append(Check(tr("Can open the controller"), "bad", f"{exc}\n\n{hint}"))
            return checks
    checks.append(Check(tr("Can open the controller"), "good", tr("DualHealth can read the controller.")))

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
            checks.append(Check(tr("Data arriving"), "bad",
                                tr("The controller is connected but sends nothing.") + "\n\n"
                                + tr("Restart it (Help ▸ Frozen, or not responding), then reconnect it. "
                                     "If that doesn't help, hard-reset it (steps below).")))
        elif rate < 100:
            checks.append(Check(tr("Data arriving"), "watch",
                                tr("Only about {rate:.0f} updates a second (a cable gives about 250).", rate=rate)
                                + "\n\n"
                                + tr("Over Bluetooth, move closer to the computer and away from Wi-Fi routers and "
                                     "USB 3 hubs.")))
        else:
            checks.append(Check(tr("Data arriving"), "good",
                                tr("About {rate:.0f} updates a second, as expected.", rate=rate)))
        if last is not None:
            if last.charging.is_error:
                error = last.charging.name.lower().replace("_", " ")
                checks.append(Check(tr("Charging"), "bad",
                                    tr("The controller reports a charging error ({error}).", error=error)
                                    + "\n\n"
                                    + tr("Try another cable and port. If it keeps happening, the battery may be "
                                         "failing.")))
            year = fw.build_date.strip()[-4:]
            if year in ("2020", "2021"):
                checks.append(Check(tr("Firmware"), "watch",
                                    tr("The firmware is from {year}.", year=year) + "\n\n"
                                    + tr("Update it with Sony's PlayStation Accessories app (Windows), or by "
                                         "connecting the controller to a PS5.")))
            else:
                checks.append(Check(tr("Firmware"), "good",
                                    tr("Firmware {version} ({date}).", version=fw.fw_version_str,
                                       date=fw.build_date.strip())))
    finally:
        if ds is not None:
            ds._dev.close()  # don't reset outputs: this was only a check
    return checks
