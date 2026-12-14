"""`DualHealth --smoke-test`: a self-check a packaged build runs on itself, with no controller and no clicking.

It opens the real window on the simulator, waits for the 3D controller on the Overview, switches pages, switches the
language, then closes the window and exits. DualHealth Lite (edition.py) has no Overview and no 3D controller: it checks
instead that there is none (no Overview page, no web engine loaded), then does the same pages, language and quit
(0 = every step passed, 1 = one failed; one JSON line on stdout says which).
It exists because a packaged app can lose a file (the model, a catalog, a Qt library) and still open: this is how the
build script and CI prove it did not. It refuses to run without DSH_DATA_DIR, so it can never touch a real history.
"""

from __future__ import annotations

import json
import os
import sys

TIMEOUT_S = 60


def main(argv: list[str]) -> int:
    if not os.environ.get("DSH_DATA_DIR"):
        print("--smoke-test needs DSH_DATA_DIR (a throwaway folder): it never uses your real data.", file=sys.stderr)
        return 2
    os.environ["DSH_SIMULATED"] = "1"
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from .. import applog, edition, i18n
    from . import theme

    applog.setup("app")
    lite = edition.lite()
    if not lite:
        try:  # registers the dsh3d:// scheme the 3D view is served from: Qt wants it before the QApplication
            from .view3d import widget as _view3d  # noqa: F401
        except Exception:  # noqa: BLE001 - reported below as "3d: false"
            pass
    app = QApplication(["DualHealth"])
    theme.apply(app)
    from .main_window import PAGES, MainWindow

    steps: dict[str, object] = {}
    w = MainWindow(simulate=argv[0] if argv else "offset")
    w.show()
    state = {"phase": "lite" if lite else "3d", "ticks": 0}
    first = "Checkup" if lite else "Overview"  # the dashboard page of this edition

    def finish(code: int) -> None:
        print(json.dumps({"ok": code == 0, **steps}), flush=True)
        os._exit(code)  # nothing of a simulated window needs a slow, polite teardown; the exit code is the result

    def tick() -> None:
        state["ticks"] += 1
        if state["ticks"] * 0.25 > TIMEOUT_S:
            steps["timeout"] = state["phase"]
            finish(1)
        if state["phase"] == "lite":
            steps["edition"] = edition.name()
            steps["no_overview"] = "Overview" not in PAGES and "Overview" not in w.nav.all_items
            steps["no_web_engine"] = not any(m.startswith(("PySide6.QtWebEngine", "dualsense_health.ui.view3d.widget"))
                                             for m in sys.modules)
            if not (steps["no_overview"] and steps["no_web_engine"]):
                finish(1)
            state["phase"] = "pages"
        elif state["phase"] == "3d":
            view = getattr(w.hero, "view", None)
            if view is not None and getattr(view, "is_ready", False):
                steps["3d"] = True
                state["phase"] = "pages"
            elif state["ticks"] > 80 and view is None:
                steps["3d"] = False  # the 2D fallback took over: the model or the viewer files are missing
                finish(1)
        elif state["phase"] == "pages":
            steps["start_page"] = PAGES[w.stack.currentIndex()]
            seen = []
            order = ["Sticks", "Settings", first]
            for name in order:
                w.show_page(PAGES.index(name))
                seen.append(PAGES[w.stack.currentIndex()])
            steps["pages"] = seen
            if seen != order:
                finish(1)
            state["phase"] = "language"
        elif state["phase"] == "language":
            i18n.set_language("en")
            english = i18n.tr("Settings")
            code = i18n.set_language("de")
            german = i18n.tr("Settings")
            steps["language"] = {"code": code, "settings": [english, german]}
            if code != "de" or german == english:
                finish(1)
            i18n.set_language("en")
            state["phase"] = "close"
            w.close()
            QTimer.singleShot(5000, lambda: (steps.setdefault("close", "the app did not quit"), finish(1)))

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(250)
    code = app.exec()  # closing the last window ends the loop: that is the "quits cleanly" step
    if state["phase"] != "close":
        print(f"event loop ended early (code {code}) in phase {state['phase']}", file=sys.stderr)
        return 1
    steps["close"] = f"window closed, app quit (code {code})"
    print(json.dumps({"ok": code == 0, **steps}), flush=True)
    return code
