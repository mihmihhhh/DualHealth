"""The light bar's colour choices for the person (Overview ▸ light bar, Sound & light ▸ Side lights). No Qt.

One list, in the engine's own terms: each choice is a steady `LightbarSpec` (or `off`), evaluated by
`profiles.lightbar_rgb`, so the colour the swatch shows, the colour sent to the controller and the colour the 3D model
glows are the same bytes. The pick is remembered in settings (`lightbar_pick`) and put back when the controller
connects while the app is open: it is the person's own choice, made on purpose. "Reset lights" forgets it.

Whites: the DualSense's LEDs are blue-leaning, so the plain full white reads cool; the warm one drops blue.
"""

from __future__ import annotations

from ..i18n import mark
from .profiles import RGB, LightbarSpec, LightProfile, MuteLedSpec, PlayerLedSpec, lightbar_rgb

SETTING = "lightbar_pick"
OFF = "off"
DEFAULT = "blue"  # shown as chosen before anyone picked: Sony's player-1 colour (profiles.BLUE)

# key, label (shown through tr()), colour. `off` has no colour: the strips go dark.
CHOICES: tuple[tuple[str, str, RGB | None], ...] = (
    (OFF, mark("Off"), None),
    ("red", mark("Red"), (255, 0, 0)),
    ("orange", mark("Orange"), (255, 96, 0)),
    ("yellow", mark("Yellow"), (255, 200, 0)),
    ("green", mark("Green"), (0, 255, 0)),
    ("cyan", mark("Cyan"), (0, 220, 255)),
    ("blue", mark("Blue"), (0, 0, 255)),
    ("purple", mark("Purple"), (140, 0, 255)),
    ("pink", mark("Pink"), (255, 0, 160)),
    ("cool_white", mark("Cool white"), (255, 255, 255)),
    ("warm_white", mark("Warm white"), (255, 176, 96)),
)  # fmt: skip
KEYS = tuple(c[0] for c in CHOICES)
WHITES = ("cool_white", "warm_white")


def label_of(key: str) -> str:
    return next((c[1] for c in CHOICES if c[0] == key), key)


def profile_for(key: str) -> LightProfile:
    """The choice as an engine profile: a steady colour, or the strips dark. (Players and mute are not touched.)"""
    colour = next((c[2] for c in CHOICES if c[0] == key), None)
    if key not in KEYS:
        raise ValueError(f"unknown light bar choice {key!r} (have: {', '.join(KEYS)})")
    spec = LightbarSpec("off") if colour is None else LightbarSpec("steady", (colour,))
    return LightProfile(name=f"lightbar_{key}", lightbar=spec, player_leds=PlayerLedSpec("off"),
                        mute_led=MuteLedSpec("off"))


def rgb_for(key: str) -> RGB:
    """The bytes the strips show for this choice (0, 0, 0 = dark)."""
    return tuple(lightbar_rgb(profile_for(key).lightbar, 0.0))  # type: ignore[return-value]


def key_for(rgb) -> str | None:
    """Which choice a lightbar colour is (None: a colour the app set some other way, e.g. a test step)."""
    if rgb is None:
        return None
    rgb = tuple(int(v) for v in rgb)
    return next((k for k in KEYS if rgb_for(k) == rgb), None)


def saved() -> str | None:
    """The remembered pick (a key), else None."""
    try:
        from ..monitor import settings

        v = settings.load().get(SETTING)
    except Exception:  # noqa: BLE001 - settings unreadable: nothing remembered
        return None
    return v if v in KEYS else None


def remember(key: str | None) -> None:
    from ..monitor import settings

    settings.save(SETTING, key if key in KEYS else None)


def apply(hub, key: str, *, remember_it: bool = True) -> bool:
    """Show this choice on the controller (False: none connected). Remembers it unless asked not to."""
    rgb = rgb_for(key)
    ok = hub.send(hub.output.with_(lightbar=rgb))
    if ok and remember_it:
        remember(key)
    return ok


def reapply(hub) -> bool:
    """The controller (re)connected: put the remembered pick back. Nothing remembered: the controller is left alone."""
    key = saved()
    return apply(hub, key, remember_it=False) if key else False


def current(hub) -> str:
    """What the strips show now: the remembered pick when the controller still shows it, else the choice whose
    colour they show, else the default."""
    out = getattr(hub, "output", None)
    key = key_for(getattr(out, "lightbar", None)) if out is not None else None
    return key or saved() or DEFAULT


__all__ = ["CHOICES", "DEFAULT", "KEYS", "OFF", "SETTING", "WHITES", "apply", "current", "key_for", "label_of",
           "profile_for", "reapply", "remember", "rgb_for", "saved"]


# ------------------------------------------------------------------------------------ the controller's other lights
# The five player lights as the PlayStation shows them per player (bit 0 = the leftmost light). One list for every
# picker (the Overview's light-bar menu, Sound & light ▸ Lights). Shown through tr().
PLAYER_PATTERNS = ((mark("Off"), 0b00000), (mark("Player 1"), 0b00100), (mark("Player 2"), 0b01010),
                   (mark("Player 3"), 0b10101), (mark("Player 4"), 0b11011), (mark("All five"), 0b11111))
MUTE_CHOICES = ((mark("Off"), 0), (mark("On"), 1))


def led_state(hub) -> tuple[int | None, int | None]:
    """(player light mask, mute light) as last sent; None where nothing is known."""
    out = getattr(hub, "output", None)
    return (getattr(out, "player_leds", None), getattr(out, "mute_led", None)) if out is not None else (None, None)


def set_players(hub, mask: int) -> bool:
    """Player lights picked: sent to the controller now (not remembered: nothing but the light bar's own pick is
    written to the controller on connect)."""
    out = getattr(hub, "output", None)
    return bool(out is not None and hub.send(out.with_(player_leds=mask & 0x1F)))


def set_mute_light(hub, value: int) -> bool:
    out = getattr(hub, "output", None)
    return bool(out is not None and hub.send(out.with_(mute_led=1 if value else 0)))
