"""Detect apps that can take over or hide the controller. Informational only: we coexist with them."""

from __future__ import annotations

from dataclasses import dataclass

import psutil


@dataclass(frozen=True, slots=True)
class KnownApp:
    name: str
    process_names: tuple[str, ...]  # lower-case, without .exe
    effect: str
    advice: str


KNOWN_APPS = (
    KnownApp("Steam", ("steam", "steam_osx", "steamwebhelper"),
             "Steam Input can manage the controller and may override trigger effects, rumble or the lightbar.",
             "Usually fine alongside us. If tests look wrong, close Steam or turn off Steam Input for PlayStation "
             "controllers while testing."),
    KnownApp("DSX (DualSenseX)", ("dsx", "dualsensex"),
             "DSX drives triggers, LEDs and haptics itself and may emulate a virtual Xbox controller.",
             "Pause or close DSX while running trigger tests, or its effects will replace ours."),
    KnownApp("DS4Windows", ("ds4windows",),
             "DS4Windows can open the controller exclusively and hide it from other apps.",
             "If we can't open the controller, stop DS4Windows (or untick 'Hide DS4 Controller') while testing."),
    KnownApp("reWASD", ("rewasd", "rewaseng", "rewasdservice"),
             "reWASD can remap or hide the physical controller.",
             "Disable the reWASD config for this controller while testing."),
    KnownApp("HidHide", ("hidhideclient", "hidhidecli"),
             "HidHide hides controllers from apps that aren't on its allow list.",
             "Open HidHide and add DualSense Health to the allowed applications, or untick the controller."),
)


def running_conflicts() -> list[KnownApp]:
    names: set[str] = set()
    for proc in psutil.process_iter(["name"]):
        n = (proc.info.get("name") or "").lower()
        names.add(n.removesuffix(".exe"))
    return [app for app in KNOWN_APPS if any(p in names for p in app.process_names)]
