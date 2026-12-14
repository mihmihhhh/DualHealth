"""The Xbox translator at run time (§85): every DualSense report becomes the virtual Xbox pad's state, and a game's
rumble comes back to the DualSense's motors.

Qt-free so it can be tested anywhere and run in the app or, later, the background tracker:
    t = Translator(send_rumble=lambda large, small: ...)   # send_rumble: safe to call from the driver's thread
    t.start()                                               # raises VigemError (plain words) if it can't
    hub.add_listener(t.feed)                                # every report, on the reader thread
    t.neutral()                                             # controller gone: let go of everything
    t.pump()                                                # on a 15 ms timer: stale check + the game's rumble
    t.stop()                                                # unplug the virtual pad, stop the rumble

Safety rules:
- A DualSense that disconnects must not leave a stick held or a button pressed in the game: `neutral()` (the app
  calls it on disconnect) and a staleness check on every `pump()` (`stale(now)`).
- The game's rumble never outlives the translator: `stop()` sends motors off.
- A game may ask for rumble hundreds of times a second; over Bluetooth that many output reports could jam the link
  (§§ on the 2026-12-12 freeze). The driver's thread only records the latest request; `pump()` sends it, at most
  RUMBLE_HZ times a second and only when it changed, on the caller's thread (the app's window thread).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from . import xusb

STALE_S = 0.25  # no report for this long while translating: the game gets a neutral pad (see `stale`)
RUMBLE_HZ = 30  # most rumble updates per second sent to the DualSense (latest value wins)


class Translator:
    def __init__(self, send_rumble: Callable[[int, int], None], pad_factory=None) -> None:
        self._send_rumble = send_rumble
        self._factory = pad_factory
        self._pad = None
        self._lock = threading.Lock()
        self.reports = 0
        self.updates_failed = 0
        self.rumble_events = 0  # requests from the game (driver's thread)
        self.rumble_sent = 0  # updates actually sent to the DualSense
        self.last_rumble = (0, 0)  # last value sent
        self._pending: tuple[int, int] | None = None
        self._rumble_lock = threading.Lock()  # the driver's thread writes _pending, pump() takes it
        self._last_rumble_t = -1.0
        self._last_feed = 0.0
        self._neutral = True

    @property
    def running(self) -> bool:
        return self._pad is not None and self._pad.is_open

    def start(self) -> None:
        with self._lock:
            if self.running:
                return
            factory = self._factory
            if factory is None:
                from .vigem import VirtualPad

                factory = VirtualPad.open
            self._pad = factory(on_rumble=self._on_rumble)
            self._neutral = True
            self._last_feed = time.monotonic()

    def player(self) -> int | None:
        pad = self._pad
        return pad.player() if pad is not None and hasattr(pad, "player") else None

    def feed(self, state, t: float | None = None) -> None:
        """One DualSense report (reader thread). Cheap: the pad only talks to the driver when something changed."""
        pad = self._pad
        if pad is None:
            return
        self.reports += 1
        self._last_feed = t if t is not None else time.monotonic()
        self._neutral = False
        if not pad.update(xusb.from_state(state)):
            self.updates_failed += 1

    def neutral(self) -> None:
        """Centre the sticks, release everything (the DualSense went away mid-game)."""
        pad = self._pad
        if pad is not None and not self._neutral:
            pad.update(xusb.XusbReport())
            self._neutral = True

    def stale(self, now: float | None = None) -> bool:
        """Called on a timer: no report for STALE_S → neutral. True if it had to let go."""
        if self._pad is None or self._neutral:
            return False
        if (now if now is not None else time.monotonic()) - self._last_feed >= STALE_S:
            self.neutral()
            return True
        return False

    def _on_rumble(self, large: int, small: int) -> None:  # the driver's thread: record only, never send from here
        self.rumble_events += 1
        if self._pad is not None:
            with self._rumble_lock:
                self._pending = xusb.rumble(large, small)

    def pump(self, now: float | None = None) -> None:
        """Timer tick on the caller's thread: let go if stale, send the game's latest rumble (rate-limited)."""
        now = now if now is not None else time.monotonic()
        self.stale(now)
        with self._rumble_lock:  # take it and clear it as one step: a newer request (often the game's "stop")
            want = self._pending  # written between the two would otherwise be wiped (audit, 2026-12-14)
            if want is None or self._pad is None:
                return
            if want == self.last_rumble:
                self._pending = None
                return
            if now - self._last_rumble_t < 1.0 / RUMBLE_HZ:
                return
            self._pending = None
        self._last_rumble_t = now
        self.last_rumble = want
        self.rumble_sent += 1
        self._send_rumble(*want)

    def stop(self) -> None:
        """Unplug the virtual pad and stop any rumble the game left on. Safe twice."""
        with self._lock:
            pad, self._pad = self._pad, None
            self._pending = None
        if pad is None:
            return
        try:
            pad.update(xusb.XusbReport())
        finally:
            pad.close()
        if self.last_rumble != (0, 0):
            self.last_rumble = (0, 0)
            try:
                self._send_rumble(0, 0)
            except Exception:  # noqa: BLE001
                pass


__all__ = ["RUMBLE_HZ", "STALE_S", "Translator"]
