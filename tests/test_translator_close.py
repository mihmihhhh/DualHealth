"""Closing the window while the translator is on asks first (owner, 2026-12-14, item 18): a game would lose its
controller. Real window on the simulator, the virtual pad faked, the question answered by the test."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from dualsense_health.translator import notice  # noqa: E402
from dualsense_health.ui import main_window  # noqa: E402


class _Pad:
    kind = "x360"

    def __init__(self, on_rumble=None, **_kw):
        self.is_open = True

    def update(self, _report):
        return True

    def player(self):
        return 1

    def close(self):
        self.is_open = False


@pytest.fixture
def drv(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings

    settings.save("intro", False)
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy", mode="dark", size=(1100, 900))
    d.window.translator.engine._factory = lambda **kw: _Pad(**kw)
    yield d
    d.window.translator.engine.stop()
    d.close()


def _ask(monkeypatch, answer):
    """`answer`: the button's words (never its position: Windows adds "Keep it running" first, §99), or None."""
    seen = []

    def fake(_parent, title, text, choices, cancel):
        seen.append((title, text, list(choices), cancel))
        return None if answer is None else list(choices).index(answer)

    monkeypatch.setattr(main_window, "ask_choice", fake)
    return seen


def test_no_question_when_the_translator_is_off(drv, monkeypatch):
    seen = _ask(monkeypatch, None)
    drv.window.close()
    assert seen == [] and drv.window.isHidden()


def test_asks_in_plain_words_with_the_safe_answer_last(drv, monkeypatch):
    drv.window.translator.engine.start()
    seen = _ask(monkeypatch, None)
    drv.window.close()
    title, text, choices, cancel = seen[0]
    assert title == notice.CLOSE_TITLE == "Your game will lose its controller."
    # Windows can hand the pad to the background tracker, so it offers that first (§99); elsewhere only "Close anyway"
    keep = [notice.CLOSE_KEEP] if notice.background_supported() else []
    assert choices == [*keep, notice.CLOSE_ANYWAY] and cancel == notice.CLOSE_STAY
    assert text == (notice.CLOSE_TEXT_BACKGROUND if keep else notice.CLOSE_TEXT)


def test_cancel_or_esc_keeps_the_window_and_the_controller(drv, monkeypatch):
    tr = drv.window.translator
    tr.engine.start()
    _ask(monkeypatch, None)  # Cancel, Esc and the dialog's own close button all answer None
    drv.window.close()
    assert drv.window.isVisible() and tr.engine.running
    assert not getattr(drv.window, "_shut_down", False)


def test_close_anyway_closes_and_the_pad_goes(drv, monkeypatch):
    tr = drv.window.translator
    tr.engine.start()
    _ask(monkeypatch, notice.CLOSE_ANYWAY)
    drv.window.close()
    assert drv.window.isHidden() and not tr.engine.running and drv.window._shut_down


def test_quitting_or_logging_off_never_asks(drv, monkeypatch):
    drv.window.translator.engine.start()
    seen = _ask(monkeypatch, None)
    drv.window.shutdown_once()  # aboutToQuit / Windows sign-out: nobody could answer
    assert seen == [] and not drv.window.translator.engine.running
    drv.window.close()
    assert seen == []


# ------------------------------------------------------------------------------------------ with a tracker (B)
def _with_tracker(drv, monkeypatch, keep_ok=True):
    tr = drv.window.translator
    calls = []
    monkeypatch.setattr(tr, "close_needs_asking", lambda: True)
    monkeypatch.setattr(tr, "can_keep_running", lambda: True)
    monkeypatch.setattr(tr, "keep_running_after_close", lambda: calls.append("keep") or keep_ok)
    monkeypatch.setattr(tr, "close_anyway", lambda: calls.append("anyway"))
    return calls


def test_keep_it_running_is_the_first_answer_and_lets_the_window_close(drv, monkeypatch):
    calls = _with_tracker(drv, monkeypatch)
    seen = _ask(monkeypatch, notice.CLOSE_KEEP)
    drv.window.close()
    _title, text, choices, cancel = seen[0]
    assert choices == [notice.CLOSE_KEEP, notice.CLOSE_ANYWAY] and cancel == notice.CLOSE_STAY
    assert "keeps its controller" in text  # the plain promise
    assert calls == ["keep"] and drv.window.isHidden()


def test_keep_it_running_that_cannot_hand_over_keeps_the_window(drv, monkeypatch):
    calls = _with_tracker(drv, monkeypatch, keep_ok=False)
    _ask(monkeypatch, notice.CLOSE_KEEP)
    drv.window.close()
    assert calls == ["keep"] and drv.window.isVisible()  # the tracker didn't take it: nothing is lost


def test_close_anyway_with_a_tracker_available_turns_it_off(drv, monkeypatch):
    calls = _with_tracker(drv, monkeypatch)
    _ask(monkeypatch, notice.CLOSE_ANYWAY)
    drv.window.close()
    assert calls == ["anyway"] and drv.window.isHidden()


def test_cancel_with_a_tracker_available_does_nothing(drv, monkeypatch):
    calls = _with_tracker(drv, monkeypatch)
    _ask(monkeypatch, None)
    drv.window.close()
    assert calls == [] and drv.window.isVisible()
