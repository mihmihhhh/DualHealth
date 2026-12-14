"""The opening undulation (owner, 2026-12-14): the intro's lines MORPH (crests rise, fall and travel, each in its own
phase) fast at first and easing out, and from the end of the morph on they are exactly the background's lines, so the
hand-off needs no trick. The background stays a rigid translating tile (cheap)."""

from __future__ import annotations

import math
import time

import pytest

from dualsense_health.ui import intro, waves

PER, BAND_H, WIN_H = 640, 460.0, 820.0


def _ys(k: int, e: float, n: int = 64) -> list[float]:
    return [waves.line_y(k, s * PER / n, PER, BAND_H, WIN_H, e) for s in range(n)]


def test_the_morph_factor_starts_at_one_falls_monotonically_and_is_exactly_zero_at_the_end():
    assert waves.morph(0.0) == 1.0 and waves.morph(-1.0) == 1.0
    prev = 1.0
    for i in range(1, 500):
        e = waves.morph(i * 0.01)
        assert 0.0 <= e <= prev + 1e-15, f"never rises (t={i * 0.01})"
        if i * 0.01 < waves.MORPH_END:
            assert e < prev, "strictly falling until it is over"
        prev = e
    assert waves.morph(waves.MORPH_END) == 0.0 and waves.morph(60.0) == 0.0
    assert waves.MORPH_END < intro.HANDOFF_AT, "over before the earliest hand-off"
    assert waves.MORPH_END <= waves.SETTLED_S, "no-intro starts (settle_waves) are past it too"


def test_it_eases_out_exponentially_then_tapers_smoothly():
    for t in (0.2, 0.7, 1.2):  # the pure exponential stretch: 1/e per MORPH_TAU
        assert waves.morph(t + waves.MORPH_TAU) / waves.morph(t) == pytest.approx(math.exp(-1), rel=1e-9)
    # the speed is the (negative) derivative, continuous everywhere, 0 at the end: no kink when the morph stops
    for t in (0.01, 0.5, 1.0, 2.0, 2.3, 2.9, 3.5, 3.99):
        h = 1e-6
        numeric = -(waves.morph(t + h) - waves.morph(t - h)) / (2 * h)
        assert numeric == pytest.approx(waves.morph_rate(t), rel=1e-4, abs=1e-8)
    assert waves.morph_rate(waves.MORPH_END - 1e-6) < 1e-6 and waves.morph_rate(waves.MORPH_END + 1) == 0.0
    rates = [waves.morph_rate(i * 0.01) for i in range(0, 400)]
    assert all(b <= a + 1e-12 for a, b in zip(rates, rates[1:], strict=False)), "the morph speed only ever falls"
    assert waves.morph_rate(1.0) < 0.3 * waves.morph_rate(0.0), "whips at the start, calm by 1 s"


def test_the_phases_advance_so_the_crests_travel_along_the_ribbon():
    """A line's crest (its highest point) moves along x as the morph runs, fast at first and then ever more slowly."""
    for k in (0, 3, 6):
        crest_x = []
        for i in range(0, 41):
            ys = _ys(k, waves.morph(i * 0.1), 256)
            crest_x.append(max(range(len(ys)), key=lambda j: -ys[j]) / 256 * PER)  # smallest y = highest
        moves = [abs((b - a + PER / 2) % PER - PER / 2) for a, b in zip(crest_x, crest_x[1:], strict=False)]
        assert sum(moves[:10]) > 120, f"line {k}: the crest travels far in the first second"
        assert sum(moves[10:20]) < sum(moves[:10]), f"line {k}: ... then slower"
        still = moves[int(waves.MORPH_END * 10) :]
        assert all(m < 1e-9 for m in still), "nothing moves after the morph (the tile does)"


def test_each_line_has_its_own_phase_and_the_lines_peel_apart_and_return():
    assert len({round(waves.morph_phases(k)[0], 6) for k in range(waves.LINES)}) == waves.LINES, "a phase per line"
    assert any(waves.morph_phases(k)[0] > 0 for k in range(waves.LINES))

    def spread(e: float) -> float:  # how far apart the lines are, at a few places
        out = 0.0
        for s in range(0, PER, PER // 16):
            col = [waves.line_y(k, s, PER, BAND_H, WIN_H, e) for k in range(waves.LINES)]
            out += max(col) - min(col)
        return out / 16

    seq = [spread(waves.morph(i * 0.1)) for i in range(0, 41)]
    assert max(seq) > 1.15 * seq[-1], "the lines breathe apart (more than the resting ribbon) ..."
    steps = [b - a for a, b in zip(seq, seq[1:], strict=False)]
    assert any(d < 0 for d in steps) and any(d > 0 for d in steps), (
        "... and come together again: not a one-way drift"
    )
    assert seq[-1] == pytest.approx(spread(0.0)), "and rest where the background rests"


def test_the_amplitude_swells_at_the_start_and_settles():
    def height(e: float) -> float:
        return max(abs(y - BAND_H / 2) for k in range(waves.LINES) for y in _ys(k, e, 128))

    assert height(1.0) > 1.2 * height(0.0)
    tallest = WIN_H * (0.03 + 0.0075 * (waves.LINES - 1)) * 1.45  # the biggest line's two sines, at rest
    assert height(1.0) <= waves.MAX_E * tallest + (waves.LINES / 2) * 3.2 + 1e-6, "bounded by MAX_E"
    # the tallest line, swollen, still fits the band (0.28 of the window above and below the centre)
    big = max(abs(y - BAND_H / 2) for k in range(waves.LINES) for y in _ys(k, 1.0, 256))
    assert big < BAND_H / 2, "the swell stays inside the lines' band"


def test_the_hand_off_has_no_difference_in_shape_position_or_speed():
    """From MORPH_END on the intro's lines (line_y with e = morph(t)) ARE the background's (e = 0), at the earliest
    hand-off and at every later one, and they move at the same speed (the translation is the shared clock)."""
    for handoff in (waves.MORPH_END + 0.01, intro.HANDOFF_AT, 5.0, 7.5):
        e = waves.morph(handoff)
        assert e == 0.0
        for k in range(waves.LINES):
            for s in range(0, PER, 37):
                assert waves.line_y(k, s, PER, BAND_H, WIN_H, e) == waves.line_y(k, s, PER, BAND_H, WIN_H), "position"
        # speed of a point on a line: d/dt of line_y(k, s + offset(t)) must equal the background's px/s
        h = 1 / 240
        for k, (speed, per) in ((0, (1.0, 640)), (1, (-0.62, 474))):
            def y(t, k=k, speed=speed, per=per):
                off = waves.offset(t, speed, per)
                return waves.line_y(k, 100 + off, per, BAND_H, WIN_H, waves.morph(t))

            def y_bg(t, k=k, speed=speed, per=per):
                off = waves.offset(t, speed, per)
                return waves.line_y(k, 100 + off, per, BAND_H, WIN_H)

            v, v_bg = (y(handoff + h) - y(handoff - h)) / (2 * h), (y_bg(handoff + h) - y_bg(handoff - h)) / (2 * h)
            assert v == pytest.approx(v_bg, abs=1e-6)


def test_a_few_instants_before_the_end_the_gap_to_the_background_is_already_tiny():
    """The taper is smooth, so the intro does not 'snap' onto the background: the last half second closes the gap
    without a step (largest per-frame change of the gap at 30 fps)."""
    worst, prev = 0.0, None
    for i in range(0, 181):
        t = 3.2 + i / 30
        gap = max(abs(waves.line_y(k, s, PER, BAND_H, WIN_H, waves.morph(t)) - waves.line_y(k, s, PER, BAND_H, WIN_H))
                  for k in range(waves.LINES) for s in range(0, PER, 40))
        if prev is not None:
            worst = max(worst, abs(gap - prev))
        prev = gap
    assert worst < 4.0, f"largest per-frame step of the gap: {worst:.2f} px"
    assert prev == 0.0


def test_the_background_stays_rigid_and_cheap():
    """The background draws the e = 0 shape only (tiles / bg.js): its tiles are built with the resting line_y."""
    from pathlib import Path

    js = (Path(waves.__file__).parent / "view3d" / "web" / "js" / "bg.js").read_text(encoding="utf-8")
    assert "morph" not in js.lower() and "requestAnimationFrame" not in js, "no per-frame JS in the page"
    assert waves.morph(40.0) == 0.0, "reduced motion (t = 40): the still frame is the resting ribbon"


# ---------------------------------------------------------------------------------------------- the Qt renderer
@pytest.fixture(scope="module")
def app():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from dualsense_health.ui import theme

    a = QApplication.instance() or QApplication([])
    yield a
    theme.apply(a, "dark")


@pytest.mark.parametrize("mode", ["dark", "light"])
def test_the_vector_lines_equal_the_tiles_once_the_morph_is_over(app, mode):
    """paint_morph at e = 0 draws what the cached tiles draw (same sample grid), to within anti-aliasing."""
    from PySide6.QtGui import QColor, QImage, QPainter

    from dualsense_health.ui import theme
    from dualsense_health.ui.ambient import WaveRenderer

    theme.apply(app, mode)
    w, h = 800, 500
    r = WaveRenderer(gain=2.6)
    imgs = []
    for fn in ("paint", "paint_morph"):
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(theme.BG))
        q = QPainter(img)
        t = waves.MORPH_END + 0.5
        if fn == "paint":
            r.paint(q, w, h, 1.0, 0, 100, t, 1.0)
        else:
            r.paint_morph(q, w, h, 0, 100, t, 1.0)
        q.end()
        imgs.append(img)
    total = diff = worst = 0
    for yy in range(100, 100 + 280, 2):
        for xx in range(0, w, 2):
            a, b = imgs[0].pixelColor(xx, yy), imgs[1].pixelColor(xx, yy)
            d = abs(a.red() - b.red())
            total += 1
            diff += d
            worst = max(worst, d)
    assert diff / total < 1.0, f"mean pixel difference {diff / total:.2f}"
    assert worst < 40, f"worst pixel difference {worst}"


def test_an_undulating_frame_is_cheap(app):
    """~9 lines x ~170 points as vector paths: a few ms for the whole 1280x820 frame, only during the intro."""
    from PySide6.QtGui import QImage, QPainter

    from dualsense_health.ui import theme
    from dualsense_health.ui.ambient import WaveRenderer

    theme.apply(app, "dark")
    img = QImage(1280, 820, QImage.Format.Format_ARGB32_Premultiplied)
    r = WaveRenderer(gain=2.6)
    q = QPainter(img)
    r.paint_morph(q, 1280, 820, 0, 130, 0.3, 1.0)  # (builds the trig grid)
    t0 = time.perf_counter()
    for i in range(30):
        r.paint_morph(q, 1280, 820, 0, 130, 0.1 * i, 1.0)
    per = (time.perf_counter() - t0) / 30
    q.end()
    assert per < 0.012, f"{per * 1000:.1f} ms per frame"
