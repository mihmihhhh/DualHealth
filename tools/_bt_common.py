"""Shared by the Bluetooth experiment tools (tools/bt_*.py).

These tools change the light bar (colour markers) and route the speaker. If one stops halfway (the link jams, Ctrl-C,
an exception), the controller keeps whatever it was last told: on 2026-12-12 it stayed white with the speaker routed,
and the jammed stream froze its firmware (fixed with the reset hole). So every tool runs inside `bt_session()`:

  * writes are timed: one that blocks longer than STALL_S means the link has jammed -> LinkStalled, stop sending
    (more reports only queue behind the jam);
  * on the way out, always: speaker unrouted (volume 0, headphone path), rumble off, light bar back to the app's
    normal blue with the middle player LED; after a stall, it waits for the link to drain first.
"""

from __future__ import annotations

import time
from contextlib import contextmanager

import hid

from dualsense_health.device import share_with_games
from dualsense_health.diagnostics.lights import DEFAULT_LIGHTBAR, DEFAULT_PLAYER_LEDS
from dualsense_health.protocol.constants import Transport
from dualsense_health.protocol.output_report import PATH_HEADPHONES, OutputState, build_output_report

STALL_S = 0.5
DRAIN_S = 2.0  # after a jam, wait this long for the link to drain before restoring
RESTORE = OutputState(speaker_volume=0, speaker_preamp=0, audio_path=PATH_HEADPHONES, rumble_left=0, rumble_right=0,
                      lightbar=DEFAULT_LIGHTBAR, player_leds=DEFAULT_PLAYER_LEDS)


class LinkStalled(RuntimeError):
    pass


class BtLink:
    def __init__(self, dev) -> None:
        self.dev = dev
        self.seq = 0
        self.stalled = False
        self.worst_ms = 0.0

    def write(self, report: bytes) -> None:
        """Raw report (0x31/0x32/0x39…). Raises LinkStalled when the link has jammed."""
        if self.stalled:
            raise LinkStalled("the link already stalled")
        t = time.perf_counter()
        self.dev.write(report)
        took = time.perf_counter() - t
        self.worst_ms = max(self.worst_ms, took * 1000)
        if took >= STALL_S:
            self.stalled = True
            raise LinkStalled(f"one write took {took * 1000:.0f} ms")

    def state(self, s: OutputState, pause: float = 0.05) -> None:
        """A regular state report (lights, speaker routing, rumble), with its own sequence number."""
        self.write(build_output_report(s, Transport.BLUETOOTH, self.seq))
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
def bt_session(require_bt: bool = True):
    """Opens the controller (gamepad interface), yields a BtLink, and ALWAYS restores lights + speaker after."""
    share_with_games()
    found = [x for x in hid.enumerate(0x054C) if x.get("usage") == 5]
    if not found:
        raise SystemExit("No controller found. Press PS (or plug in the cable) and try again.")
    if require_bt and found[0].get("bus_type") != 2:
        raise SystemExit("The controller isn't on Bluetooth.")
    dev = hid.device()
    dev.open_path(found[0]["path"])
    dev.get_feature_report(0x05, 41)  # switches a Bluetooth controller to the full 0x31 reports
    link = BtLink(dev)
    try:
        yield link
    except LinkStalled as exc:
        say(f"STOPPED: the Bluetooth link jammed ({exc}). If the controller stops responding, hold PS 10 s.")
    finally:
        say("restoring: speaker off, normal blue light" if link.restore() else
            "couldn't restore the light/speaker (link down): restart the controller (hold PS 10 s)")
        dev.close()
