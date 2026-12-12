"""Drive the real app on simulated controllers and screenshot each flow (no hands needed).

Usage: uv run python tools/agent_demo.py [out_dir]
"""

from __future__ import annotations

import sys
from pathlib import Path

from dualsense_health.sim.driver import AppDriver

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "<local media folder>/ds/agent").expanduser()


def calibration_flow() -> None:
    d = AppDriver("offset")
    sticks = d.page("Sticks")
    card = sticks.calibrate
    sticks._open_flow(card, card.advance)  # Fix ▸ Recalibrate centre: measure before (3 s), then begin
    d.pump(3.4)
    for corner in ("top-left", "top-right", "bottom-left", "bottom-right"):
        print("  wizard:", card.step.text()[:70])
        for side in ("left", "right"):
            d.sim.flick_from(side, corner)
        d.pump(1.0)  # samples by itself after the flick
    d.pump(3.4)  # measure after
    print("  result:", card.result.text().replace("\n", " | "))
    d.shot(OUT / "1_calibration.png")
    d.close()


def chatter_flow() -> None:
    d = AppDriver("chatter")
    page = d.page("Buttons")
    page.toggle_bounce()  # start (Cross selected by default)
    for _ in range(20):
        d.sim.press("cross", 70)
        d.pump(0.14)
    page.toggle_bounce()  # finish
    print("  bounce:", page.bounce_result.text(), "|", page.bounce_detail.text())
    d.shot(OUT / "2_chatter.png")
    d.close()


def dead_motor_flow() -> None:
    d = AppDriver("dead-motor")
    page = d.page("Triggers")
    page.start_motor_test()
    d.pump(7)
    print("  L2:", page.ui["l2"]["mdetail"].text())
    print("  R2:", page.ui["r2"]["mdetail"].text())
    d.shot(OUT / "3_dead_motor.png")
    d.close()


def weak_range_flow() -> None:
    import math

    d = AppDriver("weak-range")
    page = d.page("Sticks")
    page.toggle_circ()
    for i in range(3 * 72):  # 3 slow turns of both sticks
        a = 2 * math.pi * i / 72
        for side in ("left", "right"):
            d.sim.move_stick(side, math.cos(a), -math.sin(a))
        d.pump(0.012)
    for side in ("left", "right"):
        d.sim.release_stick(side)
    page.toggle_circ()
    print("  left :", page.cards["left"]["circ_d"].text())
    print("  right:", page.cards["right"]["circ_d"].text())
    d.shot(OUT / "4_weak_range.png")
    d.close()


def full_buttons_flow() -> None:
    d = AppDriver("healthy")
    page = d.page("Buttons")
    for name in ("cross", "circle", "square", "triangle", "dpad_up", "dpad_down", "dpad_left", "dpad_right", "l1", "r1",
                 "l3", "r3", "create", "options", "ps", "touchpad", "mute"):
        d.sim.press(name, 90)
        d.pump(0.18)
    d.sim.set_triggers(255, 255)
    d.pump(0.2)
    d.sim.set_triggers(0, 0)
    d.pump(0.5)
    print("  checklist:", page.progress.text())
    d.shot(OUT / "5_buttons.png")
    d.close()


if __name__ == "__main__":
    for name, fn in (("calibration (offset)", calibration_flow), ("bounce test (chatter)", chatter_flow),
                     ("motor test (dead R2 motor)", dead_motor_flow), ("range check (weak sector)", weak_range_flow),
                     ("buttons checklist (healthy)", full_buttons_flow)):
        print(name)
        fn()
    print("screenshots in", OUT)
