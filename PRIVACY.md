# Privacy

**Nothing about you is sent anywhere.** DualHealth has no account, no analytics and no ads. It has no network code
either, with two optional exceptions, both only when you press them (the second can also run once a day, but only if you
switch that on: see below):

- **High-detail textures** (Settings ▸ This app, full app only). Only if you switch it on, the app downloads one 17 MB
  file from GitHub, once, and checks it before use. Switching it off deletes the file.
- **Check for updates** (Settings, and Settings ▸ About). Only when you press it, the app makes one request to GitHub for
  the project's latest release and compares its version number with its own. If a newer one is out, **Download** opens
  the release page in your browser: the app never downloads or installs an update itself. By default it never checks
  by itself. **Optional, off by default:** *Tell me when a new version is out* (Settings ▸ About). If you switch it on,
  the app makes that same single request at most once a day, quietly, and shows one line when a newer version exists.
  Switch it off and it stops.

Neither request carries anything about you or your controller: a generic client name ("DualHealth") and the address
being asked for, nothing else (GitHub sees them as it sees any visit to a web page). A test fails the build if any other
network code is ever added (`tests/test_about.py`). The only other web links are the 3D model's credits, which open
in your browser when you click them.

## Backup & sync (optional, off by default)

Settings ▸ Your data ▸ **Backup & sync…** can keep a backup copy in **your own iCloud Drive or OneDrive** (or any folder
you choose), in a `DualHealth` folder: one file, `DualHealth-backup.zip`, with your history, settings and calibrations,
plus a small note of the app version, the date and a random install number (no name, no computer name). It is a copy, never
the live history. The app only writes the file into that folder; iCloud or OneDrive, which you already use, carries it to
your other computer. **Nothing goes to us** and DualHealth contains no network code for it. Off until you switch it on.
**Restore** brings it back on another computer (what was on that computer is kept as a safety copy first); **Export** and
**Import** do the same with a file you pick, with no cloud at all. The newest backup wins; two histories are never merged.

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
| Daily backups (`backups/`) | So a damaged file never loses your history. 7 days + 12 months. Before a restore, a safety copy of what was there (`backups/safety/`, the last 3). |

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
