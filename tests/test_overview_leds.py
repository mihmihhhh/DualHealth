"""Overview ▸ light-bar menu also holds the player lights and the mute light (owner, 2026-12-14)."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from dualsense_health.ui.widgets import hero3d  # noqa: E402


def test_the_player_patterns_are_the_playstation_ones():
    masks = dict((text, mask) for text, mask in hero3d.PLAYER_PATTERNS)
    assert masks["Off"] == 0 and masks["All five"] == 0b11111
    assert [masks[f"Player {n}"] for n in (1, 2, 3, 4)] == [0b00100, 0b01010, 0b10101, 0b11011]
    assert all(0 <= m <= 0b11111 for m in masks.values())


class _Out:
    def __init__(self, player_leds=0, mute_led=0):
        self.player_leds, self.mute_led = player_leds, mute_led

    def with_(self, **kw):
        return _Out(kw.get("player_leds", self.player_leds), kw.get("mute_led", self.mute_led))


class _Hub:
    def __init__(self):
        self.output = _Out()
        self.sent = []

    def send(self, out):
        self.sent.append(out)
        self.output = out
        return True


def test_picking_sends_the_lights_and_reads_them_back():
    fake = type("H", (), {})()
    fake.hub = _Hub()
    cls = next(c for c in vars(hero3d).values() if isinstance(c, type) and hasattr(c, "_on_leds"))
    cls._on_leds(fake, 0b01010)
    cls._on_mute(fake, 1)
    assert fake.hub.output.player_leds == 0b01010 and fake.hub.output.mute_led == 1
    assert cls._led_state(fake) == (0b01010, 1)
    cls._on_mute(fake, 0)
    assert fake.hub.output.mute_led == 0


def test_no_controller_sends_nothing():
    fake = type("H", (), {})()
    fake.hub = type("Hub", (), {"output": None})()
    cls = next(c for c in vars(hero3d).values() if isinstance(c, type) and hasattr(c, "_on_leds"))
    cls._on_leds(fake, 0b11111)  # must not raise
    assert cls._led_state(fake) == (None, None)
