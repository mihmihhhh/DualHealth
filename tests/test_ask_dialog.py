"""The app's confirmation boxes (design.ask / ask_choice): every answer shows the pointing hand, like the app's other
buttons (owner, 2026-12-15: the Turn off controller question on Windows didn't look clickable)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from dualsense_health.ui import design  # noqa: E402


@pytest.fixture
def seen(monkeypatch):
    """Stands in for the modal exec(): notes each button's words and cursor, then answers with the first button."""
    QApplication.instance() or QApplication([])
    got: list[tuple[str, Qt.CursorShape]] = []

    def fake_exec(box):
        got.extend((b.text(), b.cursor().shape()) for b in box.buttons())
        box.buttons()[0].click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    return got


def test_a_yes_no_question_shows_the_pointing_hand_on_both_answers(seen):
    design.ask(None, "Turn off the controller?", "Press PS to turn it on again.", "Turn off", "Not now")
    assert {text for text, _ in seen} == {"Turn off", "Not now"}
    assert all(shape == Qt.CursorShape.PointingHandCursor for _, shape in seen)


def test_a_question_with_several_answers_shows_it_on_every_one(seen):
    design.ask_choice(None, "Close DualHealth?", "The translator is on.", ["Keep it running", "Close anyway"], "Cancel")
    assert {text for text, _ in seen} == {"Keep it running", "Close anyway", "Cancel"}
    assert all(shape == Qt.CursorShape.PointingHandCursor for _, shape in seen)
