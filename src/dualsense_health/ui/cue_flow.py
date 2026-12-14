"""Light-bar cues for one test flow (diagnostics/light_cues.py has the rules; this is how a page uses them).

    self._cue = CueFlow(hub, "buttons_bounce")      # once, in the page's __init__
    self._cue.begin("ready")                         # the test starts: white, "get ready"
    self._cue.show("go")                             # the moment the person acts: blue
    self._cue.done()                                 # a result: green for a moment, then the light is put back
    self._cue.end()                                  # cancel, leaving the page, anything that is not a result

Everything does nothing when the setting is off or the light bar isn't confirmed (LightCue checks both once, at
`begin`), so a page calls it unconditionally. `end()` is safe to call at any time, twice, or after a disconnect, and the
controller disconnecting ends it by itself. A flow that must show a phase a little later (white for a moment, then
blue) says so with `then=`.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer

from ..diagnostics import light_cues

READY_MS = 1200  # how long "get ready" stays before a timed test's real colour
DONE_HOLD_MS = 1800  # green is shown this long before the light goes back: end() would otherwise hide it at once


class CueFlow(QObject):
    def __init__(self, hub, test: str) -> None:
        super().__init__()
        self.hub = hub
        self.test = test
        self.cue: light_cues.LightCue | None = None
        self._gen = 0  # a delayed phase from an earlier run must never fire into a later one
        self._later = QTimer(self, singleShot=True)
        self._later.timeout.connect(self._fire_later)
        self._pending: tuple[int, str] | None = None
        self._hold = QTimer(self, singleShot=True)
        self._hold.timeout.connect(self.end)
        self._following = False
        disconnected = getattr(hub, "disconnected", None)
        if disconnected is not None:
            disconnected.connect(lambda _reason: self.end())

    # ----------------------------------------------------------------------------------------- the flow
    @property
    def active(self) -> bool:
        return self.cue is not None

    def begin(self, phase: str | None = "ready", then: str | None = None, after_ms: int | None = None) -> None:
        """A test starts: a fresh cue (the setting and the confirmed lights are checked now), and its first phase."""
        self.end()
        self._gen += 1
        self.cue = light_cues.LightCue(self.hub, self.test)
        if phase:
            self.show(phase, then, after_ms)

    def show(self, phase: str, then: str | None = None, after_ms: int | None = None) -> None:
        """Show a phase (only when it changes, so a per-frame caller costs nothing). `then` follows after `after_ms`."""
        if self.cue is None:
            return
        if self.cue.shown is not light_cues.PHASES[phase]:
            self.cue.show(phase)
        self._later.stop()
        self._pending = None
        if then:
            self._pending = (self._gen, then)
            self._later.start(READY_MS if after_ms is None else after_ms)

    def sync(self, phase: str | None) -> None:
        """For flows driven by a state that changes on its own (calibration): show `phase`, begin if nothing is
        running yet. Not for finishing: use done() / end()."""
        if phase is None:
            return
        if self.cue is None:
            self.begin(phase)
        else:
            self.show(phase)

    def follow(self, phase: str | None, finished: bool = False) -> None:
        """For a flow that is a state machine polled on a timer (the calibration cards): `phase` is what the current
        state calls for, or None when no step is running. The step ending shows green when it `finished` with a
        result, otherwise the light just goes back (cancelled, failed, left the page)."""
        if phase is not None:
            self.sync(phase)  # (begin() ends the previous cue, which clears the flag: set it afterwards)
            self._following = True
        elif self._following:
            self._following = False
            if finished:
                self.done()
            else:
                self.end()

    def done(self, hold_ms: int | None = None) -> None:
        """The test produced a result: green, held for a moment, then the light goes back."""
        if self.cue is None:
            return
        self._later.stop()
        self._pending = None
        self.show("done")
        self._hold.start(DONE_HOLD_MS if hold_ms is None else hold_ms)

    def end(self) -> None:
        """Put the light bar back now. Safe at any time."""
        self._hold.stop()
        self._later.stop()
        self._pending = None
        self._following = False
        cue, self.cue = self.cue, None
        if cue is not None:
            cue.end()

    def _fire_later(self) -> None:
        pending, self._pending = self._pending, None
        if pending and pending[0] == self._gen and self.cue is not None:
            self.show(pending[1])
