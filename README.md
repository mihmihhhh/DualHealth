<div align="center">

<img src="docs/assets/icon.png" width="112" alt="DualHealth icon">

# DualHealth

**A health check for your PS5 DualSense controller.**<br>
Test every part, fix stick drift, and keep a record of how your controller is doing over time.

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
<sub>Windows 10 and 11 · Macs with Apple silicon (M1 and later) · <a href="../../releases">All releases</a></sub>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screens/overview-dark.png">
  <img src="docs/assets/screens/overview-light.png" width="860" alt="DualHealth's Overview: a live 3D DualSense that mirrors the real one">
</picture>

</div>

<br>

## What it does

| | |
|---|---|
| **Checkup** | A one-minute guided check that ends with a clear grade and what to do next. |
| **Every part, tested live** | Sticks, buttons, adaptive triggers, vibration, speaker, microphone, lights, touchpad and motion. Every check ends with a plain answer: is it the hardware or not? |
| **Stick drift, fixed** | Recalibrate the sticks. It's temporary until you choose to keep it, with undo and restore. |
| **History** | Follows drift, battery life, button bounces, phantom presses and knocks over weeks. It sums up in one calm line, such as "Controller is playable", and says if something is getting worse. Export a report to share. |
| **Background tracking** | Optional. Keeps the history going while you play, using almost no power. |
| **Controller translator** (the **Compatibility** page) | Windows, optional. Games that don't know the DualSense can see it as an **Xbox** or a **PS4** controller, and it keeps working after you close the window, until you turn it off. |
| **Live 3D view** | The full app only. A 3D DualSense that mirrors yours: every press, tilt and trigger pull. |
| **Lights** | Pick the light bar colour. Optional light cues use the light during a test: white means get ready, blue means go, red means hands off, green means done. |
| **Turn off controller** | Settings ▸ Your controller. Over Bluetooth it switches the pad off without holding PS. Press PS to turn it on again. |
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

### Windows

1. **[Download the installer](../../releases/latest/download/DualHealth-setup.exe)** (`DualHealth-setup.exe`).
2. Open it and press **Install**. No administrator rights are needed: it installs for you only.
3. Plug in your DualSense with a USB cable, or pair it over Bluetooth, and open **DualHealth** from the Start menu.

> **"Windows protected your PC"?** The app isn't code-signed yet, so Windows SmartScreen may show this the first
> time. Choose **More info ▸ Run anyway**.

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
2. Open the downloaded file and drag **DualHealth** onto **Applications**. Then open it from **Applications**, not
   from the disk image.
3. Plug in your DualSense with a USB cable, or pair it over Bluetooth, and open DualHealth.

> **"DualHealth can't be opened"?** The app isn't notarised by Apple yet, so macOS asks once. **Right-click**
> DualHealth in Applications, choose **Open**, then **Open** again. On macOS 15 or later, if there is no Open button, go to
> **System Settings ▸ Privacy & Security** and press **Open Anyway**. After that it opens like any app.
> macOS may also ask for **Bluetooth** and **Input Monitoring** access: DualHealth uses them only to read your
> controller, never your keyboard.

**Uninstall:** switch off background tracking in Settings, then drag DualHealth to the Trash. Your history stays in
`~/Library/Application Support/DualSenseHealth` until you delete that folder yourself.

**DualHealth Lite** is the same app without the 3D controller (and so without the Overview page), a smaller and lighter
download: **[DualHealth-Lite-mac.dmg](../../releases/latest/download/DualHealth-Lite-mac.dmg)**. Install and open it the same
way (**DualHealth Lite** onto **Applications**). Install one or the other, not both: they share your history and settings.
If the other one is in Applications, DualHealth offers to move it to the Bin the next time it opens.

On an Intel Mac, or to change the code, run DualHealth from source: see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
It takes three commands.

<br>

## Your controller, your data

- **Nothing leaves your computer.** No account, no analytics, no network code. Read [PRIVACY.md](PRIVACY.md).
- **Changes only what you ask for.** Tests and calibrations are temporary until you choose *Keep*. A permanent save
  happens only over the USB cable, and only after asking.
- **Installs no drivers and changes no Windows settings.** The controller translator uses the ViGEmBus driver only
  if you install it yourself, after a notice that explains the risks.
- **Plays well with others.** DualHealth only reads your controller (unless you turn on Compatibility on Windows),
  so Steam Input, DSX and your games keep working as usual.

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
<summary><b>Do I need the controller translator?</b></summary>
<br>
Usually not. Most PC games and everything started from Steam already understand the DualSense. The translator is
for the games that don't: it makes them see an Xbox controller, or a PS4 controller if you pick PS4. It needs the
free ViGEmBus driver, which you install yourself. Once it's on, it keeps working after you close the window, until
you turn it off on the Compatibility page (a small background helper holds the virtual controller). Anti-cheat games
weren't fully tested, so using it with them is up to you.
</details>

<details>
<summary><b>Does it work with PS4 or Xbox controllers?</b></summary>
<br>
Not yet. DualHealth checks the DualSense. If a PS4 or PS3 controller is connected, it says so, and that it isn't
supported yet.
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
