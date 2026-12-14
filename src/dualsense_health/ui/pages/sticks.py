"""Sticks: two dials on the stage. Check drift / range from the actions; fix from the 'Fix' menu (guided flows)."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ... import i18n
from ...device import bt_range_ok
from ...diagnostics import cause as cz
from ...diagnostics.sticks import analyse_circularity, analyse_rest
from ...i18n import mark, store, tr
from ...protocol.constants import Transport
from ...protocol.input_report import ControllerState
from .. import theme
from ..cue_flow import CueFlow
from ..cue_menu import CueMenu
from ..design import Pill, eased, fade_in, run
from ..hub import ControllerHub
from ..widgets.stick_plot import StickPlot
from .calibrate_card import CalibrateCard
from .common import actions_bar, clear_badge, flat_menu, hint, label, menu_pill, verdict_badge, why
from .flow_fx import STEP_CSS, OneOff
from .range_card import RangeCard

REST_SECONDS = 10  # PROJECT_NOTES §8
# the shared result words (UX audit P2-11/12/13); the detail sentence says what exactly (tooltip, status line)
DRIFT_LABELS = {"good": mark("Drift · good"), "watch": mark("Drift · worth a look"),
                "bad": mark("Drift · needs attention")}  # shown through tr(DRIFT_LABELS[verdict])
COVER_MIN = 90  # % of the edge a range check must cover to judge the stick (below: "retest", never "weak")
COVER_DONE = 95  # % at which the live line says both sticks are done
RANGE_LABELS = {"good": mark("Range · good"), "watch": mark("Range · worth a look"),
                "bad": mark("Range · needs attention")}  # shown through tr(RANGE_LABELS[verdict])
IDLE_SLOT = 56  # the slot under the dials: the instruction line (two lines at most); a card hangs from it
CARD_W = 700  # a flow card is no wider than a comfortable measure
CARD_H = 161  # what a flow card needs (step, result, buttons, footnote); the dials leave this much room below them
OFF_CENTRE_PCT = 2.5  # a stick resting further out than this is "off centre": the same line the Overview chip draws
CHIP_H = 26  # the two result chips under each dial, reserved for the same reason
FLOW_BUSY = tr("Finish or cancel the calibration first.")
REST_TIP = tr("Measures how far each stick rests from the centre and how much it wobbles, for 10 seconds. Put the "
              "controller down, thumbs off. A ±1 flicker at rest is normal.")
RANGE_TIP = tr("Circle both sticks along their edge to see whether each one reaches the full range.")


def side_name(side: str) -> str:
    """'left' / 'right' (the code's ids) as the word to show."""
    return tr("Left") if side == "left" else tr("Right")


def stick_name(side: str) -> str:
    return tr("Left stick") if side == "left" else tr("Right stick")


def rest_where(r) -> str:
    """Where a stick rests, in words: "5 % low", "3 % high and left" (y grows downwards on the controller)."""
    words = {"down": tr("low"), "up": tr("high"), "left": tr("left"), "right": tr("right"),
             "up-left": tr("high and left"), "up-right": tr("high and right"),
             "down-left": tr("low and left"), "down-right": tr("low and right")}
    return tr("{pct:.0f} % {where}", pct=r.offset_pct, where=words.get(r.direction, "")).strip()


class SticksPage(QWidget):
    def controller_busy(self) -> bool:
        """The sticks are being measured: they must not also steer the app (circling them walked focus onto the
        page list and switched pages mid-check)."""
        return getattr(self, "mode", None) is not None or self.calibrate.busy() or self.range_fix.busy()

    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 28)  # the bottom bar overlaps the page's last ~25 px on short windows
        lay.setSpacing(8)

        # The one place for the current instruction: under the dials. The drift countdown and the range prompt appear
        # here (UX audit P3-6). A flow card hangs from the same spot, OVER the free space under the dials, so the dials
        # keep their size and place whatever opens or closes (UX explore #6, audit P2-2). One-off messages fade after
        # ~6 s (P2-4).
        self.status = label("", "instruction")
        self.status.setStyleSheet(STEP_CSS)  # one step down: a sentence fits one line (UX explore #22)
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.status.setVisible(False)
        self.say = OneOff(self.status)
        # a spacer above the dials as tall as the slot below them, so the dials sit in the true middle of the page
        # (owner, 2026-12-13: "the joysticks aren't centred"). Shrinks first on short windows (_fit_top_pad).
        self.top_pad = QWidget()
        self.top_pad.setFixedHeight(0)  # sized from the visible height (_fit_top_pad)
        lay.addWidget(self.top_pad)
        # equal gaps above and below the dials; the one below is never less than the card needs, so a card that opens
        # always has room and the dials are sized for it from the start (they never change when it appears)
        self._gap_above, self._gap_below = QWidget(), QWidget()  # widgets, so both take an equal share of the extra
        lay.addWidget(self._gap_above, 1)

        plots = QHBoxLayout()
        plots.setSpacing(80)
        plots.addStretch(1)
        self.cards: dict[str, dict] = {}
        for side in i18n.visual(("left", "right")):
            col = QVBoxLayout()
            col.setSpacing(8)
            plot = StickPlot(side_name(side))
            plot.setMinimumSize(210, 200)  # grows with the window (4K), shrinks on small screens; never clipped
            plot.setMaximumSize(560, 620)
            plot.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            rest, circ = QLabel(""), QLabel("")
            rest_d, circ_d = QLabel(""), QLabel("")  # long explanations: tooltips only (kept for tests/tools)
            rest_d.hide()
            circ_d.hide()
            col.addWidget(plot, 1)
            chip_row = QWidget()  # fixed height: the chips fade in without moving the dial (UX audit P2-2)
            chip_row.setFixedHeight(CHIP_H)
            chips = QHBoxLayout(chip_row)
            chips.setContentsMargins(0, 0, 0, 0)
            chips.setSpacing(8)
            chips.addStretch(1)
            chips.addWidget(rest)
            chips.addWidget(circ)
            chips.addStretch(1)
            col.addWidget(chip_row)
            holder = QWidget()  # a column no wider than its dial, so the pair stays together on wide windows
            holder.setLayout(col)
            holder.setMaximumWidth(560)  # = the dial's own maximum: no slack, so the pair is exactly centred (#29)
            holder.setMaximumHeight(620 + CHIP_H + 8)  # likewise from top to bottom
            holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            plots.addWidget(holder, 3)
            self.cards[side] = {"plot": plot, "rest": rest, "rest_d": rest_d, "circ": circ, "circ_d": circ_d}
        plots.addStretch(1)
        # the dials take most of a tall window up to their maximum size; past that the room is split evenly above and
        # below them, so the pair stays centred on 2560 px screens too (UX explore #29)
        stage = QWidget()
        stage_lay = QVBoxLayout(stage)
        stage_lay.setContentsMargins(0, 0, 0, 0)
        stage_lay.setSpacing(0)
        stage_lay.addStretch(1)
        stage_lay.addLayout(plots, 1000)
        stage_lay.addStretch(1)
        lay.addWidget(stage, 12)

        # guided fixes: one card at a time, hanging from the top of the slot under the dials (not in the layout, so
        # opening one moves nothing). They are children of the page, placed by _place_cards.
        self.calibrate = CalibrateCard(hub)
        self.range_fix = RangeCard(hub)
        for card in (self.calibrate, self.range_fix):
            card.setParent(self)
            card.hide()
            card.installEventFilter(self)  # shown/hidden/resized → keep it in place, focus in/out
        self._focus = 0.0  # 0 = no card (big dials), 1 = a card open (dials make room): see _fit_top_pad
        self._focus_anim = eased(self, self._set_focus, theme.DURATION_SLOW)
        self.slot = QWidget()
        self.slot.setFixedHeight(IDLE_SLOT)
        self.slot.installEventFilter(self)
        slot_lay = QHBoxLayout(self.slot)
        slot_lay.setContentsMargins(0, 0, 0, 0)
        inner = QWidget()  # no wider than a comfortable measure; the two stretches keep it centred
        inner.setMaximumWidth(720)
        slot_col = QVBoxLayout(inner)
        slot_col.setContentsMargins(0, 0, 0, 0)
        slot_col.addWidget(self.status)
        slot_col.addStretch(1)
        slot_lay.addStretch(1)
        slot_lay.addWidget(inner, 100)
        slot_lay.addStretch(1)
        lay.addWidget(self.slot)
        lay.addWidget(self._gap_below, 1)

        self.rest_btn = Pill(tr("Check drift"))
        self.circ_btn = Pill(tr("Check range"))
        self.circ_btn.setObjectName("secondary")
        # each item says when to use it (UX audit P3-11); the two that need the USB cable say so before the click
        # over Bluetooth (P2-21), see _refresh_transport
        self.fix_btn = menu_pill(tr("Fix"), [
            (self._fix_text("centre"), lambda: self._open_flow(self.calibrate, self.calibrate.advance)),
            (self._fix_text("range"), lambda: self._open_flow(self.range_fix, self.range_fix.advance)),
            ("-", None),
            (tr("Quick fine-tune · small offset, hands off"),
             lambda: self._open_flow(self.calibrate, self.calibrate.start_fine)),
            (tr("Centre from flicks · stick wanders after use"),
             lambda: self._open_flow(self.calibrate, self.calibrate.start_landing)),
        ])
        menu = self.fix_btn.menu_
        menu.setToolTipsVisible(True)
        items = [a for a in menu.actions() if not a.isSeparator()]
        self._fix_items = {"centre": items[0], "range": items[1]}
        fine_tip = tr("Nudges the stored centre until both sticks rest dead centre. Use it when a stick rests "
                      "a little off.")
        flick_tip = tr("Teaches the centre from a few flicks. Use it when a stick rests somewhere different after "
                       "you have used it.")
        items[2].setToolTip(fine_tip)
        items[3].setToolTip(flick_tip)
        menu.aboutToShow.connect(self._refresh_transport)
        self._restore_menu = flat_menu(menu.addMenu(tr("Restore an earlier calibration")))
        self._restore_menu.aboutToShow.connect(self._fill_restore_menu)
        self.cue_menu = CueMenu(hub, self.fix_btn.menu_, self.fix_btn)  # the light-cue choice ends the Fix list
        self.actions = actions_bar(self.fix_btn, self.circ_btn, self.rest_btn)
        self._hint_usb = tr("Thumbs off for the drift check.\nA ±1 flicker at rest is normal.")
        self.hint = hint(self._hint_usb)

        self.mode: str | None = None
        self._parked: list = []  # result cards waiting for Keep that stepped aside for a check
        self.points: dict[str, list[tuple[int, int]]] = {"left": [], "right": []}
        self.rest_btn.clicked.connect(self.start_rest)
        self.circ_btn.clicked.connect(self.toggle_circ)
        hub.state.connect(self.on_state)
        hub.disconnected.connect(self._on_disconnected)
        hub.connected.connect(self._on_connected)
        self._stopped_msg: str | None = None  # the "you left" note waits for the page to come back (UX audit P2-4)
        # a calibration card starts and ends on its own: poll so the two checks follow it (UX audit P2-3)
        self._sync = QTimer(self, interval=250)
        self._sync.timeout.connect(self._sync_actions)
        self._sync.start()
        from ..activity import activity

        activity().park_while_away(self._sync)  # nobody sees it while minimised (§95)
        self._sync_actions()
        self._refresh_transport()
        self.countdown = QTimer(self)
        self.countdown.timeout.connect(self._count)
        self._left = 0
        # optional light-bar guidance (Settings ▸ Light cues): one cue per check, ended on every way out
        self._cue_rest = CueFlow(hub, "sticks_drift")
        self._cue_range = CueFlow(hub, "sticks_range")

    # ------------------------------------------------------------------------------- state of the controls
    def _usb(self) -> bool:
        """True unless the connected controller is on Bluetooth (an offline page keeps its normal wording)."""
        ds = self.hub.ds
        return ds is None or ds.transport is Transport.USB

    def _fix_text(self, kind: str) -> str:
        usb = self._usb() if hasattr(self, "hub") else True
        if kind == "centre":
            return (tr("Recalibrate centre · rests off-centre, start here") if usb else
                    tr("Recalibrate centre · needs the USB cable"))
        ok = usb or bt_range_ok()  # range works over Bluetooth where tested (temporary; Keep needs the cable)
        return (tr("Recalibrate range · stick stops short of the edge") if ok else
                tr("Recalibrate range · needs the USB cable"))

    def _refresh_transport(self) -> None:
        """Over Bluetooth the two calibrations that need the cable say so BEFORE the click: disabled, with the reason as
        a tooltip and a short faint line (UX audit P2-21). Quick fine-tune, centre from flicks and Restore work."""
        usb = self._usb()
        for kind, act in self._fix_items.items():
            ok = usb or (kind == "range" and bt_range_ok())
            act.setText(self._fix_text(kind))
            act.setEnabled(ok)
            act.setToolTip("" if ok else tr("Needs the USB cable for now. Over Bluetooth use Quick fine-tune or "
                                            "Centre from flicks."))
        if not usb:
            needs = (tr("Centre calibration needs the USB cable.") if bt_range_ok() else
                     tr("Centre and range calibration need the USB cable."))
            self.hint.setText(tr("Thumbs off for the drift check.") + "\n" + needs)
        else:
            self.hint.setText(self._hint_usb)

    def _flow_busy(self) -> bool:
        return any(c.busy() or getattr(c, "_persisting", False) for c in (self.calibrate, self.range_fix))

    def _sync_actions(self) -> None:
        """Check drift / Check range follow what is running: never while a calibration is in progress, and never two
        checks at once (UX audit P2-3). The tooltip says why before anyone clicks."""
        busy = self._flow_busy()
        if self.mode == "rest":
            rest_on = circ_on = False
        elif self.mode == "circ":
            rest_on, circ_on = False, True  # the range button is now "Done"
        else:
            rest_on = circ_on = not busy
        self.rest_btn.setEnabled(rest_on)
        self.circ_btn.setEnabled(circ_on)
        why_not = FLOW_BUSY if (busy and self.mode is None) else ""
        self.rest_btn.setToolTip(why_not or REST_TIP)
        self.circ_btn.setToolTip(why_not or (RANGE_TIP if self.mode != "circ" else tr("Stop and show the result.")))

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        view = self.parentWidget()
        compact = (view.height() if view is not None else self.height()) < 520
        self._compact = compact
        self.layout().setSpacing(2 if compact else 8)  # every pixel counts above the bottom bar
        for card in (self.calibrate, self.range_fix):
            card.set_compact(compact)
        self._fit_top_pad()
        self._place_cards()

    def _card_h(self) -> int:
        return CARD_H - (14 if getattr(self, "_compact", False) else 0)

    def _fit_top_pad(self) -> None:
        """The dials sit in the true vertical middle (owner, 2026-12-13) and never change size or place when a flow
        card opens (UX explore #6): the card hangs over the room under the dials, and that room is reserved from the
        start, so the dial size depends on the window alone. The room below is `CARD_H` less the slot and the
        page's bottom margin; the gap above matches it so the dials stay centred. On a short window the gap above
        closes and the top spacer gives way first (the dials keep their minimum). Sized from the VISIBLE height (the
        scroll viewport)."""
        view = self.parentWidget()
        avail = view.height() if view is not None else self.height()
        # The room under the dials exists only while a card is open (self._focus 0 → 1, animated): at rest the dials
        # are as big as the window allows; opening a fix shrinks them smoothly so the card gets the stage, a
        # "focus" effect the owner liked (2026-12-13, kept on purpose). Closing it grows them back.
        room = round(max(0, self._card_h() - IDLE_SLOT - 28) * getattr(self, "_focus", 0.0))
        # the gap above only mirrors the card's room while the window is tall enough; on a short one (930 x 600) it
        # closes, so the dials sit as high as they can and the card still ends inside the page, above the buttons
        above = round(room * min(1.0, max(0.0, (avail - 480) / 100)))
        self._gap_above.setMinimumHeight(above)
        self._gap_below.setMinimumHeight(room)
        # the top spacer takes whatever is left once everything else is at its smallest, so the page never needs a
        # scroll bar the window could have avoided (the mirror of slot + chip row is its upper limit)
        self.top_pad.setFixedHeight(0)
        self.layout().invalidate()
        need = self.layout().minimumSize().height()
        pad = max(0, min(IDLE_SLOT + CHIP_H + 8, avail - need))
        self.top_pad.setFixedHeight(pad)
        self.layout().invalidate()

    def _place_cards(self) -> None:
        """A card hangs from the top of the slot, centred, no wider than CARD_W."""
        if not self.slot.isVisible() and self.slot.height() == 0:
            return
        w = max(300, min(CARD_W, self.width() - 40))
        top = self.slot.mapTo(self, self.slot.rect().topLeft()).y()
        for card in (self.calibrate, self.range_fix):
            h = card.layout().totalHeightForWidth(w)
            # a sentence that needs two lines makes the card taller: it grows upwards, never out of the page
            card.setGeometry((self.width() - w) // 2, min(top, self.height() - h - 2), w, h)
            card.raise_()

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if obj is self.parentWidget() and ev.type() == QEvent.Type.Resize:
            self._fit_top_pad()
        elif obj is self.slot and ev.type() in (QEvent.Type.Move, QEvent.Type.Resize):
            self._place_cards()  # the layout settled: the card hangs from the slot's new top
        elif obj in (self.calibrate, self.range_fix) and ev.type() == QEvent.Type.Show:
            QTimer.singleShot(0, self._place_cards)
            self._focus_to(1.0)
        elif obj in (self.calibrate, self.range_fix) and ev.type() == QEvent.Type.Hide:
            QTimer.singleShot(0, lambda: self._focus_to(0.0) if all(
                c.isHidden() for c in (self.calibrate, self.range_fix)) else None)
        return False

    def _focus_to(self, target: float) -> None:
        if theme.REDUCED_MOTION or not self.isVisible():
            self._focus_anim.stop()
            self._set_focus(target)
        elif abs(self._focus - target) > 0.001:
            run(self._focus_anim, self._focus, target)

    def _set_focus(self, v: float) -> None:
        self._focus = float(v)
        self._fit_top_pad()
        self._place_cards()

    def _on_connected(self, _info) -> None:
        self.say.clear()  # a one-off message from before the reconnect is stale
        self._refresh_transport()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        view = self.parentWidget()
        if view is not None and not getattr(self, "_watching_view", False):
            self._watching_view = True
            view.installEventFilter(self)  # the visible height decides the spacer (_fit_top_pad)
        self._fit_top_pad()
        self._place_cards()
        if self._stopped_msg:  # "You left" was written while away: show it now, then let it fade
            self.say.say(self._stopped_msg)
            self._stopped_msg = None
        else:
            self.say.clear()
        self._refresh_transport()
        self._sync_actions()

    def _stop_checks(self, message: str) -> None:
        self._cue_rest.end()
        self._cue_range.end()
        self.countdown.stop()
        self.hub.end_recording()
        self.mode = None
        self._cards_enabled(True)
        self.circ_btn.setText(tr("Check range"))
        self._unpark()
        self._sync_actions()
        if message:
            self.say.say(message)

    def _on_disconnected(self, _reason: str) -> None:
        if self.mode is None and not self.countdown.isActive():
            return
        self._stop_checks(tr("Disconnected during the test, so there's no result. Reconnect and try again."))

    def hideEvent(self, e) -> None:  # noqa: N802
        """A drift or range check never finishes unseen: leaving the page stops it (UX audit P1-1)."""
        super().hideEvent(e)
        if self.mode is None and not self.countdown.isActive():
            return
        self._stop_checks("")
        self._stopped_msg = tr("Stopped because you left Sticks. Run it again when you're ready.")
        self.say.keep(self._stopped_msg)  # waits, unfaded, for the page to come back

    # ------------------------------------------------------------------------------------- flows
    def _quiet_cards(self) -> None:
        """A drift or range check is starting: a finished/undone flow card goes away, one waiting for Keep stays but
        can't start anything until the check is over (two tests reading the same stick, UX audit P2-3)."""
        for card in (self.calibrate, self.range_fix):
            card.close_quietly()
            if card.isVisible() and not card.keep.isHidden():
                card.hide()  # it hangs where the check's instruction goes: step aside, come back when the check ends
                self._parked.append(card)
        self._cards_enabled(False)

    def _unpark(self) -> None:
        for card in self._parked:
            card.show()
            fade_in(card)
        self._parked = []

    def _cards_enabled(self, on: bool) -> None:
        for card in (self.calibrate, self.range_fix):
            if not card.busy() and not getattr(card, "_persisting", False):  # never mid-save verification
                card.go.setEnabled(on)

    def _open_flow(self, flow, start) -> None:
        busy = next((f for f in (self.calibrate, self.range_fix) if f is not flow and f.busy()), None)
        if busy is not None or self.mode is not None:
            self.say.say(tr("Finish or undo the one that's running first."))
            return
        for other in (self.calibrate, self.range_fix):
            if other is not flow:
                other.hide()
        if not flow.isVisible():
            flow.show()
            fade_in(flow)
        self.say.keep("")  # the card takes the instruction's place: never two lines on top of each other
        flow.note.show()
        start()

    def _fill_restore_menu(self) -> None:
        """Snapshots of the controller's own calibration values (taken on every connect and before each change)."""
        from ...storage import calibration_values

        menu = self._restore_menu
        menu.clear()
        info = self.hub.info
        snaps = calibration_values.snapshots(info.mac)[::-1][:8] if info else []
        current = None
        if self.hub.ds is not None:
            try:
                current = self.hub.ds.read_calibration_values()
            except (OSError, ValueError, AttributeError):
                current = None
        if not snaps:
            menu.addAction(tr("Nothing saved yet")).setEnabled(False)
            return
        for snap in snaps:
            v = snap["values"]
            when = i18n.fmt_datetime(snap["when"], "dd MMM  HH:mm")
            vals = {"when": when, "lx": v["LX"], "ly": v["LY"], "rx": v["RX"], "ry": v["RY"]}
            if v == current:
                menu.addAction(tr("{when}   ·   centre L {lx}/{ly}  R {rx}/{ry}   ·   in use now",
                                  **vals)).setEnabled(False)
            else:
                menu.addAction(tr("{when}   ·   centre L {lx}/{ly}  R {rx}/{ry}", **vals),
                               lambda snap=snap: self._open_flow(
                                   self.calibrate, lambda: self.calibrate.start_restore(snap)))

    # ------------------------------------------------------------------------------------- live
    def on_state(self, s: ControllerState) -> None:
        cover = {}
        for side, x, y, pressed in (("left", s.left_x, s.left_y, s.buttons.l3),
                                    ("right", s.right_x, s.right_y, s.buttons.r3)):
            self.cards[side]["plot"].set_pos(x, y, pressed)
            if self.mode == "circ":
                self.points[side].append((x, y))
                r = analyse_circularity(self.points[side])
                self.cards[side]["plot"].sector_radius = r.sector_radius
                cover[side] = r.coverage_pct
        if cover and time.monotonic() >= getattr(self, "_cover_said_at", 0.0) + 0.25:
            # say how far round each stick has gone, live, so a half circle is noticed while circling, not after
            # (owner, 2026-12-13: tests must tell you when you're not doing it right)
            self._cover_said_at = time.monotonic()
            if all(c >= COVER_DONE for c in cover.values()):
                self.say.keep(tr("Both sticks went all the way round. Press Done."))
                self._cue_range.show("done")  # green: enough, you can stop
            else:
                if any(c > 3 for c in cover.values()):
                    self._cue_range.show("go")  # blue while circling
                self.say.keep(tr("Circle both sticks slowly along the edge.   Left {left:.0f}%  ·  Right {right:.0f}%",
                                 left=cover["left"], right=cover["right"]))

    # ------------------------------------------------------------------------------------- drift
    def start_rest(self) -> None:
        if self.mode is not None or self.hub.ds is None:
            return
        if self._flow_busy():  # a calibration is running: two tests would read the same stick (UX audit P2-3)
            self.say.say(FLOW_BUSY)
            return
        self.mode = "rest"
        self._cue_rest.begin("ready")  # white: put it down
        self._quiet_cards()
        self.hub.begin_recording()  # every report (250 Hz), so short jitter spikes are not missed
        self._left = REST_SECONDS
        self._anchor = None
        self._sync_actions()
        self.say.keep(tr("Put it down. Thumbs off.   {secs}", secs=self._left))
        self.countdown.start(1000)

    def _moved_since_start(self) -> bool:
        s = self.hub.latest()
        if s is None:
            return False
        now = (s.left_x, s.left_y, s.right_x, s.right_y)
        if self._anchor is None:
            self._anchor = now
            return False
        return max(abs(a - b) for a, b in zip(now, self._anchor, strict=True)) > 6

    def _count(self) -> None:
        if self._moved_since_start():  # smart: a touched stick restarts the countdown instead of a bad result
            self.hub.end_recording()
            self.hub.begin_recording()
            self._left = REST_SECONDS
            self._anchor = None
            self.say.keep(tr("Moved. Starting again… thumbs off.   {secs}", secs=self._left))
            self._cue_rest.show("ready")  # not still yet: white again
            return
        self._cue_rest.show("stop")  # still: red, hands off, while it measures
        self._left -= 1
        if self._left > 0:
            self.say.keep(tr("Put it down. Thumbs off.   {secs}", secs=self._left))
            return
        self.countdown.stop()
        self.mode = None
        samples = self.hub.end_recording()
        self.points = {"left": [(s.left_x, s.left_y) for s in samples],
                       "right": [(s.right_x, s.right_y) for s in samples]}
        cal = self.hub.info.calibration if self.hub.info else None
        gyro = [math.sqrt(sum(v * v for v in cal.gyro_dps(s.gyro_raw))) for s in samples] if cal else None
        moved = False
        reasons: list[str] = []
        resting: list[str] = []
        for side in ("left", "right"):
            pts = self.points[side]
            c = self.cards[side]
            if not pts:
                continue
            r = analyse_rest(pts, gyro)
            moved |= r.touched
            off = not r.touched and not r.stuck and r.offset_pct > OFF_CENTRE_PCT
            if r.touched:
                verdict_badge(c["rest"], "watch", tr("Drift · retest"))
            elif r.stuck:
                verdict_badge(c["rest"], "bad", tr("Sensor fault"))
            elif off and r.verdict.value == "good":
                # it doesn't wander, but it does not rest at the centre: never "Drift · good" for that (UX explore #2)
                verdict_badge(c["rest"], "watch", tr("Steady · rests {where}", where=rest_where(r)))
            else:
                verdict_badge(c["rest"], r.verdict.value, tr(DRIFT_LABELS[r.verdict.value]))
            diag = cz.for_rest(side_name(side), r)  # hardware or not (§53)
            numbers = (tr("Offset {offset:.1f}% · jitter {jitter:.1f}%", offset=r.offset_pct, jitter=r.jitter_pct)
                       if r.stuck else
                       tr("Offset {offset:.1f}% · jitter {jitter:.1f}% · suggested deadzone {deadzone}%",
                          offset=r.offset_pct, jitter=r.jitter_pct, deadzone=r.suggested_deadzone_pct))
            detail = (f"{r.summary(stick_name(side))}\n{numbers}"
                      + (f"\n{diag.line()}" if diag.cause not in (cz.Cause.NONE, cz.Cause.UNSURE) else ""))
            c["rest"].setToolTip(detail)
            c["rest_d"].setText(detail)
            c["plot"].trail = pts
            self._record_rest(side, r, off, detail)
            if r.verdict.value != "good" and not r.touched:
                reasons.append(r.summary(stick_name(side)))
            elif off and not r.touched:
                resting.append(tr("{stick} rests {where}.", stick=stick_name(side), where=rest_where(r)))
        if moved:
            self._cue_rest.end()  # a moved controller is a retest, not a result
        else:
            self._cue_rest.done()
        if moved:
            self.say.keep(tr("The controller moved. Try again with it flat on a table."))
        elif resting:  # steady but off centre: say where it rests, and where to put it right
            self.say.keep(" ".join([*resting, *([why(reasons)] if reasons else []),
                                    tr("Fix ▸ Recalibrate centre.")]))
        else:
            self.say.keep(why(reasons))
        self._cards_enabled(True)
        self._unpark()
        self._sync_actions()

    def _record_rest(self, side: str, r, off: bool, detail: str) -> None:
        """The drift check's result on the controller's known-issues record (health/issues.py). A moved
        controller is a retest, not a finding."""
        from ...health import issues

        if r.touched:
            return
        name = side.capitalize()
        if r.stuck:
            issues.report_problem(
                self.hub,
                f"stick:{side}:sensor",
                "bad",
                store("{name} stick sensor not responding", name=name),
                detail,
                "sticks_test",
            )
            return
        verdict = "watch" if off and r.verdict.value == "good" else r.verdict.value
        title = (store("{name} stick rests off centre", name=name) if verdict != "good" and off else
                 store("{name} stick drifts", name=name) if verdict != "good"
                 else store("{name} stick centred and steady", name=name))
        issues.report_result(self.hub, f"stick:{side}:drift", verdict, title, detail, "sticks_test")

    # ------------------------------------------------------------------------------------- range
    def toggle_circ(self) -> None:
        if self.mode != "circ":
            if self.mode is not None:
                return
            if self._flow_busy():  # (UX audit P2-3)
                self.say.say(FLOW_BUSY)
                return
            self.mode = "circ"
            self._cue_range.begin("ready")  # white: get ready; blue once the sticks move
            self._quiet_cards()
            self.points = {"left": [], "right": []}
            self.circ_btn.setText(tr("Done"))
            self._sync_actions()
            self.say.keep(tr("Circle both sticks slowly along the edge."))
            return
        self.mode = None
        self.circ_btn.setText(tr("Check range"))
        self._cards_enabled(True)
        self._unpark()
        self._sync_actions()
        self.say.keep("")
        short = []
        for side in ("left", "right"):
            r = analyse_circularity(self.points[side])
            c = self.cards[side]
            c["plot"].sector_radius = r.sector_radius
            if r.coverage_pct < COVER_MIN:  # not a weak stick: the circle wasn't finished
                verdict_badge(c["circ"], "watch", tr("Range · retest"))
                short.append(tr("{side} {pct:.0f} %", side=side_name(side), pct=r.coverage_pct))
            else:
                verdict_badge(c["circ"], r.verdict.value, tr(RANGE_LABELS[r.verdict.value]))
            diag = cz.for_range(side_name(side), r)
            numbers = {"error": r.error_pct, "coverage": r.coverage_pct, "reach": r.min_radius,
                       "angle": r.weakest_angle_deg}
            circ_line = (tr("Circularity error {error:.1f}% · coverage {coverage:.0f}% · min reach {reach:.2f}, "
                            "weakest near {angle}°", **numbers) if r.weakest_angle_deg is not None else
                         tr("Circularity error {error:.1f}% · coverage {coverage:.0f}% · min reach {reach:.2f}",
                            **numbers))
            detail = circ_line + (f"\n{diag.line()}" if diag.cause is not cz.Cause.NONE else "")
            c["circ"].setToolTip(detail)
            c["circ_d"].setText(detail)
            if r.coverage_pct >= COVER_MIN:  # a finished circle is a result; an unfinished one only says "retest"
                from ...health import issues

                name = side.capitalize()
                issues.report_result(self.hub, f"stick:{side}:range", r.verdict.value,
                                     store("{name} stick doesn't reach the edge", name=name)
                                     if r.verdict.value != "good"
                                     else store("{name} stick reaches the edge", name=name), detail, "sticks_test")
        if short:
            self._cue_range.end()  # an unfinished circle is a retest, not a result
            self.say.say(tr("Circle the whole edge, then check again.   {which}", which="  ·  ".join(short)))
        else:
            self._cue_range.done()

    def clear(self) -> None:
        self.say.clear()
        for c in self.cards.values():
            c["plot"].sector_radius = None
            c["plot"].trail = []
            c["plot"].update()
            for k in ("rest", "circ"):
                clear_badge(c[k])
            c["rest_d"].setText("")
            c["circ_d"].setText("")
