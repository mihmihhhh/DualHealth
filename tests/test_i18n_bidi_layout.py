"""Right-to-left details, bidi isolates, layout that follows the language, plural hygiene, stick names."""

import json
import re
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication

from dualsense_health import i18n
from dualsense_health.i18n.languages import LANGUAGES

SRC = Path(__file__).resolve().parents[1] / "src" / "dualsense_health"
CATALOGS = SRC / "i18n" / "catalogs"


@pytest.fixture
def lang():
    """Switch language inside a test and always come back to English, left to right."""

    from dualsense_health.ui import theme

    app = QApplication.instance() or QApplication([])
    theme.apply(app, "dark")

    def use(code):
        i18n.set_language(code)
        i18n.apply_direction(app)

    yield use
    i18n.set_language("en")
    app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)


# ------------------------------------------------------------------------------------------------ catalog hygiene
def test_plural_catalog_entries_are_only_used_through_trn():
    """A key whose catalog entry is a plural dict, looked up with tr(), silently shows English ("2 more")."""
    cat = json.loads((CATALOGS / "de.json").read_text(encoding="utf-8"))
    plural = {k for k, v in cat.items() if isinstance(v, dict)}
    assert plural
    source = "\n".join(p.read_text(encoding="utf-8") for p in SRC.rglob("*.py"))
    wrong = [k for k in plural if re.search(r"(?<![\w.])tr\(\s*[\"']" + re.escape(k) + r"[\"']", source)]
    assert not wrong, wrong


def test_every_trn_message_is_plural_in_every_catalog():
    source = "\n".join(p.read_text(encoding="utf-8") for p in SRC.rglob("*.py"))
    keys = set(re.findall(r"(?<![\w.])trn\(\s*\"([^\"]+)\"", source))
    assert keys
    for code in LANGUAGES:
        if code == i18n.DEFAULT:
            continue
        cat = json.loads((CATALOGS / f"{code}.json").read_text(encoding="utf-8"))
        flat = [k for k in keys if k in cat and not isinstance(cat[k], dict)]
        assert not flat, (code, flat[:3])


# ------------------------------------------------------------------------------------------------ bidi
def test_arabic_numbers_and_units_keep_their_order(lang):
    lang("ar")
    shown = i18n.tr("Signal {hz} Hz", hz=360)
    assert f"{i18n.LRI}360 Hz{i18n.PDI}" in shown  # one left-to-right run: "360 Hz", not "Hz 360"
    assert i18n.bidi("80–90%") == f"{i18n.LRI}80–90%{i18n.PDI}"
    # markup and entities are left alone
    assert i18n.bidi("<b>Hz</b> &amp; x") == f"<b>{i18n.LRI}Hz{i18n.PDI}</b> &amp; {i18n.LRI}x{i18n.PDI}"


def test_other_languages_are_untouched(lang):
    for code in ("en", "de", "ja"):
        lang(code)
        assert i18n.bidi("80–90% · 360 Hz") == "80–90% · 360 Hz"
        assert i18n.LRI not in i18n.tr("Signal {hz} Hz", hz=360)


def test_stored_arabic_text_is_found_again(lang):
    lang("ar")
    stored = i18n.tr("Signal {hz} Hz", hz=360)  # saved with the marks, as a result stored in Arabic would be
    assert i18n.strip_bidi(stored) == stored.replace(i18n.LRI, "").replace(i18n.PDI, "")
    # text saved in Arabic (with the marks) is found by its template and comes back the same
    assert i18n.tr_stored(stored) == stored
    english = i18n.tr_stored("Left motor is weak")
    assert i18n.LRI not in english and english != "Left motor is weak"  # a stored English title, translated


def test_stored_titles_use_the_most_specific_template(lang):
    """"L1 is bouncing" once matched the generic "{name} {value}" template and stayed English in every language."""
    for code in ("de", "pl", "ja", "ar"):
        lang(code)
        want = i18n.strip_bidi(i18n.tr("{name} is bouncing", name="L1"))
        assert i18n.strip_bidi(i18n.tr_stored("L1 is bouncing")) == want
        assert i18n.tr_stored("L1 is bouncing") != "L1 is bouncing"


# ------------------------------------------------------------------------------------------------ names
@pytest.mark.parametrize("code", [c for c in LANGUAGES if c != "en"])
def test_stick_names_are_translated_whatever_the_spelling(lang, code):
    from dualsense_health.health.analysis import stick_name

    lang(code)
    left, right = i18n.tr("Left stick"), i18n.tr("Right stick")
    assert left != "Left stick" and right != "Right stick", code
    assert [stick_name(s) for s in ("left", "Left", " LEFT ")] == [left] * 3
    assert [stick_name(s) for s in ("right", "Right", "RIGHT")] == [right] * 3


def test_stick_name_english_is_unchanged(lang):
    from dualsense_health.health.analysis import stick_name

    lang("en")
    assert (stick_name("left"), stick_name("Right"), stick_name("x")) == ("Left stick", "Right stick", "X stick")


# ------------------------------------------------------------------------------------------------ painted widgets
def _drawn_text_rects(widget, monkeypatch):
    """Where a widget draws its text: (text, QRectF) for every QPainter.drawText(rect, flags, text) it makes. Qt's own
    flip of Left alignment in a right-to-left window is applied to the rectangle, as it would be on screen."""
    seen = []
    real = QPainter.drawText

    def spy(self, *args):
        if len(args) == 3 and isinstance(args[2], str):
            rect, flags, text = QRectF(args[0]), int(args[1].value if hasattr(args[1], "value") else args[1]), args[2]
            fm = self.fontMetrics()
            adv = fm.horizontalAdvance(text)
            rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft and not flags & int(
                Qt.AlignmentFlag.AlignAbsolute.value)
            right = bool(flags & int(Qt.AlignmentFlag.AlignRight.value)) != (rtl and not flags & 4)
            if flags & int(Qt.AlignmentFlag.AlignHCenter.value):
                x = rect.center().x() - adv / 2
            elif right or (rtl and not flags & 3):
                x = rect.right() - adv
            else:
                x = rect.left()
            seen.append((text, QRectF(x, rect.top(), adv, rect.height())))
        return real(self, *args)

    monkeypatch.setattr(QPainter, "drawText", spy)
    widget.grab()
    return seen


@pytest.mark.parametrize("code", ["en", "ar"])
def test_the_wordmark_is_inside_its_widget_in_both_directions(lang, code, monkeypatch):
    from dualsense_health.ui.brand import BrandMark

    lang(code)
    mark = BrandMark()
    rects = dict(_drawn_text_rects(mark, monkeypatch))
    assert set(rects) == {"Dual", "Health"}
    for text, r in rects.items():
        assert r.left() >= -0.5 and r.right() <= mark.width() + 0.5, (code, text, r, mark.width())
    assert rects["Dual"].right() <= rects["Health"].left() + 1  # read left to right in every language


def test_the_notice_bar_mirrors_its_click_zones(lang):
    from PySide6.QtWidgets import QWidget

    from dualsense_health.ui.notice import NoticeBar

    for code, at_right in (("en", True), ("ar", False)):
        lang(code)
        host = QWidget()
        bar = NoticeBar(host)
        bar.resize(420, 40)
        view, close = bar._zones()
        assert (close.center().x() > view.center().x() > bar.width() / 2) if at_right else \
            (close.center().x() < view.center().x() < bar.width() / 2), code  # View and x: at the end edge


def test_the_switch_knob_mirrors(lang):
    from dualsense_health.ui.pages.settings_page import Switch

    for code, on_is_right in (("en", True), ("ar", False)):
        lang(code)
        sw = Switch(True)
        img = sw.grab().toImage()
        half = img.width() // 2

        def light(x0, x1, img=img):
            return sum(QColor(img.pixel(x, y)).lightness() for x in range(x0, x1) for y in range(img.height()))

        # on = a light track with a dark knob: the half that holds the knob is the darker one
        assert (light(half, img.width()) < light(0, half)) == on_is_right, code


# ---------------------------------------------------------------------------------------- layout follows the language
def test_the_light_cue_line_has_room_for_its_longest_text_in_every_language(lang):
    from PySide6.QtGui import QFontMetrics

    from dualsense_health.ui import cue_hint, theme

    for code in LANGUAGES:
        lang(code)
        w = cue_hint.hint_width()
        assert cue_hint.WIDTH <= w <= cue_hint.MAX_WIDTH, code
        fm = QFontMetrics(theme.ui_font(12))
        longest = max(fm.horizontalAdvance(i18n.tr(t)) for t in cue_hint.LINES)
        assert longest + 24 <= w, (code, longest, w)  # nothing is cut off, in any of the 12


def test_settings_gives_up_its_margins_before_it_scrolls(tmp_path, monkeypatch, lang):
    """A language with taller letters needs a few px more than English: the margins go first, not a scroll bar."""
    from dualsense_health.sim.driver import AppDriver

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    for code in ("ja", "zh_CN", "hi"):
        lang(code)
        d = AppDriver("healthy", mode="dark", size=(1280, 820))
        try:
            page = d.page("Settings")
            d.pump(0.5)
            sa = page.parentWidget()
            while sa is not None and sa.metaObject().className() != "QScrollArea":
                sa = sa.parentWidget()
            assert sa is None or sa.verticalScrollBar().maximum() == 0, code
        finally:
            d.close()
