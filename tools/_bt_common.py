"""Shared by the Bluetooth experiment tools (tools/bt_*.py).

These tools change the light bar (colour markers) and route the speaker. If one stops halfway (the link jams, Ctrl-C,
an exception), the controller keeps whatever it was last told: on 2026-12-12 it stayed white with the speaker routed,
and the jammed stream froze its firmware (fixed with the reset hole). So every tool runs inside `bt_session()`:

  * writes are timed: one that blocks longer than STALL_S means the link has jammed -> LinkStalled, stop sending
    (more reports only queue behind the jam);
  * a watcher reads the controller's own reports: SILENT_S without one = it's struggling -> stop too;
  * on the way out, always: speaker unrouted (volume 0, headphone path), rumble off, light bar back to the app's
    normal blue with the middle player LED; after a stall, it waits for the link to drain first.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager

import hid

from dualsense_health.device import share_with_games, transport_of
from dualsense_health.diagnostics.lights import DEFAULT_LIGHTBAR, DEFAULT_PLAYER_LEDS
from dualsense_health.protocol.constants import Transport
from dualsense_health.protocol.output_report import PATH_HEADPHONES, OutputState, build_output_report

STALL_S = 0.5
SILENT_S = 0.35  # the controller sends ~65 reports a second; this long without one = it's struggling: stop sending
DRAIN_S = 2.0  # after a jam, wait this long for the link to drain before restoring
RESTORE = OutputState(speaker_volume=0, speaker_preamp=0, audio_path=PATH_HEADPHONES, rumble_left=0, rumble_right=0,
                      lightbar=DEFAULT_LIGHTBAR, player_leds=DEFAULT_PLAYER_LEDS)


class LinkStalled(RuntimeError):
    pass


class BtLink:
    """Writes with two alarms: a write that blocks (the link jammed) and a controller that stops sending its own
    reports (it's struggling, the step before it freezes). A watcher thread reads the controller's reports the whole
    time; either alarm stops all streaming at once, so nothing more piles onto a controller in trouble."""

    def __init__(self, dev, transport: Transport = Transport.BLUETOOTH, on_report=None) -> None:
        self.dev = dev
        self.transport = transport  # USB too (require_bt=False): reports are built for the link in use
        self.on_report = on_report  # fn(bytes) for every controller report, on the watcher thread
        self.seq = 0
        self.stalled = False
        self.worst_ms = 0.0
        self.last_report = time.monotonic()
        self.reports = 0
        self.longest_silence = 0.0
        self._watching = threading.Event()
        self._watcher = threading.Thread(target=self._watch, daemon=True, name="bt-watch")

    def start_watch(self) -> None:
        self._watching.set()
        self._watcher.start()

    def stop_watch(self) -> None:
        self._watching.clear()
        self._watcher.join(1)

    def _watch(self) -> None:
        while self._watching.is_set():
            try:
                data = self.dev.read(78, 50)
            except (OSError, ValueError):
                return
            now = time.monotonic()
            if data:
                self.longest_silence = max(self.longest_silence, now - self.last_report)
                self.last_report = now
                self.reports += 1
                if self.on_report is not None:
                    try:
                        self.on_report(bytes(data))
                    except Exception:  # noqa: BLE001 - a tool's bug must not stop the watcher (it's the alarm)
                        pass

    def silent_for(self) -> float:
        return time.monotonic() - self.last_report

    def write(self, report: bytes) -> None:
        """Raw report (0x31/0x32/0x39…). Raises LinkStalled when the link has jammed or the controller went quiet."""
        if self.stalled:
            raise LinkStalled("the link already stalled")
        if self._watching.is_set() and self.silent_for() > SILENT_S:
            self.stalled = True
            raise LinkStalled(f"the controller stopped sending reports ({self.silent_for() * 1000:.0f} ms)")
        t = time.perf_counter()
        self.dev.write(report)
        took = time.perf_counter() - t
        self.worst_ms = max(self.worst_ms, took * 1000)
        if took >= STALL_S:
            self.stalled = True
            raise LinkStalled(f"one write took {took * 1000:.0f} ms")

    def state(self, s: OutputState, pause: float = 0.05) -> None:
        """A regular state report (lights, speaker routing, rumble), with its own sequence number."""
        self.write(build_output_report(s, self.transport, self.seq))
        self.seq = (self.seq + 1) & 0x0F
        time.sleep(pause)

    def restore(self) -> bool:
        """Back to normal. Twice, a moment apart: on a slow link the first can be lost. True if it went out."""
        if self.stalled:
            time.sleep(DRAIN_S)  # let the jam drain before asking for anything
        self.stalled = False
        ok = False
        for _ in range(2):
            try:
                self.state(RESTORE, pause=0.2)
                ok = True
            except (OSError, ValueError, LinkStalled):
                self.stalled = False
        return ok


def say(t: str) -> None:
    print(time.strftime("%H:%M:%S"), t, flush=True)


@contextmanager
def bt_session(require_bt: bool = True, on_report=None):
    """Opens the controller (gamepad interface), yields a BtLink, and ALWAYS restores lights + speaker after.
    on_report(bytes) sees every report the watcher reads (it is the only reader)."""
    share_with_games()
    found = [x for x in hid.enumerate(0x054C) if x.get("usage") == 5]
    if not found:
        raise SystemExit("No controller found. Press PS (or plug in the cable) and try again.")
    if require_bt and found[0].get("bus_type") != 2:
        raise SystemExit("The controller isn't on Bluetooth.")
    dev = hid.device()
    dev.open_path(found[0]["path"])
    dev.get_feature_report(0x05, 41)  # switches a Bluetooth controller to the full 0x31 reports
    link = BtLink(dev, transport_of(found[0]), on_report)
    link.start_watch()
    try:
        yield link
    except LinkStalled as exc:
        say(f"STOPPED: the Bluetooth link jammed ({exc}). If the controller stops responding, hold PS 10 s.")
    finally:
        if link.stalled:  # give it time to catch up; only talk to it again once it's reporting
            t_end = time.monotonic() + 5
            while link.silent_for() > 0.1 and time.monotonic() < t_end:
                time.sleep(0.05)
        say("restoring: speaker off, normal blue light" if link.restore() else
            "couldn't restore the light/speaker (link down): restart the controller (hold PS 10 s)")
        time.sleep(0.3)
        say(f"controller {'is reporting normally' if link.silent_for() < 0.2 else 'is SILENT'} "
            f"({link.reports} reports, longest gap {link.longest_silence * 1000:.0f} ms)")
        link.stop_watch()
        dev.close()
