> **Status 2026-12-15: historical.** This was the plan for the Windows port, written on 2026-12-13. The port, the Compatibility
> page (the Xbox or PS4 translator) and the in-app guide are done. What is still open, with its evidence, is in
> `docs/LIMITATIONS.md`; the decisions and measurements are in `docs/PROJECT_NOTES.md`. Read the rest as background.

# DualHealth: Windows handover (written on the Mac, 2026-12-13)

This file is for whoever continues DualHealth on Windows. That may be an agent working on the owner's PC, or the
owner. Read it fully before changing code.

**The goal:** everything that works on the Mac works on Windows 10 **and** Windows 11, with the same accuracy:
- calibration
- everything over Bluetooth
- background tracking
- history

Some things exist only on Windows and still have to be built (section 6).

Other documents:
- The full history of decisions and measurements is `docs/PROJECT_NOTES.md`. Sections are numbered (§1–§67), and
  later sections win when they disagree with earlier ones.
- The current UI audit and its fixes are `docs/ux-audit-2026-12-13.md` and §60–§66.
- The fix-round brief and the per-area notes are in `docs/notes-incoming/`.

---

## 1. What DualHealth is, in one paragraph

DualHealth is a local desktop app for the PS5 DualSense, and the DualSense Edge is recognised. It is built with
Python 3.12, PySide6/Qt 6.12 and hidapi.

It works over USB and Bluetooth. It offers:
- a one-minute guided **Checkup** with a grade, and an **internal health check** (response time, calibration memory,
  sensors);
- diagnostics for sticks, buttons, triggers, haptics, speaker, mic and lights;
- **stick calibration** written into the controller (temporary or permanent, with undo and restore);
- a **History** of the controller's health: drift, phantom inputs, button chatter, knocks and drops, battery runs,
  and report export;
- optional **background tracking** that keeps recording with the app closed;
- a **"Will games see it?"** check and a game scanner.

Nothing leaves the computer. The UI is the "PlayStation empty stage" design: black or white, glass pills,
60 fps ambient background, interface sounds and music. A live **3D DualSense** view is being built in a separate
session (`ui/view3d/`, Qt WebEngine + three.js) and isn't integrated yet.

## 2. Project layout (what's where)

```
src/dualsense_health/
  protocol/        report formats: input (USB 0x01 / BT 0x31), output (USB 0x02 / BT 0x31), feature reports,
                   CRC32 (BT seeds 0xA1 in, 0xA2 out, 0xA3 feature-get, 0x53 feature-set), calibration commands,
                   constants (PIDs, OTHER_SONY_PADS)
  device.py        hidapi access: discover(), DualSense.open_first(), feature reports with BT CRC, output writes,
                   calibration writes, reboot; share_with_games() (macOS shared-open fix)
  reader.py        reader thread (blocking reads, 250 ms timeout), seq/gap counting (BT counter is 4-bit)
  diagnostics/     pure analysis (no Qt): sticks (drift/range/centre return), buttons (chatter), triggers,
                   actuators, motion, touchpad, lights, audio (tone + mic FFT), internals, checkup grading, cause
                   ("hardware or not?"), system_detect (games check layers), game_support (scan a game folder)
  haptics/         audio.py (HD haptics over USB audio ch 3/4), bt.py (HD haptics over BT, report 0x32),
                   bt_audio.py (speaker over BT, Opus in report 0x39, experimental), waveforms
  health/          recorder.py (per-minute health summary, events), battery.py (runs, estimates, hand-over),
                   analysis.py (History findings), notices.py (health notes), report.py (export)
  monitor/         background tracker (headless process): tracker.py, lease.py (app.lock: the open app wins),
                   control.py (start/stop), autostart.py (macOS LaunchAgent / Windows Run key / Linux .desktop),
                   settings.py (settings.json)
  storage/         paths.py (data folder per OS), jsonfile.py (atomic + fsync + .bak + daily-backup fallback),
                   history.py (SQLite WAL, synchronous=FULL, quick_check + automatic restore), backup.py (daily
                   backups), registry.py (registered controllers), calibration_values.py / calibration_log.py
  sound/           mixer.py (sounddevice output stream, picks the default output, never the DualSense), synth.py
  sim/             simulated DualSense (device.py, SCENARIOS) + AppDriver (drive the real window from code)
  troubleshoot/    connection.py (connection check, pairing steps), conflicts.py (Steam/DSX/DS4Windows/reWASD/
                   HidHide detection), battery.py (charge test)
  ui/              main_window.py, design.py (Pill, ask(), Chip, fades), theme.py (palettes, fonts, OS reduce
                   motion), ambient.py (60 fps background), hub.py (ControllerHub: connect/retry, recorder, PS4/PS3
                   detection), activity.py (FRONT/BEHIND/AWAY), gamepad_nav.py (use the app with the controller),
                   hold_hint.py, notice.py, offline.py, register.py, intro.py, checkup.py, internal_check.py
  ui/pages/        one file per page; common.py (prose(), why(), verdict_badge…), flow_fx.py
  ui/view3d/       the 3D view (separate session; don't edit from here)
tools/             command-line tools on the real controller or the simulator (README "Tools"), incl.
                   platform_check.py (run first on a new computer) and windows/setup.ps1
tests/             about 620 tests (pytest). Most run on the simulator, offscreen (conftest forces offscreen + a
                   scratch data folder). The full suite takes 25–55 min.
docs/              PROJECT_NOTES.md (the log), audits, this file
```

---

## 3. Getting started on Windows (do this first)

1. Install **Git** (https://git-scm.com/download/win, defaults).
2. Clone the repo, or copy the folder from the Mac:
   ```
   git clone https://github.com/mihmihhhh/DualHealth.git dualsense-health
   ```
   Cloning is cleanest. The `.venv` folder from the Mac must NOT be copied: it is macOS-only.
3. In PowerShell, inside the project folder:
   ```
   powershell -ExecutionPolicy Bypass -File tools\windows\setup.ps1
   ```
   This installs **uv** (the Python manager) if it's missing, then runs `uv sync`, which gets Python 3.12 and the
   exact dependency versions from `uv.lock`. It then runs the **platform check** and the fast tests. Plug in the
   DualSense first.
4. Read `platform-check.json`, or the console output. It says what works on this PC: Windows 10 or 11 build,
   screen scaling, whether the DualSense opens and answers over USB and Bluetooth (reports per second), the
   DualSense audio device's channels, and whether libopus, SDL2 and XInput are present.
5. Start the app: `uv run python -m dualsense_health`. On the simulator, with no controller:
   `uv run python -m dualsense_health --simulate offset`.
6. Full test suite: `uv run pytest -q` (25–55 min).
   - Before changing code, run it once and record the result in PROJECT_NOTES.
   - Some tests are macOS-only and skip themselves, e.g. the exclusive-open test and the clang-built game
     fixtures.
   - Some depend on timing and can fail when the PC is busy (`test_games_check::test_huge_folder…`,
     `test_notices::test_window_shows_one_line…`). Re-run those alone before treating them as bugs.

**CI (GitHub Actions, `.github/workflows/ci.yml`):** every push runs lint + the fast tests on windows-2022 (Windows 10
generation) and windows-2025 (Windows 11 generation). The full suite on Windows + macOS runs only by hand
(Actions ▸ CI ▸ Run workflow): it costs a lot of runner minutes on a private repo (Windows counts 2×, macOS 10×). CI
tests the code, not the hardware. The first run already caught a Windows-only bug: a damaged history file couldn't be
moved aside while its handle was open (fixed, §69). Commits use the identity `M <m@dualhealth.invalid>`; keep it.

**Dependencies on Windows:**
- From `pyproject.toml`: hidapi, numpy, pefile, psutil, pysdl2 + pysdl2-dll, pyside6, sounddevice. All of them
  ship Windows wheels.
- `pyobjc-framework-gamecontroller` is macOS-only and is skipped on Windows by its marker.
- `winreg` and `ctypes.WinDLL` come with Python.
- **libopus is NOT a Python package.** It must be added on Windows (section 6.2).

---

## 4. What works on the Mac today (the bar for Windows)

Measured on the owner's DualSense (CFI-ZCT1W, white) on a Mac mini M4, macOS, USB and Bluetooth. "BT" means
Bluetooth.

**Windows must match every ✅ in both columns, unless the cell explains why not.**

| Area | Feature | USB (Mac) | BT (Mac) | Notes for Windows |
|---|---|---|---|---|
| Connect | Detect, open, firmware, MAC, factory calibration | ✅ | ✅ | BT feature reads need CRC handling (in `device.py`); the BT "answers but sends no input" state is detected |
| Connect | Report rate | ✅ ~250/s | ✅ 60–70/s on this Mac | Windows BT links usually run faster. Record the real rate |
| Connect | Reconnect, unplug mid-test, PS4/PS3 pad message | ✅ | ✅ | `hub._say_other_pads` |
| Live | Sticks, triggers, buttons, touchpad, gyro, accel | ✅ | ✅ | same parser; BT offset +1 and a 4-bit counter |
| Overview | Checkup (1 min, grade) and internal check | ✅ | ✅ | internal check thresholds are transport-aware (BT response ≤ 45 ms) |
| Sticks | Drift check, range check | ✅ | ✅ | |
| Sticks | **Recalibrate centre** (4-corner wizard) | ✅ | cable only (by choice) | the Fix menu says "needs the USB cable" before the click |
| Sticks | **Recalibrate range** (report 0x82) | ✅ | cable only (untested over BT) | |
| Sticks | Quick fine-tune, centre from flicks, restore an earlier calibration | ✅ | ✅ | BT feature writes need CRC32 (seed 0x53), handled in `DualSense._set_feature` |
| Sticks | **Keep permanently** + verify after a restart | ✅ | cable only (by choice) | a radio dropout mid-save is the one way to half-write permanent memory |
| Sticks | Cancel / Esc, Undo (controller reboot) | ✅ | ✅ | |
| Buttons | All 19 inputs, bounce/chatter test | ✅ | ✅ | |
| Triggers | Effects (presets, custom), motor test, range test | ✅ | ✅ | |
| Haptics | Classic rumble, actuator check | ✅ | ✅ | ⚠ a classic-rumble test over BT can **latch** the pad into rumble mode, silencing HD haptics until a full power-off (§49) |
| Haptics | **HD haptics** | ✅ USB audio ch 3/4 | ✅ report 0x32 | Mac BT link skips ~22 % of reports (slow link). Expect better on Windows; measure |
| Sound & light | Speaker, headphone jack, mic (tone + FFT) | ✅ | speaker **experimental** (Opus 0x39, choppy on this Mac); mic and headphone over BT not done | Windows retest of BT speaker is planned (§50, §54) |
| Sound & light | Light bar, player LEDs, mute LED, mute switch | ✅ | ✅ | |
| Touch & motion | Touchpad paint, two fingers, steadiness, motion check | ✅ | ✅ | |
| History | Per-minute health, events (knock, drop, phantom, chatter, stuck), battery runs and estimates, findings, health notes, export (HTML/CSV/JSON) | ✅ | ✅ | |
| Background | Tracker process, app↔tracker hand-over, start at login | ✅ | ✅ | verified on hardware §64: 3 s hand-over, 0 dropped |
| Data | settings / registration / calibration snapshots / history kept safe (atomic, fsync, .bak, daily backups, auto-restore) | ✅ | ✅ | data folder `%APPDATA%\DualSenseHealth` on Windows |
| Help | Connection check, "Will games see it?" (SDL + native layer), game scanner, reset outputs, restart controller, charge test, FAQ | ✅ | ✅ | Windows: native layer = XInput (code exists, untested); USB layer skipped (to build) |
| UI | 60 fps, light/dark, sizes 930×600 → 4K, controller navigation (hold L1/R1 on Buttons), reduce motion (follows macOS) | ✅ | ✅ | Windows: reduce-motion OS setting is stubbed (section 6) |
| Sound | Interface sounds + music on the default output | ✅ | ✅ | |

Real limits found on the Mac (not bugs):
- macOS keeps this DualSense's Bluetooth link in a slow mode: about 66 reports/s, and about 5 KB/s of output.
- That is why BT HD haptics skip about 22 % and BT speaker audio is choppy. Windows is expected to do better: measure
  it.

---

## 5. Platform-specific code: every place the OS matters

Status:
- **done**: written for Windows, still needs testing on Windows.
- **stub**: Windows returns a safe default.
- **missing**: still to build.

| Where | macOS | Windows today | Status |
|---|---|---|---|
| `storage/paths.py` data folder | ~/Library/Application Support/DualSenseHealth | %APPDATA%\DualSenseHealth | done |
| `device.share_with_games()` | hidapi opens exclusively by default on macOS → set shared | no-op (Windows HID opens are shared by default) | **verify** that games (SDL, Steam) still see the pad while the app/tracker runs |
| `monitor/control.py` start/stop tracker | new session, terminate+wait | DETACHED_PROCESS + new group; `stop()` sets the setting off then `terminate()` = TerminateProcess (no graceful flush) | done; **improve**: wait ~2 s for the tracker to exit by itself before terminating, or the last minute is lost |
| `monitor/autostart.py` login start | LaunchAgent plist, ProcessType Interactive | HKCU\…\Run value with **pythonw.exe** (no console), `--data-dir` arg | done, untested |
| Tracker priority | Interactive ProcessType (Background dropped 0.7–13 % of reports) | none | **measure**: Windows 11 "efficiency mode" / power throttling may throttle a background process; if reports drop, opt out (SetProcessInformation ProcessPowerThrottling) |
| `ui/theme.os_reduce_motion()` | NSWorkspace accessibilityDisplayShouldReduceMotion | returns False | **stub** → read SPI_GETCLIENTAREAANIMATION |
| `haptics/bt.py _latency_critical()` | NSProcessInfo latency-critical activity while streaming | no-op | maybe: timeBeginPeriod(1) during BT haptics streaming if pacing is late |
| `haptics/bt_audio._libopus()` | Homebrew libopus.dylib | looks for `opus.dll` on PATH | **done (§79)**: `native/libopus-0.dll` (MSYS2 Opus 1.6.1, x64) shipped in the package; full paths only |
| `haptics/audio.find_device()` / `diagnostics/audio.py` | DualSense = Core Audio device, 4 out / 2 in | must find "Wireless Controller"/"DualSense" with ≥ 4 out (WASAPI/MME/DirectSound list it differently) | **verify** channel count per host API; HD haptics need 4 output channels (ch 3/4) |
| `sound/mixer.pick_output()` | default output unless it's the DualSense | same | verify |
| `diagnostics/audio.MIC_BLOCKED` text | names macOS privacy settings | same text | **missing**: Windows text (Settings → Privacy → Microphone → "Let desktop apps access your microphone") |
| `troubleshoot/connection.pairing_steps()` | System Settings → Bluetooth | Win10 and Win11 menu paths (build ≥ 22000 = 11) | done (text only), verify the wording on both |
| `diagnostics/system_detect` USB layer | ioreg | returns None (skipped) | **missing**: Windows PnP (e.g. `pnputil /enum-devices /connected` or SetupAPI) |
| `diagnostics/system_detect` native layer | Apple GameController (pyobjc) | XInput 1.4 via ctypes | done, untested |
| `diagnostics/game_support` | Mach-O links via `otool` | PE imports via pefile (tested with synthetic PEs) | done; verify on real games |
| `ui/pages/games_check.pick_game` | file dialog for .app | folder dialog | done |
| `ui/pages/connection_compare` | "Mac" column | "Windows" column | done; fill the Windows column with measured facts |
| `troubleshoot/conflicts.py` | Steam process names | Steam, DSX, DS4Windows, reWASD, HidHide (.exe stripped) | done; verify the real process names |
| `ui/main_window.auto_scale_factor()` | scales up 4K at 100 % scaling | same logic | **verify** it never doubles with Windows display scaling (125–200 %) |
| Fonts (`ui/assets/fonts`, SST if installed) | Hind bundled | same | verify the rendering (ClearType) and the hint/elide widths |
| `tests/test_today_traps` exclusive-open | macOS-only test | skipped | — |

---

## 6. Development: Windows-only work

### 6.1 Must-have for parity
1. **Bluetooth on Windows, everything** (§46.1). Run the full app over BT: every page, the Checkup, background
   tracking and the hand-over.
   - Check that Windows accepts our BT output report IDs and lengths: 0x31 (78 B), 0x32 (142 B HD haptics), 0x39
     (547 B speaker). The Windows HID stack rejects report IDs or lengths not in the device's descriptor. If a write
     fails, compare against the descriptor (hidapi `get_report_descriptor`).
   - Calibration over BT: fine-tune, flicks and restore must work as on the Mac. Permanent save stays cable-only
     (a choice, §47).
   - Range calibration over BT (report 0x82) was never tried. Try it on Windows. If it works, enable it on both
     systems; if not, record the proof.
2. **USB audio on Windows**: HD haptics (4-channel output, ch 3/4), speaker, headphone jack, mic loopback test.
   Check the device's channel layout under WASAPI. If Windows offers only 2 channels in shared mode, try WASAPI
   exclusive or another host API.
3. **libopus for the BT speaker**: bundle a 64-bit `opus.dll` (from the official Opus release or vcpkg). Make
   `_libopus()` look next to the app/package first. On x64 Windows the variadic `opus_encoder_ctl` call works as
   it does now: keep the explicit argtypes.
4. **Background tracker on Windows**:
   - start at login (Run key with pythonw);
   - graceful stop (control.stop: wait for self-exit before TerminateProcess);
   - power throttling (measure dropped reports over 150 s like §31; opt out if needed);
   - single instance and app.lock lease (psutil create_time works on Windows).
5. **Reduce motion**: implement `theme.os_reduce_motion()` for Windows (SPI_GETCLIENTAREAANIMATION via ctypes
   user32.SystemParametersInfoW).
6. **Windows wording**:
   - mic privacy (MIC_BLOCKED);
   - any "macOS" mention in FAQ, Help and the connection table;
   - the Windows column in `connection_compare.py` with real measurements.
7. **"Will games see it?"**:
   - the USB layer via PnP;
   - the XInput line (no translator → "not visible (normal)"; with Steam Input or DSX → "a controller is there");
   - run it with DS4Windows, HidHide and Steam each on and off (§46.2).
8. **Check a game… on real games** (§46.3): one each of SDL, XInput-only, Unity Input System, Unreal,
   PlayStation port (libScePad) and GameInput. Compare each verdict with reality and keep a table.

### 6.2 Packaging (Windows only)
- **PyInstaller onedir build**. Include:
  - Qt WebEngine (for the 3D view);
  - opus.dll, plus the SDL2.dll from pysdl2-dll;
  - hidapi's DLL (in the wheel);
  - fonts and assets.
- An entry point for the games checker. Today it runs as `python -m dualsense_health.diagnostics.system_detect`;
  frozen apps need their own (§46.5).
- The tracker must start from the frozen app (`sys.executable` is the .exe; `-m` doesn't apply): add a
  `--tracker` switch to the main executable.
- **Installer** (Inno Setup or MSIX), a Start-menu shortcut and an icon.
- Unsigned builds get a SmartScreen warning. Code signing is a later decision.
- Data stays in `%APPDATA%`, so uninstall and reinstall keep history (owner's rule, §59).

### 6.3 Later, by choice (not parity)
- **Xbox translator** (§46): ViGEmBus + `vgamepad` + optional HidHide.
  - Off by default.
  - Warn about kernel anti-cheat games.
  - x64 Windows only.
- **PS4 DualShock 4** support (small to medium), then **PS3** (cable only; the DsHidMini driver on Windows).
  Today they show the "not supported yet" message.
- **Toast notifications** for health notes (works on 10 and 11: `windows-toasts` or `winotify`).

---

## 7. Test checklist on Windows

Do it on **Windows 10 first** (the owner's PC), then Windows 11.
- Use the owner's white DualSense, the controller that was measured on the Mac.
- Write each result into PROJECT_NOTES as a new section, with numbers: reports per second, drops, times.

**A. Setup**
- [x] setup.ps1 runs. (Windows 10, §70)
- [x] The platform check has no ✗. (§70: warnings only: libopus; SDL2 fixed)
- [x] Full test suite: note the pass count. (§70: 706 passed, 5 failed (1 timing, 4 in the 3D session's
  tests: file encoding), 10 skipped)

**B. USB**
- [x] Every page with live input. (§78)
- [x] Checkup: grade A on the healthy controller. (§78)
- [x] Internal check. (§78)
- [x] Drift and range checks. (§78)
- [x] Centre wizard → Keep permanently → verified after the restart. (§78: Keep + verify via Centre from flicks;
  §81: corner wizard retested, warning works, result worse than saved so undone)
- [x] Range calibration → Keep. (§81: re-centre hang found and fixed; kept, verified, centred)
- [x] Fine-tune; centre from flicks; restore; Undo; Cancel/Esc mid-wizard. (§78; restore §80)
- [x] Buttons: all 19 inputs; bounce test. (§78: bounce covered by 0 drops)
- [x] Triggers: effects, motor test, range. (§78)
- [x] Haptics: rumble and HD haptics. (§78, WASAPI)
- [ ] Sound & light: speaker, headphones, mic loopback, lights, mute. (§78: all but headphones: none to hand;
  loopback fixed)
- [x] Touch & motion. (§78)

**C. Bluetooth**
- [x] Pair using the in-app steps (Windows 10 wording). (§81)
- [x] Report rate (compare with the Mac's ~66/s). (§81: ~690/s, 0 lost)
- [ ] Everything in B that is ✅ for BT in section 4.
- [x] HD haptics over BT: % of reports skipped. (§81: 0 %; the check's HD step fixed)
- [x] BT speaker (standard 0x39 first). (§81: heard; 89 reports, 0 late) **Never run the GREEN variant of `tools/bt_speaker_light.py`** (it jammed
  the controller until the reset hole, §51).
- [x] Classic rumble latch: does the app leave the pad latched? (§81: no; a crash buzzes ~5 s)
- [x] Range calibration over BT (new). (§81: works, temporary; Undo restores all 12 values; Keep still needs the cable)

**D. Background**
- [x] Enable tracking. (Fixed: the switch's tracker had a black console window; closing it killed it, §81.)
- [x] Quit the app → the tracker takes over (time it). 0–1 s over Bluetooth.
- [x] Use the pad 3 min.
- [x] Reopen the app → it takes over again. 0 s.
- [x] History: no gap; ONE battery run across the hand-over (the §64 fix). One run across app → tracker → app →
      tracker. (Found and fixed: impossible Bluetooth lost counts, §81.)
- [x] Log off and on → the tracker starts at login. Owner preferred not to sign out: the exact Run-key command was
      run as the normal user (pythonw, no window, ~2 % of one core, 23 MB); Windows running the Run key itself is
      standard (DSX starts the same way). A real sign-out stays worth doing once.
- [x] Measure dropped reports over 150 s. Tracker over Bluetooth, 3 min: 116,200 reports, 2 lost (0.002 %).

**E. Data safety**
- [x] Damage settings.json and history.sqlite by hand → the app restores from `.bak` / backups. (§71, scratch
  folder, controllers.json too; `tools/data_safety_check.py`)
- [x] Daily backup folder created. (§71)
- [ ] Uninstall and reinstall (packaged build) → history still there.

**F. Games and coexistence**
- [ ] "Will games see it?" with nothing running, then Steam Input on, DSX, DS4Windows (hide on and off), HidHide.
- [ ] While the app or tracker runs, a game still sees and uses the pad (shared HID open).

**G. UI**
- [ ] 60 fps: `uv run python tools/frame_bench.py`.
- [ ] Display scaling 100 / 125 / 150 / 200 %: no double scaling, nothing clipped at 930×600.
- [ ] Dark and light.
- [ ] Sounds and music on the default output, never on the controller.
- [ ] Reduce motion follows Windows' "Show animations" setting (after 6.1.5).

---

## 8. Suggested order

1. Setup + platform check + full suite (section 3). Fix anything that breaks the suite on Windows first.
2. USB parity (7B), then Bluetooth parity (7C): this is the core requirement (§22, "Bluetooth = wired").
3. Background tracker on Windows (6.1.4, 7D).
4. Audio: USB devices, then libopus and the BT speaker (6.1.2–3).
5. Games check on Windows (6.1.7–8).
6. Windows wording + reduce motion (6.1.5–6).
7. Packaging (6.2).
8. Windows 11 pass of 7A–7G.
9. Then, by choice: PS4, toasts, and a **tray icon for the background tracker** (owner, 2026-12-13: "stays on
   the taskbar with a little icon"; Open DualHealth / Pause tracking / battery). UI: design it with the Mac session
   (menu-bar icon there). Costs the tracker Qt (~23 → ~60–80 MB).
10. **Last of all: the Xbox translator** (owner, 2026-12-13): only after everything works, the UI is done
    (3D controller included) and Mac/Windows parity is proven. Needs a warning before installing the driver and a
    disclaimer first (§45–46).

## 9. Rules that carry over (don't break these)

- **Calibration safety:**
  - temporary first, Keep only by an explicit click (now `design.ask()`, default "Not now");
  - permanent save only on the cable;
  - verify after a restart;
  - leaving the page pauses a flow;
  - Undo = controller reboot.
- **Never leave the controller in a bad state.**
  - Tools that stream to the controller use `tools/_bt_common.bt_session()`: timed writes, stop on a jam, ALWAYS
    restore.
  - The reset hole is on the back next to the SONY logo (5 s with a pin).
- **Data:** nothing is ever deleted except by "Delete history". Schema changes are additive only (`PRAGMA
  user_version`, §59). Background tracking is **off by default** (owner, 2026-12-13).
- **UI rules:**
  - plain words, with states "good · worth a look · needs attention · retest";
  - text in `prose()` (short paragraphs, roomy, ~600 px wide);
  - nothing jumps;
  - messages fade after ~6 s;
  - limits are explained before the click (§65, `notes-incoming/BRIEF.md`).
- **Tests:**
  - `tests/conftest.py` forces offscreen + a scratch data folder; never point a test or tool at the real data
    folder;
  - every behaviour change gets a test;
  - an old test that asserts deliberately changed behaviour is updated, with a note.
- `ui/view3d/` belongs to the 3D session. Coordinate before editing.

## 10. Cheat sheet

```
uv sync                                         # install / update dependencies
uv run python -m dualsense_health               # the app
uv run python -m dualsense_health --simulate offset   # no controller needed
uv run python tools/platform_check.py           # what works on this computer
uv run python tools/probe.py                    # quick console probe of the real controller
uv run python tools/check_internals.py          # internal health check, console
uv run python tools/checkup_live.py --hands-off # the Checkup's hands-off part
uv run python tools/transport_compare.py        # USB vs Bluetooth side by side
uv run python tools/background_bench.py --tracker   # CPU and dropped reports of the tracker
uv run python tools/frame_bench.py 4            # frames per second on every page
uv run python tools/screens.py out_dir          # screenshots of every page, light + dark (simulator)
uv run pytest -q                                # full test suite
uv run ruff check src tests                     # lint (line length 120)
```
