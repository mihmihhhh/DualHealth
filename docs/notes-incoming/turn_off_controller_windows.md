> **OPEN: work in flight. The Windows checks below are still owed by the PC agent.**

# Turn off controller: what the Windows agent must verify

Written on the Mac (2026-12-15), where nothing of the Windows path can run. `bluetooth_off._WinApi` is written from
Microsoft's documented IOCTL and from how DS4Windows uses it; it has **not** run on a real PC. Everything else (the
decision logic, the app's button, the hold-off, the tracker) is covered by mocked unit tests in `tests/test_turn_off.py`.

## What the code does (src/dualsense_health/bluetooth_off.py)
1. `BluetoothFindFirstRadio` / `BluetoothFindNextRadio` (bthprops.cpl) open a handle to every Bluetooth radio.
2. `DeviceIoControl(radio, IOCTL_BTH_DISCONNECT_DEVICE = 0x41000C, &BTH_ADDR (8 bytes, 0xAABBCCDDEEFF), 8, NULL, 0, ...)`.
   `BTH_ADDR` is the controller's address as one 64-bit number, first byte most significant. The address comes from
   feature report 0x09 (`hub.info.mac`), the same value Windows lists for the pad.
3. The first radio that answers success wins; every handle is closed afterwards. All calls run on a worker thread with
   a 6 s limit (`TIMEOUT_S`), so a stuck driver can't freeze the window.

## Check on the real PC (DualSense connected over Bluetooth, app open)
- [ ] Settings ▸ Your controller ▸ **Turn off controller** → confirm → the light bar goes out within ~2 s and the
      app shows the offline veil ("Turned off. Press PS to turn it on again." under the button).
- [ ] Press PS: the controller reconnects **by itself** within a few seconds and the app picks it up at once (it must
      not wait ~10 s: the hold-off ends as soon as the pad was seen gone).
- [ ] The pad is **not** unpaired: Windows ▸ Bluetooth still lists it; nothing asks for a new pairing.
- [ ] If it fails: what `Result.detail` says (log it: `DualHealth` log, line "turn off": the Windows error code from
      `GetLastError`). Likely culprits: `ERROR_ACCESS_DENIED` (5), `ERROR_INVALID_PARAMETER` (87), `ERROR_NOT_FOUND`
      (1168), `ERROR_DEVICE_NOT_CONNECTED` (1167). Wrong byte order of `BTH_ADDR` would show as NOT_CONNECTED/NOT_FOUND:
      try the reversed address first.
- [x] `argtypes` of `DeviceIoControl` / `BluetoothFindFirstRadio` in `_WinApi.__init__` are right on 64-bit Python (the
      handle type is `HANDLE`; the structure `BLUETOOTH_FIND_RADIO_PARAMS` is only `dwSize = 4`).
- [ ] The **tracker** (background, app closed): turn off from the app, close the app straight away, watch
      `tracker.log`: it must not reopen the pad while it is still listed (≤10 s) and must follow PS at once afterwards.
      With the **translator** on, the virtual Xbox pad must go neutral when the link drops and come back on PS.
- [ ] **HidHide** on: the app's own handle is closed before/while the link drops; no stuck "controller in use".
- [ ] Over **USB** the button answers "A cable keeps it on…" and does nothing.
- [ ] A PC with **two Bluetooth radios** (dongle + built-in): the loop tries each radio.
- [x] Optional: `hub.turn_off(done, dry_run=True)` from a console finds the radio and returns `DRY_RUN` without closing.

## Not changed
No pairing is added or removed, no registry key is touched, nothing is written to the controller.

## What the PC checked without the controller (2026-12-15, 05:40, normal user, no admin)
- The dry run finds the PC's one Bluetooth radio and closes it again: `DRY_RUN`, "1 radio(s) open; nothing sent".
- The real call, sent for a made-up address that no device has (02:00:00:12:34:56), comes back with Windows error
  **1167** (`ERROR_DEVICE_NOT_CONNECTED`). So the call is built correctly: the handle and the 8-byte address are
  accepted, and it needs no admin rights (no 5 or 87). It shows as `FAILED`. "Not connected" could mean `NOT_FOUND`,
  but that is your call.
- Still owed, with the owner awake: the boxes above that need the real controller over Bluetooth (the light goes out,
  PS brings it back, still paired, the tracker and translator follow).
