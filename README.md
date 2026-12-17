<div align="center">

<img src="docs/assets/icon.png" width="112" alt="DualHealth icon">

# DualHealth

**All-in-one for your PS5 DualSense controller.**<br>
A health checker that tests every part and keeps a history. A calibrator for stick drift and range.
And, on Windows, PS5-to-Xbox compatibility for games that don't know the DualSense.

<br>

<a href="../../releases/latest/download/DualHealth-setup.exe">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/download-windows-light.svg">
    <img src="docs/assets/download-windows-dark.svg" width="320" alt="Download DualHealth for Windows">
  </picture>
</a>
<a href="../../releases/latest/download/DualHealth-mac.dmg">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/download-mac-light.svg">
    <img src="docs/assets/download-mac-dark.svg" width="320" alt="Download DualHealth for Mac">
  </picture>
</a>

<br>

<a href="../../releases/latest/download/DualHealth-Lite-setup.exe">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/download-lite-windows-light.svg">
    <img src="docs/assets/download-lite-windows-dark.svg" width="320" alt="Download DualHealth Lite for Windows">
  </picture>
</a>
<a href="../../releases/latest/download/DualHealth-Lite-mac.dmg">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/download-lite-mac-light.svg">
    <img src="docs/assets/download-lite-mac-dark.svg" width="320" alt="Download DualHealth Lite for Mac">
  </picture>
</a>

<sub><b>Lite</b>: the same features, without the 3D controller; much lighter (on the Mac a 32 MB download instead of 115 MB,
and about a quarter of the memory). Install one or the other: on Windows, setup offers to remove the other edition and
keeps your history; on a Mac, the app offers to move the other one to the Bin.</sub><br>
<sub><b>No DualSense yet?</b> Install it anyway and press <b>Try a demo</b>: the whole app on a simulated controller, the
3D model included (in the full version), with nothing saved to your history.</sub><br>
<sub>Windows 10 (Windows 11 should work too, but hasn't been tested yet) · Macs with Apple silicon (M1 and later), macOS 14 or later · <a href="../../releases">All releases</a></sub>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screens/overview-dark.png">
  <img src="docs/assets/screens/overview-light.png" width="860" alt="DualHealth's Overview: a live 3D DualSense that mirrors the real one">
</picture>

</div>

<br>

## What it does

Three things in one app. Health and calibration come first; Compatibility is for Windows.

### 1. Health checker

| | |
|---|---|
| **Checkup** | A one-minute guided check that ends with a clear grade and what to do next. |
| **Every part, tested live** | Sticks, buttons, adaptive triggers (range, both motors, and every effect to feel), vibration, speaker, microphone, lights, touchpad and motion. Every check ends with a plain answer: is it the hardware or not? |
| **History** | Follows drift, battery life, button bounces, phantom presses and knocks over weeks. It sums up in one calm line, such as "Controller is playable", and says if something is getting worse. Export a report to share. |
| **Background tracking** | Optional. Keeps the history going while you play, using almost no power. It keeps running after you close the window. |

### 2. Calibrator

| | |
|---|---|
| **Stick drift, fixed** | Recalibrate the centre of the sticks, in three ways to suit what the stick does. It's temporary until you choose to keep it, with undo and restore. |
| **Stick range** | Teach the controller where each stick's edge is, so a stick that stops short reaches 100% again. Same safety: temporary until you keep it. |

### 3. Compatibility (Windows)

| | |
|---|---|
| **PS5 to Xbox** | Games that don't know the DualSense see it as an **Xbox** controller, or a **PS4** one if you pick that. It needs the ViGEmBus driver, which you install yourself, and it keeps working after you close the window, until you turn it off. |
| **HidHide** | Optional. For the few games that show two controllers, it hides the DualSense from them. |

On a Mac this part isn't needed: Mac games already understand the DualSense, so the Compatibility page is Windows only.

### And also

| | |
|---|---|
| **Will games see it?** | Help ▸ Will games see it? checks how games see your controller on this computer, and reads a game's files to tell whether it supports the DualSense as it is. |
| **Live 3D view** | The full app only. A 3D DualSense that mirrors yours: every press, tilt and trigger pull. |
| **Lights** | Pick the light bar colour. Optional light cues use the light during a test: white means get ready, blue means go, red means hands off, green means done. |
| **Turn off controller** | Settings ▸ Your controller. Over Bluetooth it switches the controller off without holding PS. Press PS to turn it on again. |
| **A guide inside the app** | Settings ▸ Guide: "How to use DualHealth", with pictures and arrows that show where to click. |
| **12 languages** | English, Arabic, Bengali, Chinese, French, German, Hindi, Japanese, Polish, Portuguese, Russian and Spanish. Choose in Settings ▸ Language. |

For the **DualSense**, over **USB or Bluetooth**. The DualSense Edge is recognised but not tested yet.

<br>

<table>
  <tr>
    <td width="50%"><img src="docs/assets/screens/history.png" alt="History: a calm summary and findings on the left, stick drift, battery and time connected charts on the right"></td>
    <td width="50%"><img src="docs/assets/screens/translator.png" alt="The Compatibility page, with an Xbox controller lit by your DualSense"></td>
  </tr>
  <tr>
    <td align="center"><sub><b>History</b>: how the controller is doing, in plain words</sub></td>
    <td align="center"><sub><b>Compatibility</b>: the controller translator, Xbox or PS4</sub></td>
  </tr>
</table>

<br>

## Install

DualHealth is free, and it isn't signed with paid Apple or Microsoft certificates yet. So macOS and Windows don't
know the app and ask you once before they open it. Nothing in it is harmful, and the code is public to
[check](#free-and-open-source). The steps below are the way through.

### Windows

1. **[Download the installer](../../releases/latest/download/DualHealth-setup.exe)** (`DualHealth-setup.exe`).
2. Open it. If Windows shows **"Windows protected your PC"**, choose **More info ▸ Run anyway**.
3. Press **Install**. No administrator rights are needed: it installs for you only.
4. Plug in your DualSense with a USB cable, or pair it over Bluetooth, and open **DualHealth** from the Start menu.

<details>
<summary><b>Microsoft Defender (or another antivirus) blocked or removed the file?</b></summary>
<br>
That is a false positive: antivirus programs often distrust unsigned apps made with PyInstaller, as this one is. The file is
safe. To be sure it is the one published here, check its SHA-256 (see <a href="#check-your-download">Check your download</a>).
If it matches, allow it:

1. Open **Windows Security ▸ Virus &amp; threat protection ▸ Protection history**.
2. Choose the DualHealth item, then **Actions ▸ Allow on device** (or **Restore**).
3. Download or open the installer again.

If it keeps being flagged, you can tell Microsoft it is a false positive:
<a href="https://www.microsoft.com/wdsi/filesubmission">microsoft.com/wdsi/filesubmission</a>.
</details>

**Uninstall:** Settings ▸ Apps ▸ DualHealth ▸ Uninstall. It asks whether to keep your history. Keeping it is the
default, so a reinstall carries on where you left off.

**DualHealth Lite** is the same app without the 3D controller (and so without the Overview page): every test,
calibration, the History, the known issues, light cues, Turn off controller, the in-app guide, Compatibility, the 12
languages and background tracking stay.
Install **[DualHealth-Lite-setup.exe](../../releases/latest/download/DualHealth-Lite-setup.exe)** the same way. Install one
or the other, not both: they share your history and settings, so switching carries on where you left off. If the other
edition is installed, the setup asks first, then removes it and keeps your history.

### macOS

1. **[Download DualHealth for Mac](../../releases/latest/download/DualHealth-mac.dmg)** (`DualHealth-mac.dmg`).
   It is for Macs with Apple silicon (M1 and later).
2. Open the downloaded file and drag **DualHealth** onto **Applications**. Then eject the disk image and open
   **DualHealth** from **Applications**.
3. macOS says it can't check the app for malware. Press **Done** (not *Move to Bin*).
4. Open **System Settings ▸ Privacy & Security** and scroll down to **Security**. Next to *"DualHealth" was blocked to
   protect your Mac*, press **Open Anyway**. (The button follows your Mac's language: in some languages it is just
   **Open**.)
5. Confirm with your password or Touch ID, then press **Open**. After that DualHealth opens like any app.
6. Plug in your DualSense with a USB cable, or pair it over Bluetooth. macOS may ask for **Bluetooth** and **Input
   Monitoring** access: DualHealth uses them only to read your controller, never your keyboard.

You have to try to open the app once (step 2) before step 4: that is what makes **Open Anyway** appear. It stays there
for about an hour.

> **On macOS 14,** the older way also works: **Right-click** DualHealth in Applications, choose **Open**, then **Open**
> again. On macOS 15 and later (including 26 and 27) that no longer works for an app Apple hasn't notarised: use the steps
> above.

**Open it from Applications first.** If you open DualHealth straight from the disk image, macOS runs a temporary copy that
starts slowly and can't start with your Mac. DualHealth notices this and asks you to move it first: it shows the Applications
folder and the app side by side, ready to drag across. Do that, eject the disk image, and open it from Applications.

**Uninstall:** switch off background tracking in Settings, then drag DualHealth to the Trash. Your history stays in
`~/Library/Application Support/DualSenseHealth` until you delete that folder yourself.

**DualHealth Lite** is the same app without the 3D controller (and so without the Overview page), a smaller and lighter
download: **[DualHealth-Lite-mac.dmg](../../releases/latest/download/DualHealth-Lite-mac.dmg)**. Install and open it the same
way (**DualHealth Lite** onto **Applications**). Install one or the other, not both: they share your history and settings.
If the other one is in Applications, DualHealth offers to move it to the Bin the next time it opens.

On an Intel Mac, or to change the code, run DualHealth from source: see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
It takes three commands.

### Check your download

Every release carries a checksum file: `SHA256.txt` (Windows), `SHA256-mac.txt` (Mac), and `SHA256-lite.txt` and
`SHA256-mac-lite.txt` for Lite. Compute the SHA-256 of the file you downloaded and compare it with the one in the
list. If the two are the same (capital or small letters don't matter), it is the file that was published here.

- **Windows** (Command Prompt or PowerShell, in the folder of the file):
  `certutil -hashfile DualHealth-setup.exe SHA256`
- **macOS** (Terminal): `shasum -a 256 ~/Downloads/DualHealth-mac.dmg`

If they differ, don't open the file: download it again from the [Releases page](../../releases), and
[tell us](../../issues).

<br>

## Your controller, your data

- **Nothing about you is sent anywhere.** No account, no analytics. There are two optional network actions, both only
  when you press them: *High-detail textures* (full app only: a one-time download of sharper 3D textures from GitHub)
  and *Check for updates* (one request to GitHub for the latest version number). Neither sends anything about you or
  your controller. Two things are optional and **off until you switch them on**: *Tell me when a new version is out*
  (the same single request, at most once a day), and *Backup & sync*, a backup copy written to your own iCloud Drive
  or OneDrive folder so you can bring your history to another computer (nothing goes to us; you can also just export
  and import a file). Read [PRIVACY.md](PRIVACY.md).
- **Changes only what you ask for.** Tests and calibrations are temporary until you choose *Keep*. A permanent save
  happens only over the USB cable, and only after asking.
- **Installs no drivers and changes no Windows settings.** The controller translator uses the ViGEmBus driver only
  if you install it yourself, after a notice that explains the risks.
- **Plays well with others.** DualHealth only reads your controller (unless you turn on Compatibility on Windows),
  so Steam Input, DSX and your games keep working as usual.

<br>

## Free and open source

DualHealth is free, and free forever. It is open source under the [MIT licence](LICENSE): anyone may read the code,
use it, and fork it and change their own copy.

- **The only official downloads are this repository's [Releases page](../../releases)** (and the buttons above, which
  point there). A copy from anywhere else isn't ours: check its SHA-256 as described
  [above](#check-your-download).
- **Changes to this project only happen through the maintainer.** A fork or a pull request can't change DualHealth:
  nothing reaches the releases unless the maintainer builds and publishes it.
- Because the app isn't signed with paid certificates yet, the code being public is how you can check what it does.
  [SECURITY.md](SECURITY.md) says how to report a security problem; [CONTRIBUTING.md](CONTRIBUTING.md) is for issues,
  pull requests and running the tests.

**Report a problem:** open an issue on [GitHub Issues](../../issues). Settings ▸ About ▸ *Copy for a bug report* gives
you the version and system to paste in (nothing personal).

<br>

## Questions

<details>
<summary><b>Will it fix my stick drift?</b></summary>
<br>
Often, yes. Drift that comes from calibration can be fixed in the app: recalibrate, try it, and keep it only if it's
better. Drift from a worn or dirty stick is physical. The History tells you which kind you have, and whether it's
getting worse.
</details>

<details>
<summary><b>Do I need Compatibility (the controller translator)?</b></summary>
<br>
Usually not. Most PC games and everything started from Steam already understand the DualSense. Compatibility is
for the games that don't: its translator makes them see an Xbox controller, or a PS4 controller if you pick PS4. It needs the
free ViGEmBus driver, which you install yourself. Once it's on, it keeps working after you close the window, until
you turn it off on the Compatibility page (a small background helper holds the virtual controller). Anti-cheat games
weren't fully tested, so using it with them is up to you.
</details>

<details>
<summary><b>Does it work with PS4 or Xbox controllers?</b></summary>
<br>
Not yet. DualHealth checks the DualSense. If a PS4 or PS3 controller is connected, it says so, and that it isn't
supported yet. A health check for every controller, genuine or not, is on the list of
<a href="docs/IDEAS.md">future ideas</a>.
</details>

<details>
<summary><b>What might come next?</b></summary>
<br>
Ideas for later, none of them promised yet, are in <a href="docs/IDEAS.md">docs/IDEAS.md</a>. Have one of your own?
<a href="https://github.com/mihmihhhh/DualHealth/issues">Open an issue</a>.
</details>

<details>
<summary><b>What's known not to work yet?</b></summary>
<br>
Everything that's limited, untested or impossible is listed honestly in
<a href="docs/LIMITATIONS.md">docs/LIMITATIONS.md</a>.
</details>

<br>

## For developers

Run from source, run the tests, use the hardware tools, or build the installer: **[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)**.<br>
How it all works, with every finding and measurement: **[docs/PROJECT_NOTES.md](docs/PROJECT_NOTES.md)**.

<br>

---

<sub>MIT licence ([LICENSE](LICENSE)). Built on Qt (LGPL-3.0) and other open-source parts:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), [CREDITS.md](CREDITS.md).
DualSense and PlayStation are trademarks of Sony Interactive Entertainment. Xbox is a trademark of Microsoft.
DualHealth is an independent project, not affiliated with or endorsed by Sony or Microsoft.</sub>
