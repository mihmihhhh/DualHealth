> **RESOLVED 2026-12-15 on the Mac side (bluetooth_off, monitor/turnoff.py, the Settings button). The Windows checks live in turn_off_controller_windows.md. Limit noted in docs/LIMITATIONS.md.**

# Turn off controller (owner's brother, 2026-12-15) and sticky hover notes

## Sticky hover notes (ui/apptip.py)
Cause: a note was only ended by an event reaching its owner (Hide/Leave/press/wheel/key) or its timer (3.5 s+, up to
15 s). A tooltip-level window outlives many things that send the owner no such event: a menu closed by a click or Esc
(the note belonged to the menu row), the owner deleted while shown, the window losing focus, a key or click elsewhere,
the pointer moving on without a Leave. Reproduced offscreen: window deactivate, press elsewhere, key elsewhere, menu
deleted, pointer moved to a row/part with no text all left the glass up.
Fix: while a note is on show the manager (a) polls every 100 ms: owner alive, visible, window active, pointer inside the
owner, and `text_for` at the pointer is still the same text; (b) installs ONE application filter that ends the note on
any press, double-click, wheel, key press, window deactivate or close, and removes it when the note ends (never left
running); (c) connects `QMenu.aboutToHide`. `Hint` (the sun hint and the Move-light note) now goes with its window
(hidden, minimised, not active), its optional owner widget (hidden or deleted) or any open menu.
Tests: tests/test_apptip_lingering.py.

## How the controller is turned off
Bluetooth only. The host closes the link; the DualSense, with no link, powers itself off (what the PS5 does).
- macOS: `IOBluetoothDevice.deviceWithAddressString_(mac).closeConnection()` through pyobjc-core
  (`objc.loadBundle("IOBluetooth", ...)`; the pyobjc IOBluetooth wrapper is NOT needed, no new dependency).
- Windows: `IOCTL_BTH_DISCONNECT_DEVICE` on the radio handle (ctypes), see turn_off_controller_windows.md.
- USB: not possible (the cable powers it); the button says so and gives the PS-hold steps.
- The OS call runs on a worker thread with a 6 s limit: on macOS IOBluetooth **blocks for good** when the process has
  no Bluetooth permission (seen on this Mac from a headless agent shell: `deviceWithAddressString_` never returned).
  A packaged app needs `NSBluetoothAlwaysUsageDescription` in its Info.plist (macOS asks once); run from a terminal
  the terminal app needs Bluetooth permission. A timeout is reported as "Bluetooth didn't answer…".

## Tracker and app
`monitor/turnoff.py` writes `turned_off.json` before the link drops. The app (hub `_try_connect`) and the tracker
(`_open`) each hold a `Holdoff`: while the pad is still listed within 10 s of the turn-off they do not open it; once
they have seen it gone, the next connection (PS pressed) goes straight through. The stamp expires after 120 s. A failed
turn-off clears the stamp and leaves the app connected.

## Where
Settings ▸ Your controller ▸ "Turn off controller" (Settings exists in both editions), confirm with `ask()`
("Turn off the controller?" / "Press PS to turn it back on."), plus the note "To use it with another device…".
The header-subtitle click menu was not added (optional).
