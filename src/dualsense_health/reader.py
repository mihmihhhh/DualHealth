"""Background reader thread: owns the HID handle, publishes the latest immutable state and link stats."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from .device import DeviceError, DualSense
from .protocol.constants import COMMON_OFFSET_BT, COMMON_OFFSET_USB, Transport
from .protocol.input_report import ControllerState, ReportError, parse_input_report, seq_modulo


@dataclass(frozen=True, slots=True)
class LinkStats:
    reports: int
    dropped: int  # gaps detected via the sequence number (8-bit over USB, 4-bit over Bluetooth)
    rate_hz: float


class Reader:
    def __init__(
        self,
        device: DualSense,
        on_state: Callable[[ControllerState], None] | None = None,
        on_disconnect: Callable[[str], None] | None = None,
        on_raw: Callable[[bytes, int], None] | None = None,
    ) -> None:
        self.device = device
        self._on_state = on_state
        self._on_raw = on_raw  # (raw report, offset of the common block) for the health recorder; must be fast
        self._on_disconnect = on_disconnect
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="dualsense-reader", daemon=True)
        self._lock = threading.Lock()
        self._latest: ControllerState | None = None
        self._reports = 0
        self._dropped = 0
        self._window: deque[float] = deque()  # report times in the last second (popleft is O(1))

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        self._thread.join(timeout)

    @property
    def latest(self) -> ControllerState | None:
        with self._lock:
            return self._latest

    def stats(self) -> LinkStats:
        with self._lock:
            w = self._window
            cutoff = time.monotonic() - 1.0  # prune here too: when reports STOP (a jammed Bluetooth link) nothing
            while w and w[0] < cutoff:  # else ever prunes, and the last good rate would be shown forever
                w.popleft()
            rate = (len(w) - 1) / (w[-1] - w[0]) if len(w) > 1 and w[-1] > w[0] else 0.0
            return LinkStats(self._reports, self._dropped, rate)

    def _run(self) -> None:
        last_seq: int | None = None
        while not self._stop.is_set():
            try:
                raw = self.device.read_raw(timeout_ms=250)
            except DeviceError as exc:
                if self._on_disconnect:
                    self._on_disconnect(str(exc))
                return
            if raw is None:
                continue
            try:
                state = parse_input_report(raw)
            except ReportError:
                continue
            if self._on_raw:
                self._on_raw(raw, COMMON_OFFSET_USB if state.transport is Transport.USB else COMMON_OFFSET_BT)
            now = time.monotonic()
            with self._lock:
                if last_seq is not None:
                    gap = (state.seq - last_seq) % seq_modulo(state.transport)
                    if gap > 1:
                        self._dropped += gap - 1
                last_seq = state.seq
                self._reports += 1
                self._latest = state
                self._window.append(now)
                cutoff = now - 1.0
                while self._window and self._window[0] < cutoff:
                    self._window.popleft()
            if self._on_state:
                self._on_state(state)
