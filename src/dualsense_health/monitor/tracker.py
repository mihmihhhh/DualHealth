"""The background tracker loop (`python -m dualsense_health.monitor`).

Light by design: no UI, reads the controller in batches every 100 ms (the OS buffers the 250 Hz reports, none are
lost) and hands each report to the shared HealthRecorder, which aggregates in memory and writes the history database
once a minute (plus rare events and battery level changes). The app window feeds the same recorder, so history keeps
building whichever process holds the controller. Steps aside whenever the app window is open (lease.py) and when
background tracking is switched off in Settings.

On Windows it also runs the translator (monitor/translate.py, §99) whenever the person left it on: the virtual pad then
lives in this process, window open or closed, so games never see it change. Then it keeps reading the controller even
while the window holds the lease (the window records the history; the tracker only translates), and it exits when
neither recording nor translating is wanted. Anywhere else nothing here changes.
"""

from __future__ import annotations

import signal
import threading
import time

import hid

from ..device import share_with_games, transport_of
from ..health.recorder import HealthRecorder
from ..protocol.constants import (
    FEATURE_CALIBRATION,
    FEATURE_CALIBRATION_SIZE,
    FEATURE_PAIRING,
    FEATURE_PAIRING_SIZE,
    INPUT_BT_FULL,
    INPUT_USB,
    SONY_VID,
    SUPPORTED_PIDS,
    Transport,
)
from ..protocol.feature import parse_mac
from ..storage.history import HistoryStore
from ..translator import notice
from . import lease, power, session_end, settings, turnoff
from .translate import TrackerTranslator

IDLE_POLL_S = 3.0
TRANSLATE_IDLE_S = 1.0  # no controller while a game has the virtual pad: look for it more often (reconnect carries on)
PUMP_MS = 15  # while translating, a read waits at most this long, so a controller that went quiet is let go of in time
CHECK_S = 1.0  # how often to re-read the on/off setting and the app lease
# Open but no usable report for this long = the half-working link (answers, sends nothing: §47, the app's NO_DATA),
# a short-report-only Bluetooth link, or a handle that went quiet over sleep/resume. A DualSense streams without
# pause while connected, so silence is never normal: close and reopen (§71). Reopening re-reads feature 0x05,
# which is what switches a Bluetooth controller to the full report. No report = no recorder = nothing written.
NO_DATA_S = 5.0


class Tracker:
    def __init__(self, store: HistoryStore | None = None, translation: TrackerTranslator | None = None) -> None:
        self.store = store or HistoryStore()
        self.translation = translation or TrackerTranslator(log=lambda text: note(text))
        self.record = True  # False while the window holds the record (or only the translator is on)
        self.dev = None
        self.recorder: HealthRecorder | None = None
        self.cid = "unknown"
        self.product_id = 0
        self._running = True
        self._last_report = 0.0  # monotonic time of the last usable report (or of the open)
        self.watchdog_reopens = 0
        self._wake = threading.Event()  # cuts an idle sleep short when asked to stop
        self._finished = threading.Event()  # set once the last minute is saved and the history closed
        self._exit_handover = False
        self.holdoff = turnoff.Holdoff()  # "Turn off controller" in the app: don't reopen it until PS is pressed again

    def stop(self, *_a) -> None:
        self._running = False
        self._wake.set()

    def end_session(self, wait_s: float = 4.0) -> bool:
        """Windows is logging off or shutting down (session_end.watch, another thread): stop, save the minute in
        memory and close the battery run with handover semantics (whoever holds the controller next continues it),
        and return only once that's written: Windows ends the process right after. True if saved in time."""
        self._exit_handover = True
        self.stop()
        return self._finished.wait(wait_s)

    # ---------------------------------------------------------------------------------------- device
    def _open(self) -> bool:
        pads = [i for i in hid.enumerate(SONY_VID) if i["product_id"] in SUPPORTED_PIDS and i.get("usage") in (0, 5)]
        if self.holdoff.blocks(bool(pads)):  # the app just turned the controller off: let the link go down first
            return False
        for info in pads:
            try:
                share_with_games()  # never hide the controller from games while tracking
                d = hid.device()
                d.open_path(info["path"])
            except OSError:
                return False
            self.dev = d
            self._last_report = time.monotonic()  # the watchdog counts silence from the open
            self.product_id = info["product_id"]
            cid = self._identify(d, info)
            if cid is None:  # never file history under a made-up id: it would split from the owner's record
                try:
                    d.close()
                except (OSError, ValueError):
                    pass
                return False
            self.cid = cid
            transport = transport_of(info)  # bus type, else the path: Windows can say "unknown"
            if transport is Transport.BLUETOOTH:
                # Bluetooth: until something reads feature 0x05 the controller sends the short 0x01 report,
                # which carries no sticks/motion/battery: with the app closed, nothing would ever be recorded
                try:
                    d.get_feature_report(FEATURE_CALIBRATION, FEATURE_CALIBRATION_SIZE + 4)
                except (OSError, ValueError):
                    pass
            self.translation.attach(d, transport)  # a pad that is already plugged in follows this controller
            return True
        return False

    @staticmethod
    def _identify(d, info: dict) -> str | None:
        """The controller's MAC (feature 0x09) keys its history; same value over USB and Bluetooth."""
        for size in (FEATURE_PAIRING_SIZE, FEATURE_PAIRING_SIZE + 4):  # BT appends a CRC32
            try:
                data = bytes(d.get_feature_report(FEATURE_PAIRING, size))
                if len(data) >= 7:
                    return parse_mac(data)
            except (OSError, ValueError):
                continue
        serial = (info.get("serial_number") or "").upper().replace("-", ":")
        return serial if len(serial) == 17 else None  # the Bluetooth address, same MAC; anything else: retry later

    def _end_recording(self, handover: bool = False) -> None:
        if self.recorder is not None:
            self.recorder.close(handover=handover)
            self.recorder = None

    def _close(self, handover: bool = False) -> None:
        self._end_recording(handover)
        self.translation.detach()  # the game gets a neutral pad: nothing held down while the controller is gone
        if self.dev is not None:
            try:
                self.dev.close()
            except (OSError, ValueError):
                pass
        self.dev = None

    # ---------------------------------------------------------------------------------------- loop
    def _drain(self, until: float) -> None:
        """Blocking reads until `until`: the process sleeps in the HID driver and wakes per report. Sleep-polling
        dropped 8–27 % of reports when launchd started us (background timers get stretched past the ~30-report
        hidapi buffer); blocking reads plus the Interactive login-agent priority
        (autostart.py) lose none, and cost about the same CPU."""
        while self.dev is not None:
            left = until - time.monotonic()
            if left <= 0:
                return
            wait_ms = max(1, int(left * 1000))
            translating = self.translation.active
            if translating:
                wait_ms = min(wait_ms, PUMP_MS)
            try:
                r = self.dev.read(78, wait_ms)
            except (OSError, ValueError):
                self._close()  # unplugged / switched off: ends the battery run unless it comes back soon
                return
            off = (1 if r[0] == INPUT_USB else 2 if r[0] == INPUT_BT_FULL else None) if r else None
            if off is None or len(r) < off + 54:
                if translating:
                    self.translation.pump()  # silence: the stale check, and a rumble that was waiting
                if time.monotonic() - self._last_report > NO_DATA_S:
                    self.watchdog_reopens += 1
                    self._close()  # like an unplug: the battery run carries on if reports return within RESUME_S
                    return
                continue
            self._last_report = time.monotonic()
            self._feed(r, off)
            if translating:
                self.translation.report_seen()
                self.translation.feed(r, off)
                self.translation.pump()

    def _feed(self, r, off: int, now: float | None = None) -> None:
        if not self.record:
            return  # the window records (or only the translator is on): never two writers of the same history
        if self.recorder is None:
            transport = "usb" if off == 1 else "bt"
            self.recorder = HealthRecorder(self.store, self.cid, self.product_id, transport, "tracker", now=now)
        self.recorder.feed(r, off, now=now)

    def run(self) -> None:
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        check_at = 0.0
        first = True
        while self._running:
            now = time.monotonic()
            if now >= check_at:  # file checks once a second, not every batch
                check_at = now + CHECK_S
                cfg = settings.load()
                translating = self.translation.sync(cfg)  # the virtual pad follows the settings (Windows only)
                wants_record = bool(cfg["background_tracking"])
                if not wants_record and not notice.wanted(cfg):
                    break  # switched off: exit completely
                app_open = lease.app_is_open()
                if not translating and (first or not app_open) and _show_to_games_again():
                    note("the app had hidden the controller from games and is gone: shown to games again")
                first = False
                self.record = wants_record and not app_open
                if not self.record:
                    self._end_recording(handover=True)  # the app window continues the record (or tracking is off)
                if not self.record and not translating:
                    self._close(handover=True)  # the app window has the controller (or nothing needs it from us)
                    check_at = 0.0
                    self._wake.wait(TRANSLATE_IDLE_S if notice.wanted(cfg) else IDLE_POLL_S)
                    continue
            if self.dev is None and not self._open():
                # no controller: sleep, poll rarely (a stop wakes it); a game holding the virtual pad looks sooner
                self._wake.wait(TRANSLATE_IDLE_S if self.translation.active else IDLE_POLL_S)
                continue
            self._drain(time.monotonic() + CHECK_S)
        try:
            self.translation.shutdown()  # the pad goes, the motors stop, HidHide is undone: before the device closes
            self._close(handover=self._exit_handover)
            self.store.close()
        finally:
            self._finished.set()


LOG_KEEP = 200  # lines


def _show_to_games_again() -> bool:
    """The Xbox translator hides the DualSense from games (HidHide) while the app runs. If the app crashed, take that
    back now rather than at its next start (translator/hidhide.py). A file check when there's nothing to do."""
    from ..translator import hidhide

    return hidhide.recover_quietly()


def note(text: str) -> None:
    """One line in tracker.log beside the pidfile: why a tracker started, skipped or ended. It runs with no window,
    so without this a tracker that quietly ended left no trace (owner's PC, §81). Never raises."""
    import os
    import time as _t

    from . import control

    try:
        log = control.pidfile().with_name("tracker.log")
        lines = log.read_text(encoding="utf-8").splitlines()[-(LOG_KEEP - 1):] if log.exists() else []
        lines.append(f"{_t.strftime('%Y-%m-%d %H:%M:%S')} pid {os.getpid()}: {text}")
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:  # noqa: BLE001 - a log must never stop the tracker
        pass


def claim_single_instance() -> bool:
    """One tracker at a time: a login start and an app start must not both hold the controller."""
    import os

    from . import control

    pid = control.running_pid()
    # From source on Windows, .venv\Scripts\python(w).exe is a small launcher that runs the real Python as a child
    # with the same arguments: control.start() wrote the LAUNCHER's pid, which is this process's parent (§80)
    if pid and pid not in (os.getpid(), os.getppid()):
        note(f"not started: another tracker is running (pid {pid})")
        return False
    control.pidfile().write_text(str(os.getpid()))
    return True


def main(argv: list[str] | None = None) -> None:
    import os
    import sys

    args = sys.argv[1:] if argv is None else argv
    if "--data-dir" in args:  # Windows Run entries can't carry environment variables
        os.environ["DSH_DATA_DIR"] = args[args.index("--data-dir") + 1]
    cfg = settings.load()
    if not (cfg["background_tracking"] or notice.wanted(cfg)):
        note("not started: background tracking is off")
        return
    if not claim_single_instance():
        return
    from .. import applog

    applog.setup("tracker")  # tracebacks for the short note below (logs/tracker.log, §84)
    note(f"started (parent {os.getppid()})")
    try:
        power.opt_out_of_throttling()  # Windows: no efficiency-mode throttling of the reads (no-op elsewhere)
        tracker = Tracker()
        watcher = session_end.watch(tracker.end_session)  # Windows log off / shut down: save first (no-op elsewhere)
        try:
            tracker.run()
        finally:
            if watcher is not None:
                watcher.stop()
    except BaseException as exc:
        import traceback

        note("stopped by an error: " + " | ".join(traceback.format_exception_only(exc)).strip())
        raise
    note("stopped normally")
