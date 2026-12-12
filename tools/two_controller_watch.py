"""Watch two controllers side by side, hands off: a known-good reference and a suspect one (§52).

READ-ONLY: no output reports are sent (no lights, rumble, triggers); only feature READS (firmware, MAC, motion and
stick calibration, permanent-memory lock state). Nobody touches either controller while it runs.

  1. identity + calibration snapshot of both;
  2. a long watch (default 15 min) of both at once: per-second min/max/mean of every stick axis, triggers, gyro,
     and every input that appears with nobody touching it (phantom buttons, touchpad, triggers, stick spikes);
  3. a written comparison: rest offset, noise, drift over time, spikes, phantoms -> software-fixable or hardware.

Usage: uv run python tools/two_controller_watch.py [minutes=15] [out_dir=local/two_controller]
"""

from __future__ import annotations

import json
import math
import statistics
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path

from dualsense_health.device import DeviceInfo, DualSense, discover
from dualsense_health.protocol.constants import Transport

AXES = ("left_x", "left_y", "right_x", "right_y")
SPIKE = 40  # a jump of this many counts from one report to the next, with nobody touching
EDGE = 0.30  # counts as "deflected" when farther than this from centre (unit circle)


def say(t: str) -> None:
    print(time.strftime("%H:%M:%S"), t, flush=True)


def snapshot(ds: DualSense) -> dict:
    out: dict = {"transport": ds.transport.name, "model": ds.info.model}
    for key, fn in (("mac", ds.mac_address), ("firmware", ds.firmware), ("stick_cal", ds.read_calibration_values),
                    ("nvs", lambda: ds.nvs_status().value)):
        try:
            v = fn()
            out[key] = v.__dict__ if hasattr(v, "__dict__") else (
                {s: getattr(v, s) for s in v.__slots__} if hasattr(v, "__slots__") else v)
        except Exception as exc:  # noqa: BLE001 - a failed read is a finding
            out[key] = f"ERROR: {exc!r}"
    out["motion_cal"] = "ok" if ds.calibration is not None else "missing"
    return out


class Watch:
    """Per-second aggregates + events for one controller, fed from its reader thread."""

    def __init__(self, name: str, ds: DualSense) -> None:
        self.name, self.ds = name, ds
        self.lock = threading.Lock()
        self.seconds: list[dict] = []
        self.events: list[dict] = []
        self.cur: dict | None = None
        self.prev = None
        self.reports = 0
        self.t0 = time.monotonic()
        self.stop = threading.Event()
        self.error = ""
        self.thread = threading.Thread(target=self._run, daemon=True, name=f"watch-{name}")

    def _bucket(self, sec: int) -> dict:
        return {"t": sec, "n": 0, **{a: [255, 0, 0] for a in AXES}, "l2": 0, "r2": 0, "gyro": [0, 0, 0, 0, 0, 0],
                "buttons": set(), "touch": 0, "battery": None, "charging": None}

    def _close_bucket(self) -> None:
        c = self.cur
        if c is None or not c["n"]:
            return
        for a in AXES:
            mn, mx, s = c[a]
            c[a] = {"min": mn, "max": mx, "mean": round(s / c["n"], 2)}
        g = c["gyro"]
        c["gyro_range"] = max(g[3] - g[0], g[4] - g[1], g[5] - g[2])
        del c["gyro"]
        c["buttons"] = sorted(c["buttons"])
        self.seconds.append(c)

    def _run(self) -> None:
        while not self.stop.is_set():
            try:
                s = self.ds.read_state(250)
            except Exception as exc:  # noqa: BLE001
                self.error = repr(exc)
                t = round(time.monotonic() - self.t0, 2)
                self.events.append({"t": t, "kind": "disconnect", "detail": repr(exc)})
                return
            if s is None:
                continue
            t = time.monotonic() - self.t0
            sec = int(t)
            with self.lock:
                self.reports += 1
                if self.cur is None or self.cur["t"] != sec:
                    self._close_bucket()
                    self.cur = self._bucket(sec)
                c = self.cur
                c["n"] += 1
                for a in AXES:
                    v = getattr(s, a)
                    m = c[a]
                    m[0], m[1], m[2] = min(m[0], v), max(m[1], v), m[2] + v
                c["l2"], c["r2"] = max(c["l2"], s.l2), max(c["r2"], s.r2)
                g = c["gyro"]
                if c["n"] == 1:
                    g[:] = list(s.gyro_raw) + list(s.gyro_raw)
                else:
                    for k in range(3):
                        g[k], g[k + 3] = min(g[k], s.gyro_raw[k]), max(g[k + 3], s.gyro_raw[k])
                pressed = s.buttons.pressed()
                c["buttons"].update(pressed)
                c["touch"] += sum(1 for p in s.touch if p.active)
                c["battery"], c["charging"] = s.battery_level, s.charging.name
                p = self.prev
                if p is not None:
                    for a in AXES:
                        if abs(getattr(s, a) - getattr(p, a)) >= SPIKE:
                            self.events.append({"t": round(t, 3), "kind": "jump", "axis": a, "from": getattr(p, a),
                                                "to": getattr(s, a)})
                    newly = set(pressed) - set(p.buttons.pressed())
                    for b in newly:
                        self.events.append({"t": round(t, 3), "kind": "button", "button": b})
                    for side, v, pv in (("l2", s.l2, p.l2), ("r2", s.r2, p.r2)):
                        if v >= 10 > pv:
                            self.events.append({"t": round(t, 3), "kind": "trigger", "trigger": side, "value": v})
                    for k, (pt, ppt) in enumerate(zip(s.touch, p.touch, strict=False)):
                        if pt.active and not ppt.active:
                            self.events.append({"t": round(t, 3), "kind": "touch", "finger": k, "x": pt.x, "y": pt.y})
                    for side, x, y in (("left", s.left_x, s.left_y), ("right", s.right_x, s.right_y)):
                        r = math.hypot((x - 127.5) / 127.5, (y - 127.5) / 127.5)
                        pr = math.hypot((getattr(p, side + "_x") - 127.5) / 127.5,
                                        (getattr(p, side + "_y") - 127.5) / 127.5)
                        if r >= EDGE > pr:
                            self.events.append({"t": round(t, 3), "kind": "deflect", "stick": side, "x": x, "y": y})
                self.prev = s

    def finish(self) -> None:
        self.stop.set()
        self.thread.join(2)
        with self.lock:
            self._close_bucket()
            self.cur = None


def analyse(w: Watch) -> dict:
    secs = [s for s in w.seconds if s["n"]]
    res: dict = {"reports": w.reports, "seconds": len(secs), "error": w.error}
    if not secs:
        return res
    dur = secs[-1]["t"] - secs[0]["t"] + 1
    res["rate_hz"] = round(w.reports / max(dur, 1), 1)
    per_axis = {}
    for a in AXES:
        means = [s[a]["mean"] for s in secs]
        mins, maxs = [s[a]["min"] for s in secs], [s[a]["max"] for s in secs]
        n = len(means)
        third = max(1, n // 3)
        per_axis[a] = {
            "rest_mean": round(statistics.fmean(means), 2),
            "offset_counts": round(statistics.fmean(means) - 127.5, 2),
            "offset_pct": round((statistics.fmean(means) - 127.5) / 127.5 * 100, 2),
            "jitter_counts": max(mx - mn for mn, mx in zip(mins, maxs, strict=False)),
            "typical_jitter": statistics.median(mx - mn for mn, mx in zip(mins, maxs, strict=False)),
            "drift_first_last_third": round(statistics.fmean(means[-third:]) - statistics.fmean(means[:third]), 2),
            "wander_range": round(max(means) - min(means), 2),
            "abs_min": min(mins), "abs_max": max(maxs),
        }
    res["axes"] = per_axis
    kinds = defaultdict(int)
    for e in w.events:
        kinds[e["kind"]] += 1
    res["event_counts"] = dict(kinds)
    res["events_first"] = w.events[:40]
    res["l2_max"], res["r2_max"] = max(s["l2"] for s in secs), max(s["r2"] for s in secs)
    res["gyro_range_median"] = statistics.median(s["gyro_range"] for s in secs)
    res["gyro_range_max"] = max(s["gyro_range"] for s in secs)
    res["buttons_seen"] = sorted({b for s in secs for b in s["buttons"]})
    res["battery_first_last"] = (secs[0]["battery"], secs[-1]["battery"], secs[-1]["charging"])
    return res


def open_both() -> dict[str, DualSense]:
    found: list[DeviceInfo] = discover()
    usb = [d for d in found if d.transport is Transport.USB]
    bt = [d for d in found if d.transport is Transport.BLUETOOTH]
    if not usb or not bt:
        raise SystemExit(f"need one on USB and one on Bluetooth; found {[d.transport.name for d in found]}")
    return {"suspect_usb": DualSense(usb[0]), "reference_bt": DualSense(bt[0])}


def main() -> None:
    minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 15.0
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "local/two_controller")
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    devs = open_both()
    snaps = {k: snapshot(d) for k, d in devs.items()}
    say("snapshots: " + json.dumps(snaps, default=str))
    watches = {k: Watch(k, d) for k, d in devs.items()}
    for w in watches.values():
        w.thread.start()
    end = time.monotonic() + minutes * 60
    last = 0.0
    try:
        while time.monotonic() < end:
            time.sleep(1)
            if time.monotonic() - last >= 60:
                last = time.monotonic()
                parts = []
                for k, w in watches.items():
                    with w.lock:
                        s = w.seconds[-1] if w.seconds else None
                        ev = len(w.events)
                    if s:
                        parts.append(f"{k}: {s['n']}/s L({s['left_x']['mean']:.0f},{s['left_y']['mean']:.0f}) "
                                     f"R({s['right_x']['mean']:.0f},{s['right_y']['mean']:.0f}) events {ev}")
                    else:
                        parts.append(f"{k}: no data {w.error}")
                say(" | ".join(parts))
    finally:
        for w in watches.values():
            w.finish()
        for d in devs.values():
            try:
                d._dev.close()  # NOT d.close(): that sends an output report; this tool never writes
            except Exception:  # noqa: BLE001
                pass
    report = {"started": stamp, "minutes": minutes, "snapshots": snaps,
              "analysis": {k: analyse(w) for k, w in watches.items()}}
    (out / f"watch-{stamp}.json").write_text(json.dumps(report, indent=1, default=str))
    raw = {k: {"seconds": w.seconds, "events": w.events} for k, w in watches.items()}
    (out / f"watch-{stamp}-seconds.json").write_text(json.dumps(raw, default=str))
    say(f"written {out}/watch-{stamp}.json")
    print(json.dumps(report["analysis"], indent=1, default=str))


if __name__ == "__main__":
    main()
