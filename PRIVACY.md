# Privacy

**DualHealth sends nothing anywhere.** It has no account, no analytics, no ads and no update check. It has no network
code either, with one optional exception: the *High-detail textures* switch (Settings ▸ This app, full app only). Only
if you switch it on, the app downloads one 17 MB file from GitHub, once, and checks it before use. Nothing about you or
your controller goes with that request (GitHub sees it as it sees any download). Switching it off deletes the file. A
test fails the build if any other network code is ever added (`tests/test_about.py`). The only web links are the 3D
model's credits, which open in your browser when you click them.

## What it keeps, and where

Everything stays in one folder on your computer:

- Windows: `%APPDATA%\DualSenseHealth`
- macOS: `~/Library/Application Support/DualSenseHealth`

| What | Why |
|---|---|
| History (`history.sqlite`): per-minute health numbers (report rate, presses and bounces per button, stick rest and reach, trigger travel, battery level), events such as hard knocks, battery runs, known issues | The History page, its verdicts and the known-issues record. No raw input is stored, nothing you typed or said. |
| Each controller's Bluetooth address | Keeps each controller's history separate. |
| Controller names and purchase month, if you registered them | Shown in the app; optional. |
| Calibration values and snapshots | Undo and Restore. |
| Settings, health notices | Your choices. |
| Logs (`logs/`) | Errors only, to find a bug. Small; old ones roll over. |
| Daily backups (`backups/`) | So a damaged file never loses your history. 7 days + 12 months. |

The microphone test records a few seconds into memory to measure them; nothing is saved. Exported reports are written
only where you choose.

## What it can change

- **The controller:** tests and calibrations are temporary until you choose Keep; a permanent save only happens over
  the USB cable, after asking.
- **Your computer:** a start-at-login entry, only if you switch on background tracking (Settings). DualHealth
  installs no drivers and changes no Windows or macOS settings. The optional Windows translator (the Compatibility page)
  uses a driver, ViGEmBus, only if you install it yourself.
- **Your other tools:** DualHealth only reads your controller, so Steam Input, DSX and your games keep working as usual.
  Only the optional translator adds a virtual controller, and only while you have it switched on.

## Deleting it

- Settings ▸ Your data ▸ **Delete history**: the history and its backups (calibration snapshots stay, for Restore).
- **Delete everything**: all of the above, nothing kept.
- On Windows, uninstalling asks whether to delete it all too. On a Mac, delete the folder above yourself.

Questions about this page: open an issue on the project's page.
