"""macOS App Nap (§95): held only while a controller is connected and the reader runs.

App Nap slows an app that is hidden or covered: it coalesces its timers hard and lowers its priority. The reader
thread sleeps between reports and must see every one of them (§31: the tracker lost up to 13 % of reports under
the background priority until it asked for Interactive). So while a controller is being read the app opts out of
App Nap with `NSProcessInfo.beginActivity`, as "user initiated, but the Mac may still idle-sleep": no display or
system sleep is held. With no controller connected the activity is released and macOS may nap the idle app as usual.

hold() / release() are idempotent. Everything else (Windows, Linux, no PyObjC) is a no-op that returns False.
"""

from __future__ import annotations

import sys

_token = None  # the object beginActivity returned; None = not holding
REASON = "Reading the DualSense controller"


def _options() -> int:
    import Foundation

    return int(Foundation.NSActivityUserInitiatedAllowingIdleSystemSleep)


def _begin(reason: str):
    import Foundation

    return Foundation.NSProcessInfo.processInfo().beginActivityWithOptions_reason_(_options(), reason)


def _end(token) -> None:
    import Foundation

    Foundation.NSProcessInfo.processInfo().endActivity_(token)


def held() -> bool:
    return _token is not None


def hold(reason: str = REASON) -> bool:
    """Opt out of App Nap while the reader runs. True if now holding (on macOS)."""
    global _token
    if _token is not None:
        return True
    if sys.platform != "darwin":
        return False
    try:
        _token = _begin(reason)
    except Exception:  # noqa: BLE001 - never let a power hint stop the controller from connecting
        _token = None
    return _token is not None


def release() -> None:
    """Let macOS nap the app again (no controller to read)."""
    global _token
    token, _token = _token, None
    if token is None:
        return
    try:
        _end(token)
    except Exception:  # noqa: BLE001
        pass
