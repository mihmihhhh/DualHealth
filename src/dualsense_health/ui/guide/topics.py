"""What the guide says, one topic per screen. Short, calm, in the words the app itself uses on its buttons.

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
            "overview", tr("Overview"), tr("The 3D controller, the buttons at the bottom right, the light bar"),
            tr("Your controller in 3D, doing what yours does."),
            ((1, tr("Drag to turn it and scroll to zoom. Every button, stick and trigger you use moves on the model "
                    "too.")),
             (2, tr("The buttons at the bottom right change the view, the lighting and the light bar colour. Tilt lets "
                    "the model lean with your real controller.")),
             (3, tr("Under it: whether the sticks rest at the centre, whether a calibration is saved, and how well the "
                    "connection is doing."))),
            ("overview",)))
    out.append(Topic(
        "checkup", tr("Your first Checkup"), tr("One minute, then a grade and what to do next"),
        tr("A full health check takes about a minute."),
        ((1, tr("Press Checkup. It guides you through the tests one at a time and tells you what to do at each step.")),
         (2, tr("No time? Internals only is the quick 4-second health check, and it needs nothing from you.")),
         (None, tr("At the end you get a grade from A to F. For each problem it says whether the app can fix it, or "
                   "whether it is the cable, Bluetooth, the computer or the hardware."))),
        ("checkup",)))
    out.append(Topic(
        "sticks", tr("Sticks"), tr("Drift, and which calibration to use"),
        tr("Drift is a stick that doesn't rest at the centre."),
        ((1, tr("Press Check drift and let go of the sticks. It measures where each one rests.")),
         (2, tr("If one is off, open Fix and pick by what the stick does.")),
         (3, tr("Recalibrate centre: it rests off-centre (needs the USB cable). Quick fine-tune: only slightly off. "
                "Centre from flicks: it wanders after you use it. Recalibrate range: it can't reach its edges."))),
        ("sticks",),
        tr("Nothing is kept until you press Keep. Undo puts the old calibration back.")))
    out.append(Topic(
        "buttons", tr("Buttons"), tr("Find a button that bounces or sticks"),
        tr("A worn button can register twice, or not at all."),
        ((1, tr("Press Check bounce, then press every button once.")),
         (2, tr("Each press lights up on the drawing. A button that bounces, or that stays down, is flagged.")),
         (3, tr("Reset clears what you have pressed so far."))),
        ("buttons",)))
    out.append(Topic(
        "triggers", tr("Triggers"), tr("The adaptive triggers: range and motors"),
        tr("L2 and R2 have small motors that push back against your finger."),
        ((1, tr("Pick an Effect, then press a trigger to feel what a game can make it do.")),
         (2, tr("Check range: press both triggers all the way, three times, then press Done.")),
         (3, tr("Check motors runs by itself: keep your hands off the triggers."))),
        ("triggers",),
        tr("Stiff or buzzing after a game crashed? Help has a button that resets them.")))
    out.append(Topic(
        "haptics", tr("Haptics"), tr("Rumble and HD vibration"),
        tr("Two precise vibration units, left and right."),
        ((1, tr("Put the controller flat on a table, hands off, and press Check actuators.")),
         (2, tr("Feel lets you try one side at a time.")),
         (3, tr("Rumble is the plain buzz, left, right or both. The HD patterns play textures."))),
        ("haptics",),
        tr("HD haptics work best on the USB cable.")))
    out.append(Topic(
        "sound", tr("Sound & light"), tr("Speaker, microphone, the light pickers and light cues"),
        tr("The speaker, the microphone and every light on the controller."),
        ((1, tr("Pick a colour and the light bar changes at once.")),
         (2, tr("Lights opens the controller's other lights.")),
         (3, tr("Player lights and Mute light set them, with the current one ticked. Below come the tests: Test side "
                "lights, Test player lights and Test mute light.")),
         (4, tr("Audio plays a tone through the speaker or the headphone jack, or listens with the microphone (USB "
                "cable)."))),
        ("sound",),
        tr("Light cues: once the side lights are confirmed, the light bar can guide a test. White: get ready. "
           "Blue: do it. Red: hands off. Green: done. Turn it on in Settings or from a test page.")))
    out.append(Topic(
        "history", tr("History"), tr("Findings, Known issues, the summary and Export"),
        tr("What is changing about your controller, in plain words."),
        ((1, tr("The summary says whether things are steady or getting worse.")),
         (2, tr("Findings list what changed, and since when.")),
         (3, tr("Known issues is the lasting record of what has gone wrong with this controller.")),
         (4, tr("Export report… saves a report you can share."))),
        ("history",)))
    out.append(Topic(
        "settings", tr("Settings"), tr("Background tracking and language"),
        tr("The few choices there are."),
        ((1, tr("Track in the background keeps History going while you play, using almost no power. It is off "
                "until you turn it on.")),
         (2, tr("Language changes every word in the app.")),
         (3, tr("Light cues follow a test with the controller's own light, once its lights are confirmed in Sound & "
                "light."))),
        ("settings",)))
    if windows:
        out.append(Topic(
            "compat", tr("Compatibility"), tr("Games that don't know it (Windows)"),
            tr("Make a game see your DualSense as an Xbox or PS4 controller."),
            ((1, tr("Switch the translator on. It keeps working after you close the window, until you turn it off "
                    "here.")),
             (2, tr("Pick Xbox for games made for Xbox controllers, PS4 for games that know the PS4 controller.")),
             (3, tr("HidHide (optional) hides the real DualSense, so a game only sees the translated one."))),
            ("compat",),
            tr("It needs the ViGEmBus driver, which you install yourself. DualHealth installs nothing.")))
    out.append(Topic(
        "reset", tr("Turn off, another device, full reset"), tr("Turn it off, pair it elsewhere, start over"),
        tr("Three things people look for, and where the buttons are."),
        ((1, tr("Turn it off: hold PS for 10 seconds, or use Turn off controller in Settings (over Bluetooth).")),
         (2, tr("It reconnects to the last device it was paired with. To pair a new one, hold {create} and PS until "
                "the light bar flashes quickly, then pick DualSense Wireless Controller in that device's Bluetooth "
                "settings.", create=create_name())),
         (3, tr("Full reset: push a pin into the small hole on the back, next to the SONY lettering, and hold it for "
                "5 seconds. Then reconnect with the USB cable and press PS."))),
        ("reset", "controller")))
    return out
