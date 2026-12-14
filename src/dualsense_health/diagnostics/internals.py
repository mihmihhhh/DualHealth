"""Internal health check: what we can prove about the controller's insides from the outside (PROJECT_NOTES §39).

The DualSense has no self-test command, but its electronics can be exercised and timed safely:

- **link**: the controller's own 3 MHz clock stamps every report; a healthy MCU sends them like a metronome
  (owner's controller: every 4.05 ms ± 0.11, none lost).
- **motion sensor at rest**: gravity must read ~1 g, the gyro must sit near 0 °/s with little noise. A sensor knocked
  loose or damaged by a fall reads off, noisy, stuck or saturated.
- **inputs at rest**: sticks steady, triggers back at 0, no button held.
- **command response**: toggle the microphone mute and time until the controller reports the new state back. That's
  a full round trip through its processor with no moving part (owner: median 10.7 ms, max 11.5, 40/40).
- **calibration memory**: read the stick calibration twice (must match), write the same values back to working
  memory and read them again, then a +1 nudge that must show up and be undone. RAM only: the permanent store
  (flash) is never written by this check, so it can't wear anything.
- **permanent memory**: the store must be locked (an unlocked/pending state means a save was cut off) and the
  values must be the same as the last time we saw this controller (or explained by a calibration we did).
- **identity**: firmware info reads the same twice; factory motion calibration is plausible.

Everything here is pure analysis over collected data, so it is testable without hardware; the UI runner collects.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import asdict, dataclass, field

from .. import i18n
from ..i18n import tr, trn

TS_HZ = 3_000_000
G = 1.0
G_OK = 0.08  # |g| within 8 % of 1 g (owner's: 1.043)
G_WATCH = 0.15
GYRO_BIAS_OK = 1.0  # °/s at rest (owner's: < 0.04)
GYRO_BIAS_WATCH = 3.0
GYRO_NOISE_OK = 0.3  # °/s standard deviation (owner's: ~0.05)
GYRO_NOISE_WATCH = 1.0
MOVING_GYRO_SD = 3.0  # above this the controller was being moved: the rest checks can't judge
SATURATED = 32000  # raw accel/gyro this close to the int16 limit = pinned
ECHO_OK_MS = 20.0  # median round trip (owner's: 10.7)
ECHO_WATCH_MS = 40.0
ECHO_OK_BT_MS = 45.0  # Bluetooth: owner's controller on a Mac answered in ~29 ms (2026-12-12)
ECHO_WATCH_BT_MS = 90.0
INTERVAL_JITTER_OK_US = 1500.0  # USB only (owner's: 110 µs); Bluetooth timing follows the radio, so only loss counts
TRIGGER_REST_MAX = 10
STICK_REST_SPREAD = 6  # raw counts at rest (worn sticks jitter more)
STICK_STUCK_COUNTS = 45  # hands off, an axis this far from 128 (~35 %) is not drift: the sensor isn't reading

ORDER = {"good": 0, "info": 0, "watch": 1, "bad": 2}


@dataclass
class Check:
    key: str
    name: str  # what was checked, in plain words
    verdict: str  # good | watch | bad | info
    result: str  # short result for the row
    detail: str = ""  # one plain sentence when something needs a look
    metrics: dict = field(default_factory=dict)


@dataclass
class Report:
    checks: list[Check]

    @property
    def verdict(self) -> str:
        return max((c.verdict for c in self.checks), key=lambda v: ORDER.get(v, 0), default="info")

    @property
    def headline(self) -> str:
        return tr("Internals: {text}", text=self.summary)

    @property
    def summary(self) -> str:
        """The headline without its 'Internals: ' lead."""
        bad = [c for c in self.checks if c.verdict == "bad"]
        watch = [c for c in self.checks if c.verdict == "watch"]
        if bad:
            name = i18n.lower(bad[0].name)
            if len(bad) > 1:
                return tr("{name} needs attention (+{more})", name=name, more=len(bad) - 1)
            return tr("{name} needs attention", name=name)
        if watch:
            return trn("{n} to keep an eye on", "{n} to keep an eye on", len(watch))
        return tr("all healthy")

    @property
    def diagnoses(self) -> list:
        """Hardware or not, per check (diagnostics/cause.py, §53)."""
        from .cause import for_check

        return [for_check(c) for c in self.checks]

    @property
    def hardware_summary(self) -> str:
        from .cause import summarise

        return summarise(self.diagnoses)

    def to_dict(self) -> dict:
        return {"verdict": self.verdict, "headline": self.headline, "checks": [asdict(c) for c in self.checks],
                "hardware": self.hardware_summary, "causes": [d.to_dict() for d in self.diagnoses]}


def _worst(*v: str) -> str:
    return max(v, key=lambda x: ORDER.get(x, 0))


# ---------------------------------------------------------------------------------------------- at rest
@dataclass
class RestSample:
    seq: int
    ts: int  # sensor clock (3 MHz)
    accel_g: tuple[float, float, float]
    gyro_dps: tuple[float, float, float]
    accel_raw: tuple[int, int, int]
    gyro_raw: tuple[int, int, int]
    sticks: tuple[int, int, int, int]
    triggers: tuple[int, int]
    buttons_down: int  # number of buttons pressed (d-pad included)


def link_check(samples: list[RestSample], usb: bool = True) -> Check:
    if len(samples) < 50:
        return Check("link", tr("Report timing"), "bad", tr("no reports"), tr("The controller stopped sending data."))
    d = [((b.ts - a.ts) & 0xFFFFFFFF) * 1e6 / TS_HZ for a, b in zip(samples, samples[1:], strict=False)]
    d = [x for x in d if x < 1e6]  # a reconnect jump is not jitter
    mod = 256 if usb else 16  # Bluetooth's report counter is 4 bits (protocol/input_report.raw_seq)
    med = statistics.median(d) if d else 0.0
    gaps = 0
    for a, b in zip(samples, samples[1:], strict=False):
        g = (b.seq - a.seq) % mod
        if not usb and med > 0:  # 16+ lost in a row wraps the 4-bit counter: the controller's clock tells
            jump_us = ((b.ts - a.ts) & 0xFFFFFFFF) * 1e6 / TS_HZ
            est = jump_us / max(med, 500.0)  # never a spacing under 0.5 ms
            if 15.5 < est < 1e6 / med and jump_us >= 100_000:  # short jumps are pauses at a fast link rate (§81)
                g += 16 * round((est - g) / 16)
        gaps += max(0, g - 1)
    total = len(samples) + gaps
    lost = gaps / total * 100 if total else 0.0
    sd = statistics.pstdev(d) if len(d) > 1 else 0.0
    uneven = usb and sd > INTERVAL_JITTER_OK_US
    verdict = "bad" if lost >= 2 else "watch" if lost >= 0.5 or uneven else "good"
    if lost >= 0.5 and usb:
        detail = tr("{lost:.1f}% of reports went missing. Try another cable or port first; if it stays, the "
                    "controller's connection hardware may be damaged.", lost=lost)
    elif lost >= 0.5:
        detail = tr("{lost:.1f}% of reports went missing over Bluetooth. Move closer to the computer or away from "
                    "Wi-Fi routers and USB 3 hubs; if it stays, check with the cable to tell the radio from the "
                    "controller.", lost=lost)
    elif uneven:
        detail = tr("Reports arrive unevenly. A busy computer can cause this; if it stays on a quiet computer, the "
                    "controller's processor is struggling.")
    else:
        detail = ""
    return Check("link", tr("Report timing"), verdict,
                 tr("every {med:.2f} ms ± {sd:.2f}, {lost:.1f}% lost", med=med / 1000, sd=sd / 1000, lost=lost),
                 detail, {"interval_ms": round(med / 1000, 3), "jitter_ms": round(sd / 1000, 3),
                          "lost_pct": round(lost, 3)})


def moved(samples: list[RestSample]) -> bool:
    """True when the controller was clearly moving: the rest checks would judge the hand, not the hardware."""
    if len(samples) < 10:
        return False
    return max(statistics.pstdev([s.gyro_dps[k] for s in samples]) for k in range(3)) > MOVING_GYRO_SD


def motion_check(samples: list[RestSample]) -> Check:
    if len(samples) < 50:
        return Check("motion", tr("Motion sensor"), "bad", tr("no data"), tr("The controller sent no motion data."))
    if moved(samples):
        return Check("motion", tr("Motion sensor"), "info", tr("moved during the check"),
                     tr("Put the controller down on a table and run the check again."))
    mag = [math.sqrt(sum(a * a for a in s.accel_g)) for s in samples]
    g = statistics.median(mag)
    bias = [statistics.mean(s.gyro_dps[k] for s in samples) for k in range(3)]
    noise = [statistics.pstdev([s.gyro_dps[k] for s in samples]) for k in range(3)]
    stuck = [k for k in range(3) if len({s.accel_raw[k] for s in samples}) == 1] + \
            [3 + k for k in range(3) if len({s.gyro_raw[k] for s in samples}) == 1]
    pinned = any(abs(v) >= SATURATED for s in samples for v in (*s.accel_raw, *s.gyro_raw))
    off = abs(g - G)
    v_g = "good" if off <= G_OK else "watch" if off <= G_WATCH else "bad"
    worst_bias, worst_noise = max(abs(b) for b in bias), max(noise)
    v_b = "good" if worst_bias <= GYRO_BIAS_OK else "watch" if worst_bias <= GYRO_BIAS_WATCH else "bad"
    v_n = "good" if worst_noise <= GYRO_NOISE_OK else "watch" if worst_noise <= GYRO_NOISE_WATCH else "bad"
    verdict = _worst(v_g, v_b, v_n, "bad" if stuck or pinned else "good")
    detail = ""
    if stuck or pinned:
        detail = tr("A motion axis is frozen or pinned at its limit: the sensor (or its connection) is likely "
                    "damaged.")
    elif v_g != "good":
        detail = tr("Gravity reads {g:.2f} g instead of 1.00: the sensor may have shifted, e.g. after a hard knock.",
                    g=g)
    elif verdict != "good":
        detail = tr("The gyro drifts or is noisy at rest. Motion controls may wander.")
    return Check("motion", tr("Motion sensor"), verdict,
                 tr("gravity {g:.2f} g, gyro {bias:.2f} °/s offset, {noise:.2f} °/s noise",
                    g=g, bias=worst_bias, noise=worst_noise), detail,
                 {"g": round(g, 4), "gyro_bias": round(worst_bias, 3), "gyro_noise": round(worst_noise, 3),
                  "stuck_axes": stuck, "pinned": pinned})


def inputs_check(samples: list[RestSample]) -> Check:
    if len(samples) < 50:
        return Check("inputs", tr("Sticks, triggers and buttons at rest"), "bad", tr("no data"))
    spreads = [max(s.sticks[k] for s in samples) - min(s.sticks[k] for s in samples) for k in range(4)]
    trig = max(max(s.triggers) for s in samples)
    held = max(s.buttons_down for s in samples)
    issues = []
    names = (tr("left stick (left/right)"), tr("left stick (up/down)"), tr("right stick (left/right)"),
             tr("right stick (up/down)"))
    means = [statistics.fmean(s.sticks[k] for s in samples) for k in range(4)]
    stuck = [names[k] for k in range(4) if abs(means[k] - 127.5) > STICK_STUCK_COUNTS]
    for name in stuck:  # hands off, yet far from centre: the sensor or its wiring (seen 2026-12-12: RX read 0)
        issues.append(tr("the {name} reads far off centre with nobody touching it", name=name))
    if max(spreads) > STICK_REST_SPREAD:
        issues.append(tr("a stick jitters at rest"))
    if trig > TRIGGER_REST_MAX:
        issues.append(tr("a trigger doesn't return to 0"))
    if held:
        issues.append(tr("a button reads as held"))
    verdict = "bad" if stuck else "good" if not issues else "watch"
    detail = ("" if not issues else
              tr("Recalibrating can't fix this: the stick's sensor isn't reporting its position. Check the Sticks "
                 "page; if it stays off centre after a restart, the stick module needs repair or replacement.")
              if stuck else
              tr("Hands off and run it again; if it stays, open the matching test page."))
    return Check("inputs", tr("Sticks, triggers and buttons at rest"), verdict,
                 tr("steady") if not issues else ", ".join(issues), detail,
                 {"stick_spread": spreads, "trigger_rest": trig, "buttons_held": held, "stick_stuck": len(stuck),
                  "stick_rest": [round(m, 1) for m in means]})


# ---------------------------------------------------------------------------------------------- round trip
def response_check(latencies_ms: list[float | None], usb: bool = True) -> Check:
    answered = [x for x in latencies_ms if x is not None]
    missed = len(latencies_ms) - len(answered)
    if not answered:
        return Check("response", tr("Command response"), "bad", tr("no answer"),
                     tr("The controller didn't confirm any command. Its processor may be stuck: restart it (Help)."))
    med = statistics.median(answered)
    worst = max(answered)
    ok_ms, watch_ms = (ECHO_OK_MS, ECHO_WATCH_MS) if usb else (ECHO_OK_BT_MS, ECHO_WATCH_BT_MS)
    verdict = ("good" if med <= ok_ms and missed == 0 else
               "watch" if med <= watch_ms and missed <= 2 else "bad")
    if verdict == "good":
        detail = ""
    elif usb and missed:
        detail = tr("Commands take {med:.0f} ms to confirm and {missed} went unanswered; a healthy controller "
                    "answers in about 11 ms over USB.", med=med, missed=missed)
    elif usb:
        detail = tr("Commands take {med:.0f} ms to confirm; a healthy controller answers in about 11 ms over USB.",
                    med=med)
    elif missed:
        detail = tr("Commands take {med:.0f} ms to confirm and {missed} went unanswered; a healthy controller "
                    "answers in about 20–45 ms over Bluetooth.", med=med, missed=missed)
    else:
        detail = tr("Commands take {med:.0f} ms to confirm; a healthy controller answers in about 20–45 ms over "
                    "Bluetooth.", med=med)
    return Check("response", tr("Command response"), verdict,
                 tr("{med:.1f} ms (slowest {worst:.1f}), {answered}/{total} answered",
                    med=med, worst=worst, answered=len(answered), total=len(latencies_ms)), detail,
                 {"median_ms": round(med, 2), "max_ms": round(worst, 2), "missed": missed,
                  "n": len(latencies_ms)})


# ---------------------------------------------------------------------------------------------- memory
@dataclass
class MemoryProbe:
    read_a: dict | None
    read_b: dict | None
    writeback_ok: bool | None  # None = not tried (only tried while the permanent memory is locked)
    nudge_seen: bool | None
    restored: bool | None
    nvs: str  # locked | unlocked | pending_reboot | unknown
    last_seen: dict | None  # values from the previous connection (snapshot), if any
    last_seen_when: float | None = None
    changed_by_us: bool = False  # a calibration made in this app since that snapshot


def memory_check(m: MemoryProbe, usb: bool = True) -> Check:
    if m.read_a is None and not usb:  # reads work over Bluetooth too (§49): unreadable is a finding, not a limit
        return Check("memory", tr("Calibration memory"), "watch", tr("not readable"),
                     tr("The controller didn't return its calibration values over Bluetooth. Try again closer to "
                        "the computer, or with the USB cable."))
    if m.read_a is None:
        return Check("memory", tr("Calibration memory"), "watch", tr("not readable"),
                     tr("This controller didn't return its calibration values (some clones and old firmware "
                        "don't)."))
    if m.read_a != m.read_b:
        return Check("memory", tr("Calibration memory"), "bad", tr("reads differ"),
                     tr("Two reads of the same memory gave different values: the memory or its processor is "
                        "faulty."))
    if m.writeback_ok is False or m.nudge_seen is False:
        return Check("memory", tr("Calibration memory"), "bad", tr("write didn't take"),
                     tr("A change written to working memory didn't read back. Calibration can't be trusted to "
                        "stick."))
    if m.restored is False:
        return Check("memory", tr("Calibration memory"), "bad", tr("couldn't restore"),
                     tr("Restart the controller (Help) to drop the test value; then run the check again."))
    # the write test only runs while the permanent memory is locked (then a write is guaranteed temporary)
    tested = (tr("reads, writes and restores cleanly") if m.writeback_ok else
              tr("reads cleanly (write test skipped: permanent memory not locked)"))
    return Check("memory", tr("Calibration memory"), "good", tested, "", {"writes_tested": bool(m.writeback_ok)})


def storage_check(m: MemoryProbe) -> Check:
    if m.nvs in ("unlocked", "pending_reboot"):
        return Check("storage", tr("Permanent memory"), "watch", tr("left open"),
                     tr("A save to permanent memory was left unfinished. Restart the controller (Help)."),
                     {"nvs": m.nvs})
    if m.read_a is not None and m.last_seen is not None and m.read_a != m.last_seen and not m.changed_by_us:
        return Check("storage", tr("Permanent memory"), "watch", tr("calibration changed"),
                     tr("The stick calibration is different from last time, and not by this app. If no other tool "
                        "calibrated it, the controller lost its saved calibration."),
                     {"nvs": m.nvs, "changed": True})
    result = tr("locked, calibration unchanged") if m.last_seen is not None else tr("locked")
    return Check("storage", tr("Permanent memory"), "good" if m.nvs == "locked" else "info", result, "",
                 {"nvs": m.nvs, "changed": False})


def identity_check(fw_a, fw_b, motion_cal) -> Check:
    if fw_a is None:
        return Check("identity", tr("Firmware and factory data"), "watch", tr("firmware not readable"))
    if fw_a != fw_b:
        return Check("identity", tr("Firmware and factory data"), "bad", tr("firmware reads differ"),
                     tr("The same information read twice came back different."))
    plausible = motion_cal is not None and all(
        c.denom != 0 and c.numer != 0 and abs(c.bias) < 2000 for c in (*motion_cal.gyro, *motion_cal.accel))
    if not plausible:
        return Check("identity", tr("Firmware and factory data"), "watch", tr("factory calibration looks wrong"),
                     tr("The factory motion calibration is missing or implausible (common on clones)."))
    return Check("identity", tr("Firmware and factory data"), "good",
                 tr("firmware {version}, factory data OK", version=fw_a.fw_version_str))


def build_report(rest: list[RestSample], latencies: list[float | None], memory: MemoryProbe, fw_a, fw_b,
                 motion_cal, usb: bool = True) -> Report:
    return Report([link_check(rest, usb), response_check(latencies, usb), memory_check(memory, usb),
                   storage_check(memory),
                   motion_check(rest), inputs_check(rest), identity_check(fw_a, fw_b, motion_cal)])
