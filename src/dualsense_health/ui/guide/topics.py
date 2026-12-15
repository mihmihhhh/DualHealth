"""What the guide says, one topic per screen. Short and plain: what each feature is for and the clicks that matter,
never every possible move (Help ▸ Questions holds the details). At most about three numbered steps a screen, one or two
sentences each.

Each topic has a title, a line for the contents list, an opening sentence, numbered steps and the figures it shows: a
shot name (art.ShotView, annotated from spec.json) or "controller" (the drawn controller). A step's number is the badge
on the picture where that step happens; a step with no number is a plain paragraph. Built on demand, so a language
change is picked up, and edition and platform decide which topics exist:
- Overview: the full app only (Lite has no 3D controller);
- Compatibility: Windows only (Mac games already understand the DualSense).
Every mention of Create says where it is, as in Help: "Create (the small button left of the touchpad)".
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from ... import edition
from ...i18n import tr


@dataclass(frozen=True)
class Topic:
    key: str
    title: str
    summary: str
    lead: str
    steps: tuple[tuple[int | None, str], ...]
    shots: tuple[str, ...]
    note: str = ""


def create_name() -> str:
    return tr("Create (the small button left of the touchpad)")


def topics(lite: bool | None = None, platform: str | None = None) -> list[Topic]:
    """The topics for this edition and computer, in reading order."""
    lite = edition.lite() if lite is None else lite
    windows = (platform or sys.platform) == "win32"
    out: list[Topic] = []
    if not lite:
        out.append(Topic(
            "overview", tr("Overview"), tr("Your controller in 3D"),
            tr("A 3D controller that does what yours does."),
            ((1, tr("Drag to turn it, scroll to zoom.")),
             (2, tr("The buttons at the bottom right change the view, the lighting and the light bar colour.")),
             (3, tr("Below it: are the sticks centred, is a calibration saved, is the connection good."))),
            ("overview",)))
    out.append(Topic(
        "checkup", tr("Your first Checkup"), tr("One minute, then a grade"),
        tr("The easiest start: a guided check that ends with a grade and what to do next."),
        ((1, tr("Press Checkup and follow the steps.")),
         (2, tr("Short on time? Internals only takes 5 seconds and needs nothing from you."))),
        ("checkup",)))
    out.append(Topic(
        "sticks", tr("Sticks"), tr("Drift, and fixing it"),
        tr("Drift is a stick that doesn't rest at the centre."),
        ((1, tr("Press Check drift and let go of the sticks.")),
         (2, tr("If one is off, open Fix.")),
         (3, tr("Start with Recalibrate centre. It needs the USB cable."))),
        ("sticks",),
        tr("Nothing is kept until you press Keep, and Undo brings the old one back. Which fix suits which problem: "
           "Help ▸ Questions.")))
    out.append(Topic(
        "buttons", tr("Buttons"), tr("A button that bounces or sticks"),
        tr("A worn button can register twice, or not at all."),
        ((1, tr("Press Check bounce, then press every button once.")),
         (2, tr("Each press lights up on the drawing. A button that misbehaves is flagged.")),
         (3, tr("Reset starts over."))),
        ("buttons",)))
    out.append(Topic(
        "triggers", tr("Triggers"), tr("The adaptive triggers"),
        tr("L2 and R2 have small motors that push back against your finger."),
        ((1, tr("Pick an effect, then press a trigger to feel it.")),
         (2, tr("Check range: press both triggers all the way, three times.")),
         (3, tr("Check motors runs by itself. Keep your hands off."))),
        ("triggers",)))
    out.append(Topic(
        "haptics", tr("Haptics"), tr("Rumble and vibration"),
        tr("Two precise vibration units, left and right."),
        ((1, tr("Put the controller flat on a table and press Check actuators.")),
         (2, tr("Feel lets you try one side at a time, or the HD patterns."))),
        ("haptics",)))
    out.append(Topic(
        "sound", tr("Sound & light"), tr("Speaker, microphone, lights"),
        tr("The speaker, the microphone and the lights on the controller."),
        ((1, tr("Pick a colour and the light bar changes at once.")),
         (2, tr("Lights sets the player lights and the mute light, and tests them.")),
         (3, tr("Audio tests the speaker, the headphone jack and the microphone (USB cable)."))),
        ("sound",),
        tr("Light cues, in Settings, let the light bar tell you what to do during a test.")))
    out.append(Topic(
        "history", tr("History"), tr("What is changing, in plain words"),
        tr("DualHealth quietly keeps track, and says so when something gets worse."),
        ((1, tr("The summary at the top says whether things are steady.")),
         (2, tr("Findings and Known issues list what changed, and since when.")),
         (3, tr("Export report… saves a report you can share."))),
        ("history",)))
    out.append(Topic(
        "settings", tr("Settings"), tr("Background tracking and language"),
        tr("Only a few choices."),
        ((1, tr("Track in the background keeps History going while you play. It is off until you turn it on.")),
         (2, tr("Language changes every word in the app.")),
         (3, tr("Light cues follow a test with the controller's light."))),
        ("settings",)))
    if windows:
        out.append(Topic(
            "compat", tr("Compatibility"), tr("Games that don't know the DualSense (Windows)"),
            tr("Makes a game see your DualSense as an Xbox or PS4 controller."),
            ((1, tr("Switch the translator on. It keeps working after you close the window.")),
             (2, tr("Pick Xbox, or PS4 for games that know the PS4 controller."))),
            ("compat",),
            tr("It needs the ViGEmBus driver, which you install yourself.")))
    out.append(Topic(
        "reset", tr("Turn off, another device, full reset"), tr("The three things people look for"),
        tr("The controller reconnects to the last device it was paired with."),
        ((1, tr("Turn it off: hold PS for 10 seconds, or use Turn off controller in Settings.")),
         (2, tr("Pair a new device: hold {create} and PS until the light bar flashes, then pick DualSense Wireless "
                "Controller in that device's Bluetooth settings.", create=create_name())),
         (3, tr("Full reset: push a pin into the small hole on the back, next to SONY, for 5 seconds. Then plug in the "
                "USB cable and press PS."))),
        ("reset", "controller")))
    return out
