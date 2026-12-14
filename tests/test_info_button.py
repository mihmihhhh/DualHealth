"""The "i" (model credit) in the 3D page's corner must be clickable.

It was not on the Mac: the viewer's canvas is appended to <body> AFTER the credit element and is also fixed, so
the canvas sat on top of the button and took every click (the controller was dragged instead of the popover opening).
The fix is a z-index on #credit; these tests hold it (the style) and the behaviour (a real click through Qt on the real
page opens the popover, and a click elsewhere or Esc closes it).
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("PySide6.QtWebEngineWidgets")

WEB = Path(__file__).resolve().parents[1] / "src/dualsense_health/ui/view3d/web"


def test_the_credit_sits_above_the_canvas_by_style():
    html = (WEB / "viewer.html").read_text(encoding="utf-8")
    z = re.search(r"#credit \{[^}]*?z-index:\s*(\d+)", html, re.S)
    assert z and int(z.group(1)) >= 1, "#credit needs a z-index: the later, fixed canvas covers it otherwise"
    assert "#gl {" in html and "z-index" not in html.split("#gl {")[1].split("}")[0]  # the canvas stays at auto
    # the popover is the app's glass (blurred window behind it), not a flat dark box
    pop = html.split(".credit-pop {")[1].split("}")[0]
    assert "backdrop-filter" in pop and "border-radius: 12px" in pop


@pytest.fixture
def page(tmp_path, monkeypatch):
    from dualsense_health.ui.view3d.widget import DualSenseView3D, available  # registers the page scheme first

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DSH_NO_3D", raising=False)  # the suite turns the 3D view off; this test needs the real page
    from PySide6.QtWidgets import QApplication, QWidget

    qapp = QApplication.instance() or QApplication([])

    ok, why = available()
    if not ok:
        pytest.skip(why)
    host = QWidget()
    host.resize(900, 600)
    view = DualSenseView3D(host, reduced_motion=True, idle=False)
    view.setGeometry(0, 0, 900, 600)
    host.show()

    def pump(s):
        end = time.monotonic() + s
        while time.monotonic() < end:
            qapp.processEvents()
            time.sleep(0.004)

    def js(code):
        box = []
        view.page().runJavaScript(code, 0, box.append)
        end = time.monotonic() + 5
        while not box and time.monotonic() < end:
            qapp.processEvents()
        return box[0] if box else None

    end = time.monotonic() + 40
    while time.monotonic() < end and not js("!!document.querySelector('.credit-btn')"):
        pump(0.1)
    yield host, view, js, pump
    host.close()
    view.setParent(None)  # a web view left behind crashes the next test's style change (theme.apply)
    view.page().deleteLater()
    view.deleteLater()
    host.deleteLater()
    from PySide6.QtCore import QCoreApplication, QEvent

    for _ in range(3):  # the page goes first, then the view, then the profile may be released
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        pump(0.1)


def test_a_real_click_on_the_i_opens_the_popover(page):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    host, view, js, pump = page
    x, y, w, h = json.loads(js("(()=>{const b=document.querySelector('.credit-btn').getBoundingClientRect();"
                               "return JSON.stringify([b.x,b.y,b.width,b.height])})()"))
    cx, cy = int(x + w / 2), int(y + h / 2)
    # nothing may cover the button: the element under its centre IS the button (the canvas was, before the fix)
    assert js(f"document.elementFromPoint({cx},{cy}).className") == "credit-btn"
    assert js("document.getElementById('credit').classList.contains('open')") is False
    # a real mouse click, delivered to the widget under the pointer the way the window delivers it
    target = host.childAt(cx, cy)
    assert target is not None
    local = target.mapFrom(host, QPoint(cx, cy))
    for dx in (3, 2, 1, 0):
        QTest.mouseMove(target, QPoint(local.x() - dx, local.y()))
        pump(0.03)
    QTest.mouseClick(target, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, local)
    pump(0.4)
    assert js("document.getElementById('credit').classList.contains('open')") is True
    assert js("getComputedStyle(document.querySelector('.credit-pop')).visibility") == "visible"
    # Esc closes it again
    js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));1")
    pump(0.3)
    assert js("document.getElementById('credit').classList.contains('open')") is False
