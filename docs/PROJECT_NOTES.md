# DualSense Health: Project Notes

> Living document. It holds the ideas, research, decisions and plan for this project.
> **New agent? Read §1–§5 for the idea, §16 for the hardware facts, §17 + §19 for what to verify next, §18 for the battery life feature, §20 for the 3D controller UI, §21 for future ideas, §22 for the **Bluetooth = wired parity requirement**, and §23 for onboarding (model number).**
>
> **3D DualSense work happens in a separate session: start from `docs/HANDOFF_3D.md`.**
>
> **3D UI inspiration video:** https://x.com/JaydenDavisNC/status/2131377384796618921. Download it and analyse it frame by frame per **§24**, then build a **higher-fidelity** model from real reference photos.
>
> **Our test controller is a standard DualSense (NOT an Edge).** V1 (CFI-ZCT1W) or V2 (CFI-ZCT2W) is still unknown, see §19.1. Edge support is **out of scope for v1**. Keep the code Edge-tolerant (don't crash on PID `0x0DF2`), but don't build Edge features.
> Update it whenever a decision changes. Last updated: 2026-12-12 (§54). Where an early section and a later one disagree,
> the later one wins (Bluetooth especially: §47–§54 supersede the early "BT untested / USB-only" notes).

---

## 1. Vision

A **local Windows desktop app** for the PS5 DualSense controller (connected to the PC by USB or Bluetooth) that:

1. Shows **controller status** at a glance: battery level, charging state, connection type.
2. Runs **diagnostic tests**: buttons, sticks (drift, circularity, range), triggers (range and adaptive resistance).
3. Can **recenter / recalibrate the sticks** (L3/R3), in software and optionally stored on the controller.
4. **Runs in the background** (system tray), quietly logging input health, and **warns early** when the controller shows signs of failing: growing stick drift, phantom inputs, button chatter, a dead trigger motor.
5. Keeps a **history** of errors and test results so you can see how the controller changes over weeks or months.
6. Has a **clean, simple UI** that's easy to understand, with settings to personalise it.

What makes it different from existing tools: they're mostly one-off testers (open a web page, test, close). **The new part here is long-term health monitoring**: trend tracking and phantom input detection while you actually play.

> **Positioning (owner, 2026-12-11):** a **local checker + troubleshooter** that confirms the controller works and fixes
> what can be fixed on the controller itself (calibration, stuck outputs, restart). It does **not** replace Steam Input,
> DSX or DS4Windows and must coexist with them: it only *explains* when one of them blocks access (§26).

### Non-goals (for now)
- Running on the PS5 itself (not possible, Sony doesn't allow it).
- Remapping, emulating an Xbox controller, or competing with Steam Input / DSX / DS4Windows (they do that; we coexist).
- Repairing hardware. Software can compensate for drift but can't fix a worn potentiometer.
- macOS/Linux. Keep the code portable where it's cheap, but Windows is the target.

---

## 2. Feature list and feasibility

| # | Feature | Feasible | Notes |
|---|---|---|---|
| F1 | Battery level | ✅ | The input report's status byte holds the battery level in the low nibble (0–10, so ~10% steps). Not an exact percentage. |
| F2 | Charging state | ✅ | High nibble of the same byte: discharging / charging / full / error states (abnormal voltage, abnormal temperature, charging error). |
| F3 | USB + Bluetooth | ✅ | USB input report ID `0x01`, BT extended report `0x31` (data shifted by 1 byte). BT output reports need a CRC32 (seed `0xA2`). |
| F4 | Button accuracy test | ✅ | Live button map, press counter, press duration, chatter detection. |
| F5 | Stick drift test | ✅ | Hands-off resting measurement: offset from center (128,128), noise (std dev), suggested deadzone. |
| F6 | Stick circularity / range test | ✅ | Rotate the stick around its edge and plot the outline. Compute circularity error and max reach per direction. |
| F7 | Recenter sticks (software) | ✅ | Per-stick offset and deadzone applied inside our app (and to our drift metrics). Doesn't affect games unless we emulate a virtual pad (out of scope). |
| F8 | Recalibrate sticks (stored on controller) | ⚠️ | Possible with undocumented feature reports. `dualshock-tools` does exactly this (MIT licensed, so we can port it with attribution). Risky: a bad calibration makes things worse. Ship it later, behind warnings, **USB only**. DualSense Edge stick modules reportedly can't save permanently without a hardware mod. |
| F9 | Trigger range test | ✅ | L2/R2 analog values 0–255. Check that the full travel reaches 0 and 255, and check smoothness. |
| F10 | Adaptive trigger profiles | ✅ | Send effect modes Off / Feedback / Weapon / Vibration plus the derived ones (slope, multi-position, bow, galloping, machine). |
| F11 | Trigger resistance "check" | ⚠️ | **No force sensor**, so we can't measure force. What we can do: apply a profile, watch the trigger position (does the travel stop where a wall should be?), read the trigger-effect status bits in the input report (to verify), and ask the user to confirm what they felt. Good enough to catch a dead or weak trigger motor. |
| F12 | Background tray monitoring | ✅ | Tray app that reads HID reports, computes rolling metrics and stores summaries in SQLite. Must coexist with Steam Input / DS4Windows (see Risks). |
| F13 | Fault and phantom input detection | ✅ | Heuristics, see §7. |
| F14 | Error and test history | ✅ | SQLite plus charts in the UI. |
| F15 | Settings / personalisation | ✅ | Theme (light/dark/accent), lightbar colour, thresholds, notification preferences, start with Windows, polling rate for background mode. |
| F16 | Notifications | ✅ | Windows toast when a threshold is crossed (for example "Left stick drift up 40% this month" or "Battery low").|
| F17 | Battery drain tracking | ✅ (nice-to-have) | Log level over time and estimate drain per hour. Over months this hints at battery wear. |

---

## 3. Research: existing projects and websites

Checked on 2026-12-11 (GitHub stats taken from the GitHub API that day).

### 3.1 Websites (browser-based, WebHID / Gamepad API)

| Site | What it does | Relevance |
|---|---|---|
| **[dualshock-tools.github.io](https://dualshock-tools.github.io)** ("DualShock Calibration GUI") | **This is the stick recenter site you remembered.** Connects through WebHID (Chrome/Edge), does **stick center calibration and range calibration stored on the controller**, input visualisation. DS4, DualSense and DualSense Edge. Calibration needs a USB connection. The center wizard can't be cancelled once started. | ⭐ Main reference for F8. Open source, MIT. |
| [gpad.pages.dev/test/ps5-controller](https://gpad.pages.dev/test/ps5-controller) | Drift, trigger range, buttons, rumble. No battery. | UX reference for the tester screens. |
| [webcammictest.com/gamepad/drift](https://webcammictest.com/gamepad/drift/) | 10-second resting drift measurement with a severity grade. | Good idea to copy: **severity grade + suggested deadzone**. |
| [ghacks Controller Tester](https://www.ghacks.net/tools/controller-tester/), [zap-hosting gamepad tester](https://zap-hosting.com/en/tools/pc-peripherals/gamepad-tester) | Generic gamepad testers: circularity, resting offset, suggested deadzone. | UX reference. |
| [DriftGuard (Steam)](https://store.steampowered.com/app/3174550/DriftGuard_Gamepad_Maintenance_Tool/) | Paid gamepad maintenance tool, battery/status data. | The closest commercial competitor. Worth a look at its feature set. |

**Limitation of all web tools:** the browser Gamepad API doesn't expose battery or adaptive triggers (WebHID does, but only while the tab is open). **Nothing web-based can monitor in the background.** That's why this project is a native app.

### 3.2 GitHub: libraries and apps

| Repo | Lang | License | Stars / last push | Use for us |
|---|---|---|---|---|
| **[dualshock-tools/dualshock-tools.github.io](https://github.com/dualshock-tools/dualshock-tools.github.io)** | JS | **MIT** | 823 / Oct 2026 | ⭐ **Port the calibration protocol** (feature reports for center/range calibration and the permanent-store sequence). Look at `js/`. |
| **[flok/pydualsense](https://github.com/flok/pydualsense)** | Python | **MIT** | 166 / Nov 2026 | ⭐ **Candidate base library** for the HID layer: input parsing, trigger modes, lightbar, battery. Docs: [flok.github.io/pydualsense](https://flok.github.io/pydualsense). PyPI `pydualsense` (0.7.x). |
| [yesbotics/dualsense-controller-python](https://github.com/yesbotics/dualsense-controller-python) | Python | unclear ("NOASSERTION") | 85 / Aug 2026 | Event-based API, battery examples. Triggers are "experimental". **Unclear license, so reference only.** |
| [nsfm/dualsense-ts](https://github.com/nsfm/dualsense-ts) | TypeScript | LGPL-3.0 | 61 / Dec 2026 | Very complete, active (battery, triggers, BT+USB, motion). Reference for the protocol. Only a candidate base if we pick an Electron/Tauri stack. |
| [nowrep/dualsensectl](https://github.com/nowrep/dualsensectl) | C | **GPL-2.0** | 452 / Feb 2026 | Linux CLI: battery, trigger modes. **Reference only, don't copy code** (GPL would force our license). |
| Linux kernel `hid-playstation.c` ([source](https://sources.debian.org/src/linux/6.1.133-1/drivers/hid/hid-playstation.c)) | C | GPL-2.0 | n/a | ⭐ **Most authoritative protocol documentation**: report structs, battery/charging bits, CRC seeds, output report layout. **Read it, don't copy it.** |
| [Nielk1 TriggerEffectGenerator gist](https://gist.github.com/Nielk1/6d54cc2c00d2201ccb8c2720ad7538db) | C# | **MIT** | n/a | ⭐ **The reference for adaptive trigger effect bytes**: Feedback `0x21`, Weapon `0x25`, Vibration `0x26`, plus Slope, MultiplePosition*, Bow, Galloping, Machine. Port it to Python. |
| [Game Controller Collective wiki: DualSense data structures](https://controllers.fandom.com/wiki/Sony_DualSense/Data_Structures) | docs | n/a | n/a | Byte-level docs for input/output/feature reports. |
| [SensePost: DualSense reverse engineering](https://sensepost.com/blog/2020/dualsense-reverse-engineering/) | blog | n/a | n/a | Background reading. |
| [Paliverse/DualSenseX](https://github.com/Paliverse/DualSenseX) | C# | n/a | n/a | Popular Windows app (paid on Steam). UX and feature reference for trigger profiles. |
| [Ohjurot/DualSense-Windows](https://github.com/Ohjurot/DualSense-Windows), [localcc/Daisy](https://github.com/localcc/Daisy) | C++ | n/a | n/a | Older C++ libs, reference only. |
| [BadMagic100/DualSenseAPI](https://github.com/BadMagic100/DualSenseAPI) | C# | MIT | **archived 2021** | Don't use. |
| DS4Windows (Ryochan7's) | C# | n/a | discontinued (unverified, repo moved/renamed) | Well-known remapper. Matters to us mostly as **a program that may grab the controller exclusively** (see Risks). |

### 3.3 Conclusion: what to build on

There's **no single repo that fits as a whole base**. The plan is to **build our own app on solid, permissively licensed pieces**:

- **HID transport:** `hidapi` (Python package `hidapi` / `hid`).
- **DualSense protocol:** start with **`pydualsense` (MIT)** as a dependency. If it gets in the way (threading model, missing fields, BT quirks), replace it with our own thin `protocol/` module written against the kernel driver docs.
- **Trigger effects:** port **Nielk1's generator (MIT)** into `triggers/effects.py`.
- **Stick calibration on the controller:** port the sequence from **dualshock-tools (MIT)**, with attribution in `CREDITS.md`.
- **GPL/LGPL projects** (dualsensectl, kernel, dualsense-ts): **read for understanding, never copy code.**

---

## 4. Tech stack decision

**Chosen (v1): Python 3.12+ · hidapi · pydualsense · PySide6 (Qt 6) · SQLite · PyInstaller**

Why:
- Quickest to prototype with. The protocol is just bytes, which is easy to handle in Python.
- PySide6 gives a native-feeling, themeable UI, `QSystemTrayIcon` for background mode, and QtCharts / pyqtgraph for live stick plots.
- SQLite is built in, zero setup, and perfect for local history.
- PyInstaller produces a single `.exe`.
- PySide6 is LGPL, which is fine for a dynamically linked app.

Alternatives considered:
- **C# / .NET 8 + WPF + HidSharp:** smaller exe, very native. Good fallback if Python packaging or performance becomes a problem.
- **Tauri (Rust + web UI) + dualsense-ts / hidapi-rs:** nicest UI options, but more moving parts.
- **Web app (WebHID):** rejected because it can't run in the background.

> Note: the machine has Python 3.14 installed. Check that PySide6 / hidapi wheels exist for 3.14. If they don't, use a 3.12/3.13 venv (for example with `uv`).

---

## 5. Architecture

```
┌────────────────────────────── UI (PySide6) ──────────────────────────────┐
│  Dashboard │ Sticks │ Buttons │ Triggers │ History │ Settings │ Tray icon │
└──────────────▲─────────────────────────────────────────────▲─────────────┘
               │ Qt signals (state snapshots, events)         │
┌──────────────┴──────────── Core / Services ─────────────────┴────────────┐
│ DeviceManager   discovery, hot-plug, USB/BT detection, reconnect          │
│ InputReader     dedicated thread, reads reports → ControllerState         │
│ OutputWriter    lightbar, rumble, trigger effects (CRC32 on BT)           │
│ Diagnostics     drift / circularity / button / trigger test procedures    │
│ HealthMonitor   rolling metrics + fault/phantom heuristics (§7)           │
│ Calibration     software offsets; (later) on-device calibration           │
│ Notifier        Windows toasts                                            │
└──────────────▲───────────────────────────────────────────────────────────┘
               │
┌──────────────┴──────────── Storage (SQLite) ─────────────────────────────┐
│ sessions · battery_samples · health_snapshots · events · test_results ·   │
│ settings · controllers                                                    │
└──────────────────────────────────────────────────────────────────────────┘
               │
          hidapi  ⇄  DualSense (USB 0x054C:0x0CE6 / Edge 0x0DF2, or Bluetooth)
```

Principles:
- **The protocol layer is pure and testable**: `parse_input_report(bytes) -> ControllerState` and `build_output_report(...) -> bytes` have no I/O, so they can be unit-tested with recorded report captures.
- **One reader thread** owns the HID handle. The UI only receives immutable snapshots, throttled to about 60 Hz for display, while the monitor sees every report (DualSense sends up to ~250 Hz on USB / BT).
- **Background mode doesn't store raw input streams** (too much data, and privacy). It stores **aggregated metrics** per minute or session, plus **anomaly events** with a short raw context window (±1 s) for debugging.
- **Identify each controller** (MAC address / serial from a feature report) so history is per controller. You may own more than one.

### Proposed folder layout
```
dualsense-health/
├─ README.md
├─ CREDITS.md                 # attributions (pydualsense, dualshock-tools, Nielk1)
├─ pyproject.toml             # deps, ruff, pytest config
├─ .gitignore
├─ docs/
│  ├─ PROJECT_NOTES.md        # this file
│  └─ protocol.md             # byte-level notes we verify ourselves
├─ src/dualsense_health/
│  ├─ __main__.py
│  ├─ protocol/               # report parsing/building, CRC, constants
│  ├─ device/                 # discovery, reader/writer threads
│  ├─ triggers/               # effect generators + profile presets
│  ├─ diagnostics/            # test procedures
│  ├─ monitor/                # health metrics + anomaly detection
│  ├─ calibration/
│  ├─ storage/                # sqlite schema + repository
│  └─ ui/                     # PySide6 windows, widgets, theme
├─ tests/
│  └─ fixtures/               # captured raw reports (USB + BT)
└─ tools/
   └─ capture_reports.py      # dev tool: dump raw reports to fixtures
```

---

## 6. Protocol cheat sheet (to verify in Phase 1)

> **Superseded by §16** (round 2 research, exact byte layout with confidence levels). Kept here as a quick summary.

Sources: kernel `hid-playstation.c`, the controllers wiki, pydualsense, Nielk1.

- **Vendor/Product:** Sony `0x054C`, DualSense `0x0CE6`, DualSense Edge `0x0DF2`.
- **USB input:** report `0x01`, 64 bytes. **BT input:** after requesting feature report `0x05` (calibration), the controller switches to extended report `0x31` (78 bytes, payload offset +1, CRC32 at the end).
- **Common input fields:** LX, LY, RX, RY (0–255, center ~128), L2/R2 analog (0–255), buttons bitfields (D-pad as hat value), timestamp, gyro/accel (int16 ×3 each), touchpad (2 fingers), **trigger effect status** per trigger, **status byte**: battery `& 0x0F` (0–10), charging `>> 4`:
  - `0x0` discharging, `0x1` charging, `0x2` full, `0xA` abnormal voltage, `0xB` abnormal temperature, `0xF` charging error.
- **Output report:** USB `0x02` / BT `0x31` (+ sequence tag, + CRC32 with seed `0xA2`). Holds valid-flag bytes, rumble, **right trigger effect (11 bytes)**, **left trigger effect (11 bytes)**, mic LED, player LEDs, lightbar RGB.
- **Trigger effect modes (Nielk1):** `0x05` Off, `0x21` Feedback (zone-based resistance, strength 0–8 for each of 10 zones), `0x25` Weapon (start, end, strength), `0x26` Vibration (zones, amplitude, frequency). Derived: Slope Feedback, Multiple Position Feedback / Vibration, Bow, Galloping, Machine. Avoid the legacy "Simple_*"/"Limited_*" modes.
- **Feature reports:** `0x05` calibration (gyro/accel), `0x09` pairing info (MAC address, used as the controller ID), `0x20` firmware info. Stick calibration commands: see dualshock-tools source.

---

## 7. Health monitoring and fault detection (the core idea)

### 7.1 Metrics tracked over time (per controller, per stick/button)
| Metric | How |
|---|---|
| **Resting offset** per stick | When the stick is "idle" (no movement for N seconds, near center), sample the position. Track the mean distance from center. **Rising trend = developing drift.** |
| **Resting noise** | Std dev of the idle samples. Jitter also points to a worn potentiometer. |
| **Max reach / range** per direction | Does the stick still reach the edge in all directions? A shrinking range is a wear sign. |
| **Circularity error** | From explicit tests, plus passively from the outline of observed edge samples. |
| **Trigger full travel** | Does L2/R2 still reach 255 when pressed hard, and return to 0? |
| **Button press stats** | Count, duration distribution, **chatter rate** (release→press again in < ~10–15 ms while held = bouncing contact). |
| **Battery** | Level samples during sessions → drain rate per hour. Over months, rising drain = battery wear. |
| **Connection** | BT disconnects per hour, report-rate drops, missing sequence numbers. |

### 7.2 Phantom ("fake") input detection
Heuristics, combined into a score rather than single triggers:
- **Controller is resting but inputs happen:** gyro and accelerometer are almost perfectly still (nobody is holding it), **yet** a stick leaves its deadzone or a button registers. A phantom input almost by definition. ⭐ This is the strongest signal and a unique idea.
- **Impossible timing:** presses shorter than ~5 ms, or many rapid toggles a human can't produce.
- **Bounce / chatter** on release (see above).
- **Stick spikes:** a single-report jump to an extreme value and straight back (an electrical glitch, not a movement).
- **Stuck input:** a button held continuously for an unusually long time while other inputs show the user isn't active.

### 7.3 Alerts and severity
- Each metric gets **thresholds** (configurable in Settings) → `OK / Watch / Warning / Failing`.
- Use **trends, not single readings**: compare the 7-day median against the controller's own baseline from its first week of use.
- Toast notification + an entry in the History timeline. Never spam: one alert per metric per day maximum.

### 7.4 Recommended actions shown to the user
- Drift is small → suggest a deadzone value / software recenter.
- Drift is growing → suggest on-device recalibration (F8).
- Drift is still bad after calibration, or noise is high → probably hardware wear (cleaning, a stick module replacement, warranty).

---

## 8. Diagnostic tests (UI flows)

1. **Stick drift test:** "Put the controller on a flat surface and don't touch it" → 10 s countdown → result card per stick: offset, noise, severity grade, suggested deadzone. Use the gyro to verify it really wasn't touched.
2. **Circularity / range test:** "Rotate each stick slowly around the edge 3 times" → plot the outline against a perfect circle → circularity error %, weak directions highlighted.
3. **Button test:** controller diagram where every button lights up when pressed. Checklist "press every button once" plus a chatter test ("press X 20 times quickly"). Includes the touchpad click, PS, Create, Options, mute, and the Edge back paddles if present.
4. **Trigger range test:** press L2/R2 fully, see the analog bar from 0→255 and a smoothness graph.
5. **Adaptive trigger test:** pick a profile → feel it → the app checks where the travel stopped / whether the effect status bit reports active → user confirms "I felt it: Yes / Weak / No".
6. **Rumble / lightbar / speaker check:** quick output sanity checks (nice-to-have).
7. **Full checkup:** runs 1–5 in sequence and produces a single "Health report" saved to History.

### Trigger profile presets (user-facing names)
- **Off**: no resistance
- **Light / Medium / Heavy**: constant feedback across the full travel
- **Gun (single shot)**: Weapon, wall then a break
- **Machine gun**: Vibration at high frequency
- **Bow**: increasing tension, snap release
- **Brake pedal**: slope feedback (soft → hard)
- **Galloping**: rhythmic pulses
- **Stiff click / Two-stage**: multi-position feedback
- **Custom**: zone editor (10 zones, strength 0–8), saved per user

---

## 9. UI / UX direction

- **Clean and simple**: a sidebar with Dashboard, Sticks, Buttons, Triggers, History, Settings.
- **Dashboard** = a single glance: big controller illustration, battery ring + charging icon, connection badge (USB/BT), overall health status pill (OK/Watch/Warning), last checkup date, "Run full checkup" button.
- **Plain language** everywhere ("Your left stick drifts slightly, set a deadzone of 6%") instead of raw numbers. Raw numbers live behind an "Advanced" toggle.
- Dark mode by default, light mode available. Accent colour can follow the lightbar colour.
- **Tray icon** shows the battery level. Right-click menu: open, run checkup, pause monitoring, quit.
- Accessibility: never use colour alone for status (add an icon + text), and support keyboard navigation.

### Settings
- Theme / accent / lightbar colour
- Start with Windows, start minimised to tray
- Background monitoring on/off, sampling detail (low/normal/high)
- Alert thresholds (simple: Sensitive / Balanced / Relaxed; advanced: per metric)
- Notifications on/off per type (battery low %, drift, phantom input, disconnects)
- Software deadzone/offset per stick
- Data: history retention (for example 6 months), export CSV/JSON, clear history

---

## 10. Data model (SQLite, first draft)

```sql
controllers(id TEXT PK /*MAC*/, model TEXT, nickname TEXT, firmware TEXT, first_seen, last_seen)
sessions(id PK, controller_id, started_at, ended_at, connection TEXT /*usb|bt*/)
battery_samples(session_id, ts, level INT /*0-10*/, status INT)
health_snapshots(controller_id, ts, metric TEXT, value REAL)   -- per-minute/session aggregates
events(id PK, controller_id, ts, type TEXT, severity TEXT, details JSON) -- anomalies, disconnects, alerts
test_results(id PK, controller_id, ts, test TEXT, result JSON, grade TEXT)
settings(key TEXT PK, value JSON)
```

---

## 11. Risks and gotchas

| Risk | Mitigation |
|---|---|
| **Steam Input / DS4Windows / HidHide grab the controller** (exclusive access, or the device is hidden) | Detect open failures and show a clear message: "Close Steam Big Picture / DS4Windows, or allow access". Usually Windows allows shared read access to HID. |
| Bluetooth starts in a simplified report mode | Request feature report `0x05` to switch to the full `0x31` mode, like the kernel/pydualsense do. Note: this may change how other apps see the controller until it reconnects. |
| BT output reports need a correct CRC32 | Unit-test the CRC against known-good captured reports. |
| On-device calibration can make things worse | USB only, explicit warnings, back up the current calibration first, a "temporary (until power-off)" option before "permanent". Port carefully from dualshock-tools. |
| Polling in the background costs battery / CPU | Reading HID is cheap. Aggregate in memory and write to the DB once a minute. No UI updates while hidden. |
| Battery reports only 10 levels | Display a range ("~60–70%"), don't fake precision. |
| False drift alarms (user is resting a thumb on the stick) | Use the gyro "untouched" check and require a sustained trend. |
| Fake/clone controllers behave differently | Read the firmware/feature reports and warn if unexpected. |
| Python 3.14 wheel availability | Pin the venv to a supported Python version. |
| Licensing | Only copy MIT code (pydualsense, dualshock-tools, Nielk1) with attribution. GPL/LGPL code is reference only. |

---

## 12. Roadmap

**Phase 0: Setup** *(current)*
- [x] Project folder, notes, research
- [x] `git init`, `pyproject.toml`, venv, ruff + pytest, `.gitignore`, `CREDITS.md` (2026-12-11, uv, Python 3.12)

**Phase 1: Connect and read (MVP proof)** *(done on macOS/USB 2026-12-11; still to do: BT on hardware, Windows run)*
- [x] Discover the DualSense over USB and BT, detect the connection type (`device.py`, hidapi `bus_type`; **BT path untested on hardware yet**)
- [x] `tools/capture_reports.py`: dump raw reports into fixtures (MAC anonymised) → `tests/fixtures/usb_*`
- [x] Parse the input report → `ControllerState` (sticks, triggers, buttons, touchpad, gyro/accel + 0x05 calibration, battery, charging, headset) — USB + BT 0x31 with CRC; 32 tests
- [x] Minimal window: live battery + charging + connection + raw values (`uv run python -m dualsense_health`; verified live on macOS, 250 Hz, 0 dropped)

**Phase 2: Diagnostics UI** *(built 2026-12-11; drift check verified live; range/button/trigger flows need a hands-on run by the owner)*
- [x] App shell (sidebar, theme), Dashboard (`ui/main_window.py`, `ui/hub.py` auto-connect/reconnect)
- [x] Stick drift test + circularity plot (`diagnostics/sticks.py`; drift check samples every report, 250 Hz)
- [x] Button test with controller diagram (stylised 2D, no logos: `ui/widgets/controller_2d.py`)
- [x] Trigger range test (`diagnostics/triggers.py`; full-rate recording, dead-spot count)

**Phase 3: Adaptive triggers** *(done 2026-12-11 on macOS/USB; owner's L2/R2 motors pass)*
- [x] Output report builder (USB + BT CRC) — `protocol/output_report.py`; USB verified live, BT unit-tested
- [x] Port the Nielk1 effect generators, plus presets and a custom zone editor (`protocol/trigger_effects.py`, 8 presets, 4 custom modes)
- [x] Adaptive trigger test flow — **automatic motor test from the arm-position readback** (`diagnostics/trigger_motor.py`)

**Phase 4: Background monitoring and history** *(mostly done 2026-12-12; §31, §34)*
- [x] Background tracker (headless process, off by default) + start at login (macOS LaunchAgent, Interactive priority; Windows Startup entry untested)
- [ ] Tray / menu-bar icon (deliberately skipped so far: the tracker is invisible and costs ≈ 0.4 % CPU)
- [x] HealthRecorder metrics + phantom / stuck / spike / chatter detection (§34)
- [x] SQLite storage, History screen with charts, verdicts, events, report export (HTML + CSV + JSON)
- [x] In-app health notes when something gets worse (§36; in-app only, by the owner's choice)
- [x] Battery runs + runtime estimate + battery health trend (History screen); "original vs ours" card still to do

**Phase 5: Calibration and polish**

> ⛔ 3D viewer (§20, §24) = **Phase 6, after everything else** (owner, 2026-12-11, §25.4). Phase 2.5 3D prototype is cancelled/deferred.

- [ ] Software recenter/deadzone (deprioritised, F7)
- [x] On-device stick **centre** + **range** calibration ported from dualshock-tools (moved forward 2026-12-11/12, owner: "we want fixes"; §25.8, §27.1). **Restore an earlier calibration: done 2026-12-12** (Sticks → Fix menu)
- [ ] Settings complete, export, PyInstaller build (Windows `.exe` + macOS signed/notarised `.app`), icon, README screenshots

---

## 13. Conventions / best practices

- Everything lives in this folder. Use **git** from the start with small, focused commits.
- Python: `src/` layout, type hints, **ruff** (lint + format), **pytest**, dependencies pinned in `pyproject.toml`.
- The protocol code is pure and covered by tests using captured fixtures (USB and BT).
- Don't commit personal data: history DBs and logs live in `%APPDATA%\DualSenseHealth\`, not in the repo.
- Attribute all ported code in `CREDITS.md` and in file headers.
- Keep this notes file up to date when decisions change (record changes in §14).

---

## 14. Decision log

| Date | Decision |
|---|---|
| 2026-12-11 | Native Windows app (not web) because background monitoring is required. |
| 2026-12-11 | Stack: Python + hidapi + pydualsense + PySide6 + SQLite. Fallback: C#/.NET. |
| 2026-12-11 | Build on MIT pieces: pydualsense, dualshock-tools (calibration), Nielk1 (triggers). GPL/LGPL projects are reference only. |
| 2026-12-11 | Round 2 research: full hardware inventory in §16. Added F18–F28 (touchpad, motion, haptics, audio, LEDs, report rate, model detection, Edge). HD haptics = USB audio ch 3/4 first. BT haptics optional/later. |
| 2026-12-11 | Never flash firmware. Point users to Sony's PlayStation Accessories app. |
| 2026-12-11 | Target hardware = **standard DualSense** (owner's controller). Edge out of scope for v1. |
| 2026-12-11 | **Cross-platform: Windows AND macOS** (owner). Same Python/PySide6 codebase; OS-specific bits behind small adapters (§25). Supersedes "native Windows app" above. |
| 2026-12-11 | Phase 0 done on the Mac mini (uv + Python 3.12, hidapi, ruff, pytest). First live read of the owner's DualSense over USB-C on macOS succeeded (§25.2). |
| 2026-12-11 | **Bluetooth testing happens on the owner's Windows PC only** (BT is set up there, not on the Mac). Everything BT stays unit-tested until then. |
| 2026-12-11 | **Rumble and HD haptics tests (F20/F21/F23) are built when that phase starts**, not earlier (owner). The output builder already supports rumble. |
| 2026-12-11 | Phase 2 gap pass after a full read of these notes: 10 s drift test + gyro "untouched" check + suggested deadzone + plain-language results (§8), battery shown as a range (§11), dark mode default (§9), button press stats + bounce/chatter test (§7.1, §8.3), touchpad test (F18), motion test (F19), "did you feel it?" on trigger effects (§8.5), presets renamed per §8 + Bow/Galloping/Two-stage. |
| 2026-12-11 | **Owner priority: the app must FIX problems, not just report them.** F8 (on-controller stick calibration) moved forward from Phase 5 and built now. Software-only recentre (F7) is low value because games never see it. |
| 2026-12-11 | **Positioning: local checker + troubleshooter, not a Steam Input/DSX/DS4Windows replacement** (owner). New Troubleshoot screen (§26): connection diagnosis, battery/charging tester, one-click fixes. |
| 2026-12-11 | **Calibration fixes are top priority** (the owners have a controller with the offset right now). Simulator + app driver + session recorder built so an agent can use the whole app autonomously (§27). |
| 2026-12-12 | **Owner answers (§19.1):** model **CFI-ZCT1W (V1)** → firmware `hw_info 0x00000514` = V1 (first data point for auto-detection); battery reference = V1 (~6–10 h, community, no official Sony figure). Uses **Steam occasionally**, had **DSX** in the past, neither in daily use; the Mac has none running. |
| 2026-12-12 | **Battery estimate must survive partial sessions** (owner: plugs in at ~50 %, stops playing at ~30 %): estimate from timed 10 % steps across many sessions (§18.2), plus an optional guided full-run test and an in-app explainer (§18.8). Add **time-until-fully-charged** (§18.9). |
| 2026-12-12 | **Calibration must be the controller's default after unplugging:** "Keep permanently" now restarts the controller and re-measures to prove it stuck; the dashboard re-checks the saved calibration on every connect (§25.9). |
| 2026-12-11 | New feature F29: battery runtime tracking ("original lasts X, ours lasts Y"). A run stops when charging starts **or the controller goes offline** (§18). |

## 15. Open questions
- Project / app name? (working name: **DualSense Health**)
- ~~Support the DualSense Edge from day one?~~ **Answered 2026-12-11: no. Our controller is a standard DualSense. Edge is out of scope for v1** (F27 deferred).
- Should the software recenter also apply to games? That would need a virtual controller driver and is a big scope increase. Current answer: no.
- Which controllers do we have for testing (standard / Edge, V1 / V2, firmware version)?

---

## 16. Hardware deep dive (research round 2, 2026-12-11)

> Goal: understand **every input, output and feature** of the DualSense so the app maps all of them properly.
> **How sure we are about each fact** (legend used below):
> - 🟢 **Official / authoritative**: Sony itself, or the Linux `hid-playstation` driver, **which is copyrighted "Sony Interactive Entertainment" and was written by Sony engineers** (Roderick Colenbrander). This is the closest thing to an official protocol spec. Also official Microsoft and Apple developer docs.
> - 🟡 **Strong community**: several independent reverse-engineering projects agree.
> - 🔴 **Unverified**: one source only, or from memory. **The next agent must verify these.**

### 16.1 Models and identification
| Model | Product code | USB VID:PID | Notes |
|---|---|---|---|
| DualSense (original, "V1") | CFI-ZCT1W | `054C:0CE6` 🟢 | 2020 launch model. |
| DualSense "V2" revision | CFI-ZCT2W | `054C:0CE6` (assumed same 🔴) | Shipping since ~Sep 2025 with PS5 Pro/Slim bundles. Reportedly a MediaTek low-power Bluetooth chip, **~15 h+ battery vs ~6–10 h**, same 1560 mAh cell, **second microphone removed** 🔴 (press/modder reports). How to tell V1 and V2 apart in software: **unknown**. Probably the firmware/hardware info in feature report `0x20`. |
| DualSense Edge | CFI-ZCP1 | `054C:0DF2` 🟢 | Pro controller (see 16.9). The kernel notes the firmware version format differs from the standard DualSense 🟢. |
| DualSense Edge (revised) | n/a | n/a | Reportedly a revision exists with better battery 🔴. |

- **Battery:** built-in Li-ion, **1560 mAh** (🔴 third-party, psu.com; not on Sony's spec page).
- **Connectivity:** USB-C (wired, data + charge) and Bluetooth (reported as 5.1 🔴).
- **Firmware updates on PC:** Sony's official **PlayStation Accessories** app for Windows 10/11 (formerly "Firmware updater for DualSense wireless controller"). It updates firmware over USB or Bluetooth and customises the Edge 🟢. Our app should **show the firmware version** (feature report `0x20`) and link to Sony's app. **We should never flash firmware ourselves.**

### 16.2 Complete physical inventory
**Inputs**
| Group | Controls | Type |
|---|---|---|
| Face buttons | △ Triangle, ○ Circle, ✕ Cross, □ Square | digital |
| D-pad | Up/Down/Left/Right (reported as an 8-way **hat** with diagonals) | digital (hat 0–8) |
| Shoulders | L1, R1 | digital |
| Triggers | L2, R2 | **analog 0–255 + separate digital bit**, with **adaptive resistance motors** |
| Sticks | Left stick (X/Y + L3 click), right stick (X/Y + R3 click) | analog 0–255 per axis + digital click |
| System | Create, Options, PS button, **Mute** button | digital |
| Touchpad | 2-point capacitive surface 1920×1080 + whole pad is **one click button** | analog (2 × X/Y) + digital |
| Motion | 3-axis gyroscope + 3-axis accelerometer (six-axis) | analog int16 |
| Audio in | Built-in microphone array (V2: reportedly one mic), headset mic via 3.5 mm jack | audio |
| Detection | Headphone plugged, mic plugged | status bits |
| Edge extras | Fn1, Fn2, left back button, right back button | digital |

**Outputs**
| Group | What | Notes |
|---|---|---|
| Haptics | **2 voice-coil actuators** (left/right grip) | Audio-driven HD haptics, or "compatible rumble" emulation (16.5) |
| Adaptive triggers | **1 motor per trigger** (L2, R2) | Effect blocks (16.6) |
| Lightbar | RGB light strip on both sides of the touchpad | 0–255 per channel |
| Player LEDs | 5 white LEDs under the touchpad | bitmask + brightness |
| Mute LED | Orange LED on the mute button | off / on / pulse 🟡 |
| Speaker | Built-in mono speaker | volume 0–255 |
| Audio out | 3.5 mm headphone jack | volume 0–127 |

### 16.3 Input report: exact layout 🟢 (from Sony's kernel driver)

Report IDs: **USB `0x01`, 64 bytes**. **Bluetooth `0x31`, 78 bytes**. Bluetooth needs feature report `0x05` read once to switch from the simple report into this full one, and ends with a CRC32.
Offsets below are relative to the **common struct**. **USB byte index = offset + 1** (after the report ID). **BT byte index = offset + 2** (report ID + 1 BT header byte) 🟡.

| Offset | Field | Details |
|---|---|---|
| 0 | `x`: left stick X | 0 = left, 255 = right, ~128 center |
| 1 | `y`: left stick Y | 0 = **up**, 255 = down |
| 2 | `rx`: right stick X | |
| 3 | `ry`: right stick Y | |
| 4 | `z`: **L2 analog** | 0 released → 255 fully pressed |
| 5 | `rz`: **R2 analog** | |
| 6 | `seq_number` | increments each report. **Use it to detect dropped reports** |
| 7 | `buttons[0]` | bits 0–3 **hat** (D-pad: 0=N, 1=NE, 2=E, 3=SE, 4=S, 5=SW, 6=W, 7=NW, **8 = released** 🟡 order), bit4 □ Square, bit5 ✕ Cross, bit6 ○ Circle, bit7 △ Triangle |
| 8 | `buttons[1]` | bit0 L1, bit1 R1, bit2 L2 (digital), bit3 R2 (digital), bit4 **Create**, bit5 **Options**, bit6 **L3**, bit7 **R3** |
| 9 | `buttons[2]` | bit0 **PS**, bit1 **Touchpad click**, bit2 **Mute**. **Edge only:** bit4 Fn1, bit5 Fn2, bit6 left paddle, bit7 right paddle |
| 10 | `buttons[3]` | unused by the kernel 🔴 |
| 11–14 | reserved | 🔴 unknown |
| 15–20 | `gyro[3]` | int16 little-endian X, Y, Z. After calibration: **1024 units per °/s**, range ±2048 °/s |
| 21–26 | `accel[3]` | int16 LE X, Y, Z. After calibration: **8192 units per g**, range ±4 g |
| 27–30 | `sensor_timestamp` | uint32 LE (unit commonly cited as 0.33 µs 🔴) |
| 31 | reserved | |
| 32–35 | touch point 0 | see 16.7 |
| 36–39 | touch point 1 | |
| 40–51 | reserved (12 bytes) | 🟡/🔴 community docs put the **adaptive trigger status/position for R2 and L2** in here. Apple's API exposes a trigger **status** and **arm position** read back from the controller, which proves the data exists. **Exact offsets still to verify.** |
| 52 | `status[0]` | **battery** = bits 0–3 (0–10), **charging** = bits 4–7 (this is USB byte **53**, matching community "report[53]") |
| 53 | `status[1]` | bit0 **headphone plugged**, bit1 **mic plugged**, bit2 **mic muted** |
| 54 | `status[2]` | 🔴 unknown |
| 55–62 | reserved | 🔴 |

**Battery decoding** 🟢 (kernel): `level = status0 & 0x0F`, `state = status0 >> 4`
- `0x0` discharging → capacity ≈ `min(level*10 + 5, 100)` % (level 0 = 0–9 %, 10 = 100 %)
- `0x1` charging → same formula
- `0x2` **full** → 100 %
- `0xA` voltage or temperature out of range → not charging
- `0xB` temperature error → not charging
- `0xF` charging error → unknown

> Error states `0xA`/`0xB`/`0xF` are **health signals**. Log them as events (§7). Repeated charging errors can mean a bad battery, cable or port.

**Raw motion data needs calibration** 🟢: feature report `0x05` (41 bytes) has the gyro bias/scale and accel scale. The kernel applies it. We must too, or the gyro "is the controller resting?" check (§7.2) won't be reliable.

### 16.4 Output report: exact layout 🟢 + 🟡

**USB:** report `0x02`, 63 bytes = report ID + 47-byte common block + 15 reserved.
**BT:** report `0x31`, 78 bytes = report ID + `seq_tag` (sequence number in the high nibble, increments every report) + `tag` = `0x10` + common block + 24 reserved + **CRC32 (LE)** computed over the seed byte `0xA2` followed by the report bytes before the CRC 🟢.

Common block (offset 0 = USB byte 1):
| Offset | Field | Notes |
|---|---|---|
| 0 | `valid_flag0` | bit0 compatible vibration, bit1 haptics select, **bit2 right-trigger effect, bit3 left-trigger effect** 🟡 (the kernel leaves these 2 bits unnamed, which fits), bit5 speaker volume, bit6 mic volume, bit7 audio control |
| 1 | `valid_flag1` | bit0 mute LED, bit1 power-save control, bit2 lightbar, bit3 release LEDs, bit4 player LEDs, bit7 audio control 2 |
| 2 | `motor_right` | compatible rumble, **right = small/high-frequency** 🟡 |
| 3 | `motor_left` | compatible rumble, **left = large/low-frequency** 🟡 |
| 4 | headphone volume | 0x00–0x7F |
| 5 | speaker volume | 0x00–0xFF |
| 6 | mic volume | 0x00–0x40 |
| 7 | audio control | output path select (bits 4–5) |
| 8 | mute button LED | 0 off, 1 on, 2 pulse 🟡 |
| 9 | power save control | bit4 = mute mic (other bits can switch off subsystems such as the touchpad, motion and haptics 🔴) |
| 10–20 | **right trigger (R2) effect: 11 bytes** 🟡 | (the kernel calls bytes 10–36 "reserved2[27]") |
| 21–31 | **left trigger (L2) effect: 11 bytes** 🟡 | |
| 32–36 | misc 🔴 | community docs mention haptic/trigger intensity ("motor power reduction") around here, to verify |
| 37 | audio control 2 | speaker pre-amp gain (bits 0–2) |
| 38 | `valid_flag2` | bit1 lightbar setup, bit2 compatible vibration v2 |
| 41 | lightbar setup | bit1 = "light out", **releases the default blue startup pulse so we can set the colour** 🟢 |
| 42 | LED brightness | player LED brightness |
| 43 | player LEDs | 5-bit mask (+ bit 5 instant/fade 🔴) |
| 44–46 | lightbar R, G, B | 0–255 |

**Feature reports** 🟢: `0x05` calibration (41 B) · `0x09` pairing info (20 B, **MAC address** at bytes 1–6, little-endian, which we use as the controller ID) · `0x20` firmware info (64 B, build date, versions). Stick calibration reports: see dualshock-tools (§3).

### 16.5 Vibration and HD haptics: how they actually work

**Concept (Sony):** The DualSense **dropped the classic rumble motors** (spinning eccentric weights, ERM) and replaced them with **two voice-coil actuators**, one in each grip. Sony's pitch was to make *touch* as central to games as audio, with a "broader range of feedback" than rumble 🟢 (PlayStation Blog). A voice coil works **like a speaker without a cone**: you feed it a **waveform**, and it moves a mass back and forth to follow that waveform exactly. Some explainers call them LRAs (linear resonant actuators) 🟡.

**Why it feels so good:** because the input is an audio-band waveform, developers can control **frequency** (low thud vs high buzz), **amplitude envelope** (sharp click vs soft swell), **texture** (sand, rain, ice, gravel) and **left/right placement**. Games author haptics **as audio files**. (Housemarque/Returnal and other PlayStation Blog developer posts describe this workflow 🟢.)

**Two ways to drive the actuators:**
1. **"Compatible vibration" (rumble emulation)** 🟢: set `motor_left` / `motor_right` (0–255) in the output report with valid-flag bit0. The firmware synthesises a classic rumble feel. **Works over USB and Bluetooth.** This is what DS4Windows/Steam use for normal PC games.
2. **True HD haptics (audio)** 🟡: over **USB** the DualSense appears in Windows as a **USB audio device with 4 channels at 48 kHz**: **channels 1–2 = speaker/headphones, channels 3–4 = left/right haptic actuators.** Any app can play a waveform to channels 3–4 (through WASAPI; in Python `sounddevice`) and the actuators reproduce it. The output report's "haptics select" bit is involved in the switch 🔴.
   - **Over Bluetooth, Windows exposes no audio device**, so HD haptics officially don't work on BT (PCGamingWiki) 🟡. Reverse-engineered workaround: BT output report **`0x32`, 141 bytes, 64 stereo 8-bit PCM samples per report, CRC32 seed `0xA2`** (SAxense project, ~10.7 ms of buffering) 🔴 single source. The commercial DSX v3.2 added BT haptics 🟡. Hardware workaround: the DS5Dongle (Pi Pico 2 W pretending to be a wired controller).

**What this means for our app:**
- **Rumble test (USB + BT):** left/right sliders 0–255 and presets (light buzz, heavy thud, alternating L/R).
- **HD haptic test (USB):** play generated test signals to channels 3/4: a **frequency sweep** (e.g. 20 Hz → 1 kHz 🔴 usable range to verify), left only, right only, click patterns, a "texture" demo. The user confirms what they feel.
- 💡 **Idea: automatic actuator health check using the accelerometer.** Play a known vibration on the left actuator, then the right, and measure the accelerometer response amplitude. Compare it to the controller's own baseline from its first checkup and to the other side. A big drop = weak or dead actuator. **Experimental, needs testing.** The same trick could detect whether a trigger "vibration" effect (0x26) really runs.
- Global **"vibration intensity"** setting in our app (like the PS5's own Off/Weak/Medium/Strong), applied as a multiplier.

### 16.6 Adaptive triggers (L2/R2): how they work

**Concept (Sony):** let players *feel the tension* of actions. The classic example from Sony's 2020 introduction is **drawing a bow** 🟢. Games use them for gun recoil and jams, brake pedals, etc.

**Mechanism** 🟡 (teardowns: TechRadar, Engadget, Hackaday): each trigger has a small **DC motor** that drives a **worm/spiral gear**, which moves an **internal lever/arm**. When the arm is out of the way, the trigger is a normal analog trigger. When the motor pushes the arm into the trigger's path (and actively applies force), you feel **resistance, a wall, a click/break, or vibration**. A **potentiometer** on the gear reports the arm's position back. This is **separate from the haptic actuators**. **The controller has no force sensor**, which confirms F11's approach (§2).

**Effect block (11 bytes per trigger):** byte 0 = mode, bytes 1–10 = parameters. The travel is divided into **10 zones (positions 0–9)**, and strength is **0–8**.

Official ranges from Microsoft's GameInput DualSense sample 🟢 (Microsoft):
| Effect | Mode byte | Parameters |
|---|---|---|
| **Off** | `0x05` | none |
| **Feedback** (constant resistance from a position onward) | `0x21` | position 0–9, strength 0–8 |
| **Weapon** (resistance that "breaks" like a gun trigger) | `0x25` | start 2–7, end > start and ≤ 8, strength 0–8 |
| **Vibration** (trigger buzzes from a position onward) | `0x26` | position 0–9, amplitude 0–8, frequency 0–255 |
- Zero strength/amplitude/frequency = Off. A new effect **replaces** the previous one (they don't layer) 🟢.

Extended effects from Nielk1's generator (MIT) 🟡: **Multiple-position Feedback** (a strength for each of the 10 zones, so arbitrary resistance curves), **Slope Feedback** (resistance ramping from a start strength to an end strength, such as a brake pedal), **Multiple-position Vibration** (amplitude per zone). Legacy/raw modes **Bow, Galloping, Machine** also exist 🟡 (mode bytes to be confirmed from the gist 🔴). Avoid the "Simple_*"/"Limited_*" legacy modes.

**Readback** 🟡/🔴: the controller reports a **trigger status** and **arm position** in the input report. Apple's GameController framework (`GCDualSenseAdaptiveTrigger`) exposes `status` (with states such as feedback no-load/load-applied, weapon ready/firing/fired, vibration on/off, slope ready/applying/finished 🔴 recalled, the Apple page didn't render) and `armPosition`. **This is valuable for testing:** apply Weapon, press the trigger, and check that the status goes ready → firing → fired. That gives a **semi-automatic trigger motor health check** on top of user confirmation.

**Also note:**
- The PS5 system has a global "trigger effect intensity" setting. Our app should offer the same (scale strengths).
- Wear symptoms to ask about or detect: grinding/clicking noise, effect not engaging, weaker than before, status never reaching "load applied".
- **Edge:** hardware **trigger stops** (3 positions) shorten the travel 🟢. With a stop on, adaptive effects can't be felt fully, and the analog range may behave differently 🔴. **Don't flag a short trigger range as a fault when a trigger stop is engaged.**

### 16.7 Touchpad 🟢
- Capacitive, **2 simultaneous touch points**, resolution **1920 × 1080**.
- Each point = 4 bytes: `contact` (**bit7 = 1 means NOT touching**; bits 0–6 = touch ID/counter that increments with each new touch 🟡), X = 12 bits (`x_lo` + low nibble of byte 2), Y = 12 bits (high nibble of byte 2 + `y_hi`).
- The **whole pad is one physical click button** (`buttons[2]` bit1). The PS5 splits left/right click **in software** by touch position, and our app can do the same.
- Browsers' Gamepad API only sees the click, not the fingers. We read raw HID, so we get everything.
- **App tests:** 1) **coverage/paint test**: drag a finger over the whole surface and highlight dead or erratic regions, 2) two-finger test, 3) click test, 4) jitter test (finger held still → coordinate noise).

### 16.8 Audio, lights and power features
- **Speaker / headphone jack / mics:** USB only on PC (Bluetooth audio isn't supported by Windows or the kernel 🟢). Jack detect bits in `status[1]`. Tests: play a tone on the speaker, check jack detection, mic level meter.
- **Mute button** = an input (`buttons[2]` bit2) **plus** an orange LED we control, plus a "mic muted" status bit.
- **Lightbar:** release the startup animation first (lightbar setup "light out"), then set RGB. Use cases: show the battery level as a colour, a test pattern.
- **Player LEDs:** 5-LED bitmask + brightness. Use case: show a battery bar (1–5 LEDs).
- **Power save control:** bits to switch off subsystems 🔴. Interesting later for a low-power background mode.
- **Report rate:** we'll **measure** it ourselves from `seq_number`/timestamps instead of assuming (commonly cited ~250 Hz USB, BT similar 🔴).

### 16.9 DualSense Edge specifics 🟢 (PlayStation.com / PlayStation Blog)
- **2 back buttons** (half-dome or lever style, swappable) and **Fn1/Fn2** below the sticks. All four appear in `buttons[2]` bits 4–7 🟢.
- **Trigger stops:** 3-position hardware switches on L2/R2.
- **Stick sensitivity curves and deadzones, trigger deadzones, vibration intensity, trigger effect intensity**: set on the console or in Sony's PlayStation Accessories app, stored in on-controller profiles (Fn + face button to switch). The profile count in sources is inconsistent: 3 on the controller for quick switching, up to 30 saved on console 🟡.
- **Replaceable stick modules** (sold separately by Sony 🟢) and 3 sets of stick caps. For us this matters because the **calibration of a new module** and permanent-save restrictions apply (§2 F8).
- **On PC**, Fn can only switch profiles stored on the controller 🟢. Our app must be aware that **an Edge profile may already remap or curve the sticks before we see the data**. Readings depend on the active profile, so record which profile is active if that's detectable 🔴.

### 16.10 Official platform APIs worth knowing (references for semantics)
| Platform | What | Use for us |
|---|---|---|
| **Linux kernel `hid-playstation.c`** (by Sony) | Input/output/feature structs, battery, touchpad, motion, LEDs, Edge buttons | 🟢 Main source of truth for byte layout |
| **Microsoft GameInput** (v3+ raw output, DualSense companion sample) | Official adaptive trigger contract (modes and ranges above), PIDs `0x0CE6`/`0x0DF2` | 🟢 Source for trigger parameter ranges. GameInput itself could be an alternative input backend on Windows |
| **Apple GameController** (`GCDualSenseGamepad`, `GCDualSenseAdaptiveTrigger`) | Trigger modes incl. multi-position and slope, **status + arm position readback** | 🟢 Semantics/naming reference for trigger tests |
| **Sony PlayStation Accessories app** (Windows) | Firmware updates, Edge profiles | Point users to it; never compete with or duplicate firmware flashing |

### 16.11 New features this research adds to the plan
| # | Feature | Phase |
|---|---|---|
| F18 | **Touchpad coverage / two-finger / jitter / click test** | 2 |
| F19 | **Motion sensor test**: resting gyro bias and noise, accelerometer gravity check (≈1 g at rest) | 2 |
| F20 | **Rumble test** (compatible vibration, USB+BT) and **HD haptic test** (USB audio ch 3/4: sweeps, L/R, patterns) | 3 |
| F21 | **Accelerometer-verified actuator health check** (experimental) | 4 |
| F22 | **Trigger status readback** check during adaptive tests (Weapon ready→fired) | 3 |
| F23 | Speaker / headphone jack / mic checks (USB) | 3 |
| F24 | Lightbar / player LED / mute LED test, and **battery shown on the lightbar/player LEDs** (option) | 3 |
| F25 | **Report rate and dropped-report monitor** (seq_number gaps, BT signal quality) | 4 |
| F26 | **Model detection** (DualSense / V2 / Edge), firmware version, MAC-based identity | 1 |
| F27 | **Edge support**: back buttons, Fn, trigger-stop awareness, profile awareness | ~~2–3~~ **deferred, out of scope for v1** (we own a standard DualSense) |
| F29 | **Battery life tracking: "original vs ours"** (see §18) | 4 |
| F28 | Battery error events (`0xA`/`0xB`/`0xF`) logged as health events | 4 |

---

## 17. Handoff for the next (research/implementation) agent

**You're inheriting a baseline.** The idea, scope and architecture are set, and the protocol is mostly mapped. Items marked 🔴 in §16 are open. Priorities:

### 17.1 Must verify before or while coding
1. **Input report bytes 40–51**: exact offsets and meaning of the **adaptive trigger status/arm position** for R2/L2 (cross-check pydualsense, dualsense-ts, Nielk1's ExtendInput, Apple `GCDualSenseAdaptiveTrigger.Status` enum values).
2. **Output report bytes 32–36** (haptic/trigger intensity, "motor power reduction"), the exact `valid_flag0` bits 2/3 for trigger effects, and the player LED bit 5.
3. **Nielk1 gist**: exact mode bytes and packing for Multi-position Feedback/Vibration, Slope, Bow, Galloping, Machine.
4. **D-pad hat value order** (confirm 0=N clockwise, 8=neutral) against the kernel's `ps_gamepad_hat_mapping`.
5. **Sensor timestamp unit**, and how to apply the gyro/accel calibration from feature `0x05`.
6. **V1 vs V2 vs Edge detection** from feature report `0x20` (hardware/firmware fields).
7. **Bluetooth HD haptics** (report `0x32`): confirm from the SAxense source, then decide whether it's worth supporting.
8. **Touchpad contact byte bits 0–6** (touch ID semantics).
9. **Stick calibration protocol** from dualshock-tools `js/` (center vs range, temporary vs permanent, Edge module restrictions). Document it in `docs/protocol.md`.
10. **Edge**: does the input report reflect profile remaps/curves, and is the active profile readable? How do trigger stops affect L2/R2 analog values?
11. **Python 3.14 wheels** for `hidapi`, `PySide6`, `sounddevice`.

### 17.2 Method
- Write `tools/capture_reports.py` first. Capture raw reports for every button, each stick direction, both triggers, the touchpad, motion, plugging the jack in and out, and charging states, **over both USB and BT**. Save them as fixtures and **verify every offset in this document against real captures**. Real data beats any doc.
- Record findings in `docs/protocol.md`, and update §16's colours from 🔴 to 🟢 as things are verified.
- Respect licensing (§3.3): **port only MIT code**, and use GPL/LGPL sources (kernel, dualsensectl, dualsense-ts) only for understanding.

### 17.3 Sources used in round 2
- Sony kernel driver: [torvalds/linux drivers/hid/hid-playstation.c](https://github.com/torvalds/linux/blob/master/drivers/hid/hid-playstation.c) · original patch series by Roderick Colenbrander (Sony): [lore.kernel.org](https://lore.kernel.org/linux-input/20210117234435.180294-5-roderick@gaikai.com/)
- Microsoft GameInput DualSense sample: [README](https://raw.githubusercontent.com/microsoftconnect/GameInput/main/companion/DualSense/README.md)
- Apple: [GCDualSenseAdaptiveTrigger](https://developer.apple.com/documentation/gamecontroller/gcdualsenseadaptivetrigger) (JS-rendered, open in a browser)
- Sony: [DualSense product page](https://www.playstation.com/en-us/accessories/dualsense-wireless-controller/) · [DualSense Edge page](https://www.playstation.com/en-us/accessories/dualsense-edge-wireless-controller/) · [Edge hands-on (PS Blog)](https://blog.playstation.com/2022/12/20/dualsense-edge-wireless-controller-hands-on-key-takeaways) · [How DualSense Edge can raise your game](https://www.playstation.com/en-id/editorial/how-dualsense-edge-can-raise-your-game/) · [Devs on DualSense (PS Blog)](https://blog.playstation.com/2021/05/13/devs-reveal-their-upcoming-dualsense-wireless-controller-implementations/) · [Returnal haptics (PS Blog)](https://blog.playstation.com/2021/05/13/how-housemarque-created-returnals-immersive-dualsense-controller-effects/)
- PlayStation Accessories app: [Windows Central](https://www.windowscentral.com/gaming/pc-gaming/playstations-accessories-app-lets-players-customize-their-dualsense-edge-controllers-on-windows-pc-heres-what-you-need-to-know) · [Engadget](https://www.engadget.com/gaming/playstation/you-can-now-customize-playstation-dualsense-edge-controllers-on-pc-151715163.html)
- Haptics: [PCGamingWiki DualSense](https://www.pcgamingwiki.com/wiki/Controller:DualSense) · [Jellybit DualSense-Haptic-Designer](https://github.com/Jellybit/DualSense-Haptic-Designer) · [gamepadbench haptic test](https://gamepadbench.com/ps5-haptic-feedback-test) · [SAxense feasibility notes](https://drqp.readthedocs.io/en/latest/Dev/saxense-feasibility.html) · [Notebookcheck on DSX BT haptics](https://www.notebookcheck.net/DualSense-PS5-controller-gains-haptics-over-Bluetooth-on-PC-closing-gap-with-Xbox.1321356.0.html) · [DS5Dongle](https://github.com/loteran/DS5Dongle)
- Adaptive trigger mechanism: [TechRadar](https://www.techradar.com/news/this-is-how-ps5-dualsense-controller-adaptive-triggers-work) · [Engadget teardown](https://www.engadget.com/dualsense-teardown-070738419.html) · [Hackaday](https://hackaday.com/tag/haptic-triggers/) · [Nielk1 gist](https://gist.github.com/Nielk1/6d54cc2c00d2201ccb8c2720ad7538db) · [OpenDS5 Trigger Lab](https://github.com/LordVicky/OpenDS5/wiki/Trigger-Lab)
- V2 revision: [psu.com](https://www.psu.com/news/dualsense-cfi-zct2w-revision-reportedly-improves-battery-life-is-packaged-with-new-ps5-slim-cfi-2116/) · [Notebookcheck](https://www.notebookcheck.net/New-DualSense-PS5-controller-that-could-improve-battery-life-now-bundled-with-PS5-Pro-and-Slim.1177677.0.html)
- Specs: [psu.com spec guide](https://psu.com/news/dualsense-wireless-controller-specifications-guide)
- Not reachable this round: controllers.fandom.com DualSense data structures (HTTP 402). Try it via a browser or an archive.

---

## 18. Feature F29: battery life tracking ("original lasts X, ours lasts Y")

**Owner's idea (2026-12-11):** measure how long **our** battery really lasts on one charge and compare it with what an original/new DualSense battery lasts. This gives a simple, honest **battery health** indicator over months.

### 18.1 Core rules
- A **discharge run** = one continuous period on battery, **with no charging in the middle**.
- A run **starts** when the controller is connected over **Bluetooth** and on battery (`status0 >> 4 == 0x0`, discharging).
  - Over USB it charges, so USB time never counts. Plugging in USB ends the run.
- A run **ends** when any of these happens:
  1. **Charging starts** (state `0x1` charging or `0x2` full, or a USB connection) → `ended_reason = "charging"`
  2. **The controller goes offline** (BT disconnect, controller powered off, PC sleep, app closed) → `ended_reason = "offline"`. **Per the owner: tracking stops when the controller goes offline.**
  3. **The battery dies** (last level 0 and then offline) → `ended_reason = "depleted"`. This is the gold-standard full run.
- **Only time while connected and on battery counts.**

### 18.2 The 10%-step problem (important)
The controller only reports **11 levels (0–10)**, so a single reading is ±5%. Measuring from "the moment we connected" would be inaccurate, so:
- **Measure from level transition to level transition.** Record the timestamp of every level change (e.g. 8→7, 7→6…). The time between the **first and the last transition** of a run covers an exact number of 10% steps.
- **Drain rate** = `steps_covered × 10% / time_between_first_and_last_transition` → **% per hour**.
- **Estimated full runtime** = `100 / drain_rate` hours.
- **Confidence** grows with steps covered: 1 step = low, 3–5 = medium, 6+ = high, a full run 100→0 ("depleted") = measured, not estimated. Show this in the UI ("based on 4 steps, medium confidence").
- **Hysteresis:** the level may flicker between two values near a boundary (to verify, §19). Only accept a level change after it's been stable for N seconds, and ignore upward "recoveries" while discharging.

### 18.3 Partial and interrupted runs
- Runs ended by **"offline"** still contain valid level-to-level segments. Store them, but **don't count them as complete runs**. Mark them as **partial**. A setting decides whether partial runs feed the drain-rate estimate (default: yes, weighted by steps covered; the headline "lasts X h" number prefers complete/long runs). The next agent should confirm this default with the owner.
- **Never stitch runs together across an offline gap.** We can't know what happened while offline (the controller might have been used on the PS5, which drains it invisibly).
- **Blind spot:** usage on the PS5 console (or with the app closed) is invisible to us. A run that starts after such usage is fine, because we measure from transitions, not from 100%.

### 18.4 The "original" baseline
Two baselines, shown side by side:
1. **Reference value (generic):** what a new DualSense typically lasts. **Sony doesn't publish an official hours figure** 🔴 (to verify on playstation.com / the PS5 user guide). Community figures: **V1 (CFI-ZCT1W) ≈ 6–10 h**, heavily dependent on haptics/trigger use. **V2 (CFI-ZCT2W) reportedly ≈ 12–15 h+** (modder/press reports, §16.1). The reference must match **our model**, which is why V1 vs V2 matters (§19.1).
2. **Personal baseline (better):** the average of **our own first ~3 high-confidence runs** after the app is installed. All later runs are compared to it.

**Display (example):**
> 🔋 **Battery life**: Typical new DualSense: ~8 h · Your first measured: 7.6 h · **Now: 6.1 h** (last 5 runs) · **Battery health ≈ 80%** · trend ↓ 3% per month

Battery health % = `current_avg_runtime / personal_baseline` (fall back to the reference value until a baseline exists). Warn when it drops below a threshold (default 70% 🔴 to tune).

### 18.5 Make the comparison fair (usage context)
Battery drain depends heavily on **how** the controller is used: haptics/rumble intensity, adaptive trigger effects, lightbar brightness, speaker, headset on the 3.5 mm jack, mic. To compare like with like:
- For each run, log **context stats**: % of time with rumble/haptics active (only what *our* app sends is known; game haptics sent by other apps can be inferred only weakly 🔴), lightbar brightness, jack plugged %, an input activity level (idle vs active play), and the BT report rate.
- Tag runs automatically: "idle", "light use", "heavy gaming". Compare runtimes **within the same tag**, and show the drain rate per hour of *active* use as the main metric.
- Our own app must **not distort the measurement**: in background mode, don't change the lightbar/LEDs or send output reports (see §19.3).

### 18.6 Data model addition
```sql
battery_runs(id PK, controller_id, started_at, ended_at,
             ended_reason TEXT /* charging|offline|depleted */,
             start_level INT, end_level INT, steps_covered INT,
             first_transition_at, last_transition_at,
             drain_pct_per_hour REAL, est_full_runtime_h REAL,
             confidence TEXT /* low|medium|high|measured */,
             is_complete BOOL, usage_tag TEXT, context JSON)
battery_transitions(run_id, ts, from_level INT, to_level INT)
```

### 18.7 UI
- Dashboard card: current level, **live estimate of time remaining** (from the current drain rate), "lasts X h vs original Y h", health %.
- History → Battery tab: a chart of runtime per run over time (complete vs partial runs styled differently), health trend line, and a list of runs with their end reason.
- Toast notifications: low battery (configurable %), and "battery health dropped below 70%".

---

## 19. Notes for the next worker: investigate these BEFORE building

> From the baseline author. These are the things I'd want checked first, because they affect the design. Ordered by priority. Record results in `docs/protocol.md` and update this file.

### 19.1 Ask the owner / check physically
1. **Which DualSense revision?** Check the label on the back of the controller or the box: **CFI-ZCT1W (V1)** or **CFI-ZCT2W (V2)**. This changes the battery reference (§18.4) and maybe the protocol (new BT chip). Then check whether **feature report `0x20`** (firmware info) can tell V1 and V2 apart, so the app detects it automatically.
2. Firmware version currently installed (from `0x20`, and compare with Sony's PlayStation Accessories app).
3. Does the owner use **Steam**, **DS4Windows**, **DSX** or **HidHide**? These affect device access (§19.3).
4. Confirm the defaults for partial battery runs (§18.3) and alert thresholds.

### 19.2 Battery behaviour (needed for §18)
5. **Does the battery level flicker** between two values near a boundary? Record a long BT session and look at the raw level stream. This decides the hysteresis design.
6. **How quickly does a level change appear?** Is the reported level smoothed by the firmware, or does it jump when haptics start (voltage sag)? Compare idle vs heavy rumble.
7. **What happens on BT disconnect/power-off?** How fast do we detect it: does the HID read error out immediately, or do reports just stop (so we need a timeout)? What does the controller's idle auto-off do on PC (does a timeout exist when connected to Windows)?
8. **Windows sleep/resume and app restarts:** make sure runs end cleanly (`offline`) and never get stitched together.
9. Does the controller report state `0x2` (full) over BT right after unplugging, and how long does level 10 last?
10. Is there anything beyond 0–10, such as a finer battery value in a feature report or the reserved bytes? Check how pydualsense, dualsense-ts and Sony's PlayStation Accessories app display the battery.
11. Try to find an **official Sony battery-life figure** (PS5 user guide, playstation.com support) for V1 and V2.

### 19.3 Coexistence with games and other software (critical for background mode)
12. **Background mode must be read-only.** Sending output reports (lightbar, triggers, rumble) while a game or Steam Input is also driving the controller will **fight** with them (flicker, wrong trigger effects). Verify that **reading only** never disturbs a game.
13. **Bluetooth "extended report" switch:** reading feature report `0x05` switches BT into the full `0x31` mode. Check that this doesn't break **Steam Input** or games that expect the simple report. Steam usually does this switch itself. Test with Steam open, with games running, and with DS4Windows/HidHide running (where the device may be hidden or opened exclusively).
14. Can we open the device **shared** while Steam has it open? On which Windows builds? What error do we get when it's exclusive? This turns into a clear message for the user.
15. **Microsoft GameInput** as an alternative backend: does it give shared, non-exclusive access to the raw DualSense reports on Windows? It might coexist better than raw hidapi.

### 19.4 Protocol checks (in addition to §17.1)
16. Real **report rate** over USB and BT (from `seq_number`/timestamps), and whether it drops when the controller is far away. This is useful as a "signal quality" metric.
17. **Stick resting values on a healthy controller**: what's normal noise and offset? We need this to set the drift thresholds (§7) with real data. Collect it from the owner's controller early (it becomes the personal baseline).
18. Whether **adaptive trigger status bytes** change when a *game* (not us) applies effects. If they do, the background monitor can passively verify trigger motors while you play.
19. Can we detect **game-driven haptics/rumble** passively (for §18.5 context)? Probably not from HID input. Maybe the USB audio channel 3/4 activity, or nothing over BT. Document what's possible.

### 19.5 Engineering checks
20. **Python 3.14 wheels**: `hidapi`/`hid`, `PySide6`, `sounddevice`, `pyqtgraph`. If any are missing, pin a 3.12/3.13 venv (e.g. with `uv`).
21. **pydualsense fit:** does its threading/reporting model let us read raw bytes and all fields (touchpad, trigger status, seq_number, status bytes)? If not, write our own thin protocol layer (§3.3).
22. **Tray app essentials:** single-instance lock, start with Windows (registry Run key or Startup folder shortcut), Windows toast notifications from Python (e.g. `windows-toasts` / `winotify`, to evaluate), low CPU while idle.
23. **Data location and privacy:** `%APPDATA%\DualSenseHealth\`, no raw input streams stored long-term, a clear "delete my history" button.
24. **Packaging:** PyInstaller single exe. Check antivirus false positives (common with PyInstaller). Consider code signing later.

### 19.6 Things I deliberately did NOT decide
- Exact UI visual design (colours, typography, layout details). Use the `frontend-design` / design guidance when building the UI.
- The phantom-input scoring weights (§7.2). They need real data first.
- ~~Whether to support Bluetooth HD haptics (report `0x32`).~~ **Decided by the owner: Bluetooth must match wired 1:1 (§22), so BT HD haptics is REQUIRED, not optional.**

---

## 20. BIG IDEA: live 3D DualSense in the UI (owner's idea, 2026-12-11)

**Vision:** the centre of the app is a **real-time 3D DualSense** that mirrors exactly what you do with the physical controller. Buttons press in, sticks tilt, triggers pull, fingers show on the touchpad, the lightbar glows in its real colour. The owner has a **video that inspired this. Ask for it before designing** (§20.6).

### 20.1 What the 3D model should animate (mapped to §16 inputs)
| Physical input | 3D animation |
|---|---|
| Face buttons, D-pad, L1/R1, Create, Options, PS, Mute | Button mesh **moves down** by ~1 mm while pressed, plus a subtle glow/highlight |
| Sticks (X/Y) | Stick **tilts** around its pivot in proportion to the axis values (max tilt ≈ 20–25°) |
| L3 / R3 | Stick moves **down** along its axis |
| L2 / R2 analog | Trigger **rotates** around its hinge from 0 to 255 (smooth, not on/off) |
| Touchpad | Glowing **finger dots** at the real X/Y (1920×1080 mapped onto the pad surface), plus a pad press animation on click |
| Lightbar | Emissive material in the **live RGB** colour |
| Player LEDs / mute LED | Lit according to the real state |
| Gyro / accelerometer (optional) | **The whole model rotates with the real controller** (sensor fusion, e.g. a Madgwick/Mahony filter on the calibrated gyro+accel) with a "recenter view" button. Toggleable, because it can be distracting |
| Rumble / haptics we send | Ripple / pulse effect on the left/right grip |
| Adaptive trigger effect | Coloured zone overlay along the trigger travel showing the active profile (10 zones, strength as colour) |
| Battery | Battery state shown near the USB-C port / lightbar area |

### 20.2 Diagnostic overlays on the 3D model (where it gets really useful)
- **Health mode:** each part is coloured by its health status (green/yellow/red). A drifting left stick glows yellow, a chattering ✕ button turns red. Click a part → its detail page and history.
- **Drift visualisation:** under each stick, a small ring shows the resting position cloud and the deadzone.
- **Exploded view** (stretch goal): the controller pulls apart to show internals (actuators, trigger motors, battery) and explains how each works, using the content from §16.5–16.6.
- **Replay mode:** play back recorded input sequences on the 3D model. This is especially useful for **phantom input events** (§7.2): "here's the 2 seconds around the ghost press, you weren't touching the controller".
- **Guided tests in 3D:** the model shows what to do ("press the highlighted button", "rotate the left stick", an arrow animation) and ticks parts off as they pass.

### 20.3 Technology options (to evaluate, my recommendation first)
1. **Recommended: Qt WebEngine (`QWebEngineView`) + three.js** inside the PySide6 app. three.js is the best-documented 3D web stack (glTF loading, PBR materials, bloom for glowing LEDs, easy animation). Python sends controller state to the page over **QWebChannel** at 60 Hz. Downsides: the bundle gets bigger (Chromium) and memory goes up.
2. **Qt Quick 3D (QML)**: native Qt 3D. Loads glTF (via the `balsam` tool), smaller footprint, integrates directly with PySide6. Smaller ecosystem than three.js, and post-processing effects are fewer.
3. If we ever switch to Tauri/Electron (§4 alternatives), three.js becomes the natural fit anyway.

**Must-haves either way:** 60 fps render loop **decoupled** from the HID thread (render the latest snapshot and interpolate), low CPU/GPU use, **paused when the window is hidden or minimised to the tray**, and a **2D SVG fallback** for weak GPUs or remote desktop.

### 20.4 The 3D model asset ⚠️
- We need a DualSense model in **glTF/GLB** with **every moving part as a separate, named node** (`btn_cross`, `stick_left`, `trigger_r2`, `touchpad`, `lightbar_left`, …), with **pivots set correctly** (stick base, trigger hinge).
- **Licensing:** don't rip Sony's models (from games or Sony's site). Options: a model with a proper licence (e.g. CC-BY/CC0 on Sketchfab or similar, check the licence carefully, credit it in `CREDITS.md`), a commissioned model, or model it ourselves in Blender (a stylised/low-poly look is fine and avoids trademark issues).
- **Trademark:** avoid Sony/PlayStation logos on the model and in the app name/icon if the app is ever published. The working name "DualSense Health" uses a Sony trademark: fine for personal use, **rename before any public release**.
- Blender pipeline: model → name and rig the nodes → export GLB (Draco-compressed) → test pivots in the viewer.

### 20.5 Phasing
- Phase 2: the 2D SVG controller (needed anyway as a fallback) with the same input mapping.
- **Phase 2.5: 3D viewer prototype** (one stick + one button animated) to choose between WebEngine/three.js and Qt Quick 3D.
- Phase 3+: full 3D mapping, then the overlays (health mode, replay, guided tests).

### 20.6 Before starting the 3D work
- **Get the owner's inspiration video** and note the style it shows: realistic vs stylised, camera behaviour, lighting, how inputs are highlighted.
- Find and check the licence of a usable DualSense 3D model, or decide to build one.

---

## 21. Future ideas (from the baseline author, not yet requested by the owner)

> Ranked roughly by value ÷ effort. ⭐ = I'd strongly consider these.

### 21.1 Health and diagnostics
- ⭐ **Shareable health report (PDF/HTML)**: one click produces a clean report with graphs (drift over time, battery health, error events). Useful for a **warranty claim** ("here's proof of drift since March"), or when **selling a used controller** (proof it's healthy).
- ⭐ **Warranty helper:** store the purchase date. If drift or faults appear while the controller is still under warranty, remind the owner to claim before it expires.
- ⭐ **Charging analytics:** also time **how long a full charge takes** (0→full). On an aging battery, both runtime and charge time change, so this is a second battery health signal alongside §18. Also log charging errors (`0xA`/`0xB`/`0xF`), which may point to a bad cable or port.
- ⭐ **Single "controller health score"** (e.g. 0–100 or A–F) on the dashboard, combining sticks, buttons, triggers, battery and haptics, with drill-down.
- **Wear prediction:** count button presses and stick movement over the controller's life ("✕ pressed 1.2 million times"). Show usage heatmaps and estimate wear trends. Stick "travel map": where each stick spends its time.
- **Before/after calibration comparison:** save stick test results before and after recalibration and show the improvement.
- **Maintenance tips** triggered by findings: drift → cleaning tips / recalibration / repair options (e.g. Hall-effect or TMR stick replacement kits for out-of-warranty controllers). Button chatter → cleaning the contacts. Plain-language guidance, with a warning that opening the controller voids the warranty.
- **Per-game tracking:** detect which game process is running (e.g. via a process list) and tag sessions with it. You get battery drain per game, which games stress the controller most, and per-game deadzone suggestions.
- **Motion sensor health:** gyro bias drift over months (important for gyro-aim players).

### 21.2 Fun ways to test (makes regular checkups something people want to do)
- ⭐ **Mini-games as tests:** a stick precision game (trace a shape, scored on accuracy, which doubles as a circularity/range test), a reaction-time game on buttons, a "hold the trigger steady at 50%" game (tests analog stability), a trigger "feel the resistance zone" game (tests adaptive motors). Scores tracked over time, so a declining score can point to hardware decline.
- **Haptic playground:** drag and drop any audio file (WAV/MP3) and feel it on the actuators over USB (channels 3/4). Includes a library of sample textures (rain, heartbeat, engine). Shows off the most impressive part of the DualSense.
- **Trigger profile designer:** draw a resistance curve over the 10 zones, feel it live, save and share it as JSON.

### 21.3 Integrations
- ~~Streaming overlay (OBS)~~: **dropped by the owner (2026-12-11), don't build it.**
- **Phone companion / LAN dashboard:** a small local web page showing battery and health on your phone while you play (local network only, opt-in).
- **Phone notifications** (e.g. via ntfy) for "battery low" when you're away from the PC. Opt-in.
- **Steam Input awareness:** detect whether Steam is managing the controller and explain what that means. Maybe export suggested deadzone values for the owner to enter in Steam Input.
- **CLI + JSON export / local API** so power users can script it.

### 21.4 Developer experience and quality
- ⭐ **Simulator / replay device:** a fake controller that replays recorded fixture captures (from `tools/capture_reports.py`). It enables UI development and automated tests **without a physical controller**, and doubles as a demo mode.
- **Automated tests** for the protocol layer from captures, and for the health heuristics with synthetic drift/phantom data.
- **Auto-update** through GitHub Releases (if the project goes public). Crash logs stay local.
- **Settings import/export** and a backup of history.

### 21.5 Platform reach (later)
- **DualShock 4 support:** same HID family, mostly the same parsing approach, and the kernel driver covers it too. That brings in many more potential users.
- Linux / Steam Deck support (hidapi works there, Qt too).
- Multiple languages (i18n from the start is cheap with Qt's `tr()`).
- Accessibility: colour-blind safe palettes, keyboard navigation, screen-reader labels, reduced motion (the 3D view respects it).

### 21.6 Opt-in community data (careful, privacy first)
- Anonymised, opt-in sharing of aggregate health metrics (drift growth per month, battery hours by model V1/V2) to build **real-world reference values**, e.g. "the average V2 battery lasts 13.2 h after 1 year". This would also answer §18.4's missing official baseline. It needs a server, a privacy policy and real care, so it's a long-term idea only.

---

### Decision log additions (2026-12-11)
- §20: the 3D live controller is a core UI goal. A 2D SVG fallback is required. Tech to be prototyped (WebEngine+three.js recommended vs Qt Quick 3D).
- §21: future ideas list added. None of it is committed scope until the owner approves.

---

## 22. CORE REQUIREMENT: Bluetooth = wired, 1:1 (owner, 2026-12-11)

> **Every feature must work with the same accuracy over Bluetooth on PC as over USB.** The only accepted differences are ones that are physically impossible to remove (e.g. tiny transport latency differences), and each must be **documented and explained in the UI**, never silently hidden.

### 22.1 What this means in practice
- **No "USB only" features by default.** If something works over USB, the job is to make it work over BT too. "USB only" is allowed only after research proves it impossible. Record the proof in `docs/protocol.md` and explain it in the app.
- **Same data, same precision:** always switch BT into the full extended report (`0x31`, via feature report `0x05`) so BT gives the **same fields at the same resolution** as USB: sticks, triggers, buttons, touchpad, gyro/accel, trigger status, battery. Never accept the simplified BT report.
- **Same analysis:** drift, phantom-input, chatter and trigger tests must produce **the same results** for the same physical behaviour on both transports. Thresholds must not depend on the connection type, unless measured report-rate differences require normalising (e.g. normalise chatter timing by the actual report interval).
- **Transport is always recorded** with every measurement and event (`usb`/`bt`), so any difference can be analysed later.

### 22.2 Parity matrix (status of each feature, the next agent must fill in the "verified" column)
| Feature | USB | Bluetooth | Parity plan | Verified |
|---|---|---|---|---|
| Sticks, triggers, buttons, touchpad, motion | ✅ | ✅ in `0x31` mode | Same parser; offsets differ by +1 byte; CRC check on BT input | ☐ |
| Battery level / charging state | ✅ | ✅ | Same status byte. (Runs in §18 are BT only by nature: USB charges the controller, this isn't a parity gap) | ☐ |
| Adaptive triggers | ✅ | ✅ | Same effect blocks; BT needs seq tag + CRC32 (seed `0xA2`) | ☐ |
| Trigger status readback | ✅ | ✅ (expected) | Verify the same bytes in the BT report | ☐ |
| Lightbar / player LEDs / mute LED | ✅ | ✅ | Same output common block | ☐ |
| Compatible rumble | ✅ | ✅ | Same output common block | ☐ |
| **HD haptics (audio waveform)** | ✅ USB audio ch 3/4 | ⚠️ No Windows audio device | **REQUIRED:** implement the reverse-engineered **BT haptics report `0x32`** (SAxense approach, §16.5). Proof that it's possible: DSX v3.2 and SAxense do it. Build one haptics API with two backends (USB audio / BT `0x32`) so features above it don't care which is used | ☐ |
| **Speaker / headphone jack audio** | ✅ USB audio ch 1/2 | ⚠️ No Windows audio device | **Investigate:** can the same BT audio report path also carry speaker/headphone audio? (DSX / DS5Dongle / dualsense-bluetooth-as-usb claim wireless speaker support 🔴). Goal: parity | ☐ |
| **Microphone input** | ✅ USB audio | ❓ | **Investigate:** BT mic capture may be impossible on PC. If so, document it as an accepted exception | ☐ |
| Headphone/mic plugged detection | ✅ | ❓ | The kernel only parses it over USB ("BT audio not supported"). Check whether `status[1]` bits are valid over BT | ☐ |
| Feature reports (pairing/MAC, firmware, calibration) | ✅ | ✅ (expected) | BT feature reports use CRC32 seed `0xA3` | ☐ |
| **On-device stick calibration** | ✅ | ⚠️ dualshock-tools refuses BT | **Investigate** whether the calibration feature reports work over BT (with CRC). If they do, support it. If it's a safety or reliability issue, document why and ask the user to plug in only for this step | ☐ |
| Report rate / latency | measure | measure | Measure both. Show the real values. A small BT latency/jitter difference is an accepted exception | ☐ |
| Phantom/drift/chatter detection | ✅ | ✅ | Must give the same results; normalise by the measured report interval; test with the same recorded physical actions on both | ☐ |

### 22.3 How to prove parity (testing)
- **Paired captures:** record the same physical test sequence (stick circles, button taps, trigger pulls, touchpad paint, resting drift) **once over USB and once over BT**, then compare the parsed results automatically. Values must match within noise.
- **Parity tests in CI** using those fixtures: the parser and health metrics must give equivalent outputs for both transports.
- **Parity checklist in the app's debug page:** shows the transport, report rate, CRC error count, dropped reports (from `seq_number`), and which features are active.
- Measure **BT signal quality** (dropped-report rate, CRC errors) and show it. Bad BT conditions must never be mistaken for controller faults: **phantom/drift detection must exclude periods with packet loss**.

### 22.4 Accepted, documented exceptions (only these, unless research adds more with proof)
- Transport latency/jitter differences (BT adds some milliseconds of variability).
- Charging happens only on USB, by definition.
- Anything proven impossible during §22.2 investigation (most likely: microphone over BT). Each gets an in-app explanation like: "Mic test needs a USB cable: Windows can't receive the controller's microphone over Bluetooth."

---

## 23. Onboarding: optional model number (owner, 2026-12-11)

On the **first launch** (or when a new controller is seen for the first time), a short, friendly onboarding step:

1. "Connect your DualSense" (USB or BT, both supported equally, §22).
2. **"What's the model number on the back of your controller?"** (optional)
   - Show an **illustration of where the label is** (on the back of the controller) and the box as an alternative.
   - Quick-pick buttons: **CFI-ZCT1W** (original) · **CFI-ZCT2W** (newer revision, longer battery) · Other/unsure (free text).
   - Validate the format (`CFI-` + letters/digits). Unknown codes are accepted and stored as-is, never rejected.
   - **"Skip" is always available.** Explain why we ask: *"It lets us compare your battery life with the right original value."*
3. If the model can be **auto-detected** (feature report `0x20`, see §19.1), pre-fill it and just ask the user to confirm. If what the user enters conflicts with detection, keep the user's value and record both (debug info).
4. Optional: give the controller a **nickname** ("Main controller", "Blue one"). Useful once multiple controllers are tracked.
5. Optional: **purchase date** (for the warranty helper idea, §21.1). Also skippable.

Details:
- Everything entered is editable later in **Settings → Controllers**.
- Stored per controller (keyed by MAC address) in the `controllers` table: add `model_code`, `model_source` (`user`|`detected`|`unknown`), `nickname`, `purchase_date`.
- If skipped, the battery comparison (§18.4) uses the generic reference value with a note: "Add your model number for a more accurate comparison."
- Onboarding must be finishable in under ~30 seconds, and nothing in it blocks using the app.

### Decision log additions (2026-12-11, owner)
- Streaming overlay: **dropped**.
- **Bluetooth must match wired 1:1** (§22). BT HD haptics (report `0x32`) moves from optional to **required**. BT speaker/mic/calibration need investigation to prove whether parity is possible.
- **Onboarding asks (optionally) for the model number on the back of the controller** (§23), plus an optional nickname and purchase date.
- The owner will hand the 3D UI inspiration video to the next agent.

---

## 24. 3D inspiration video and high-fidelity model plan (owner, 2026-12-11)

### 24.1 The inspiration video
- **Source:** tweet by @JaydenDavisNC: https://x.com/JaydenDavisNC/status/2131377384796618921
- **What the owner likes about it:** a **3D DualSense that animates button presses** with a **very minimal, aesthetic layout**.
- **Owner's goal:** **our model must be better**, more realistic and detailed, built from **real reference photos** of the DualSense, including **macro shots** of the details.
- ⚠️ The video belongs to its author. Use it **only as personal design inspiration**: don't copy its assets, don't commit it to git (`reference/inspiration/` is gitignored), and don't redistribute it.

### 24.2 Download and frame-by-frame analysis (to do first in the 3D phase)
Tools aren't installed on this machine yet (checked 2026-12-11). Install with the owner's OK:
```powershell
winget install yt-dlp.yt-dlp
winget install Gyan.FFmpeg
```
Download (X may require being logged in. If so, use cookies from the owner's browser with their permission):
```powershell
yt-dlp -o "reference/inspiration/inspo_%(id)s.%(ext)s" "https://x.com/JaydenDavisNC/status/2131377384796618921"
# if blocked: add  --cookies-from-browser chrome   (or edge/firefox)
```
Extract frames:
```powershell
# every frame (for timing analysis of presses)
ffmpeg -i reference/inspiration/inspo_<id>.mp4 reference/inspiration/frames/%05d.png
# only scene/visual changes (quick overview, key moments)
ffmpeg -i reference/inspiration/inspo_<id>.mp4 -vf "select='gt(scene,0.08)'" -vsync vfr reference/inspiration/keyframes/%04d.png
# metadata: fps, resolution, duration
ffprobe -v error -show_entries stream=r_frame_rate,width,height,duration reference/inspiration/inspo_<id>.mp4
```

**Analysis checklist.** Write the results to `docs/inspiration-analysis.md` with annotated keyframes:
| Aspect | What to extract |
|---|---|
| Composition | Camera angle (front ¾? top-down?), field of view, framing, how much empty space, where the model sits on screen |
| Background and palette | Background colour/gradient (sample **hex values** from frames), accent colours, contrast |
| Materials and lighting | Matte vs glossy, light direction, soft shadows / ground shadow, rim light, reflections, ambient occlusion |
| **Button press animation** | Press depth, **duration in frames → milliseconds** (frames ÷ fps), easing (linear / ease-out / spring with overshoot), release speed, any colour/glow highlight while pressed |
| Sticks | Tilt amount, smoothing, does L3/R3 show a push down? |
| Triggers | Rotation amount, analog or binary? |
| Idle behaviour | Does the model float/breathe/rotate slowly when nothing is pressed? |
| Camera motion | Static, orbiting, reacting to inputs? |
| UI around the model | Labels, input readouts, typography, overlays, or pure model only? |
| Transitions | How it starts/ends, any camera cuts |
| **What we keep / what we improve** | Explicit list per aspect: the target is "same minimal aesthetic, much higher fidelity" |

### 24.3 Better-than-the-inspiration model: reference material plan
**The best reference source is the owner's own DualSense** (photos we take ourselves, with no copyright issues, and an exact match for the colourway). Official Sony product images can be used **as visual reference only**, never as textures.

**A. Orthographic reference set** (for modelling proportions)
- 6 views: front, back, top, bottom, left, right. Plain, evenly lit background. Use a **long focal length / zoomed in from a distance** to minimise perspective distortion. Put a ruler in frame for scale.
- **Measure with calipers:** overall size (commonly cited ≈ 160 × 66 × 106 mm, ≈ 280 g 🔴 verify), stick spacing, button diameters, touchpad size, trigger lengths.

**B. Macro detail shots** (for textures and materials). Owner's request plus additions:
| Detail | Why it matters |
|---|---|
| **Stick caps**: the rubbery grip surface with its concentric/textured ring (the "leather" feel), the stick's convex rim, the stick shaft and opening | Normal map + roughness of soft rubber |
| **Back of the grips**: the micro-texture made of **tiny △ ○ ✕ □ symbols** | Tileable normal map. This detail would instantly put us above the inspiration |
| Touchpad surface (fine matte finish) and its edge/seam | Roughness map |
| Face buttons (material, symbol engraving, translucency) and the D-pad | Materials, edge bevels |
| Triggers L2/R2 and bumpers L1/R1 (curvature, ridges) | Geometry + animation pivots |
| Lightbar (diffusion around the touchpad) | Emissive + translucent material |
| Player LED strip, mute button, PS button, Create/Options | Small details, emissive parts |
| Speaker grille holes, microphone holes, 3.5 mm jack, USB-C port | Fine geometry/normal detail |
| **Two-tone shell**: white outer plates vs black core, the seams/part lines between them | Panel lines are what make it look real |
| Wear marks on the owner's controller (optional) | A "your controller" mode with real wear (fun, optional) |

Photography tips: diffuse light (cloudy daylight or a softbox), a phone macro mode or a clip-on macro lens, several angles per detail, plus raking light from the side to reveal surface textures.

**C. Optional photogrammetry scan**
- ~100–200 overlapping photos of the controller (turntable, or walking around it) → **RealityScan** or **Meshroom** (free) → a dense reference mesh with exact proportions.
- Use it **as reference for clean retopology** in Blender, not as the final mesh (scans are too heavy and messy). The shiny/white surfaces may need a matte scanning spray or chalk spray (washable) to scan well. Ask the owner before suggesting they spray their controller.

### 24.4 Modelling and texturing pipeline
1. Blender: block out from the orthographic photos/scan → refine → **every moving part a separate object with a correct pivot** (naming in §20.4: `btn_cross`, `stick_left`, `trigger_r2`, …).
2. **PBR materials** (base colour, roughness, normal, AO), using the macro photos for:
   - stick rubber: normal + high roughness
   - the back's symbol micro-pattern: tileable normal map
   - touchpad: fine matte roughness
   - lightbar: emissive + translucent, driven live by the real RGB
3. Bake high-poly detail into normal maps for a **real-time-friendly mesh**: target ~50–150k triangles, 2K textures (4K optional for close-ups), compressed GLB (Draco/meshopt), LODs if needed.
4. Look development to match the inspiration's **minimal aesthetic**: soft studio lighting (HDRI), subtle ground shadow, clean background, restrained colour. Realism comes from materials, not from visual clutter.
5. Test animations in the chosen engine (§20.3), using the press timings measured in §24.2 as the starting point, then tuning for feel.

**Effort note:** a high-fidelity, fully rigged DualSense model is a **substantial modelling job** (days to weeks of skilled 3D work). Options: model it ourselves in Blender, commission a 3D artist using our reference pack, or start from a properly licensed model and upgrade it with our textures and details. Decide after the reference pack exists.

### 24.5 Questions for the owner (next agent: ask these)
- Which **colourway** is the controller (standard white, Midnight Black, a colour edition)? The model should match it, or offer several.
- Is the owner willing to take the **reference photos/macros** (and maybe a photogrammetry set)? Store them under `reference/photos/` (raw originals gitignored).
- Should the app also offer **other colourways/skins** later?

### Decision log additions (2026-12-11, owner)
- Inspiration video recorded (§24.1). It will be downloaded and analysed frame by frame.
- **The 3D model must be higher fidelity than the inspiration**, built from real reference photos and macro shots of the owner's DualSense (stick texture, the back's symbol pattern, seams, etc.), keeping the same minimal aesthetic.

### 24.6 First-pass analysis done (2026-12-11)
- The owner supplied the video file. Its copy is `reference/inspiration/inspo_jaydendavis.mp4` (gitignored).
- **Full frame analysis: [`docs/inspiration-analysis.md`](inspiration-analysis.md)**. Key findings:
  - It's an **interactive web 3D viewer**: mouse orbit/zoom, colour swatches, camera presets (Studio/Front/Back/Top/Bottom/Side/Right trigger/Left trigger), and click-to-press buttons.
  - **Button press ≈ 70–100 ms**: subtle inward motion, no glow. **Stick drag tilts with spring return.** Colour swaps are instant. Camera presets fly smoothly (~0.3–0.6 s).
  - **Minimal layout:** light radial gradient background (`#DFE3E9`→`#EBECF1`), contact shadow, title top-left, 3 round icon buttons top-right, hints bottom-left, swatches bottom-centre, view pill bottom-right.
  - **How we beat it:** live real-controller input (analog triggers, touchpad, lightbar, gyro), macro-photo textures (back △○✕□ pattern), diagnostic overlays, dark mode.
- Analysis scripts: `tools/video_analysis/` (OpenCV).


---

## 25. CROSS-PLATFORM: Windows + macOS (owner, 2026-12-11)

The app targets **Windows and macOS** from one codebase. Development and first hardware tests happen on the
owner's **Mac mini (Apple M4, macOS 27)** with the DualSense on USB-C; Windows-only parts still need a Windows PC.

### 25.1 What changes per OS
| Area | Windows | macOS |
|---|---|---|
| HID transport | hidapi (Win32 HID) | hidapi (IOHIDManager). **Opens non-exclusively alongside macOS's own GameController support** ✅ (verified) |
| Background mode | System tray (`QSystemTrayIcon`) | Menu bar extra (same Qt API) |
| Start at login | Registry Run key / Startup shortcut | Login item (`SMAppService`) or a LaunchAgent plist |
| Notifications | Toasts (`windows-toasts`/`winotify`, or Qt) | `QSystemTrayIcon.showMessage` first; native UserNotifications via pyobjc if needed |
| Permissions | Steam Input / DS4Windows / HidHide can grab the device | Possible TCC prompt (Input Monitoring / Bluetooth) for the **packaged** app — verify; none needed from a terminal run |
| Packaging | PyInstaller `.exe` | PyInstaller `.app` (arm64, maybe universal2), **codesign + notarise** or Gatekeeper blocks it |
| HD haptics / speaker | USB audio ch 3/4 | macOS exposes the DualSense as a **4-out / 2-in USB audio device** ✅ (verified), so the same approach should work |
| Firmware updates | Sony PlayStation Accessories app | No official Sony Mac updater → link to the Windows app / PS5 console |

Rule: keep OS-specific code in `platform/` adapters (`autostart`, `notify`, `tray`, `permissions`); the core
(`protocol/`, `monitor/`, `storage/`) must stay OS-agnostic and be tested on both.

### 25.2 First live read on macOS (2026-12-11, USB-C, `tools/probe.py`)
- Enumerates as `054C:0CE6`, "DualSense Wireless Controller", interface 3, usage page 1 / usage 5. hidapi `serial_number` is **empty** on macOS → use the MAC from feature `0x09` as the controller ID (as planned).
- Feature `0x09` (20 B) and `0x20` (64 B) both readable. Firmware info layout matches §16: build date/time at 1–19,
  `fw_type` u16 @20, `sw_series` u16 @22, `hw_info` u32 @24, `fw_version` u32 @28, `update_version` u16 @44.
- Owner's controller: build "Jul  4 2025", fw_type 2, sw_series 4, **hw_info 0x00000514**, fw_version 0x0110002A,
  update_version 0x0630. (Private identifiers, incl. serial and MAC, live in gitignored `local/my-controller.md`.)
- **Input rate ≈ 250 Hz** on USB (501 reports in 2.0 s). Report id 0x01, 64 bytes.
- Battery byte 53: level 4 → ~45 %, status 1 = charging. Rest sticks LX 127 / LY 133 / RX 128 / RY 129 (LY +5 off centre at rest: keep an eye on it for the drift baseline).
- Still to verify on macOS: Bluetooth (report 0x31 + CRC), output reports (lightbar/triggers/rumble), audio haptics, packaged-app permissions.
- V1 vs V2 (§16.1): `hw_info 0x514` is our first data point. Owner to confirm the model code on the back label so we can map it.

### 25.3 Reference images gathered (2026-12-11)
- `reference/photos/online/sony_spinset/`: **the playstation.com "3D" viewer is NOT a 3D model.** It is a
  **360° spin-set: 36 CG renders at 3840×2160, one every 10°, one fixed elevation**, drawn on a canvas
  ("zoom" just magnifies the 4K frame). No mesh exists to extract. At 100 % crop the frames clearly show the
  **△○✕□ grip micro-texture** and the **stick-cap knurl pattern**: the best proportion/turntable reference we have.
  Sony copyright → visual reference only, never textures, never shipped (§20.4 rule unchanged).
- `reference/photos/owner_supplied/`: 9 web images from the owner (incl. the 160 × 106 × 66 mm dimension drawing).
- `reference/photos/online/{ortho,macro,teardown}/`: ~470 images from an automated web sweep (stopped early, not yet curated).
- `reference/photos/online/sony_spinset_crops/`: 23 native-res detail crops from the 4K frames (buttons gloss,
  sticks knurl, PS/mute/grille, triggers, seams, grip texture). Only true top/bottom views are impossible from it.

### 25.4 PRIORITY ORDER (owner, 2026-12-11) ⛔
**The app comes first. The 3D DualSense visual is the LAST phase.** Do not start Blender/3D work until the app
(connect + read over USB and BT, diagnostics, triggers, monitoring/history, packaging on Windows + macOS) is done.
Phase 2's 2D SVG controller is still needed (diagnostics + fallback). Reference images are already collected (§25.3).

### 25.5 Stick thresholds used by Phase 2 (2026-12-11, tunable)
- Rest offset (distance of the resting mean from centre, % of full deflection): **< 5 % good** (hidden by typical
  game deadzones), **5–8 % watch**, **≥ 8 % bad**. Jitter (max distance of a sample from the mean): **≥ 1.5 % watch**
  (~2 raw counts; a healthy resting stick shows 0–1), ≥ 3 % bad.
- Circularity: 36 × 10° sectors, edge samples only (r ≥ 0.5); error = mean |r − 1| (r capped at √2).
  Bad if min reach < 0.85 or error > 15 %; watch if < 0.93 or > 8 %, or coverage < 90 % (incomplete test).
- Owner's controller baseline: left 4.3 % down, right 2.8 % down, both 0 jitter → GOOD (fixed centre offset, not drift).

### 25.6 Adaptive trigger readback — VERIFIED live (2026-12-11, owner's controller, USB) 🟢
Resolves the 🔴 "exact offsets" in §16.3 / §16.6. Common-struct offsets (USB byte = offset + 1):
| Offset | Field |
|---|---|
| 41 | **Right** trigger: low nibble = arm **stop zone** (0–9, 9 = parked), high nibble = status |
| 42 | **Left** trigger: same layout |
| 43–46 | host timestamp (changes every report) |
| 47 | Active effect type: **low nibble = right, high nibble = left**; 0 off, 1 feedback, 2 weapon, 3 vibration |
| 48–51 | device timestamp |
- The arm position is **physical**: after a command it steps 9→8→7… at ~12 ms per zone; parked→top takes ~0.17 s.
- Reported zone depends on approach direction: from below it reads `zone − 1`, from above `zone` → the motor test accepts either.
- Status nibble = 1 seen when Feedback starts at zone 0 (arm touching the trigger at rest); full meaning still to map with presses.
- Effect encodings confirmed accepted by the controller: feedback(3,6) `21f80300dab62d00000000`, weapon(4,7,7)
  `2590000600000000000000`, vibration(2,6,25) `26fc0340dbb62d00001900`.
- `DualSense.close()` always sends triggers-off + rumble-off (verified: effect 0 / arm 9 after the app closes).
- Rumble (compatible vibration v2 flags, firmware update_version ≥ 2.21) is in the builder but has no UI yet.

### 25.7 Findings from the Phase 2 gap pass (2026-12-11, owner's controller, USB)
- **Stick centring hysteresis:** the resting position depends on where the stick was last released from.
  Left stick rested at Y 133 in one test and Y 134 in the next (4.3 % → 5.1 %); right moved from X 128 to X 125.
  Jitter stayed 0 both times. ⇒ **One drift test can't decide drift.** The background monitor (Phase 4) must use the
  median of many idle moments over days (§7.3), and a single reading near a threshold must never alarm.
- Motion sensors at rest: gyro bias 0.02 °/s, noise 0.05 °/s, gravity 1.03–1.04 g (within the 5 % tolerance).
- Trigger status nibble (Nielk1 gist, rev 6): Feedback/Vibration report 0 before the effect zone and 1 inside it;
  **Weapon reports 0 before, 1 inside, 2 after the break ("fired")**. Only the official modes (0x21/0x25/0x26)
  update it; Bow (0x22), Galloping (0x23), Machine (0x27) are unofficial firmware leftovers that "might be removed".
- Unofficial effect packing (MIT, Nielk1): Bow = zones(start|end) + pair(strength-1 | (snap-1)<<3);
  Galloping = zones + (secondFoot | firstFoot<<3) + frequency; Machine = zones + (ampA | ampB<<3) + frequency + period.

### 25.8 On-controller stick centre calibration — VERIFIED live (2026-12-11, USB) 🟢
- Port of dualshock-tools (MIT) → `protocol/calibration.py`, `DualSense.calib_center_*`, `save_calibration_permanently`,
  `nvs_status`, `reboot`; UI `ui/pages/calibrate_card.py` (Sticks page).
- Feature payload sizes read from the controller's own HID report descriptor: 0x80/0x81/0x83 = 63 B, 0x82 = 9 B.
- Owner's controller: NVS status `locked` (normal → calibration changes are temporary). begin / 4 samples / end all
  acknowledged. **Rest before: L (127,134) R (125,131) → after: L (128,128) R (128,128).**
- **Undo verified:** `0x80 [1,1]` restarts the controller; it re-enumerates on USB after ~2 s with the old
  calibration back (L 127/134, R 125/131). The owner's controller is currently on its ORIGINAL calibration.
- Guided flow releases both sticks from each corner (TL, TR, BL, BR) before each sample, so the firmware averages
  the spring's return points (fixes the hysteresis from §25.7).
- **Permanent save is never automatic:** explicit button + confirmation dialog; USB only. dualshock-tools FAQ: the only
  real risk is a disconnect during the split-second save; calibrating itself is risk-free; a new calibration can always
  overwrite an old one.
- USB-only for now: calibration over BT is unverified (§22.2 says investigate) → test on the owner's Windows PC.
- Rest offsets are now measured from **128** (what a calibrated stick reports), not 127.5 → the owner's left stick
  reads 4.0–4.8 % instead of 4.3–5.1 %.
- Still to port: range calibration (0x82 [1,1,2] / [2,1,2]) and "restore a previous calibration" (calibration history).

---

## 26. Troubleshoot screen (owner, 2026-12-11)

Plain-language help for the problems people actually have. Each item = an **automatic check** + a **fix button** where the
app can fix it itself, otherwise clear steps.

| Problem | Automatic check | Fix in the app / guidance |
|---|---|---|
| **Controller won't connect / isn't detected** | Is a Sony device visible at all (HID enumeration)? Can we open it? Are reports arriving? Transport? Report rate / dropped reports | Charge-only cable hint, other port, pairing steps (hold PS + Create until the lightbar flashes), restart controller, reset pinhole steps |
| **Another app is blocking it** | Running-process scan (psutil): Steam, DSX, DS4Windows, reWASD, HidHide | Explain, never fight: "close X, or allow DualSense Health in HidHide". We don't replace them |
| **Battery** | Live level range + charging state + charging-error states (0xA/0xB/0xF) | Charging test: plug in → state must switch to charging within ~10 s; errors → cable/port/battery advice. Long-term runtime = F29 (Phase 4) |
| **Triggers stay stiff / constant vibration** (a game or app crashed and left an effect on) | Trigger readback shows an active effect while nothing is running | **Reset outputs** (triggers off, rumble off) |
| **Controller frozen / acting weird** | Reports stopped / not updating | **Restart controller** (0x80 [1,1], re-enumerates in ~2 s), then the physical reset pinhole if needed |
| **Stick drift / buttons / touchpad / motion** | Links to the Sticks / Buttons / Touchpad & motion tests | Stick centre calibration (§25.8) |
| **Outdated firmware** | Firmware build date (dualshock-tools flags 2020/2021 builds as old) | Point to Sony's PlayStation Accessories app / PS5 console update. Never flash ourselves |

---

## 27. Autonomous testing: simulator, app driver, session recorder (2026-12-11)

An agent can't press physical buttons (no software can make the real controller report a press). What it CAN do:
1. **Drive everything the controller does by itself** on the real hardware: trigger motors + readback, calibration
   commands, restart, battery/charging state, motion sensors at rest (used throughout §25).
2. **Simulated controller** `sim/device.py` (`SimDualSense`, same interface as `DualSense`): scripted presses, stick
   moves, corner flicks, triggers, touch, battery, unplug; faults: `offset` (like the owner's), `drift` (growing +
   jitter), `chatter`, `phantom`, `weak-range`, `dead-motor`, `disconnect`. Behavioural models of the calibration
   (temporary vs permanent, undo by restart) and of the trigger arm (~12 ms/zone). **It's a model, not the firmware:
   real-hardware checks still decide** (§25.6–25.8).
   Run the app on it: `uv run python -m dualsense_health --simulate offset` (or env `DSH_SIMULATE`).
3. **AppDriver** `sim/driver.py`: runs the real app window offscreen on a simulated controller and drives it from code
   (pages, buttons, sim inputs, screenshots). `tools/agent_demo.py` walks every flow; `tests/test_e2e_sim.py` makes
   four of them regression tests (calibration fixes the offset + undo, bounce test, dead motor, weak sector).
4. **Session recorder** `tools/record_session.py <name> [s]` → `recordings/<name>.dsr` (timestamp + raw report;
   no MAC/serial; gitignored). Replay in the app: `--simulate replay:recordings/<name>.dsr`. The owner does the
   physical part once; the agent replays it as often as needed.

**Bugs found by driving the app this way (fixed):** dead trigger motor was reported as "reached 1 of 9" (a parked arm
at 9 matched zone 9 → parked never counts now); bounce-test button squeezed to "20 tir" and result text clipped;
verdict badges stretched across the whole row.

### 27.1 Findings from the owner's 30 s recording (`recordings/corners-and-circles.dsr`, 2026-12-12, USB)
- 7,502 reports, ~250 Hz, **0 dropped**. Triggers: full 0–255 range both sides, no dead spots.
- 🔴 **Left stick never goes above Y 39 upward** (0 = full up) while the right stick reaches 0 at the same circling speed.
  Left-stick reach by direction: right/down/left ≈ 1.0, **up region 50–150° only 0.59–0.80**. With the ~5 % downward
  rest offset this points to the left stick's Y range being off → **range calibration** is the fix. To confirm by hand:
  push the left stick straight up and hold; the Sticks plot should show Y near 0.
- Left stick rest after releases: Y 134–135 from both directions (hysteresis ±0.5 counts) → the centre calibration
  will land well. Right stick: Y 127–130.
- **Digital L2/R2 bit turns on at analog ~12–20**, not near the end of travel (my earlier tests assumed > 200; the sim
  now uses ~15).
- **D-pad roll-over blips:** releasing ← then a 4 ms ↑ 8 ms later = thumb rolling across the rocker, not a worn
  contact. The button tracker now counts these as `rollover` (within 25 ms of another D-pad direction), not "too short".

### 27.2 Range calibration (built 2026-12-12) — protocol from dualshock-tools, flow adapted
- `0x82 [1,1,2]` begin → user circles both sticks along the rim → `0x82 [2,1,2]` end (temporary until saved).
- dualshock-tools counts a circle only when ≥95 % of directions exceed 0.80, so **a stick that stops short (the very
  case being fixed) can never fill its bar**. Found by driving the app on the `offset` sim (left reach 0.69 up).
  We count above 0.60 and unlock Done after 15 s once both sticks covered ≥90 % of directions.
- Sim result (`offset`): left weakest reach **69 % (up) → 99 %**. Real-controller result pending (needs the owner's
  hands: circling can't be automated).

### 18.8 Battery estimate: the owner's partial-session problem + in-app explainer (2026-12-12)
Owner: "sometimes I plug it in at 50 %, sometimes I stop playing at 30 %, that creates false tracking." Answer: §18.2
already avoids it. **We never need a 100→0 run.** Every 10 % step the battery takes (e.g. 60→50) is timed exactly from
level change to level change; a 50→30 evening gives two clean steps. Steps from many sessions are pooled (weighted, only
on battery, only while connected); the partial step at the start and end of a session is discarded because we don't
know where inside that step we joined or left. Never stitch across an offline gap.
- Estimate = 10 % ÷ median minutes-per-step → full runtime; confidence by number of steps (§18.2).
- **Optional "full battery test"** (gold standard, labelled *measured*): charge to full → unplug → connect over
  Bluetooth → play normally until it switches off. The app guides it and marks the result.
- **In-app explainer (draft):** *"How we measure your battery: the controller only reports its charge in 10 % steps, so
  we time each step as it happens (for example from 60 % to 50 %). You don't need to run it from full to empty: every
  session on battery adds a few clean steps, and we combine them. Time on the cable, time with the app closed and play on
  a PS5 aren't seen, and never count. The estimate gets more precise the more steps we've seen (shown as confidence).
  Want an exact number? Run the full battery test: charge to 100 %, unplug, and play until the controller turns off."*
- Fair comparison (§18.5): steps are tagged by activity (idle / light / heavy) so a heavy-haptics evening isn't
  compared with a menu-idling one.

### 18.9 Charging time ("how long until it's full")
- While on the cable, time each upward 10 % step → minutes per step → "about X min until full". The last steps are
  slower (lithium charging tapers near full), so use the *observed* per-step times per level band, with a default
  curve until we've seen a few charges. The controller's own `full` state marks the exact end.
- Store each 0→full charge duration: a lengthening (or suspiciously shortening) charge time is a second battery-health
  signal next to runtime (§21.1 charging analytics). Charging error states 0xA/0xB/0xF are logged (F28).

### 25.9 Making the calibration the controller's default (2026-12-12)
- **Temporary** calibration lives only until the controller restarts/unplugs. **Keep permanently** writes it into the
  controller's own memory (NVS) → it survives unplugging, power-off, and applies on PC, Steam and the PS5.
- **Proof it stuck:** after saving, the app restarts the controller (`0x80 [1,1]`, same as unplugging), waits for it to
  reconnect, and re-measures: centre ≤ 2.5 % off on both sticks (or, for range, weakest reach ≥ 93 % after the user
  circles once more). Result + before/after are stored per controller (MAC) in
  `<app data>/calibration_history.json` (macOS `~/Library/Application Support/DualSenseHealth/`).
- **Every connect:** the dashboard compares the resting offset with the last saved calibration → "still holding ✅" or
  "now X % off ⚠️ recalibrate" (catches a failed save, a recalibration elsewhere, or new wear).
- Verified on the owner's real controller (nothing saved): restart → auto-reconnect (~2 s) → re-measure loop works; it
  correctly reported the original offset (left 126/135 = 5.7 %, right 126/130.5 = 2.5 %) as "not stuck".
- Unknown 🔴: whether a firmware update resets user calibration. The every-connect check covers it either way.

### 25.10 First real permanent calibration by the owner (2026-12-12) — and what it taught us
- Log (`calibration_history.json`): **left 5.7 % → 0.0 % (128/128) ✅; right 2.5 % (down) → 2.4 % (UP, Y ≈ 125.3)**,
  saved permanently, restart check passed (threshold was 2.5 % — too lax).
- The right stick flickers 125 ↔ 126 at rest: the resting point sits on the boundary between two values (normal ±1
  sensor noise, < 1 %), but it's ~3 counts above centre → the calibration sampled the right stick before it had settled
  (the wizard sampled the moment Continue was pressed).
- **Fixes:** the wizard now waits until both sticks are back within 20 counts of 128 and hold still (±1) for 0.4 s at full
  rate before each sample (it samples by itself; Continue just arms it). "Done" now requires both sticks ≤ 1.6 % (~2
  counts); the after-restart check uses 1.6 % too. A note under the stick plots explains the normal ±1 flicker.
- Only the centre calibration is in the log: the range calibration hasn't been kept yet.

### 25.11 Direct calibration values ("finetune") + hands-off fine centre — VERIFIED live (2026-12-12)
- Protocol (dualshock-tools, MIT): read `0x80 [12,2]` → ~100 ms → `0x81` = `81 0C 02|04 02` + 12 × uint16 LE in order
  `LL LT RL RT LR LB RR RB LX LY RX RY` (edges per direction + centres, 12-bit ADC scale). Write `0x80 [12,1] + 24 bytes`
  = working memory only (temporary until the NVS save). Read-back after write matches; writing the old values restores.
- Owner's controller after their centre + range calibration: `LL 554 LT 663 RL 558 RT 674 LR 3489 LB 3475 RR 3473
  RB 3439 LX 1988 LY 2060 RX 1990 RY 2090`; rest left 129/127, **right 132/126 (3.5 %)** → **the controller's range
  calibration also moves the centre** (owner: "it put the stick centre off").
- Model verified: output ≈ 128 + (raw − centre)/(edge − centre) × 127.5 per half-axis; RX +40 moved 132 → 128.
  `diagnostics/fine_centre.py` computes the correction; 2 passes → **all four axes 128.0 ± 0.2**
  (LX 1988→2000, LY 2060→2049, RX 1990→2024, RY 2090→2068). Left TEMPORARY on the controller for the owner to try.
- App: "Fine-tune centre automatically (hands off)" on the Sticks page; runs automatically right after every range
  calibration; Keep permanently → restart → re-measure (§25.9). Undo = restart (temporary values vanish).
- Safety net: the app snapshots the raw calibration values on every connect when they change
  (`<app data>/calibration_values.json`); a first manual snapshot was taken before the fix. A "restore previous
  calibration" button can write any snapshot back (UI still to build).
- Range post-restart check now waits until the sticks actually move (the owner's first permanent range save logged
  "verified: false" because the 6 s window passed before they circled).

---

## 28. UI redesign: PlayStation "empty stage" (owner brief, 2026-12-12)

Brief: premium, extremely minimal, PlayStation-like emptiness (the inspiration video), no fluff or repeated text, short
instructions, generous spacing, small micro-animations, light AND dark themes, less populated, easier to understand.
**Rule (owner): anything clickable is a filled pill; information is never boxed** (dot + text on the stage).

- **Stage:** radial gradient floor (light `#F3F4F7 → #DCE0E7`, sampled from the video; dark `#252A32 → #0D0F12`), every
  page = one hero object with a soft contact shadow (controller, stick dials, trigger numbers, touchpad).
- **Corners, like the video:** top-left name + live status line (connection · battery range · charging); top-right
  round theme button; bottom-left one or two lines of hint; bottom-right the page's actions; bottom-centre the
  **navigation as colour-swatch-style circles** with a sliding PlayStation-blue ring and the section name underneath.
- **Controls:** primary pill = ink fill (light) / white fill (dark); secondary = white/graphite fill; every control has
  a fill and animated hover/press (custom-painted, 140 ms). Dropdowns get a chevron. Menus open from a pill ("Fix ⌃",
  "More ⌃") like the video's view picker.
- **Status:** coloured dot + short text, no background (`Chip`, `verdict_badge`). Long explanations → tooltips.
- **Motion:** page cross-fade 220 ms; nav ring slide 320 ms ease-out; results fade in; stick dot eased + short fading
  trail; L2/R2 sink back and tint as they're pulled.
- **Copy:** pages have no headers (the nav names them); flows say one short sentence at a time ("Push both sticks to
  the top-left, let go, then Continue. 1 / 4").
- Fonts: system UI font in **pixel sizes** (same size on macOS 72 dpi and Windows 96 dpi).
- Files: `ui/theme.py` (tokens), `ui/design.py` (Stage, Pill, RoundButton, SwatchNav, FadeStack, Chip, StepDots),
  `ui/assets/chevron_*.svg`, `tools/screens.py` renders every page in both themes for review.

### 28.2 Redesign v3 — "spatial suite" (owner feedback, 2026-12-12)
Owner: v2 felt cheap (built around a 2D controller drawing), gradient unwanted, icons weak, fonts "AI-ish", buttons
screen should be outline drawings, trigger icon bad; wants pitch black like space, smoother animation, smart
interactions; the 3D DualSense will be the centrepiece later.
- **Stage:** pure black (`#000`) / pure white. No gradient, no 2D controller body anywhere.
- **Type:** bundled **IBM Plex Sans** (text, ExtraLight numerals) + **IBM Plex Mono** (tracked uppercase labels,
  readouts), OFL, `ui/assets/fonts/`.
- **Navigation:** top centre, tracked mono section names, a blue light point glides under the active one.
- **Overview hero:** `OrbitView` — orbit rings that tilt live with the controller's accelerometer, a breathing core,
  a satellite point. It holds the space for the 3D model.
- **Buttons:** `InputConstellation` — every input as an outline (no body); press = instant fill + soft 220 ms fade;
  used inputs stay brighter so untested ones stand out without text; sticks, triggers and touch are live.
- **Triggers:** `TriggerGlyph` outlines that fill with pressure (eased), with an accent tick at the motor-arm zone.
- **Controls:** primary = solid ink pill; secondary = hairline outline pill; clickable list rows are outlined.
  Information = dot + text only. Crossfade page transitions with a 10 px settle (OutQuint, 420 ms).
- **Smart interactions:** centre calibration samples by itself after each flick-and-release (Continue → "Sample
  now" fallback); range calibration finishes by itself after 4 circles per stick; the drift countdown restarts if a
  stick is touched instead of producing a bad result.

### 28.3 Haptics + vibration (built 2026-12-12) — VERIFIED live on the owner's controller (USB, macOS)
- The controller's own accelerometer measures its vibration: rest ≈ 4 mg; **rumble 180–200 → 118–159 mg per side**;
  **HD haptics (150 Hz on audio ch 3 / ch 4) → left ≈ 14 mg, right ≈ 58–62 mg** (the IMU sits nearer the right
  actuator, so compare each side with its own baseline, not L vs R).
- macOS exposes the DualSense as a **4-channel 48 kHz output** (`sounddevice`): ch1/2 speaker, **ch3 left / ch4 right
  actuator** — HD haptics work on the Mac, not only Windows.
- 🔴→🟢 **Bug found and fixed:** while an output report sets `HAPTICS_SELECT` (valid_flag0 bit1, used with the v2
  rumble flags) **audio haptics are silenced**. Our builder sent it on every report (even "triggers off"), so the app
  disabled HD haptics — also for games after it closed. Now rumble flags are only sent while rumbling; a stop sends
  motors 0 once, then a report without the flags to release the actuators. Verified: HD works after reset and after
  a rumble stop.
- App: **Haptics** page (`ui/pages/haptics.py`): two actuator outlines that ripple when driven; "Feel" menu (rumble
  L/R/both, HD pulse/sweep/clicks/heartbeat/rain from `haptics/waveforms.py`); **Check actuators** = rest → left
  rumble → right rumble → (USB) HD left → HD right, each measured by the accelerometer (`diagnostics/actuators.py`,
  verdict by ratio to resting noise: ≥ 8× works, ≥ 3× weak, else not moving). Sim scenario `dead-rumble`.
- Still to do: **Bluetooth HD haptics (report 0x32, §22 required)** — Windows/BT session; global vibration-intensity
  setting (Settings page); store actuator baselines in history (Phase 4).

## 29. Audit of this file (2026-12-12): what's done, what's left
**Done (verified on the owner's controller unless noted):** F1–F6, F8 (centre + range + fine-centre + verified
permanent save), F9, F10 (10 presets + custom), F11 (motor test from arm readback + "did you feel it"), F18, F19,
F20 (rumble + HD haptics over USB), F21 (accelerometer actuator check), F22 (arm position; see below), F25 live
(rate/dropped shown, not logged), §26 troubleshooter, §25 cross-platform code paths, simulator/recorder (§27),
redesign (§28).

**Not done yet — the backlog:**
| Item | Where | Blocker / note |
|---|---|---|
| **Git history** (§13: small commits from the start) | repo | **no commits yet** — needs the owner's git name/email (asked 3×) |
| **All Bluetooth verification** (§22 parity matrix: input 0x31, outputs + CRC, feature reports, calibration over BT, BT HD haptics 0x32, speaker/mic) | §22 | Windows PC with BT (owner's choice) |
| ~~Phase 4: background mode, start at login, phantom detection, SQLite history + History screen + report~~ **done 2026-12-12** (§31, §34). Left: notifications, tray icon | F12–F14, F16 | — |
| **Battery runs** (timed 10 % steps, full-run test, explainer, time-to-full) | F17, F29, §18 | Phase 4; needs BT sessions to observe discharge |
| Battery/charging error events logged (F28), dropped-report logging (F25) | Phase 4 | — |
| Settings page (thresholds, vibration + trigger-effect intensity, notifications, data export/delete, controllers) | F15, §9 | — |
| Onboarding: model number (CFI-ZCT1W known for the owner), nickname, purchase date | §23 | auto-detect: `hw_info 0x514` = V1 (one data point) |
| ~~"Restore a previous calibration"~~ **done 2026-12-12** (Sticks → Fix → Restore) | F8 | — |
| ~~Speaker / headphone jack / mic tests~~ **built 2026-12-12** (§33). Live mic + loopback need the owner to allow microphone access once | F23 | — |
| ~~Lightbar / player LED / mute LED test~~ **built 2026-12-12** (§33); colours not eyeballed yet | F24 | — |
| Weapon status ready → firing → fired check, unofficial-effect status | F22, §16.6 | needs a hand on the trigger |
| Output bytes 32–36 ("motor power reduction"/intensity) | §17.1 #2 | research |
| `docs/protocol.md` (byte-level findings) — findings currently live in §25–§28 | §17.2 | consolidate |
| Clone / fake controller check | §21, §26 | port from dualshock-tools |
| Software recenter (F7) | F7 | deprioritised: games never see it; on-controller calibration replaced it |
| Packaging: PyInstaller `.exe` + signed/notarised `.app`, icon | Phase 5 | — |
| 3D DualSense (model, viewer, health overlays, replay) | §20, §24 | last phase (owner) |
| Edge support | F27 | out of scope v1 |

### 28.4 PlayStation atmosphere (owner, 2026-12-12): "spatial, sublime, a weird feeling of a unique space"
Flat black was too empty. `ui/ambient.py` (`AmbientStage`) adds three slow, low-contrast layers behind every page,
drawn from the consoles' own system UIs: **haze** (faint deep-blue light pools drifting on long loops — PS5 depth),
**dust** (120 particles at three depths, drifting up and twinkling — PS4), **ribbon** (nine thin flowing light lines
low on the screen — the PS3 menu waves). It **reacts to the real controller**: tilt = parallax of all layers (from the
accelerometer), a button press = a soft brightening pulse through the dust. 40 fps, paused when hidden; text and
controls unchanged. Idea for later: subtle UI sounds (the consoles use them), with a setting to turn them off.

## 30. Pre-Phase-4 audit (2026-12-12): error checks, stress tests, traps

**Owner question — "why did my stick centre change again?"** The controller's stored calibration is unchanged since
the verified permanent save (`LX 2000 LY 2049 RX 2024 RY 2068`, identical read-back). What moved is the right stick's
physical resting point: 128/128 at save time → 127/131 now. The recording already showed the right stick lands
between Y 127 and 130 depending on the release direction (spring hysteresis, ≈ 2.5 %, inside game deadzones).
**Lesson:** the hands-off fine-tune centres on wherever the stick last stopped, so it is biased by the last
movement; the corner centre calibration averages 4 release directions and is the recommended fix (menu now says
so). Phase 4 should centre on the **long-run median of release points** collected passively, not single readings.

**Trap suite `tests/test_traps.py` (32 tests).** Bugs it found, all fixed:
| Trap | Bug before | Now |
|---|---|---|
| Unplug during the trigger motor test | reported **"motor didn't move"** (false hardware fault) | "Disconnected during the test, so there's no result" |
| Unplug during the actuator check | reported **"not moving"** | same honest message, button re-enabled |
| Unplug during centre/range calibration | wizard stuck mid-flow | "Stopped: the controller disconnected. Nothing was changed." (the intended restart of the "did it stick?" check is excluded) |
| Close the app right after an unplug | **crash** in closeEvent | shutdown never raises |
| Simulator runs | **wrote fake calibration snapshots into the owner's real data folder** (removed) | simulations use `<data>/simulated` |
| Double clicks on Check actuators / Test motors | could start twice | ignored while running |

Also covered: 5,000 fuzzed input reports (only clean `ReportError`s), 300 BT bit flips (all rejected by CRC),
garbage feature/calibration replies, zero calibration ranges (no division by zero), out-of-range finetune writes and
trigger-effect parameters, empty/degenerate inputs to every analyser, controller that refuses calibration, failing
permanent save (never reported as saved, not logged), clone without calibration values, another app overriding
triggers, calibration over Bluetooth (refused), drift check with a touched stick (restarts), bounce test with no taps,
120 rapid page switches with theme toggles, a 60 s long run (no recording left running, 0 dropped), corrupted JSON
data files.

**Real-hardware stress (owner's controller, USB):** 500 trigger-effect writes + 60 feature reads in 6 s while the reader
streamed: 0 errors, 0 dropped, 250 Hz steady, triggers end off.

**Performance:** the app used **77 % of a core** (hidden pages kept animating, ambient at 40 fps). Now hidden pages do
no per-frame work, orbit 30 fps, ambient 30 fps (8 fps when the app isn't active), dashboard analysis 4×/s →
**≈ 22 %** of a core (offscreen software rendering, an upper bound), memory flat at ~90 MB.

### 28.5 Typeface (owner, 2026-12-12): "a font similar to the PlayStation website's"
The PlayStation site uses **SST** (Sony's proprietary family). It is **not downloaded or bundled**. The app uses SST
if it is already installed on the computer ("SST", "Playstation SST", "SST Pro"); otherwise it uses bundled **Hind**
(SIL OFL, `ui/assets/fonts/`). Hind is the closest free match: a humanist sans with an open, even rhythm. Families that
aren't installed are dropped at startup, because asking Qt for a missing family triggers a slow alias scan. Numbers use
tabular figures. Labels use tracked Hind Medium uppercase, like the site's navigation. All sizes are in pixels.

## 31. Background tracking (owner, 2026-12-12): "very lightweight, and a setting: yes or no"
**Off by default.** It is switched on in **Settings → Track in the background**.

**Architecture:** `monitor/` is a separate headless process (`python -m dualsense_health.monitor`) with no Qt and no
window. It survives the app closing.

- **settings.py:** `settings.json` in the data folder, shared with the app. Writes are atomic, because the tracker
  reads the file every second and a half-written file would read as "off".
- **lease.py:** only one process can hold the controller on macOS, so the **open app always wins**. The app writes
  `app.lock` (its pid) on start and removes it on close. The tracker sees a live lock, closes the controller and polls
  every 3 s. A stale lock from a crashed app is ignored. The simulator never takes the lease.
- **tracker.py:** blocking hidapi reads (the process sleeps in the HID driver and wakes per report) and hands every
  report to the shared `HealthRecorder` (§34), which aggregates in memory and writes the history database once a
  minute. The setting and the lease are re-checked once a second. With no controller attached it sleeps 3 s between
  attempts. (The first version sleep-polled a 100 ms batch; under launchd that dropped 8–27 % of reports, see below.)
- **control.py:** `start()` saves the setting and spawns a detached process (new session on macOS, DETACHED_PROCESS on
  Windows). `stop()` saves the setting off, then terminates and reaps the process. The tracker also exits by itself
  when it sees the setting off.
- **App start:** if the setting is on and no tracker is running, the app starts one. It waits while the window is
  open, then takes over when the window closes.

**Measured on the owner's controller (USB, macOS, 2026-12-12):**

| | CPU (one core) | Memory |
|---|---|---|
| Headless full parse (every report) | 1.3 % | — |
| Lean parse | 0.5 % | — |
| Lean parse, batch drain every 100 ms | **0.2 %** (249/250 reports/s, 0 lost) | ~29 MB |
| Real tracker process, 30 s, including the 1 s checks | **0.4–0.5 %** | **22 MB** |
| App opens → controller free for the app | **0.3 s** | |
| Switched off → process gone | immediate (terminate + reap) | |

The minute summary looked like this: `reports 10017, dropped 0, battery 9, charging [2], rest 400/400`.

**Start at login (built 2026-12-12).** The same switch registers a user LaunchAgent on macOS
(`~/Library/LaunchAgents/…plist`, `RunAtLoad`) or a Startup entry on Windows (`monitor/autostart.py`); switching off
removes it. The simulator never registers. Measured under launchd, 150 s per run, owner's controller over USB:

| Login-agent `ProcessType` | Reports dropped |
|---|---|
| Background (the default for agents) | 0.7 % → 3.2 % → 13 %, worse as macOS throttled it |
| Standard | 0.3–1.4 % |
| **Interactive** (used) | **0 %**, same as a terminal start |

Blocking reads alone did not fix it; the priority did. Because the tracker sleeps inside blocking reads, Interactive
costs no extra CPU. **Still to check on real use:** a real login start (the measurement used a temporary test agent).

**Still to do:** Windows/Bluetooth verification of the tracker (§22).

Tests: `tests/test_monitor.py` covers:
- settings defaults, round-trip and a corrupt file
- lease: live, stale, own claim, release
- parser: presses, drops across the seq wrap, rest medians, battery
- d-pad excluded
- flush (an empty minute writes nothing)
- the process exits at once when the setting is off

## 32. 3D session log (3D DualSense, phase 1 of 3: the model, 2026-12-12)

Spec: `docs/HANDOFF_3D.md`. This section is the 3D session's log. (§31 was already taken, so the HANDOFF's "§31" is here.)

**Decision: the model is defined fully in code (signed distance fields), not in Blender.**
- Every part is an SDF in millimetres, built from measured profiles: plan outline, side profile, seam lines and
  feature positions, all in `docs/3d/ANALYSIS.md`.
- Each part is meshed on its own: narrow-band surface nets, Newton projection onto the exact surface, quadric
  decimation to a per-part triangle budget, then normals taken from the SDF gradient again.
- Benefits: the build is reproducible, diffable and parametric (fix a number, rebuild in about 40 s), and needs no
  `.blend` file. Nothing comes from Sony assets or the private `reference/` folder.

**Files**
| Path | What |
|---|---|
| `tools/model3d/sdf.py` | numpy SDF toolkit (smooth/rounded booleans, 2D/3D primitives, `Field2D`, Catmull-Rom, `Frame`) |
| `tools/model3d/mesher.py` | SDF → mesh (narrow-band sampling, surface nets, projection, exact normals) |
| `tools/model3d/build_model.py` | **the model**: every part, pivot, material; own GLB writer |
| `tools/model3d/glbview.py` | GLB loader + numpy rasteriser (offscreen check renders; can pose any node) |
| `tools/model3d/check_model.py` | verification: names, pivots, pose tests, interference, bbox, render sheet |
| `src/dualsense_health/ui/assets/model/dualsense.glb` | output (134 068 triangles, 3.57 MB, uncompressed) |
| `docs/3d/ANALYSIS.md`, `BRIEF.md`, `PROGRESS.md` | measurements, feature checklist, progress log |

**Rebuild and check** (no project dependencies are touched; both use throw-away `uv --with` environments):
```
uv run --with numpy --with fast-simplification python tools/model3d/build_model.py        # ~40 s
uv run --with numpy --with fast-simplification python tools/model3d/build_model.py --draft # fast, no decimation
uv run --with numpy --with pillow python tools/model3d/check_model.py   # report + PNGs in <local media folder>/dualsense3d/
```

**Model contract for the viewer (phase 2)**
- Units are metres. The origin is the controller bbox centre. +Y is up (the face), −Z is forward (the trigger
  edge), +X is the player's right.
- The bbox measures 159.9 × 66.7 × 106.4 mm against the spec's 160 × 66 × 106.
- Node names follow HANDOFF §4 exactly, all children of the root `dualsense`.
- `touch_point_0/1` are children of `touchpad`, and `mute_led` is a child of `btn_mute`, so they move with their
  button.
- **Every moving node's origin sits on its pivot, and its `extras.motion` says how to drive it.** Axes are
  node-local; angles are maxima.

| Node | Motion (extras) |
|---|---|
| Buttons (`btn_cross/circle/square/triangle`, `btn_ps`, `btn_create`, `btn_options`, `btn_mute`) | `translate` along local −Y by `mm` |
| `dpad_*` | `rocker`: origin = rocker centre; rotate about `axis` by up to 4° and translate 0.6 mm down |
| `btn_l1/r1` | `rotate` about local −X, 6°, on the front-edge hinge |
| `trigger_l2/r2` | `rotate` about local −X by (value/255)·20° on the hinge at the wedge's top-front; the tip travels ≈ 9 mm |
| `stick_left/right` | origin = centre of the dome sphere. `tilt_x_axis` = −Z for x > 128, `tilt_y_axis` = +X for y > 128 (toward the player), max 20°; press 1.5 mm along −Y |
| `touchpad` | `rotate` about +X by 1.4° on the rear-edge hinge (front edge drops ≈ 0.8 mm) |

- **LEDs:** each has its own material, so the viewer can set the emissive colour per node. `player_led_2` ships
  lit and the others ship off; the "on" values are in material `extras`.
- **Lightbar:** `lightbar_left/right` are emissive blue with `KHR_materials_emissive_strength` 3.
- **Touch mapping:** `touch_point_*.extras.map` gives the touch mapping in model mm (x 0–1919 → −31.8…31.8,
  y 0–1079 → Z 2.4…35.8 from the rear) plus a surface-height table; raycasting onto the pad is the exact method.
- **Actuators:** `actuator_left/right` are empties inside the grips.

**Verified:**
- The Khronos glTF validator reports 0 errors.
- `check_model.py` passes 23/23 pose tests:
  - each button moves its stated distance, down its face normal
  - each stick tilts toward +X / +Z around its dome centre (dome radius about the pivot 13.00 mm)
  - the triggers' tips move ≈ 8.5 mm toward the player and up, without entering the shell (a swept trigger
    cavity is cut into the body)
  - L1/R1 drop ≈ 1.5 mm
- Check sheet: `<local media folder>/dualsense3d/check_sheet.png`.

**Known gaps / next:**
- No textures yet. Still to come: the △○✕□ grip micro-pattern, stick knurl, touchpad grain, normal and roughness
  maps.
- The model has no UVs yet.
- It is uncompressed (meshopt/Draco can be added at viewer time with gltf-transform).
- L1/L2 shapes are simplified (a rounded bumper and a solid wedge).
- Small shading streaks along the side seam come from decimation.
- The optional `trigger_l2_arm/r2_arm` nodes are not built.
- The PS button is a plain disc on purpose.
- The model needs a true top-down photo from the owner to confirm the plan outline (the spin set is a single
  elevation).

### 32.1 Route switch: Blender + Sketchfab base (owner, 2026-12-12)

The owner stopped the code-only SDF route. The new direction is `docs/3d/BLENDER_BRIEF.md`: take the CC BY 4.0
Sketchfab model "Playstation 5 Dualsense" by AHarmlessPotato as the base and finish it in Blender with scripted bpy.
Credit is mandatory (`assets/model/CREDITS.md`). Nothing from the SDF run is deleted; the SDF GLB will be kept as
`dualsense_sdf_v0.glb`.

**Prep done** (no base model yet, no Blender launched):
- **Build plan:** `docs/3d/BLENDER_PLAN.md` covers import/inventory → part mapping → normalise → split → caps →
  pivots (table) → hierarchy/extras → glass materials → emissive lights → back label → QA → export/validator/checks →
  check sheet. It ends with the risks and open questions.
- **Scripts in `tools/model3d/blender/`:**
  - `common.py`
  - `contract_sdf_v0.json`: the SDF GLB's names, pivots and extras, frozen so the viewer contract stays identical
  - `inventory.py`, `build.py`, `build_config.example.json`
  - `export.py`: export + contract patch
  - `check_blender_glb.py`: `check_model.py` adapted; it passes 23/23 on the SDF GLB
  - `render_sheet.py`, `validate_glb.cjs`, `three_material_test.html`
- **Back label:** `back_label.svg` (real text, IBM Plex Sans) and `back_label_paths.svg` (outlined, for Blender),
  generated by `make_back_label.py`. Size 42.4 × 21.2 mm, single ink colour (placeholder until the SONY logo colour
  is sampled from the base model). Previews are only in `<local media folder>/dualsense3d/blender/`.
- **Work files** (.blend, inventory, bakes) live outside the repo in `~/side-projects/dualsense-3d-src/work/`.

**Blocked on:** the Sketchfab download (M's login/API token).

### 32.2 Blender build done (session 5, 2026-12-12)

**Shipped:** `src/dualsense_health/ui/assets/model/dualsense.glb` = the Sketchfab base (glTF, unpacked in
`~/side-projects/dualsense-3d-src/sketchfab_878c1f/`) split, rigged and re-materialled by
`tools/model3d/blender/build.py` + `export.py`. The SDF model is kept next to it as `dualsense_sdf_v0.glb`.
`CREDITS.md` carries the licence's credit line verbatim. The .blend stays outside git:
`~/side-projects/dualsense-3d-src/work/dualsense_blender_v1.blend`. Full log: `docs/3d/PROGRESS.md` (session 5).

- **Numbers:** 160.0 × 65.6 × 104.0 mm (depth −2 mm vs ANALYSIS; uniform scale kept), metres, +Y up, −Z toward the
  TV, origin = bbox centre. 118 524 triangles, 36 nodes, 20.06 MB. Textures: 2K, except `1001_baseColor` 4K (button
  symbols, 1.4 MB) and `1002_normal` 4K JPEG q95 (grip △○✕□ micro-pattern, 7.9 MB); the base's emissive map is
  dropped (live light materials instead); label decal 4096 × 2048 RGBA.
- **How the base splits:** 3 meshes (one per UDIM tile), but every moving part is already a loose island, so the
  split is by explicit island ids (`build_config.json`), not by volumes; no ragged cuts and no holes behind parts.
  Lightbars = the UV-emissive faces of the touchpad surround; mute LED = the mute cap's top; player LEDs are new
  conformal strips in the slit under the touchpad lip. Sticks get a dark backing sphere under the dome (tilt/press).
- **Rig:** every HANDOFF §4 node by name with the frozen `extras.motion` contract; pivots from the mesh (cap axis from
  the cap's side walls, D-pad rocker centre, stick dome sphere fit r 16.0 mm, L1 front-edge hinge, L2/R2 SDF hinge,
  touchpad rear hinge). Largest SDF deltas: mute 5.4 mm (the base's mute sits lower), stick 4.5 mm (real dome centre).
- **Materials:** clearcoat on face buttons / D-pad / PS / Create / Options (`KHR_materials_clearcoat`); the base's own
  20 %-alpha glass shells stay BLEND over the opaque symbol cores. Transmission was tested in three.js and **not**
  shipped (2× draw calls for a barely visible difference). Everything else is opaque (the base had BLEND on whole
  tiles). 8 light nodes, each with its own material (`KHR_materials_emissive_strength`).
- **Back label:** vector SVG → RGBA decal in the base's SONY ink (#8D8D8D, sampled from `1002_baseColor`), conformal
  patch +0.04 mm on `back_shell`, MASK; position aligned to spin frame 1019 (plan Z 45.6); dark reset hole painted in.
- **Verification:** Khronos validator 0 errors / 0 warnings; `check_blender_glb.py --penetration` PASS, 23/23 pose
  tests (penetration warnings are hidden internal overlaps); asset-QA: 0 floating / inverted / non-manifold, z-fight
  flags only on the accepted decals and on the base's own layered faces; three.js (ANGLE Metal, M4) 60 fps, 61 draw
  calls; check sheet + spin compare in `<local media folder>/dualsense3d/blender/`.
- **Contract change for the viewer:** none in names/schema. Values: `touch_point_*` now sit on the real pad surface
  (y 24.67) and their `extras.map` heights are re-measured on the new pad; the root gains a `credit` key. LED/mute
  materials ship with emissive 0 (off): the app sets `emissive` and `emissiveIntensity` from the material extras
  `emissive_on` / `emissive_strength` (3.0). Multi-material nodes load in three.js as a Group of meshes.
- **Open for M:** the base's PS button IS the PS-logo shape (real geometry), not a plain disc; kept, easy to swap
  (`btn_ps` = islands 1011:17 + 1001:20-23). Label position ±1 mm (spin-set label is a simpler variant), font is a
  substitute. CC-BY credit in an About screen is still a question for `pages/` owners.

### 32.3 Live 3D viewer (phase 2, session 6, 2026-12-12)

**Built:** `src/dualsense_health/ui/view3d/` (three.js r170 in a `QWebEngineView`, QWebChannel bridge). **Not wired into
any page yet** (phase 3, with the app session). Log: `docs/3d/PROGRESS.md` (phase 2).

| File | What |
|---|---|
| `view3d/state.py` | `build_payload()` / `StateAdapter`: `ControllerState` + `OutputState` (+ `MotionCalibration`) → the HANDOFF §5 payload (+ `live`). Pure Python |
| `view3d/widget.py` | `DualSenseView3D(QWebEngineView)`: `dsh3d://` scheme serving `web/` + the GLB + Qt's `qwebchannel.js`; private off-the-record profile; signals `ready` / `failed` / `jsEvent`; `available()` pre-check |
| `view3d/web/` | `viewer.html`, `js/main.js` (loop, idle, tilt, bridge, API), `rig.js` (extras.motion drivers), `lights.js` (lightbar/LEDs/mute, touch dots, haptic ripples), `stage.js` (code-generated environment, contact shadow, light pool), `camera.js` (presets, fly-to) |
| `view3d/web/vendor/three/` | three.js r170 verbatim from npm (min build, GLTFLoader, OrbitControls, BufferGeometryUtils) + MIT `LICENSE` + `README.md`. 856 KB, no CDN |
| `view3d/demo.py` | standalone demo with a simulated input loop; `--shots DIR`, `--bench [JSON]`, `--ambient`, `--light` |
| `tests/test_view3d_state.py` | 31 tests: schema, hat → D-pad (incl. diagonals), every button, sticks/triggers/zones, touch, lights default/clamp, mute from mic status, tilt axes + calibration + fallback, change-only + deadbands, cost, **every extras.motion field in the shipped GLB exists in the payload**, offline assets, scheme path confinement |

**Run:** `uv run python -m dualsense_health.ui.view3d.demo` (keys 1-0 presets, Space pause sim, I idle, H highlight,
T theme, C recenter tilt, S stats). No controller is opened; the loop builds real `ControllerState`/`OutputState`.

**Payload** (≤ 60 Hz, only on change): `live`, `buttons{19: cross circle square triangle dpad_up/down/left/right l1 r1
l2 r2 l3 r3 create options ps touchpad mute}`, `left_x/left_y/right_x/right_y` (0-255), `l2/r2` (0-255),
`l2_zone/r2_zone` (0-9), `touch[2]{active,x,y}`, `lightbar[r,g,b]` (app's value, else firmware blue 0,0,255),
`player_leds` (5-bit, bit 0 = leftmost: assumption §33.4), `mute_led` (0/1/2; the app's value, else mirrors the
mic-mute status bit), `tilt{ax,ay,az}` in g in **model axes** or null, `rumble{left,right}`, `theme`.

**Decisions**
- **Everything moves from `extras.motion` only** (translate / rotate / rocker / stick); axes node-local, rest pose =
  the GLB's. Checked in the running viewer with a posed payload: cross/triangle 1.000 mm along local −Y, R1 6°,
  D-pad right 4° + 0.6 mm, L2 at 150 → 11.76° (= 150/255 · 20), R2 20°, sticks 17.5°/17.2° for their axis values,
  touch point at the mapped mm. Presses: 45 ms down / 60 ms up, smoothstep (video: 70-100 ms). Sticks: damped spring
  (ω 42, ζ 0.9, no visible overshoot). Triggers: exponential smoothing τ 30 ms. LEDs ease τ 50 ms.
- **Accel axes:** the owner's held recording reads (0.00, +1.01, +0.16) g with the face tilted toward the player →
  sensor +Z points toward the TV = model −Z (`ACCEL_TO_MODEL = (1, 1, -1)`; X sign not yet checked by hand). The
  model turns so its measured gravity points down (no yaw), clamped to 55°; `recenter_tilt()` makes the hand pose level.
- **Render on demand.** A frame is drawn only when the state changed, a part is still easing, the camera moves or a
  slow ambient animation runs (15 fps). Still view = 0 frames. Idle float starts after 12 s without input, lasts 2 min,
  then settles and the loop stops. Reduced motion (`DSH_REDUCED_MOTION=1` / setting) = no float, instant fly-to.
  Hidden page / minimised window → paused (0 frames; the latest payload is re-sent on show).
- **Change detection in the adapter:** exact dedup + tilt deadband 0.02 g + analog deadband 2 counts vs the last
  payload SENT (jitter never wakes the renderer, slow creep still goes through; values are never altered). The owner's
  resting controller (`recordings/smoke-idle.dsr`): 151 UI frames → 1 payload.
- **Look:** transparent canvas (the ambient stage shows through: `06_window_over_ambient.png`), NeutralToneMapping
  (= the Blender sheet's Khronos PBR Neutral), PMREM of a code-built studio (big overhead softbox, two neutral rim
  strips, a low horizon strip, near-black room), contact shadow (depth from below + 2 blur passes, re-rendered only
  when the tilt changes; the idle sway just turns the plane), a faint cool light pool on black. LED glow = additive
  sprites (no bloom pass, keeps alpha). Optional test-mode tint `set_highlight(0.6)` (default off: motion only).
- **White balance:** the Sketchfab albedo whites are lilac (brightest quartile sRGB 232/226/238). The viewer
  multiplies the `base_*` materials by linear (1.0, 1.058, 0.965) → neutral Glacier White. Better fixed in the
  textures at the next model build (then delete `whiteBalance()` in `main.js`).
- **Camera presets** (product-photo convention, as in the video): studio, front (face), back (underside + label),
  top (trigger edge, USB-C), bottom (jack edge), side, left_trigger, right_trigger, macro_buttons, macro_sticks;
  fly-to 0.5 s ease-in-out cubic, rotating the offset around the target (never through the model). Orbit: damping
  0.085, distance 0.07-0.6 m, zoom-to-cursor for macro, target clamped to the controller's box.
- **No compression:** the GLB loads from local disk in 0.23-0.7 s (20 MB, mostly textures); meshopt would only shrink
  the geometry. three r170 = the version the GLB was validated with in session 5.

**Measured** (`demo.py --bench`, 1280 × 800 canvas at DPR 1, Apple M4, ANGLE Metal; CPU = python/Qt process +
QtWebEngine helpers, % of one core; `<local media folder>/dualsense3d/viewer/bench.json`):

| Phase | CPU | Frames |
|---|---|---|
| Static view, no input change | **1.0 %** | 0 fps |
| Owner's resting controller replayed at 60 Hz | **2.2 %** | 37 frames in 20 s (the recording itself yields 1 payload, so these are the settle after switching from the previous pose) |
| Idle float | **7.7 %** | 14.6 fps |
| Active, simulated loop (every part, continuous) | **20.2 %** | 44 fps |
| Active, `set_max_fps(30)` | **15.0 %** | 32.5 fps |
| Hidden window (paused) | **1.7 %** | 0 fps |

GPU: **3.0 ms per frame** (WebGL timer query, studio view, 72 draw calls, 134 k triangles drawn; the model is 118.5 k) →
≈ 13 % of the GPU's time at 44 fps, 0 when still. System GPU % (ioreg) is not usable here: other apps held the GPU at
~100 % during setup. The CPU cost is per frame (≈ 0.45 % of a core per fps, mostly Qt WebEngine compositing; the
transparent canvas costs nothing: 21.6 % vs 20.4 % opaque), so frame count is the lever. Load: 0.23-0.7 s to ready.
Retina (DPR 2) quadruples the pixels; the GPU time will grow, CPU much less (not measured, this Mac's display is DPR 1).

**Screenshots:** `<local media folder>/dualsense3d/viewer/` (default dark + light, 10 presets, posed with recoloured
lights, L2 at half, macros, test highlight, the window over the ambient stage, `contact_sheet.png`).

**Integration points for phase 3** (details in `view3d/__init__.py`): `pages/dashboard.py` swaps `OrbitView` for
`DualSenseView3D` when `widget.available()`; keep `OrbitView` as the fallback on `view.failed` or `DSH_NO_3D=1`;
`on_state` → `view.update_from(s, hub.output, hub.info.calibration)`; `hub.disconnected` → `view.set_live(False)`;
`MainWindow.toggle_theme` → `view.set_theme`; Settings reduced motion → `view.set_reduced_motion`; a "Free view ⌃"
pill → `view.set_preset(name)`; Buttons test mode → `view.set_highlight(0.6)`; on battery / weak GPU →
`view.set_max_fps(30)`. Import `view3d.widget` at module level (registers `dsh3d://` before the QApplication).
**Dependencies:** none new (PySide6 6.12.1 with WebEngine and psutil are already in the lock).

**Open / next:** the dark stage swallows the black core's underside (rim is subtle by design; owner to judge);
`trigger_l2_arm/r2_arm` don't exist in the GLB, so `l2_zone/r2_zone` are sent but not drawn yet; player-LED bit order
and accel X sign still unverified on the real controller; health colouring, drift rings, replay and exploded view
(§20.2) not started.

### 32.4 Model polish pass (v2, session 7, 2026-12-12)

**Shipped:** `assets/model/dualsense.glb` = v2 (model_version 2), rebuilt only through `prep_textures.py` → `build.py`
→ `export.py` (reproducible; v1 kept as `assets/model/dualsense_blender_v1.glb`, .blend/.glb staging now
`work/dualsense_blender_v2.*`, v1 files untouched). Polish only: no remodel, no restyle. 119 817 triangles, 46 nodes,
20.27 MB. Log: `docs/3d/PROGRESS.md` (session 7). Evidence: `<local media folder>/dualsense3d/blender/polish/`.

**What changed (and why)**
- **White balance (textures).** The Sketchfab whites were lilac (sRGB 231/225/237). `prep_textures.py` neutralises
  ONLY the lilac-white pixels (luminance x lilac-cast ramp; alpha-weighted so the grey glass is untouched): linear gain
  [1, 1.061, 0.955] on 1001/1011/1002 -> 231/231/232 (faintly cool). Black core, symbols, SONY ink unchanged.
  Render check (grip top, `white_patch.json`): 240/235/246 -> 244/244/245. Root extras `white_balanced: true` (+ the
  gains in `white_balance`) -> **the viewer's `whiteBalance()` hack can go** when that flag is set.
- **Face buttons / D-pad.** Cause found: the clear cap was a closed cup whose inner ceiling sat 0.044-0.053 mm over the
  symbol core (double 20 % milky veil, double-sided, the base texture's alpha bled opaque white at island edges), and
  the symbol core itself had clearcoat + glossy texture roughness that mirrored the key light at 45 deg. Fix: inner
  ceiling deleted (384 faces per face button, ~870 per D-pad arm), caps = constant clear material (base 0.93/0.94/0.96,
  alpha 0.10, roughness 0.04, clearcoat 1/0.02, BLEND, single-sided), the core = a satin print plane (roughness 0.42,
  specular 0.3, no coat), symbols re-inked in the texture to sRGB 112/112/116 (AA kept). Material names unchanged
  (`face_button_glass/core`, `dpad_glass/core`).
- **PS button.** Logo kept; the part above the recess floor compressed 1.02 mm -> 0.35 mm proud (`build_config
  polish.ps_logo_height_mm`). Pivot re-measured (cap top 0.6 mm lower).
- **Grip length:** unchanged, accepted as the base's proportions (owner: don't restyle).
- **Stick tilt 20 -> 15 deg** (contract value override, schema unchanged; `common.MOTION_OVERRIDES`): the inspiration
  video clamps the dragged cap on a 40 px circle = 6.0 mm on our 23.8 mm lever (PROGRESS session 7). Press depth 1.0 mm
  and the trigger arc 20 deg are unchanged (video consistent / triggers never animated in the video).

**New nodes and conventions (viewer contract additions; all existing names unchanged)**

| Node | Parent | What | How the viewer uses it |
|---|---|---|---|
| `lightbar_left_glow`, `lightbar_right_glow` | root | conformal halo band over each strip (1.8 mm onto the touchpad edge, 2.0 mm onto the surround, 2.5 mm past the bottom end), 0.25 mm off the surface | additive (One/One, depthWrite false, depthTest true, toneMapped false), colour = the lightbar's live colour x `COLOR_0` x intensity |
| `player_led_0_glow` ... `player_led_4_glow` | root | one gaussian halo per LED (sigma x 1.6 / z 0.6 mm, 9 x 2.4 mm patch) in the slit under the touchpad lip; neighbours overlap | additive, white x `COLOR_0` when that LED's bit is on; all five on = one smooth band |
| `mute_led_glow` | **`btn_mute`** | pill halo: 0.6 over the cap, gaussian (sigma 0.9 mm) to 2.4 mm outside | additive orange x `COLOR_0`, follow on/off/pulse |
| `trigger_l2_arm`, `trigger_r2_arm` | root | simplified motor arm (sector gear + lever + pad) inside the housing; origin = gear axis (gl mm (+-49.11, -6.57, -32.27)) | `extras.visible_default: false` (show in a "mechanism" mode with the shells hidden/transparent); driven by `extras.motion` |

- **Glow meshes** carry `COLOR_0` (linear intensity 0..1, baked falloff) and `TEXCOORD_0`; their shipped material is
  an invisible placeholder (alphaMode MASK, alpha 0, material extras `glow: true`), so an unaware viewer draws
  nothing. Node `extras.glow = {for, blend, intensity, ...}`; the light nodes point back (`extras.glow = "<name>_glow"`);
  root `extras.glow_nodes` maps every glow to its light. COLOR_0 appears on glow meshes only (checked).
- **Lightbar UVs** (`lightbar_left/right` TEXCOORD_0): **u = along the strip, 0 = top end (the touchpad's top edge at
  x = 0), 1 = bottom end of the side curve; v = across, 0 = touchpad side, 1 = outer side** (glTF convention, already
  flipped from Blender). Strip 57.5 mm long, 2.7 mm wide, top corner at `u_corner` 0.562 (`extras.uv`). The glow
  bands use the same u (up to ~1.04 on the end extension) and v = across the halo.
- **Fade:** the lightbar materials now have `emissiveTexture` = `lightbar_fade.png` (256 x 4 along u: 1.0 up to
  u_corner + 0.08, smoothstep down to 0.15 at u = 1) and `emissiveFactor` = PS blue; three.js multiplies
  `material.emissive` (the app colour) by the map, so the fade works with no viewer change. `extras.fade` documents the
  curve; the glow COLOR_0 already includes the same fade.
- **Arm motion** (`extras.motion`): `{type: rotate, axis: [1,0,0], max_deg: 50.562, field: l2_zone | r2_zone, range:
  [9, 0], zones_deg[10], parked_zone: 9, ms_per_zone: 12}` -> the existing rig's analog `rotate` driver already maps
  zone 9 -> 0 deg (rest pose = parked) and zone 0 -> 50.6 deg (arm tip on the trigger at rest); exact per-zone table
  `zones_deg` (linear map max error 0.31 deg). `extras.mechanism`: gear axis, tip positions at zone 0 / parked, arm
  length 7.5 mm, tip-follow error 0.43 mm. Geometry: the gear axis sits on the perpendicular bisector of the trigger's
  inner-end positions at 0 % / 100 % travel, so the pad meets the trigger at every zone within the chord/arc sag. The
  real arm steps ~12 ms/zone (parked -> top ~0.17 s, §25.6); a smoothing tau of ~12-30 ms per zone looks right.
  Checked: with the shells on, the arm is not visible from the L2 side view (0 px of a red-painted arm).
- **Trigger zones** (`trigger_l2/r2 extras.zones`, added next to the unchanged `motion`): `{count 10, field, parked 9,
  deg_per_zone 2.222, zone_deg[10] (k/9 x 20 deg), band_edges_deg[11], arc_radius_mm 25.82, tip_rest_gl_mm}` -> draw
  resistance bands along the trigger arc: zone k spans `band_edges_deg[k]..[k+1]` of the same rotation as
  `extras.motion`. The linear zone-to-angle map is an approximation (zones are firmware positions, §25.6/§25.7).
- **Root extras** (new keys): `white_balanced`, `white_balance`, `model_version: 2`, `glow_nodes`, `lights` (the
  conventions above in short), `arms`, `contract_overrides` (`stick_left/right.max_deg 15`).
- **Tests:** `tests/test_view3d_state.py::test_every_motion_field_in_the_glb_exists_in_the_payload` now expects
  `l2_zone` / `r2_zone` too (the arm nodes name them; the payload already has them).

**Verification (v2):** Khronos validator 0 errors / 0 warnings (53 infos: unused tangents/UVs on untextured
primitives); `check_blender_glb.py --penetration` PASS 25/25 (23 contract poses + 2 arm-zone tests; polish checks:
white_balanced, 8 glows with own placeholder material + COLOR_0, lightbar u 0 -> 1 top -> bottom + fade map, trigger
zones); asset-QA (game, eps 0.2 mm, tol 0.5 mm, all 41 meshes): 0 floating, 0 non-manifold, 0 inverted, 0 degenerate,
0 zero-area UV faces; z-fight flags = the v1-accepted ones (label, player LEDs on the core, the base's own layered
faces in the core and the PS logo - the logo's internal layers moved closer after the flattening: 121 pairs, hidden
inside the logo, macro renders clean) + additive glow overlays by design (neighbouring player-LED halos, glow vs its
light). Before/after macros: `polish/compare_*.png`, `polish/polish_sheet.png` (+ `_web.jpg`).

### 32.5 Viewer polish (session 8, 2026-12-12): 60 fps, stress test, soft lights, triggers, credit, colourways

**Scope:** `ui/view3d/` only (no protocol/, pages/, GLB or tools/ change). Uses the v2 GLB (§32.4) and keeps every
fallback for the v1 GLB. Log: `docs/3d/PROGRESS.md` (session 8). Evidence: `<local media folder>/dualsense3d/viewer/polish/`.
Still **not wired into a page** (phase 3).

**1. Frame loop (main.js / rig.js).** One rAF chain (an `invalidate()` inside a frame only marks it dirty), payloads
queued on arrival and applied once per frame (coalesced; every queued sample still feeds the rig, so a tap shorter
than a frame still presses). Python stamps each payload (`t`, ms); sticks and triggers are rendered ~1 payload period
in the past and interpolated between samples, then a critically damped spring (exact closed form, frame-rate
independent): sticks ω 55 rad/s, triggers ω 60. Presses: smoothstep 35 ms down + 50 ms up (a tap = ~85 ms, inside
the video's 70-100 ms); a tap shorter than that latches the full press. Render on demand: still view = 0 fps.
`set_max_fps(30)` now really caps (it was waking a frame per 60 Hz payload: 58.8 fps "capped"); 30.1 fps measured.

**The bottleneck (measured, not guessed).** JS work per frame is 0.5-1.5 ms (p95), so the frame budget was never the
code. A control phase that draws an EMPTY scene through the same loop showed the rest: with the GPU shared with
other busy apps (system GPU 100 % all session: Preview.app ~90 % CPU for 11 h, a WebKit page, a remote-desktop
agent), **any 4x MSAA cost 6-12 fps**: multisampled canvas 45-52 fps, even empty 48-52; an MSAA render target
every frame was worse (39.7). Without MSAA the empty control holds 60.0 / 0 dropped. Fix = **settle AA**: frames
drawn while something moves go to a single-sampled canvas (motion hides the steps); the frame the loop stops on (and
the slow ambient frames) is drawn into a 4x MSAA target flagged like an XR target (so every material tone-maps and
sRGB-encodes in its own shader, byte-identical to the canvas path) and copied once. A still view is always
antialiased (the first still frame after motion; edges step while moving, the accepted trade). `aa=settle|rt|1|0` (widget `antialias=`) forces a mode; Retina (DPR >= 1.75) stays no-AA.
Also: the bench harness blocked the GUI thread itself (QtWebEngine presents frames there): `wait()` now runs a real
`QEventLoop`, `ioreg` sampling moved to a thread. Same lesson for the app: never block the GUI thread > 16 ms.

**Measured** (`demo.py --bench`, 8 s phases, 1280 × 800 at DPR 1, Apple M4, system GPU 100 % busy with other apps
throughout; CPU = python/Qt + QtWebEngine helpers, % of one core, varies ±10 points with the machine's load; frame
times = intervals between consecutive animation frames; `polish/bench_session8.json` (v2 GLB, 13:51) and
`polish/bench_session8_v3.json` (v3 GLB, 14:03, the installed model)):

| Phase | v1 (session 6) | Session 8, v2 GLB | Session 8, v3 GLB |
|---|---|---|---|
| Static view | 1.0 %, 0 fps | 1.6 %, 0 fps | 0.9 %, 0 fps |
| Owner's resting controller (replay) | 2.2 % | 4.0 % (the settle after the pose switch) | 4.0 % |
| Idle float (ambient, AMBIENT_FPS 30) | 7.7 % @ 14.6 fps | 18.0 % @ 25.8 fps | 19.6 % @ 25.5 fps |
| Active simulated loop | 20.2 % @ 44 fps (avg) | 29.1 %; 59.9 fps animating, 16.7/16.8/16.8/33.4 ms, 3 dropped | 32.2 %; 59.7 fps, 16.7/16.8/16.8/33.4, 10 dropped |
| Continuous motion (sticks + triggers) | - | 29.8 %; **60.0 fps**, 16.7/16.7/16.8/16.8, **0 dropped** | 43.8 %; 59.6 fps, 16.7/16.8/16.8/33.4, 3 dropped |
| Same, emulated Retina (DPR 2, no AA) | - | 48.2 fps, p99 50 ms, 95 dropped | 40.7 fps, p99 83 ms, 158 dropped |
| `set_max_fps(30)` | 15.0 % @ 32.5 | 19.4 % @ 30.1 fps | 27.9 % @ 29.2 fps |
| Hidden window | 1.7 % | 3.0 %, 0 fps | 1.7 %, 0 fps |

(ms = p50/p95/p99/max.) Before the AA fix (same day, same load, canvas MSAA): continuous motion 45-52 fps, p95
33-50 ms, 55-90 dropped per 6 s.

**Stress test** (OWNER_ADDENDUM_2; `demo.py --stress`, also part of `--bench`; orbit = REAL Qt mouse events into the
web view at 125 Hz, the camera moved 0.41-0.44 m; chord = 2-4 buttons + a D-pad direction, a new chord every 45 ms;
8 s each; v2 run | v3 run):

| Scenario | fps | p50 / p95 / p99 / max ms | dropped | CPU |
|---|---|---|---|---|
| Control: EMPTY scene, same loop | 60.0 \| 60.0 | 16.7/16.8/16.8/16.8 \| same | 0 \| 0 | 28 \| 34 % |
| Orbit drag + mashing | 60.0 \| 59.3 | 16.7/16.7/16.8/16.8 \| 16.7/16.8/33.3/33.4 | 0 \| 6 | 34 \| 49 % |
| Both sticks circling + both triggers sweeping | 60.0 \| 59.4 | 16.7/16.7/16.8/16.8 \| 16.7/16.8/33.2/33.4 | 0 \| 5 | 37 \| 39 % |
| Live light recolouring (new lightbar colour every tick, LEDs, mute) | 59.9 \| 60.0 | 16.7/16.7/16.8/33.3 \| 16.7/16.8/16.8/16.8 | 1 \| 0 | 45 \| 43 % |
| Trigger effects cycling (6 modes, readback, weapon fire) + rumble | 60.0 \| 59.3 | 16.7/16.8/16.8/16.8 \| 16.7/16.7/33.3/33.4 | 0 \| 6 | 31 \| 44 % |
| Preset fly-tos every 0.35 s (interrupted mid-flight) + motion | 58.4 \| 58.8 | 16.7/16.8/33.3/33.4 \| 16.7/16.8/33.4/33.4 | 13 \| 10 | 49 \| 42 % |
| EVERYTHING at once (+ a fly-to every 0.9 s) | 58.9 \| 58.5 | 16.7/16.8/33.3/33.4 \| 16.7/16.8/33.3/33.4 | 9 \| 12 | 42 \| 48 % |
| Resize every 0.5 s + motion | 59.3 \| 59.3 | 16.7/16.8/33.3/33.4 \| 16.7/16.7/33.3/49.9 | 6 \| 6 | 49 \| 40 % |
| Hide 0.4 s / show 1.1 s + motion | 59.2 \| 59.8 | 16.7/16.8/33.3/33.4 \| 16.7/16.7/16.8/33.3 | 5 \| 1 | 32 \| 36 % |

p50/p95 = one vsync in every scenario. What is left over 20 ms: single missed vsyncs (33 ms; one 2-vsync miss during
a resize, 49.9 ms), ≤ 2.5 % of frames, with the JS work of those frames at 0.5-1.5 ms: GPU time-sharing with the other
busy apps (the empty-scene control loses none, so it is the viewer's GPU cost under contention, not code stalls).
Not measured on an idle GPU this session (it never was idle). Resume after show: first frame 0.2-20.7 ms after
`visibilitychange`. Colourway switch while moving: 59.3 fps, workMax 2 ms (shaders compiled off-screen first).
Every scenario's `worst` list (interval, JS work before, JS work of the late frame) is in the JSON.

**Integration finding: the AmbientStage behind the view costs ~10-14 fps.** `ui/ambient.py` repaints the whole window
at 30 fps with QPainter on the GUI thread, which is also where QtWebEngine presents. Continuous motion, measured twice
each: without the stage 59.5-59.7 fps (3/2 dropped per 6 s); with it animating 45.4-50.0 fps (89/61 dropped, +12
points CPU); with it static (`set_reduced_motion(True)`) 59.0 fps (6 dropped). Phase 3: keep the stage still (or
paint it once) while the 3D view is on screen, at least while the viewer animates. A smoke run also found a real bug,
now fixed: test-mode highlight cloned the v2 mute glow (a child of btn_mute) and threw in every frame, and an
exception inside `frame()` froze the loop for good; glow meshes are now skipped (`userData.glowMesh`) and `frame()`
reports an error (`frameError` event) and keeps running.

**3. Soft lights (lights.js).** The v2 `*_glow` meshes render as spec'd: a ShaderMaterial, One/One for colour and
alpha (alpha = brightest channel, so the transparent canvas stays valid premultiplied), depthWrite off, depthTest on,
no tone mapping, colour = live light colour × COLOR_0 × gain (lightbar 0.9, LEDs 0.75, mute 0.7), a little less
edge-on. Colour changes ease 150 ms (smoothstep). The lightbar's own fade is the model's `emissiveTexture` (the v1
shader fade is skipped when the map exists: no double fade); along the top edge (u < u_corner) the halo's
touchpad-side half is dimmed to 15 % (it lay on the pad's face as blue specks). The four tint point lights are gone
with v2 glows (their specular showed as specks on the glossy pad and they cost a light term in every PBR fragment);
v1 models keep billboards + tints. Player LEDs: the five gaussians merge into one white band under the lip. Mute: an
orange pill + halo (follows the press: child of btn_mute). Compare shots: `polish/compare/compare_*.png`.

**4. Adaptive triggers + haptics (triggers.js, rig.js, state.py).** Payload per trigger: `<t>_effect` (readback type),
`<t>_status`, `<t>_zone`, `<t>_fx` {mode, start, end, strength, frequency, zones[10]} decoded from the block the app
sent (all 7 mode bytes; unknown = quiet). A resistance fan in the trigger's swing plane: opacity per zone strength,
the entered stretch brighter, Weapon break tick + flash on status 1 → 2 and a 160 ms kick (1.6° × strength), Vibration
/ Galloping / Machine buzz (0.35° × amplitude, at the effect frequency; < 12 Hz as a pulse) + a shimmer on the band;
rumble = grip roll about the quieter grip + x-ray rings from the actuators. Zone→travel from `extras.zones.zone_deg`.
Arms: `trigger_*_arm` driven by `l2_zone/r2_zone` through `zones_deg` (exact per-zone angles) at `ms_per_zone` 12;
hidden (`visible_default false`) until `set_mechanism(True)` (x-ray accent, zone scale on the band). The demo loop cycles
Feedback/Slope, Weapon (two shots), Vibration/Galloping; the stress scenario adds Machine, Bow, Multiple-position.

**5. Credit.** Viewer corner "i" → popover with the exact CREDITS.md line + links (open in the system browser via the
bridge), modes button/line/hidden (`set_credit`). `view3d.MODEL_CREDIT` (+ `_SHORT`, `_MODIFIED`, `_LINKS`) for an
About page; tests keep all three copies identical.

**6. Underside + model flags.** Rim: a cool band just below the horizon baked into the PMREM environment (free per
frame); `R_underside_*.png`. `white_balanced: true` → the viewer's white-balance multiply is skipped (info reports
"model (white_balanced)"). Root `contract_overrides` are merged over each node's `extras.motion` (stick 15°; the v2
export already writes it, the merge keeps a root-only override right).

**7. Colourways (colourway.js, web/colourways/).** A colourway is a JSON preset; `view.set_colourway("white" | dict)`
switches live (colours/roughness/coat ease 0.3 s; new shader variants compile with `compileAsync` before the swap;
materials shared between groups are cloned once per group: same programs, same draw calls). `widget.colourways()`
lists the presets; only `white.json` ships (the model's own values, written from the running viewer).
Schema per group: `color` (sRGB; multiplies the albedo texture, or IS the colour when the group has no texture /
`texture: "none"`), `texture` ("model" | "none" | an overlay PNG in `web/colourways/`), `roughness`, `metalness`,
`clearcoat`, `clearcoat_roughness`, `opacity` (null = as modelled); top-level `symbol_tint` colours the symbol groups.
**The 18 groups a new colourway gives values for:** `shell_front` (white front shell), `shell_back` (underside shell),
`core` (black core: centre, stick wells, rim), `core_wells` (dark well insides), `touchpad`, `sticks`, `triggers`,
`bumpers`, `face_buttons`, `face_symbols`, `face_caps` (clear caps), `dpad`, `dpad_symbols`, `dpad_caps`,
`small_buttons` (Create/Options/PS), `mute_button`, `lightbar_diffuser` (unlit colour only), `back_label`.
Notes for real colourways: Midnight Black = dark `color` on shell_front/shell_back/touchpad/buttons (the albedo is
white, so the factor IS the colour) + lighter `symbol_tint`; Cosmic Red = red shells, black core stays; the PS1 30th
Anniversary needs a grey overlay texture + the coloured symbols (`texture` overlay + per-symbol tints would need a
symbol mask: not in the atlas today). Textured groups share UV atlases (1001/1002/1011), so an overlay is a full
atlas-sized PNG.

**Open / needs the real controller:** player-LED bit order and accel X sign (unchanged from §32.3); the effect
readback (`zone/status/effect`) timing is simulated from §25.6/§25.7 only; Retina (DPR 2) motion is GPU-bound under
contention (48 fps here; this Mac's display is DPR 1: a dynamic motion resolution would be the next lever); the idle
float costs 18 % of a core at 30 fps; benches ran with the GPU at 100 % from other apps (numbers are a worst case).

### 32.6 Taller glossy face buttons (v3, session 9, 2026-12-12)

**Shipped:** `assets/model/dualsense.glb` = v3 (root `extras.model_version` 3), built only through `build.py` (new step
`face_raise`, config `build_config.json → polish.face_raise`) → `export.py`. v2 kept as
`assets/model/dualsense_blender_v2.glb` (byte-identical to the session-7 install); staging is now
`work/dualsense_blender_v3.{blend,glb}`. Only the four face buttons changed; everything else is identical to v2.
Log + all numbers: `docs/3d/PROGRESS.md` (session 9). Evidence: `<local media folder>/dualsense3d/blender/face_buttons/`.

**Why (owner addendum 2):** the D-pad keys read as glossy glass because their tall walls catch the highlight; the face
buttons read flat. Measured (new `tools/model3d/blender/measure_protrusion.py`, protrusion = cap top edge above the
local shell surface): face buttons 1.21 mm median (1.08-1.63), D-pad outer ends 1.02-2.59 (mean 1.89), D-pad
sides 0.9-1.5. The Sony spin set (fitted-camera wall-band compare at f1004) matched v2 within ~15 %, but the owner's
own photo of his controller reads ~1.3 mm (✕) to ~2.3 mm (○) and he asked for "between today and the D-pad".

**What changed:** face caps +0.45 mm → **1.66 mm median** (✕ 1.64, ○ 1.89, □ 1.65, △ 1.66) = 64 % of the tallest
D-pad end, 88 % of the D-pad outer-end mean; visible side wall roughly doubles. How (per button, node frame):
- clear cap moves up except its foot ring → its vertical glass wall is stretched down to its old foot at the shell
  lip, so the whole visible wall is glass (like the D-pad); top + rounded edge move rigidly (fillet ~0.34 × 0.54 mm,
  3 segments, smooth custom normals, unchanged);
- symbol core moves up rigidly with the cap (print plane, UVs, satin material and the v2 "no inner ceiling" fix
  unchanged → symbols as crisp as v2); its outer 0.8 mm band is pulled in radially by 0.25 mm so the core wall sits
  inside the glass wall (same radius before = coplanar; 0.08 mm was flagged by asset-QA at eps 0.2 mm);
- the `face_button_1011` well skirt stays; at rest the glass foot is where it was, so no gap opens at the well, and a
  1 mm press still leaves the cap ~0.66 mm proud with the glass wall filling the lip (pressed render checked).

**Viewer contract:** no name, schema or motion change (`extras.motion` translate 1.0 mm unchanged). Values: the four
face-button **pivots move +0.45 mm along their press axis** (origin = cap top, rule `cap_top_centre`; e.g. btn_cross
gl mm (49.86, 25.44, -10.32)). Root extras gain `face_buttons = {raised_mm, protrusion_mm{...}, note}`.

**Verification (v3):** Khronos validator 0 errors / 0 warnings (53 infos, as v2); `check_blender_glb.py
--penetration` PASS 25/25; asset-QA (all 41 meshes) errors = exactly the v2-accepted set, 0 floating /
non-manifold / inverted / degenerate / zero-area UV; `tests/test_view3d_state.py` 61 passed. Before/after (v2 | v3)
at 0°, 45°, grazing (both clusters in frame), grazing macros, pressed and 3/4 hero: `face_buttons/compare_*.png`,
`compare_sheet.png`, `compare_web.jpg` (`render_sheet.py --face` + `compose_face.py`).

### 32.7 Owner feedback v4 (model v4 + viewer, session 10, 2026-12-12)

Owner's notes on v3 (annotated screenshot `<local media folder>/dualsense3d/owner_feedback_annotated.png`). Evidence:
`<local media folder>/dualsense3d/feedback_v4/` - `compare_web.jpg` (every item, v3 | v4), `before/` (v3 GLB + v3
viewer), `after_final/` (v4), `blender/{v3,v4final}/` (EEVEE of the exported GLBs, same views), `bench_v4.json` +
`bench_compare.md`, `v4_demo.mp4` (24 s, canvas only). Work files: `~/side-projects/dualsense-3d-src/work/v4/`.

1. **Face-button glass = D-pad.** Measured (key sections, `work/v4/keysec_v3`): the D-pad is a thin glass film
   (0.15-0.25 mm) over a white core with a rounded top edge - the gloss rim is that white edge seen through the
   film; a v3 face cap was a thick clear dome over a flat core whose square rim sat 1.0-1.3 mm under the glass (a grey
   ring, no highlight). `step_face_gloss` lifts each face core to a 0.38 mm gap under the glass and rounds its rim
   (r 0.42 mm, existing rings re-spaced, smooth custom normals; min clearance 0.215 mm > QA eps). Viewer: new
   `glass.js` draws every clear cap (face + D-pad, same program) premultiplied: the 10 % veil keeps its alpha, the
   specular + clearcoat reflections are added at full strength (before, three.js scaled the whole output by alpha,
   so a cap showed 10 % of its own reflection). Colourway clones keep the glass shader.
2. **PS logo:** v1 height kept (`polish.ps_logo_height_mm = null`: 1.02 mm proud of the recess floor at rest);
   pressed, the button travels 0.8 mm and the logo sits near-flush with the surround (Blender `v4_ps_pressed`; not
   measured to 0.1 mm); penetration check PASS. btn_ps z-fight pairs 121 -> 11 (the compressed
   v2/v3 logo layers were coplanar).
3. **Lights.** (a) lightbar halo: no light where no surface lies under a halo vertex (the Create/Options well) -
   glow stays in the slot. (b) box a: the lightbar fade map is dark from the top centre to 9 mm before the top
   corner, full from 1.5 mm before it (`FADE.top_dark_mm/top_full_mm`; map 0 for u < 0.43, corner u 0.562), the
   halo rows along the rear edge are dropped -> the light only wraps a little past the corner, rear centre dark.
   (c) box b: the v2/v3 resistance fan (and the interim track) hung in the air under L2/R2 - gone. Nothing is drawn
   with no effect on; with an effect, a slim bar lies ON the paddle's outer face (child of the trigger): armed =
   a hairline, the zone's resistance a soft tint, one pulse when the trigger reaches the start zone (the wall), a
   white pulse when a Weapon breaks; buzz/shimmer for vibration modes. (d) mute: pill emission x1.6 + the v1-style
   billboard blooms over the v2 halo (bright core + soft bloom, as photo 11). (e) player LEDs fade 0.22 s in a gamma-2
   space (trace: 90 % at 198 ms, smooth start; v3: 88 ms with a 0.03 -> 0.26 jump in one frame).
4. **L2/R2 full travel = 36 deg** (`common.TRIGGER_MAX_DEG`; v3: 20 deg; tip chord 9.2 -> 16.3 mm). No pressed
   reference exists, so the stop is the contact geometry: the paddle's lower band meets the grip cavity at 38.0 deg
   (`work/v4/trigger_sweep_v3.json`), the same angle where the lip's path meets the grip outline on the fitted Sony
   spin-set side frames 1010/1028; minus ~1 mm lip clearance -> 36 deg. 255 = that bottom-out; zones re-spaced
   4 deg each (`extras.zones.zone_deg` 0..36). Adaptive effects never stop the drawn trigger (it follows the reported
   analog value; the wall is the pulse above). Motor arms lengthened 7.5 -> 13 mm (tip follow err 0.41 mm, zone 0 =
   52.0 deg) and `step_liner` adds a dark static liner that closes the shell gap a 36-deg trigger opens (257 mm^2
   of interior seen at 36 deg before it, `trig_reveal.py`).
5. **Audit.** GLB 20.27 -> 15.75 MB; images 15.83 -> 11.09 MB; GPU texture memory (RGBA8 + mips) 363 -> 283 MB
   (flat maps 2K -> 1K, 1001/1011 normals PNG -> JPEG q95 4:4:4, back-label ink 4096 -> 2048 px; kept 1001 baseColor
   4K for the symbols and 1002 normal 4K for the grip glyphs = 7.9 MB, the largest item). Tris 119 817 -> 121 209:
   body_core_black +2 456 (liner), lightbar glows 1 400 -> 868 each, everything else unchanged (largest: core 40.3 k,
   back shell 14.0 k, white shell 10.6 k, btn_ps 5.8 k, touchpad 5.3 k, D-pad 3.8 k each, sticks 3.4 k each).
   Never-visible faces of the static shells (`work/v4/hidden_v4.json`, 128 directions, every moving part removed):
   2 816 tris (2.3 % of the model) - NOT removed (≈100 KB, and a 128-direction sample can miss a sliver: a hole costs
   more than the bytes). meshopt: not used (no locally vendored decoder; geometry is only ~4.7 MB of the file).
   Asset-QA errors = the accepted set (back label decal, additive LED glows, LEDs on the core).
6. **Perf** (`demo --bench`, v3 session 8 -> v4): idle float 19.6 % @ 25.5 fps -> 10.1 % @ 15.4 fps (AMBIENT_FPS
   15 + slow-motion frames skip the settle-AA pass); active loop 32.2 -> 27.1 % (49.4 -> 51.3 fps, dropped 10 -> 2);
   continuous motion 43.8 -> 30.2 %; STRESS everything 48.1 % / 58.5 fps / p99 33.3 ms -> 38.5 % / 60 fps / p99
   16.8 ms; static 1.0 %, hidden 2.1 %. Caveat: the empty-scene control also moved 33.5 -> 25.2 %, so part of the
   active-load drop is the machine. GPU 7.4 ms/frame, 59 draw calls. (The bench's phase label still says "ambient 30
   fps"; the cap is 15.)
7. **Bugs.** Smoke (recolour x15, colourway x4 incl. a custom dict, 4 trigger modes + mechanism, L2/R2 0-255,
   hide/show, resize x4, theme, highlight, sim): 0 JS console errors; feedback shots, bench, record: 0 too. Fixed:
   triggers.js left half-written by the crashed run (duplicate identifier; update() fed removed uniforms);
   render_sheet.py now gives the lightbar diffuser the viewer's neutral grey (the GLB's bluish base colour read as a
   lit band in EEVEE).

**Verification (v4):** Khronos validator 0 errors / 0 warnings (53 infos); `check_blender_glb.py --penetration`
PASS 25/25 + arm zones; `test_view3d_state.py` 64 passed; ruff (src, tests) clean.

### 32.8 Official colourways (session 11, 2026-12-12)

**Shipped:** 9 presets beside `white.json` in `ui/view3d/web/colourways/`: `midnight_black`, `cosmic_red`,
`starlight_blue`, `galactic_purple`, `nova_pink`, `sterling_silver`, `volcanic_red`, `cobalt_blue`, `anniversary_30th`.
White stays the default and unchanged. Generated by `tools/build_colourways.py` (target colour → factor = target /
albedo in linear light; the atlas whites are sRGB 231 (1011, 1002) and 203 (1001)); rerun it after changing a
target, and the test fails if the files and the generator disagree. Sources, per-part choices and which cells are
inferred: `docs/3d/COLOURWAYS.md`. Grey Camouflage was not built (needs texture work: see that file). No model change;
viewer only. Evidence: `<local media folder>/dualsense3d/colourways/`. Log: `docs/3d/PROGRESS.md` (session 11).

**Schema additions (colourway.js), per group:** `metal_map: "none"` drops the model's metalness map. It is 0
everywhere, so before this no factor could make a part metallic; now the factor is absolute. `ink` (symbol groups)
paints the printed symbol in `ink` and the button body in `color`. `ink_by_node` gives one ink per button.
`logo` (small_buttons) is 4 colours for the PS logo: P, S left, S right inner, S right outer. `_target`
(informational) records the colour the generator aimed at.

**Symbol tint (the 30th Anniversary's coloured △○✕□): viewer shader, no new texture (`js/ink.js`).** The symbol cores
sample the 1001 atlas, where each symbol is a mid-grey line (sRGB ~120) on a light-grey cap (~230). No multiply turns
that into light-on-dark, or into four colours. So the shader derives a mask from the texel's luminance (linear
0.3-0.6 smoothstep; the texture's own anti-aliased edge stays soft) and paints body = material colour, symbol = `dsInk`.
`dsInkOn = 0` is the stock `diffuseColor *= texel` path, so white is unchanged. Every symbol core is its own material
clone (a uniform per button), but all share one program (`customProgramCacheKey "ds-ink"`), so a colour change is a
uniform write. **PS logo:** the btn_ps logo mesh has 4 connected components (base disc, P, two S halves). `tagLogoParts`
finds them at load (welded union-find on the index buffer: widest = base, tallest in z = P, S halves by x) and writes
a `dsPart` vertex attribute; logo mode paints the parts, with the right S half split at its centre (object-space x)
into green / blue. This is the cleanest path: the alternative, a Blender-side mask texture, needs a new map and a model
rebuild for the same result. The split boundaries are an approximation of the PS1 logo (P red; S yellow → green →
blue).

**Switching (colourway.js).** Material **variants** (albedo map on/off, metalness map on/off, physical for a coat) are
built once per owned material and reused, so a switch back and forth never creates or compiles anything twice. Once
the page is ready, the widget sends `colourwayPrepare` with every shipped name: each preset's variants are built and
`compileAsync`-ed in the background (63 ms total, async), so even the first switch to a metallic or the 30th finds its
programs ready. Eases over **EASE_S 0.25 s** (smoothstep): colour, roughness, metalness, coat, opacity and the ink
uniforms. Metal in/out eases in the space that is on screen. Entering a metallic variant starts from metalness 0. Leaving
one eases the current material to 0 and swaps at the end of the ease (no pop). A texture on/off swap (30th core and
sticks) swaps at the start: a short colour pop there is accepted. The newest switch wins; an older one returns `false`.
Test-mode highlight (rig.js) clones now keep the glass/ink shaders and follow a colourway's ease or swap (`_hlSource`).

**Switch cost** (`demo --colourway-shots`, `switch_cost.json`; continuous stick + trigger motion; an eased switch every
1.2 s through all 10, twice; 1400 × 900 at DPR 1, Apple M4): main-thread work of a switch is prep ≤ 0.3 ms +
compileAsync's synchronous part ≤ 0.1 ms + swap ≤ 0.2 ms. While easing, **20/20 switches ran at 60 fps, 0 dropped,
max frame interval 16.8 ms, max JS work per frame 5.4 ms**. Before variant caching + prepare, the first switch to
Sterling Silver or the 30th compiled 7 programs and missed one vsync (33.3 ms with 0.7 ms of JS, so GPU-side). After:
cold 0-1 new programs. `dsh.colourwayStats()` reports the last switch.

**Look checks.** White vs the session-10 code, same cameras: hero / macro / PS diff max 1 LSB. The front view
differs in one pixel: the fix below. Symbol contrast on black: light-grey ink #B4B8C1 on #1E1F24 (`macro_sheet_web.jpg`).
The glass caps' highlight still reads on dark buttons (smoked veil, reflection at full strength). Lights (lightbar,
player LED, mute) render on every colourway (every shot has them on). **Fixed (pre-existing):** white.json gave
`small_buttons` one roughness/metalness for two materials (gloss body 0.1/0, logo core 1/1 × map), so switching back
to white made the Create/Options/PS cores glossier than at load; they are now `null` (= as modelled).

**Demo:** key **W** next colourway (Shift+W previous); `--colourway NAME`; `--cycle-colourways [S]` (default 3 s);
`--colourway-shots DIR` (cold/warm switch cost, highlight-while-switching pass, hero + front + face macro + PS macro per
colourway, `contact_sheet_web.jpg` 2400 × 1292 labelled, `macro_sheet_web.jpg`, `ps_sheet_web.jpg`, canvas-only
`colourways_cycle.mp4`: 16.9 s, 1024 × 640, 60 fps; while recording 59.5 fps, p99 16.8 ms, 8 dropped, from the
in-page recorder's own cost); `--no-record`. `widget.colourways()` = white first, then release order
(`COLOURWAY_ORDER`).

**Verification:** `tests/test_view3d_colourways.py` 17 tests. Every preset is checked against the 18 groups and the
schema; the generator and the files must agree; the widget order; the demo flags. The **real colourway.js / ink.js /
glass.js under node** (vendored three r170, stand-in model with every group's node + material) switches through every
preset: each switch lands, metallics drop the metal map, the 30th inks + logo are on, the white round trip is exact
(material objects + values), the second round compiles 0, and an interrupted switch leaves the last one. `--colourway-shots` run:
0 JS errors/warnings; demo smoke (`--ambient --colourway cosmic_red --cycle-colourways 1`, 16 s): 0. ruff
(src, tests, tools/build_colourways.py) clean.

**Open:** cells marked *inferred* in COLOURWAYS.md (touchpad / trigger / button colour per colourway) need a check
against the real controllers or official photos; Grey Camouflage needs an overlay texture or a baked camo mask; the
PS-logo colour boundaries are approximate; the 30th core/sticks swap textures at the start of the ease (short pop).

### 32.9 Lights v5 + studio light (session 12, 2026-12-12)
Owner on v4: "everything else seems much better"; the side lightbars are too "flashy", the mute LED "not even close to
that strong" (docs/3d/OWNER_FEEDBACK_PENDING.md). Plus a new request: a user-controllable studio light. Viewer only, no
model change. Log: `docs/3d/PROGRESS.md` (session 12). Evidence: `<local media folder>/dualsense3d/lights_v5/`.
**Calibration (owner photos 11-18, private).** Densest saturated cluster per photo: mute pill sRGB ~232-239 /
131-165 / 18-31 (photos 14, 15), purple lightbar ~182-186 / 55-60 / 231-250 (16, 18); a box around either holds 0
near-white pixels (0-0.4 %). Every light on the real controller is a lit diffuser: saturated, no white core, almost no
spill. v4's white core was the tone mapper: emissive strength 3 (mute 3 × 1.6) puts a saturated colour's peak channel
at 3-4.8, and Khronos PBR Neutral desaturates anything that far over 1 toward white (purple 140,0,255 → pastel);
the halo meshes and the mute's billboard blooms (toneMapped false) added more on top.
**Changes (lights.js `LIGHT_STRENGTH`, `GLOW_GAIN`, `MUTE_ON`, `PILL`).**
| light | v4 | v5 |
|---|---|---|
| lightbar emission (× colour, peak channel) | 3 (GLB) | **1.25** |
| lightbar halo gain (slot + touchpad-edge tint) | 0.9 | **0.4** |
| mute emission | 3 × 1.6 = 4.8 | **0.72** |
| mute halo / blooms | 1.25 + billboards 0.085 / 0.06 | **0.05**, no billboards (−1 draw call) |
| mute colour (linear) | 1, 0.42, 0.08 (GLB) | **1, 0.355, 0.012** (photo amber) |
| mute pill shading (rim level, fall-off start) | 0.28 from 0.15 (bright centre) | **0.62 from 0.55** (evenly lit) |
| player LEDs emission / halo | 3 / 0.75 | **1.45 / 0.42** |
Also: a lit pill's pale base colour fades by 90 % × its level (`dimBase`; the studio key on the white plastic
otherwise washed the amber toward yellow), and the mute halo was kept faint because pill + halo pushed red over 1
(red clipped, green kept rising: the amber read yellow). Rendered (`/tmp/renderstats.py` logic, same cameras): mute
pill v4 brightest sRGB 255,185,92 with 3 137 near-white px around it → v5 251,168,17 with 77 (specular on the
surrounding black plastic, not the pill). The v4 corner fade (rear centre dark), the 0.15 s colour cross-fade, the
smooth mute pulse and the 0.22 s gamma-2 player-LED fades are unchanged; only the levels moved. Colourways do not touch
the light materials (the `lightbar_diffuser` group is the unlit colour), so the levels are the same on all ten.
**Studio light (js/studio.js, new).** The v4 PMREM room (stage.js `buildEnvironment`, removed) moved into `StudioLight`
and gained a movable key: (1) a soft key PANEL in the generated environment (the area-light look on the glossy caps,
clearcoat and the metallic colourways; no RectAreaLight: its LTC tables are not vendored and its clearcoat support is
partial), the v4 fill + rim strips placed relative to it, and a soft SCRIM opposite the key (what the upward faces
mirror toward a 3/4 camera: it is what makes Midnight Black read on the dark stage); (2) two DirectionalLights, key
(warmth-tinted) + a cool rim from behind, for form. The room is baked relative to the key (key at azimuth 0) and turned
with `scene.environmentRotation` (three r170 looks up R(−e)·dir, so rotation.y = azimuth puts the panel at the
key's azimuth: checked in the shader source): a sideways drag costs nothing. Elevation / intensity / warmth / preset
changes re-bake (PMREM `fromScene`, measured 3.3-4.0 ms median incl. GPU, p90 3.9-5.1), at most every 2nd frame while
easing and once exactly when it settles. Both lights always exist (intensity may be 0): moving the light never
recompiles a shader. At rest: no bake, no frame (`update()` false).
Presets (`STUDIO_PRESETS` in studio.js = `STUDIO_LIGHT_PRESETS` in state.py, a test keeps them equal):
`studio` (default; az 28°, el 52°, warmth 0.08), `dramatic` (az 78°, el 24°, small panel, strong rim, little fill),
`soft` (az 0°, el 62°, large panel, more fill + scrim), `top` (az 0°, el 88°, slightly cool). Azimuth 0 = from the
player's side, +90 = from the right; elevation 5-90°; intensity 0-2 (1 = the preset's level, 0 = no key);
warmth −1 cool .. +1 warm.
**API.** `view.set_studio_light(azimuth=, elevation=, intensity=, warmth=, preset=, instant=False)` (eases ~0.3 s;
explicit values on a preset or on the current values), `view.studio_light()`, signal
`view.studioLightChanged(dict)` (+ `source` "api" / "drag"), `state.studio_light_settings(...)` validates /
normalises a saved dict (azimuth wraps, the rest clamps, unknown preset / NaN / bool → ValueError). A user's drag
is remembered and replayed after a page reload. JS: command `studioLight` / `studioOrb`, `dsh.studioLight()`,
`info().studioLight` / `studioBakes`.
**Control in the viewer.** Option/Alt + drag on the canvas orbits the LIGHT instead of the camera (0.4°/px; window
capture-phase listeners, so OrbitControls never sees it); a small warm orb shows where the light is while Option is
held or the drag runs (fades 0.15 s in / 0.5 s out); Option + double-click returns to the preset. Drag ease 0.07 s,
presets 0.32 s (exponential), shortest way round.
**Demo.** Key **L** next preset (Shift+L previous); `--studio-light NAME`; `--cycle-lights [S]`;
`--lights-shots DIR` (before/after set + presets sheet + bake cost) and `--lights-record MP4` (canvas-only film) in
`demo_lights.py`.
**Perf** (`demo --bench` / `--stress`, v4 web dir vs v5, same machine, back to back; the GPU was shared with other
apps, as in §32.7): 60 fps in every phase both ways; continuous motion 38.0 → 25.8 % of a core, active loop 30.5 →
24.4 %, idle float 10.5 → 9.2 % @ 15.4 fps, static 1.1 → 0.8 % at 0 fps; draw calls 59 → 58 (the mute blooms); GPU
5.97 ms/frame (timer query). Stress drops are noise (the v4 re-run dropped as much: EVERYTHING 14 vs 10). Light drag
(`drag_bench.json`): sideways 0 bakes, 60 fps; diagonal ~1 bake per 2 frames, 60 fps, 0 dropped, JS p95 5.4 ms;
0 frames in the 3 s after it. The load-time bakes averaged 21 ms (`info().studioBakes` before any drag: the PMREM
programs compile on first use), once per page load.
**Evidence** (`<local media folder>/dualsense3d/lights_v5/`): `before/` (v4) + `after/` (v5) from `demo --lights-shots`,
`pairs/*.jpg` (lightbar purple/blue front + corner on white, mute on white + Midnight Black, all lights, player LEDs),
`after/presets_sheet.jpg` (4 presets × white, Midnight Black, Sterling Silver, 30th Anniversary), `compare_web.jpg`
(2430 × 2396), `lights_v5_demo.mp4` (23.8 s, 1024 × 640, 60 fps, canvas only: colour + LED fades, mute pulse, an
Option-drag with the orb, the presets, Midnight Black + a second drag; 58.9 fps / 19 dropped while recording = the
in-page recorder's own cost), `bench_*.json`, `stress_*.json`, `drag_bench.json`, `after/bake_cost.json`.
**Verification:** `tests/test_view3d_studio.py` 25 (Python presets / validation / widget command + replay, JS = Python
presets, demo flags, and the REAL studio.js under node with a stub renderer: presets land and aim the key, eases then
rests with 0 bakes, clamps / wraps / short way round, drag eases faster, intensity 0 keeps both lights, unknown preset
throws, the orb fades); the v4 viewer test now asserts the v5 levels. view3d tests 106 passed; full suite 475 passed (768 s); ruff clean; every web JS
passes `node --check`; smoke (`--ambient --studio-light dramatic --cycle-lights 1 --cycle-colourways 1.5`, and
themes × 4 + presets + drag + reload replay): 0 JS errors.
**Open:** the level calibration is against web/owner photos (camera exposure unknown) - a side-by-side with the real
controller in a dim room would pin the lightbar level (±15 %); the drag is mouse/trackpad only (no touch gesture, no
on-screen orb handle to grab: the orb is an indicator); the app does not yet save the light (`studioLightChanged` is
the hook; pages/ belong to the app session); RectAreaLight not used (not vendored).

### 32.10 Final pass: lightbar notch (model v5) + release audit (session 13, 2026-12-12)
Owner: on the side lights "a really small deviation… instead of being continuous it has like a little chip of black
that stops the light". Audit: `docs/3d/RELEASE_AUDIT.md` (go/no-go table, numbers, recommendations, the
dashboard checklist). Log: `docs/3d/PROGRESS.md` (session 13). Evidence: `<local media folder>/dualsense3d/final/`.
**Lightbar.** Ruled out with measurements: the fade map (monotonic past the corner), the strip's UVs/winding
(0 inverted, 0 degenerate), occlusion along u (raycasts), the glow's slot masking. A u-coded ID pass (78 views)
found one consistent hole at u 0.95, and a top-down raster showed it: a **V notch in the strip's top face at the
lower end of the side leg** (gl z −23.0 → −21.2 mm, x ∓28.5). The black core showed through it, and a thin tooth of
light continued past it. **Cause:** `build.py step_split` claims a lightbar face when the emissive texel at its UV
CENTRE is > 0.15, and the end-cap fan triangle's centre fell on a dark texel. **Fix (model v5):**
`_fill_notches` also claims any same-island face sharing ≥ 2 edges with the strip (+1 face per side; tris
unchanged). `common.py` v5 paths, `MODEL_VERSION 5`, v4 kept as `assets/model/dualsense_blender_v4.glb`. Validator
0/0/53, pose tests 25/25. `tests/test_view3d_release.py` scans the strip for uncovered points (v4: 31, v5: 2 on the
diagonal end edge, ≤ 3 allowed). Before/after: `final/lightbar_fix_web.jpg`; film: `final/lightbar_continuous.mp4`.
**Textures (v5b).** `1011_normal` 2048 → 512 and `1002_baseColor` 1024 → 256: flat maps, no visible change. GPU
textures 282.4 → 257.4 MiB. 4K → 2K on `1001_baseColor` (symbols) and `1002_normal` (grips) was rejected: visible
at macro zoom. `build_config.json _texture_budget_v5`.
**Viewer robustness (`main.js`).** No WebGL: `fail("webgl")` used `bridge` before its `let` (ReferenceError), and
the module died before the QWebChannel existed, so **`view.failed` never fired**. The bridge and channel now come
before the renderer: `failed` arrives in 0.01 s. New: `webglcontextlost` → `failed("context")` unless restored
within 3 s; restored → env re-bake + shadow + redraw.
**Numbers** (GPU shared with another agent's job at 100 %): 60 fps / 0 dropped in every motion and stress phase
incl. DPR 2; at rest 1.0 % CPU at 0 fps; idle float 9.0 % @ 15.4 fps; ready 0.81-1.01 s (reload 0.46-0.52 s);
10-min soak (input + colourways + presets + resize + hide/show): no growth, 0 JS errors. A view built but never
shown loads anyway (RSS 90 → 856 MB): create it lazily. The wheel is 84.9 MB, of which 79.9 MB are backup GLBs:
exclude them. **Integration checklist for the app session:** RELEASE_AUDIT.md.

### 32.11 Fix pass v6 (session 14, 2026-12-12)
**Lightbar glow + fade (viewer, session 14c; the model part of this section is session 14's).** Owner on v5: close-ups
show "small squares touching other areas of the remote", the light "reads as a harsh cut-out instead of an ambient
cut-out", and from far "not a continuous fading out but a cut". Mute LED untouched. Log: `docs/3d/PROGRESS.md`
(session 14c). Evidence: `<local media folder>/dualsense3d/v6/` (`lightbar_web.jpg`, `lightbar_profile.png`,
`lightbar_v6.mp4`).
**Causes (measured, not guessed).** (a) *Squares*: the halo was `lightbar_*_glow`, a floating shell of 32 × 15 quads
(1.2 mm steps along, 0.25 mm off the surface) with the falloff in per-vertex COLOR_0. Gouraud over those quads gives
blocks, and every flat quad that dips under a convex surface or hangs over a gap is depth-clipped along its triangle
edges: hard-edged patches on the slot walls and the touchpad edge. (b) *Cut*: the strip's baked fade map kept a 15 %
floor to the very end; × 1.25 that still saturates after tone mapping, so the strip stayed at full blue (peak 240-255)
right up to its end and then stopped on the dark core.
**Fix (`lights.js`, viewer only, works on the v5 and v6 GLBs).**
- One fade for strip and halo: `LIGHTBAR_FADE` p(u) = top onset (v4 box a: dark until 9 mm before the corner, full
  1.5 mm before) × (1 − smoothstep(u_corner, 1, u)); emission × p^1.6 (linear light, before tone mapping), 0 with zero
  slope at the end. The diffuser's pale plastic gives way to its light where lit (base × (1 − 0.85 × p^1.6 × level)),
  so the strip reads as saturated light all the way down instead of turning grey (`fadeStripMaterial`, `dsFade6b`).
- Halo = `LightbarHalo`: each strip is a line light along its centreline (33 points from the strip's own UVs).
  Per fragment, per segment: a gaussian across (0.9 mm plateau, σ 1.0 mm) × the exact integral of a gaussian along
  the segment (erf, σ 1.6 mm) × that segment's share of the same fade, a floor of 0.2 for surfaces turned away. A sum
  of smooth terms: no seam at the corner, no blocks, nothing past the end. It is drawn on the REAL surfaces: the
  triangles of `body_core_black` / `body_shell_white` / `back_shell` / `touchpad` within 4 mm (+ half the triangle) of
  a lit segment are drawn again by one additive ShaderMaterial (LessEqual + polygon offset, depthWrite off, FX layer,
  children of their surface; 6 461 tris on v5, 6 809 on the v6 candidate, built in ~40 ms at load). Buttons, D-pad
  and sticks are never receivers. The v2-v5 lightbar glow shells stay hidden; LED and mute glows are unchanged.
  Levels unchanged: `LIGHT_STRENGTH.lightbar` 1.25, `GLOW_GAIN.lightbar` 0.4 (same v5 meaning: added like the v5 glow).
- First try (dropped): the same line light patched into the receivers' own materials (pre-tone-map) cost
  +4.5-5 ms/frame at a 3200 × 1918 close-up, since every body fragment ran it. The patch redraw costs ~0.3 ms there.
**Numbers (rendered canvas, u-coded ID passes so only visible strip pixels count, 0.9 mm bins along u).**
| | v5 | v6 |
|---|---|---|
| light the strip adds, max step between neighbouring bins incl. the end (8-bit, close-up White blue) | 126 (202 → 75 at the end) | 16 (fades to 0 by u 0.98) |
| same, default view (Midnight Black purple / White blue) | 101 / 89 | 18 / 18 |
| max step incl. the end, worst of all 16 views (4 cameras × 2 colourways × blue/purple) | 89-126 | 15-21 |
| rise anywhere after the corner (all 16 views) | up to 4.6 | 0 (monotone) |
| halo hard-edge px inside a surface (Sobel > 0.2 of halo peak/px, mesh/silhouette edges excluded), 12 close/macro views | 246-1 182 | 0-107 (only on Midnight Black: the touchpad's rounded edge by the corner catching the light, a crease) |
| halo level near the strip (p95, White / Midnight Black) | 0.74 / 0.24 | 0.72 / 0.34 |
| demo bench continuous motion (same load, GPU shared with a Blender job) | 59.9 fps, DPR 2: 41.0 | 59.5 fps, DPR 2: 40.8 |
`tests/test_view3d_lightbar.py` (5): Python twins of the fade and the halo shader on the GLB's centreline (monotone,
0 at the end, no jump: 2nd difference < 0.1 % of peak per 0.05 mm; < 2 % of peak on any button/D-pad/stick vertex) +
the config. Open: the unlit diffuser end is the colourway's plastic colour (`lightbar_diffuser`), so on Midnight Black
the last ~2 mm of strip read as a grey stub (a material, not light); the halo is added after tone mapping like v5's.

**Model v6 (sessions 14 + 14b): L2/R2 bay + a closed device.** Owner on v5: the triggers clip through the body; moving
a stick or pressing a button shows a void or the inside of the shell. Log: `docs/3d/PROGRESS.md` (sessions 14, 14b).
Evidence: `<local media folder>/dualsense3d/v6/triggers_web.jpg`, `void_test_web.jpg`; numbers in
`~/side-projects/dualsense-3d-src/work/s14/` (`void_table_v5_v6.md`, `check_v6/`, `qa_v5.json`, `qa_v6.json`,
`validator_v6.json`).
- **Bay** (`closure.step_bay`, `build_config polish.bay`): web closing the paddle's open back (moves with it); slot in
  the back shell along the iso-line of the swept-volume field (clear 0.6 mm); dark pocket from the dilated swept
  volume, 0.05 mm inside the uncut shell; dark inner skin round the opening; the base model's L1/L2 separator plate
  (coplanar with the paddle top at rest) lifted 0.15 mm (`_rest_clear`). `check_blender_glb.py --penetration` now
  FAILS on any trigger/shell crossing (10 angles over the full travel, all static shells incl. the liner).
- **Wells + sockets** (`closure.step_wells`): a dark cup under every pressed part, stick sockets centred on the tilt
  pivot. **Visibility skin** (`_vis_skins`, `wells.vis_skin`): for every moving part at 0/50/100 % of its press,
  rays from 320 directions × 2 radii (origins outside the device) at its vertices; every static shell face hit from
  behind gets a dark inner skin (0.25 mm in, +2 face rings), a part's own open underside a skin joined to the part.
  It closed what no local fix could: a pressed L1/R1 drops ~1.6 mm under the shell lip and the view crossed the
  hollow body to the white shell's inside ~50 mm away.
- **Hygiene**: per-island winding (`_orient`), sliver faces + loose verts removed, core n-gons triangulated;
  `export.py`: zero tangents fixed, TANGENT dropped on the 45 primitives without a normal map + BIN compacted.
- **Void test** (`tools/model3d/void_test.py`): real viewer, flat diagnostic shading, 20 cameras × 13 poses
  (`--each`: + one pose per button). Fixed in 14b: `shoot()` re-applies the pose (the rig loop ran between the calls;
  results depended on pose order). v5 → v6, 13 poses: shell interior px 38 991 → 489, interior REVEALED by a
  pose (vs rest, ±2 px) 27 370 → 21, see-through holes (background enclosed by the device) 27 → 9 (all 1-2 px
  raster slivers under a stick-cap rim at the horizon); per button, revealed: D-pad right 2 846 → 1, PS 960 → 10.
  Not met: "0 magenta inside the closed silhouette": 2 955 → 3 762 px. In both versions these are silhouette
  notches (background under the stick-cap overhang at the horizon, grip crotches) that the 4 px closing bridges;
  v6's +77 px per pose is a <= 1 mm flap of the bay side wall that the slot cut removed (see Open).
- **Numbers**: trigger crossings, 37 angles: v5 7 011 / 7 078 points (every angle) → v6 0 / 0. Validator 0 errors /
  0 warnings (v5 0 / 0). Asset-QA (game, eps 0.2 mm, tol 0.5 mm, 41 meshes): 20 errors, all z-fighting (v5 20, all
  z-fighting; v6's new pairs are the dark skins 0.25 mm behind their own faces, facing away), 0 floating /
  non-manifold / inside-out / degenerate. Checker PASS, pose tests 25/25 (WARN: 170 462 tris over the 150 k budget).
  Size: 121 209 → 170 462 tris (+49 253, +41 %: bay/wells +10.6 k, visibility skins +38.7 k), 15.66 → 20.34 MB.
- **Installed**: `assets/model/dualsense.glb` = v6 (v5 kept as `dualsense_blender_v5.glb`). View3d tests 118
  passed; demo --stress 9 phases ≥ 59.5 fps while animating, 0 JS errors.
- **Open**: (1) the bay side-wall flap: fix by subdividing the shell round the bay and cutting with a lateral margin
  (the swing never changes s); a plain lateral limit left big floor triangles uncut (L2 crossed at 32-36°).
  (2) Triangle budget. (3) `_v6_candidate.glb` / `_v6g_test.glb` in assets/model are scratch GLBs the app session
  committed; the owner decides their removal.

### 32.12 Owner fixes v7: trigger first stop, longer lightbar, no grey stub, size (session 15, 2026-12-12)
Owner on v6: "Good light now… only the R2/L2 clipping fixes, a longer light and removing that grey stripe." Log:
`docs/3d/PROGRESS.md` session 15; scratch `~/side-projects/dualsense-3d-src/work/s15`.

- **L2/R2 = the first stop, 23°** (`common.TRIGGER_MAX_DEG`, the one travel value; GLB motion, zone table and arms
  follow it). Measured on the ORIGINAL v5 shells (`work/s15/rim_x.py`, v5 trigger, 1° steps 0–40°): the paddle's
  back already sits in the recess rim at rest, and up to 23° every trigger/shell contact stays within 3.0 mm of the
  shell's open edge (the rim band; 2.6 mm at rest). From 24° the paddle cuts into the grip's outer surface (3.3, 3.5,
  … 6.3 mm from the rim at 40°). L2 = R2. v3 was 20°, v4–v6 36° (the deep bay the owner rejected). Plain
  "0 crossings on the uncut shell" can't define it: the open-C paddle crosses the uncut back shell at every angle
  including 0°.
- **Bay**: same closure (web + slot + pocket + inner skin), swept over 23° instead of 36°. The slot is still needed
  because the paddle's back is in the rim at rest, so it can't be removed. Slot area −17 % (back shell 18 145 →
  18 273 mm²; v5 18 912). The pocket and inner skin are QEM-decimated (0.5 / 0.3). The full-mesh sweep (white +
  back + black core incl. liner and pocket, 0–23° at 1°) gives L2 0 / R2 0 crossings, also 0 at 28°, so the bay
  keeps margin. The core pocket is first crossed at 30° and the back shell at 34°.
- **Size**: `closure._decimate` QEM-collapses the dark covers (static `_vis_skins` 0.12, a part's own skins 0.3)
  and gives every face of a collapsed cover a box-projected UV (no zero-area UVs). Skin/shell BVH overlaps barely
  change after decimation. Pushing the cover deeper made overlaps worse, so it was dropped. v6 170 462 tris /
  20.34 MB → v7 134 945 / 16.04 MB (v5 121 209 / 15.66 MB).
- **Void test** (`void_test.py --each`, alone, v6 → v7): 13 poses: void 3762 → 3571, see-through holes 9 → 9,
  interior 489 → 644, revealed vs rest 21 → 19. All 28 poses: 8338 → 7652 / 37 → 37 / 1134 → 1544 / 37 → 35.
  triggers_50 void 271 → 380 is background between the half-pulled paddle and the grip, seen from the side (a
  silhouette notch, not a hole). Interior +17 px in every pose comes from the coarser covers (trigger_l_below).
- **Lightbar length** (viewer): photos 16 / 18 (= the 12 frame) / 11, strip traced by saturation with geodesic
  distance from the corner (`work/s15/photo_lit.py`). Brightness stays ≥ 85 % of the plateau over 0.82–0.97 of the
  visible strip, and half brightness falls at 0.97–1.00, i.e. the light runs to the end. `LIGHTBAR_FADE.tailFrom =
  0.85` of the side leg: full brightness to 0.85, then a smoothstep tail over the last 15 % (~3.8 mm). Light is at
  85 % at 0.88, half at 0.91 and 10 % at 0.96 of the leg, and 0 exactly at the end. In v6 the tail spanned the whole
  leg (half at 0.40). Max step 10 sRGB levels per 0.1 mm at peak, monotone, with no cut. Rendered (close view, light
  only) at u 0.92 / 0.96 / 0.99: v6 5 / 1 / 1 → v7 207 / 165 / 47. The halo keeps the v6 levels and shader. Its
  glow spills 0.18 of peak at the strip's end and decays to 0.03 at +3 mm.
- **Grey stub**: the unlit diffuser plastic was #9EA3AD (#7C808A on Midnight Black) and read as a grey insert with a
  hard edge against the slot. In all 10 colourways `lightbar_diffuser` is now the slot's own tone (#30323D, the core
  atlas averaged within 1.2 mm of the strip's lower leg, roughness 0.46). Anniversary uses its flat core #85868B
  (`tools/build_colourways.py`, `white.json`). Light OFF, close view, strip end vs slot (sRGB luminance): v6 95–136
  vs 25 → v7 26–35 vs 25. The lit look is unchanged because the base is ×0.15 where lit.
- Checks: validator 0/0; `check_blender_glb --penetration` on a 0.5-decimated copy: PASS, 25/25. asset-QA 20
  errors, all z-fighting (= v6), and 0 floating, non-manifold, inside-out or degenerate. view3d tests 119 passed (the
  travel asserts now expect 23°, plus a new slot-tone test). ruff clean on the changed tests; 11/11 web JS
  `node --check`. Demo `--stress` 9 × 2.3 s with 0 JS errors; v7_demo.mp4 with 0 JS errors.
- Evidence `<local media folder>/dualsense3d/v7/`: lightbar_web.jpg, triggers_web.jpg (incl. 18 / 23 / 28°),
  v7_demo.mp4 (15.5 s, 1024 × 640, 60 fps, canvas only). v6 kept as `assets/model/dualsense_blender_v6.glb`.
- Open: the bay side-wall notch is only partly closed (−33 void px per pose vs v6, not the full 77). To change the
  first stop, edit `TRIGGER_MAX_DEG` and rebuild. The bay is clean to 29°.

## 33. Speaker, microphone and lights (2026-12-12)

Features F23 (speaker / headphone jack / microphone) and F24 (lightbar / player LEDs / mute LED, battery on the LEDs).
Page `AudioLightsPage` (`ui/pages/audio_lights.py`, nav name "Audio"), logic without Qt in `diagnostics/audio.py` and
`diagnostics/lights.py`, live check `tools/check_audio_lights.py`, tests `tests/test_audio_lights.py` (66).

### 33.1 Output-report bytes (common block offsets; USB byte = offset + 1)
Source for everything marked **Sony**: `hid-playstation.c` (copyright Sony Interactive Entertainment), read in full
2026-12-12. It routes audio itself in `dualsense_output_worker` when the jack state changes. `OutputState` has new
optional fields; `None` = "leave as it is" (the flag isn't sent), so nothing is claimed unless a test needs it.

| Offset | Field (`OutputState`) | Value / flag | Status |
|---|---|---|---|
| 0 bit 5 (`0x20`) | speaker volume enable | `speaker_volume` → byte 5, 0–255. Sony uses `0x64` = 100 %, "accepted range [0x3D..0x64]". We use `0x50` | Sony |
| 0 bit 6 (`0x40`) | mic volume enable | `mic_volume` → byte 6, 0–`0x40` | Sony (flag, range); never sent by the app |
| 0 bit 7 (`0x80`) | audio control enable | `audio_path` → byte 7 bits 4–5 | Sony |
| 0 bit 4 (`0x10`) | headphone volume enable | `headphone_volume` → byte 4, 0–`0x7F` | 🔴 community only, **not in Sony's driver**; the builder supports it, the app never sends it (headphone loudness = digital level of the tone, 0.12) |
| 7 bits 4–5 | **output path** | 0 = L,R → headphones (speaker muted) · 1 = L,L → headphones · 2 = L,L → headphones, R → speaker · **3 = speaker only, playing the RIGHT channel** | Sony (table in the driver comment) |
| 1 bit 7 (`0x80`) + 37 bits 0–2 | speaker pre-amp | `speaker_preamp`; Sony sets `2` (+6 dB) when routing to the speaker | Sony |
| 1 bit 1 + 9 bit 4 (`0x10`) | **mic mute** (power-save control) | `mic_mute` True/False | Sony; **verified live, see 33.3** |
| 1 bit 0 + 8 | mute button LED | `mute_led` 0 off / 1 on / 2 pulse | Sony (0/1); pulse (2) 🟡 community |
| 1 bit 2 + 38 bit 1 + 41 + 44–46 | lightbar | existing; setup byte `0x02` releases the startup animation | Sony |
| 1 bit 4 + 43 | player LEDs, 5-bit mask | bit 0 = leftmost is an assumption (🔴, not checked by eye). Sony's "player 1" = `0b00100` | Sony (mask); order 🔴 |
| 38 bit 0 + 42 | player LED brightness | `player_brightness` | 🔴 community only. In the builder, **unused by the app** |

Rules that follow from this:
- **The speaker is mono and path 3 plays the right channel**, so every tone is written to both channels 1 and 2.
- **Audio and light reports never set HAPTICS_SELECT / COMPATIBLE_VIBRATION** (§28.3: HAPTICS_SELECT silences HD
  haptics). A test (`test_audio_never_sets_the_haptics_select_bit`) guards this.
- Sony's driver default for a fresh controller: lightbar `(0, 0, 128)`, player LED `0b00100`. Used as the restore value
  when the app hadn't set anything itself (the controller can't tell us what its lights were showing).

### 33.2 How the tests work
- **Audio device (macOS):** two entries with the same name "DualSense Wireless Controller": output 4 ch / 48 kHz (ch1/2
  speaker or headphones, ch3/4 haptics) and **input 2 ch / 48 kHz** (the microphone). Found by name; the sound is played
  on the 4-channel device with ch3/4 silent.
- **Speaker:** route (path 3, volume `0x50`, pre-amp 2) → soft two-note chime (660 / 990 Hz, 0.84 s, digital level
  0.30) → "Did you hear it?". **Headphones:** only offered when the input report says something is plugged in
  (`status[1]` bit 0, live, shown as a chip and a lit ring); path 0, left ear then right ear, level 0.12.
- **Microphone:** a live meter (RMS per 21 ms block, −66…−16 dBFS). First 0.8 s = room (noise floor), then "speak or
  tap". Verdict from the rise of the 95th-percentile block over the floor: ≥ 12 dB and ≥ −55 dBFS good, ≥ 6 dB faint,
  otherwise "heard nothing". **Exactly zero samples for the whole recording** = "no signal": the test stops after 1.4 s
  instead of asking anyone to talk, and says macOS may block the microphone (or the controller's mic is muted).
- **Automatic loopback (Check):** speaker plays a 1000 Hz tone for 1 s while the mic records ~1.6 s. The loudest
  0.5 s is analysed (Hann FFT): SNR = power within ±25 Hz of the tone ÷ the *median* noise power of 150 Hz–8 kHz; detected
  = SNR ≥ 12 dB and the strongest peak (parabolic interpolation) within ±25 Hz. Synthetic checks: pure sine 99 dB,
  sine in noise detected, white noise / silence / a 1500 Hz tone not detected. Runs in a worker thread, never longer than
  the tone + 2 s.
- **Mute button:** on a PC the button does nothing by itself; the host toggles the LED and the mic switch (as Sony's
  driver does). While the page is visible and idle, a press toggles `mute_led` + `mic_mute`. Leaving the page undoes it.
- **Lights:** lightbar R, G, B, white, then white at 12 / 35 / 100 % (brightness = RGB level); the five LEDs one by one
  then all; mute LED off / on / pulse; "Battery on the lights" (1–5 LEDs from the battery level, lightbar green / amber /
  red). Each asks "Did it …?". "Reset lights" = Sony's defaults.
- **Restore (always):** `AudioTester.finish/abort` → stop the sound, send speaker volume 0 + pre-amp 0 + path 0, then a
  report with all audio fields `None`. `LightSequence.restore` → what the app had set before, else Sony's defaults, then
  `None` for fields the app hadn't set (so later reports don't keep claiming the lights). Triggered by the end of a test,
  switching pages (`hideEvent`), unplug (`hub.disconnected`), and `AudioLightsPage.shutdown()`. As a last line of
  defence **`DualSense.reset_outputs` (called on close) now unroutes a speaker that was left on** (`device.py`).
- **Bluetooth:** speaker, headphone and mic tests say "need the USB cable for now … output report 0x32/0x34, which
  this app doesn't send yet" (§22: still to do). Lights and mute LED use the same output block and are expected to
  work over BT (not verified: no BT session).
- **Simulator:** accepts all LED/audio output; audio tests answer "Not available on a simulated controller."
  `SimDualSense.plug_headphones(plugged, mic=False)` plugs the jack; `mic_mute` shows in the simulated status byte.

### 33.3 Verified live (owner's DualSense CFI-ZCT1W, USB, macOS 27, 2026-12-12)
- **Lights, mute-switch and speaker routing: 38 output reports sent in one run, 0 errors**, and the controller is restored
  (lights default, speaker volume 0, mic unmuted). Lights read-back is impossible; nobody looked at the controller
  during the run, so **the colours, the LED order and the pulse were not seen by a human yet**.
- 🟢 **Mic mute is mirrored by the controller:** output `power_save_control` bit 4 → input `status[1]` bit 2
  (`mic_muted`) went `True`, and back to `False` when cleared (read back from the report 0.4 s later). So the status
  bit reflects the host-set mute (Sony's driver defines the bit but never reads it).
- 🟢 Headphone jack read live: empty (`headphones` False, `mic_plugged` False).
- 🟢 The 4-channel output accepted the chime with the routing set: no error. **Audibility and loudness were not judged
  by ear.**
- 🔴 **Microphone and loopback could not be measured from this session:** macOS delivers *silent zeros without any
  error* when the process has no microphone permission. A Swift probe
  (`AVCaptureDevice.authorizationStatus(for: .audio)`) returned **2 = denied** for the process chain that ran these
  tests, and **0 = not determined** for Terminal.app. Result: idle mic floor −99 dBFS, loopback SNR −99 dB, peak 0 Hz
  (reported as "no signal", never as a fault of the controller). The app path was driven on the real controller:
  microphone test ended after **1.6 s**, automatic check after **2.0 s**, both with the clear message, no hang, lights /
  speaker routing restored.
- **To finish the verification (needs a person, once):** open Terminal.app, `cd ~/side-projects/dualsense-health`,
  `uv run python tools/check_audio_lights.py`, click **Allow** on the macOS microphone prompt (Terminal is "not
  determined", so it will ask). The script then prints the detected frequency and SNR of the loopback.

### 33.4 Unverified / limits
- Speaker loudness at `0x50` + pre-amp 2 and the chime level (0.30): chosen conservatively, not heard.
- Loopback numbers (frequency, SNR, mic noise floor, whether the two mic channels are in phase): only synthetic so far.
- Headphone path 0 and the headphone volume byte (`0x10` flag): no headphones were plugged in; the volume byte is never
  sent by the app.
- Player LED order (bit 0 = leftmost) and the brightness byte 42 / flag2 bit 0 (unused).
- Whether the firmware does anything itself when the mute button is pressed (the app mirrors it from the host side).
- Restoring the lights to Sony's defaults when the app hadn't set anything: the true prior state can't be read.
- Packaging (Phase 5): the macOS `.app` needs `NSMicrophoneUsageDescription` in its Info.plist, otherwise macOS never
  shows the prompt and the mic stays silent. Windows: the audio devices are matched by the "DualSense"/"Wireless
  Controller" name (not tried on Windows); microphone privacy setting is Settings › Privacy › Microphone.
- The page isn't registered in `ui/main_window.py` yet; the lead should add `AudioLightsPage(hub)` (nav name "Audio")
  and call `page.shutdown()` before `hub.shutdown()` in `closeEvent`, so a test running while the window closes puts
  the lights and the speaker back.

## 34. Health recording: HealthRecorder + history database (Phase 4, 2026-12-12)
One recorder (`health/recorder.py`) is fed **every raw report** by whichever process holds the controller: the app
window (`ui/hub.py`) or the background tracker. It writes `history.sqlite` (`storage/history.py`, WAL, stdlib only)
once a minute, plus rare events and battery level changes. Nothing leaves the computer.

### 34.1 What one minute row holds
Reports and dropped reports (sequence gaps), presses per button, chatter (re-press < 15 ms), impossible presses
(< 5 ms), one-report stick spikes, the fraction of time the controller moved, per-stick rest median + IQR (only from
seconds when the stick was untouched), furthest reach per direction, trigger max, battery level and charging state.
Timing uses the controller's 3 MHz sensor clock, not wall time, so millisecond presses are exact even when the
reader is late. A clock jump of more than 5 s (reconnect) counts as one report, so time is never invented.

### 34.2 Phantom inputs (§7.2)
A press or stick push counts as **phantom** when the gyro says the controller lay perfectly still for 2 s before it
and 0.4 s after it. Measured on the owner's controller: lying on a desk ≤ 4 counts of gyro change per 0.2 s, held in
a hand ≥ 95, so the threshold is 12. Real presses always shake the controller. PS is excluded (pressing it on a
resting controller to wake the console is normal). A button held down for 2 min while nobody touches the controller
is reported once as **stuck**.

### 34.3 Battery runs (§18)
`health/battery.py`: a run is continuous time on battery (discharge) or on the cable (charge). Only level *changes*
are timed (a new level must hold 30 s; a step in the wrong direction is ignored; FULL is accepted at once), so partial
sessions still give exact 10 % steps. The app ↔ tracker hand-over continues the same run if the gap is < 20 s.
Estimates pool all clean one-level steps; confidence = none / low / medium / high / measured (a complete run).

### 34.4 Tests (`tests/test_recorder.py`, 23)
Phantom button/stick on a still controller, a real press (shaken), a press while already holding it, PS wake, picked
up within 0.4 s; chatter, impossible presses, d-pad not chatter, one-report spike vs a held push; stuck once, held
while playing not stuck; sequence wrap + drops, sensor-clock wrap, reconnect jump; minute flush; battery flicker,
wrong direction, FULL, unplug, error state, hand-over window, empty estimate; 20,000 fuzzed reports; hot-path cost.
Mutation check: raising the stillness threshold makes 4 of them fail. **Cost: ≈ 1.3 µs per report** (one core),
i.e. about 0.03 % of a core at 250 Hz.

## 35. Integration + polish pass (2026-12-12)
- **Navigation:** Help and Settings moved from the section names to round buttons top right (next to light/dark),
  which keeps the centred nav to the eight sections: Overview · Sticks · Buttons · Triggers · Haptics · Sound & light ·
  Touch & motion · History. `Ctrl+,` opens Settings. The window's minimum width follows the nav (≈ 1250 px).
- **Settings → Your data:** "Show" opens the data folder; "Delete history" wipes minutes/events/battery runs (with a
  confirmation) but keeps calibration snapshots so a calibration can still be restored.
- **Sticks → Fix → Restore an earlier calibration:** lists the controller's own calibration snapshots (taken on every
  connect and before each restore); writing one back is temporary, measured, then Keep / Undo like any calibration.
- **Haptics:** the HD-haptics chip and message now say the real reason (simulated, Bluetooth, or the audio device
  not showing up) instead of always "need USB".
- **Touchpad checks** show a hollow dot until done (a to-do, not a result).
- **Robustness found by stress tests:** two processes opening a brand-new history database at once failed with
  "database is locked" about 1 time in 4 (switching to WAL ignores the busy timeout) → retried in `HistoryStore`;
  history writes that fail (busy, disk full) queue and catch up instead of stopping recording; one corrupt JSON row
  no longer hides the rest; an exception in any background thread now fails the test suite.

## 36. In-app health notes + glass navigation (owner, 2026-12-12)
Owner: notifications must **stay inside the app**, must not become too much information, and the top bar should be
a **pill of transparent glass**; everything shown must read properly and not be noise.

**Health notes** (`health/notices.py` rules, `ui/notice.py` bar; Settings → *Health notes*, on by default):
- One flat see-through line under the navigation: `● Right stick drift is getting worse · 4 more   View  ×`. Never an OS
  notification, never a list. "View" opens History; History, View and × all count as seen.
- Only watch/bad findings over the last 30 days, never while the history is thin. Each finding notifies **once**;
  it returns only if it gets worse (watch → bad). Phantom/stuck/spike return only for new events, at most once a day.
  One or two stick spikes a month are normal and never notify.
- Headlines are short (≤ 56 characters): "Circle pressed itself 2 times", "Cross button is bouncing",
  "Battery now lasts 6.6 h, down from 8.0 h". The detail lives on the History screen.
- Checked 4 s after start, then every 30 minutes and 3 s after a controller connects, on a worker thread.
  Seen state: `notices.json` in the data folder.

**Navigation pill (flat):** the section names sit on a flat see-through pill: one even translucent tint, no sheen,
no edge, no shadow. The active section is the same flat tint a step stronger, gliding to the chosen name. Same 36 px
height as the round buttons beside it. ⛔ Owner, 2026-12-12: a first version with a top sheen, hairline edge and a
"raised" inner pill read as **3D and was rejected**: the whole app follows a **flat, minimal, future-PS5** language.
No gradients-as-lighting, bevels, sheens or drop shadows on controls.

**History screen, less noise:** problems first, worst on top, each with one detail line; everything fine collapses
into one muted line at the end ("Left stick: steady · Signal: clean"). The separate events list is gone: each
event finding says when it last happened ("Last: 10 Dec 21:09"); the exported report keeps every event.

**Simulator fix:** scripted presses now nudge the gyro like a real thumb, so screenshots/tests no longer record fake
phantom inputs (injected phantoms in the `phantom` scenario are unaffected).

Tests: `tests/test_notices.py` (9: thin/good → nothing, titles, spikes, notify-once/only-worse, once-a-day events,
one-line headline, corrupt state file, the bar in the real window incl. "seen" persisting across restarts and the
switch turning it off without marking anything seen).

### 36.1 Side light strips (lightbar) fix (owner, 2026-12-12: "the lights on the sides as well")
The DualSense "lightbar" is the **two light strips either side of the touchpad**, one RGB value for both. Our builder
sent the lightbar take-over (`valid_flag2` bit 1 + byte 41 = `LIGHT_OUT`) with **every** colour. In Sony's driver that
is sent **once per connection, in its own report** (`dualsense_reset_leds`), and it means "fade the light out", so
repeating it kept fading the strips while the player LEDs (no such setup) worked. Now `DualSense.send()` sends the
setup once before the first colour of a connection; colours carry only `valid_flag1` bit 2 + bytes 44–46. Sound &
light draws the strips where they are (curving down both sides of the touchpad), the player lights under it and the
mute light below. Live: 9 colour reports + restore, 0 errors; **owner to confirm by eye** that both strips change.

## 37. Sound: interface sounds + ambient music (owner, 2026-12-12)
Owner: "a little smooth abstract soundtrack, PS5-style sounds and background theme, so it really gives you the
feeling when you select a different option, enter the app etc."

**Original, synthesised in code** (`sound/synth.py`, numpy only): no samples and nothing taken from Sony; the
*style* is the airy, glassy, softly reverberant feel of a console UI. Sine partials, soft envelopes, filtered air and
a synthetic stereo room (decaying decorrelated noise, convolved by FFT).
| Sound | When | Character |
|---|---|---|
| `enter` | app opens | ~4 s bloom: air swells, a wide Dmaj9 opens, three high sparkles rise |
| `move` | a different section in the nav | a tiny glass tick (A6), short room |
| `select` | any pill / round button, "View" | two soft bells rising a fifth (E6 → B6) |
| `back` | dismissing a health note | the same falling (G6 → D6) |
| `notice` | a health note appears | gentle A5 → E6 chime |
| ambient | background | 64 s seamless loop: Dmaj9 → Bm11 → Gmaj9 → A6sus2 crossfading, faint shimmer + air |

The loop is seamless by construction: every frequency/LFO is snapped to whole cycles in 64 s, chord windows wrap,
the reverb is circular (measured: the jump at the seam is smaller than one ordinary sample step). Roots stay above
~90 Hz (no rumble on headphones). Peaks: UI 0.10–0.30, music 0.12 (full scale = 1).

**Mixer** (`sound/mixer.py`): one sounddevice stream on the **system output, never the DualSense** (if the controller
is the default output, the next real output is used). Music gain eases (1.6 s) instead of cutting: it fades in under
the intro, **fades out when the window isn't in front**, and is **ducked during speaker / headphone / mic tests**
(Sound & light). Rapid nav moves restart the tick instead of piling up; at most 8 voices. Any audio failure disables
sound silently. Rendering takes ~2 s on a background thread at start; anything asked for earlier is skipped.
Settings: **Sounds** and **Music** switches (both on). `DSH_SILENT=1` (tests, simulator driver, screenshots) = no-op.
Previews: `uv run python tools/render_sounds.py` → WAVs incl. a 30 s "using the app" demo.
Tests: `tests/test_sound.py` (13): levels, no clicks, no DC, seamless loop, no rumble/hiss, determinism, fades not
cuts, ducking, switches, voice limits, the silent switch, never the controller.

### 37.1 Quiet by design (owner, 2026-12-12: "not loud … we don't want to scare people when they enter or touch through it")
Levels (dBFS, 0 = full scale; the computer's volume scales everything further):
| | before | now |
|---|---|---|
| move (tick) | -20 | **-30**, rounder attack (4 ms), no noise click on top |
| select / back | -16 / -19 | **-26 / -28**, softer bells, darker |
| notice | -18 | **-26** |
| enter (bloom) | -11 peak | **-20** peak, reaches half its level only after ~1.1 s; sparkles quieter and softer |
| music | -21 peak, -33 RMS | **-26 peak, -39 RMS**; the first fade-in after opening takes **8 s** |
Every sound is in the music's key (D major: A, E→B, G→D, A→E) and shares its room, so they blend into the
background instead of cutting through it. Switching sounds off fades anything playing (150 ms) instead of cutting.
Off switches: Settings → Sounds / Music, and **Ctrl+M** turns all sound off or on. Tests enforce the ceilings
(`test_nothing_is_loud`, `test_music_sits_underneath`).

## 38. Design language from the sounds (owner, 2026-12-12) ⛔ applies to every screen
Owner: "these sounds encapsulate the feeling and the minimum aesthetic of what we want the UI design to feel like …
also ensure that UX is being followed properly." Each quality of the sounds has a visual rule:

| The sounds are… | so the UI is… | where |
|---|---|---|
| soft attack (no clicks) | nothing snaps: every state change eases (OutCubic), presses sink to 0.97, hovers fade 320 ms | `design.EASE`, `Pill`, `RoundButton` |
| a long gentle tail (reverb) | a press leaves an **afterglow** that decays over 700 ms (`_Echo`), like the sound's tail | `design._Echo`, `theme.ECHO` |
| in one key (D major) | **one colour family**: greys cooled toward the blue accent; good/watch/bad softened to the same gentle intensity, per theme | `theme.PALETTES` |
| quiet, sitting under the music | calm chrome, content in focus: one solid primary per screen, no saturated blocks, raw numbers only while a test needs them | pages |
| the opening bloom | the app **opens like the sound**: the space fades up over ~2 s, then brand → nav → corner buttons → page → actions arrive ~110 ms apart | `MainWindow._bloom`, `AmbientStage.presence` |
| airy, flat (no 3D) | flat surfaces only: no sheen, bevel or drop shadow; menus and drop-downs are frameless, rounded, shadowless | `common.flat_menu`, `flat_combo` |

**UX rules that go with it:**
- **Contrast:** all text ≥ 4.5:1 (TEXT, MUTED, SUBTLE); FAINT is decoration only, never text. Inactive nav names
  use SUBTLE.
- **Keyboard:** Tab reaches every control, Enter/Space activates pills and switches, arrows move the nav. Focus is
  shown flat (the outline turns accent) **only when it came from the keyboard**, so mouse use stays calm. Esc puts
  the health note away; Ctrl+1…9 sections, Ctrl+, Settings, Ctrl+M all sound.
- **Targets:** pills, round buttons and the nav are 40 px tall; a whole Settings row toggles its switch; the note's
  View/× are 56/40 px wide.
- Reduced motion: no bloom, no stagger, still background.

## 39. Internal health check + knock detection (owner, 2026-12-12)
Owner: "is there a way to confirm the internals are all okay … people throw or punch the controller … response time,
inputs, the capability of memorising calibration … could go onto history … stress test it."

The DualSense has **no self-test command**, so the check exercises and times its electronics from outside
(`diagnostics/internals.py` = pure analysis, `ui/internal_check.py` = runner, Overview → **Check internals**, ~4 s):
| Check | How | Owner's controller (USB) |
|---|---|---|
| Report timing | the controller's 3 MHz clock in every report; sequence gaps | every 4.05 ms ± 0.11, 0 % lost |
| Command response | toggle mic-mute, time until the status byte echoes it (24×); a full round trip through its processor, no moving part | median 11.3–11.8 ms, 24/24 |
| Calibration memory | read twice (equal), write same values back to **RAM**, +1 nudge must read back, restore | clean |
| Permanent memory | NVS lock state; values at connect vs last connection (and not changed by us) | locked, unchanged |
| Motion sensor | at rest: |g| ≈ 1, gyro offset/noise, frozen or pinned axes; moving → "retest", never a verdict | 1.04 g, 0.03 °/s, 0.06 °/s noise |
| Inputs at rest | stick spread, triggers back to 0, no button held | steady |
| Identity | firmware read twice, factory motion calibration plausible | 1.16.002A, OK |
**Flash is never written** by the check (only RAM, then restored), so running it can't wear anything. The mic is left
exactly as it was. Every result is stored as a history event (`internal_check`); History flags a slowing command
response (> 1.5× and ≥ 5 ms vs the first check) even while each single check still passes.

**Knocks** (`health/recorder.py`): the accelerometer passing 3.5 g logs an `impact` (peak, `pinned` at the ~4 g sensor
limit, `fell` = ≥ 0.16 s of free fall just before). Bounces within 2 s are the same knock; vigorous play/shaking
(≤ ~3 g) and a quick set-down are not knocks. Cost: a 3-byte test per report. History compares the **3 days before
and after** the latest knock: stick rest offset (+1.5 points), phantom inputs (+2), internal-check verdict →
"After the knock on 8 Dec, the right stick rests further off centre (2.4% → 4.7%)" (bad) + a health note; otherwise
"1 hard knock (1 drop)" (watch) with "Nothing changed after it so far".

**Stress (live, 2026-12-12):** 20 checks back to back: 20/20 all healthy, response medians 11.25–11.69 ms (spread
0.13 ms), 480 RAM calibration writes all restored, saved calibration unchanged afterwards. Tests:
`tests/test_internals.py` (14: owner's numbers, lost reports, uneven timing USB vs BT, slow/silent processor,
memory faults, lost saved calibration, fallen-sensor gravity, frozen axis, moved-during-check, inputs, factory data,
knock → drift story, knock with no change, slowing checks in history, runner on the simulator incl. a memory that
drops writes and an unplug mid-check) + 4 knock tests in `tests/test_recorder.py`.
**Not possible from outside:** battery cell internals beyond level/charging, the haptic motors' coils (covered by
Haptics → Check actuators), flash wear level. Bluetooth: the write test needs USB (reads only).

### 39.1 UX audit fixes (docs/ux-audit-2026-12-12.md)
P1 all fixed: calibration/range/fine-tune pause when the page is hidden and re-measure on return; drift/range checks
stop when you leave; two flows can't overlap; Undo clears the undone result and says when the controller is back; a
"No controller found" veil on live pages (Help/History/Settings stay usable; top-left says "Not connected"); the health
note has its own 46 px row; Help rows and the note are keyboard-operable. Also: confirm dialogs default to **No**
(Delete history, Keep permanently); the note's × and "·" at readable contrast. Remaining P2/P3: see the audit file.

## 40. Every window size (owner, 2026-12-12: "small screen resolution or a 4K one")
- **Density by width** (`MainWindow.apply_density`): the roomiest chrome whose top row fits is chosen live while
  resizing: 0 = roomy (44 px margins, full nav), 1 = tighter, 2 = narrow ("Sound", "Motion" in the nav, 20 px
  margins). Short windows (< 720 px) also trim the vertical margins and the note row. **Minimum window 930 × 600**
  (was 1324 × 700, too big for a 1366 × 768 laptop at 125 %).
- **Bottom row:** the hint shrinks (180–360 px, wraps); the actions always get their pills' full width.
- **Pages never squash or clip:** each page sits in a frameless scroll area that only scrolls when the window is too
  short, with a soft fade at the bottom edge when there's more below. Measured: at 930 × 600 Triggers (+49 px) and
  Settings scroll; at 1280 × 720 only Settings; from 1440 × 900 nothing.
- **Heroes scale:** stick dials (230–560 px) and trigger outlines (110–320 px) grow with the window and stay a pair
  (column max widths); History charts grow up to 1.8× their base height.
- **4K at 100 % OS scaling** (3840 logical px): `auto_scale_factor` restarts the app once with `QT_SCALE_FACTOR` 1.5
  (2.0 for 5K-class) before any window shows, so it looks like the 1440p layout. Screens the OS already scales, and
  2560 × 1440, stay at 1. `DSH_NO_AUTOSCALE=1` turns it off. The window opens at ~¾ of the screen (max 1600 × 1000).
- **Checks:** `tools/size_sweep.py` renders all 10 pages at 8 sizes (1000×600 … 3840×2160) and fails on overlapping
  chrome, clipped labels, squeezed or off-page buttons: **0 problems**. `tests/test_sizes.py` (7) runs it at 4 sizes and
  tests density switching, dial growth and the scale factor.

## 41. DualHealth: brand, opening titles, controller registration (owner, 2026-12-12)
- **Name:** the app is shown as **DualHealth** (window title, wordmark, intro). Internal names (package
  `dualsense_health`, data folder `DualSenseHealth`, settings keys) are unchanged so existing data stays put.
- **Brand mark** (`ui/brand.py`): the owner-supplied DualSense outline icon (SVG Repo, `ui/assets/brand/`; licence to
  confirm, CREDITS.md) tinted to the theme + "**Dual**Health" (medium + light), replacing the "DUALSENSE" text.
- **Opening titles** (`ui/intro.py`, ~6 s, any key/click skips): a light point blooms → the outline settles in (fade +
  6 % scale) → "DualHealth" fades up while its letter spacing gathers in → "developed by M" → everything fades and the
  app blooms in underneath. Original, in the spirit of a console boot (nothing taken from Sony). Off with reduced
  motion, or Settings → Intro. Music: `synth.intro()` (~6.5 s, retimed to the plain intro in §43): air + low D drone
  swell, a rising D5–F♯5–A5–E6 motif with the outline, a Dmaj9 bloom under the name, sparkles with the credit; same key
  and room as the ambient loop. Peak −21 dBFS. Skipping fades it out (0.55 s).
- **Register your controller** (`ui/register.py`, `storage/registry.py`, §23): on the first connection of a controller
  (after the intro), an optional sheet: model number (quick picks CFI-ZCT1W / CFI-ZCT2W, or typed; pre-filled from
  firmware `hw_info 0x514` → CFI-ZCT1W; unknown codes kept as typed), name, purchase month (03/2025, 3/25, March 2025
  …; 2020–now). Skip is remembered; Settings → Your controller → Edit reopens it. The name replaces the transport in
  the top-left line (elided, full text in its tooltip). Stored in `controllers.json` (local).
- Tests: `tests/test_brand_intro_register.py` (18). Previews: `<local media folder>/dsh-intro/`, `dsh-register/`.

## 42. Checkup: one guided minute, one grade (owner, 2026-12-12)
Overview → **Checkup** (primary; "Internals only" stays as the 4 s check). Six steps, each starts and ends by itself,
one instruction at a time, progress dots, a live "what's left" line (e.g. "3 left: Mute, L3, D-pad left"):
| # | Step | Hands | Uses | Items |
|---|---|---|---|---|
| 1 | Internals | off | `InternalCheckRunner` (§39); its 3 s of rest data also gives drift | Internals, Left/Right stick drift |
| 2 | Vibration | off | rumble L then R, measured by the accelerometer (`analyse_actuator`) | Left/Right vibration motor |
| 3 | Trigger motors | off | the 9-zone arm sweep (`analyse_motor`) | L2/R2 trigger motor |
| 4 | Sticks | on | circle both; ends at 95 % coverage (15 s max) | Left/Right stick range |
| 5 | Buttons | on | all 18 (PS excluded: it may open overlays on PCs); 35 s max | Buttons |
| 6 | Triggers | on | full press + release (`analyse_trigger`); 12 s max | L2/R2 range |
**Grade** (`diagnostics/checkup.py`): good 100 / watch 60 / bad 0, weighted (internals ×2, drift and buttons ×1.5);
A ≥ 95, B ≥ 85, C ≥ 70, D ≥ 50, F; **any bad item caps the grade at C**; skipped or unjudgeable items are "not
checked" and don't count. Result: the grade, a one-line headline, problems first with "Open <page>" straight to the
fix, everything fine on one quiet line. Saved to History (event `checkup`): History shows the latest grade and
flags a drop. Skip (hands-on steps), Stop and Esc-free unplug all end cleanly; outputs (rumble, triggers) are always
restored, the mic is left as it was. Live (owner's controller, hands-off part ×3): grade A, ~6.5 s, outputs restored.
Tests: `tests/test_checkup.py` (8): grades, fix links, buttons item, healthy → A/B, dead actuator caps and links to
Haptics, skipping, Stop + unplug, History grade/drop. Tool: `tools/checkup_live.py [--hands-off] [runs]`.

## 43. Visual walkthrough + code audit (owner, 2026-12-12: "the intro … I want it simple, no glow / white dot")
**Walkthrough tool** `tools/walkthrough.py [out] [scene…]`: plays the real app on the simulator and films each
animation as a contact sheet of timed frames (intro dark/light, opening bloom, page change, nav glide, registration,
health note, offline veil, Checkup, theme). Temp data folder, silent. Before/after: `<local media folder>/dsh-walk/`.
**Visual fixes**
- ⛔ **Intro is plain** (owner's call): no light point, no halo, no scale or letter-spacing motion; only fades, one
  scene at a time: outline 0.3 s → name 1.3 s → credit 2.5 s → titles out 4.2 s → the empty field lifts 4.8 s → done
  5.6 s. Its clock starts with the first note of the music (rendered on the fly ~0.2 s late; waits ≤ 0.8 s, never if
  silent), so the notes land on the pictures.
- Nav: a name lights by how much of the gliding pill covers it (it used to light at the destination before the pill
  arrived). Pages: the new page no longer flashes at full opacity for a frame; a second change mid-transition lands
  the first cleanly. Hints/actions fade in with their page. Registration sheet fades out (was a cut).
- Offline veil: waits 0.9 s after a drop (a quick reconnect never flashes "No controller found"); its Help pill fades
  with it instead of popping in first.
- Reduced motion: nothing slides or glides (pill and page rise off); fades stay.
**Audit fixes** (two read-only reviews, every finding reproduced, then fixed; `tests/test_audit_traps.py`, 17)
- Data files: `storage/jsonfile.py`: atomic writes for settings, controllers, calibration snapshots and log; a file
  that isn't a JSON object is moved aside as `*.corrupt-<time>` (never silently overwritten); wrong shapes inside are
  skipped. Before: `calibration_values.json` = `[]` stopped the app connecting at all.
- Hub: a failed connect closes the handle it opened (was leaking one per retry); the calibration snapshot can't stop a
  connection; a listener exception no longer kills the reader (looked like an unplug); a repeated error is said once.
  Recording buffer capped (~2 min at 1 kHz).
- Internal check: the LX+1 nudge is restored in `finally`, and only attempted with NVS `LOCKED`. Permanent save
  re-locks NVS if it fails half-way. Checkup Stop mid-echo restores the mic.
- Calibration: Keep/Undo hidden after an unplug (Keep would have saved the controller's own calibration); device
  re-checked after the Yes/No dialog; Again disabled during the Keep verification; the verification finishes exactly
  once (a late reconnect used to start a second one); a log write error never skips it; Undo connects once.
- Tracker lock stores pid + start time: a reused pid after a crash no longer stops background tracking forever.
- Registration sheet isn't reset by a reconnect while open.
**Performance** (offscreen, simulator, 1440×900; whole process incl. ~5 % simulator)
- Ambient stage: draws a frame only on its clock (≤ 30 fps) into a cached pixmap; the 60 Hz repaints caused by
  see-through widgets above it just copy it. Haze layer at ¼ size, refreshed 5×/s. Idle wake-ups 1/s when minimised.
  CPU per page before → after: Overview 48 → ~22 %, Buttons 71 → ~16 %, Touch & motion 61 → ~17 %, Sticks 52 → ~15 %.
- Button glyph repaints only when something drawn changed (was 60×/s); Haptics view and the orbit have no timer at
  rest / while hidden.
- Ambient music cached on disk (`<data>/cache/ambient-<hash>.npy`, 25 MB, keyed by synth.py's source): later launches
  0.05 s and ~60 MB instead of 2.7 s and ~720 MB peak.
- History page skips its 30 s re-analysis when the database hasn't changed; the start-up and on-connect health-note
  checks coalesce into one analysis.
**Open (needs hardware or a decision)**: what the firmware does if the app quits between `calib_*_begin` and `_end`
(a restart clears it); history roll-up of minute rows older than ~90 days (a year of 24/7 tracking ≈ 200 MB, "All"
analysis ~5 s, off the UI thread); one owner for `begin_recording`.

## 44. Background mode: minimised = nearly free (owner, 2026-12-12: "once minimised … it will be very light")
`ui/activity.py` gives one app-wide answer: **FRONT** (visible, app active), **BEHIND** (visible, another app in
front), **AWAY** (minimised, hidden, or fully covered: macOS reports an occluded window as not exposed). Changes settle
for 250 ms before anything reacts. Everything that animates or polls follows it:
| | FRONT | BEHIND | AWAY |
|---|---|---|---|
| Ambient stage | 30 fps | 8 fps | stopped |
| Hub → UI (`state`) | 60 Hz | 30 Hz | 4 Hz (60 Hz while a measurement records) |
| Orbit (Overview) | 30 fps | 30 fps | stopped |
| Music | on | fades out | fades out; the audio stream stops once silent (restarts on the next sound) |
| Intro | plays | plays | ends at once |
Page timers (Buttons counts 5 Hz, Settings tracker line 0.5 Hz) run only while their page is shown. Reading every
report and the health recorder are untouched in every level (own thread), so history, knocks and phantom inputs are
still caught; reconnect retries are timed (0.5 s), not counted in ticks. **3D view (integration):** it already pauses
on minimise/hide; when wiring it in, also `view.set_paused(level == AWAY)` and keep the ambient still while it shows.
Measured (`tools/background_bench.py`, owner's controller on USB, offscreen, whole process, % of one core):
front ~20 %, behind ~14 %, **away ~3 %** (offscreen still paints a few times a second; a real minimised or covered
window doesn't, so less). Background tracker alone (app closed, `--tracker`): **1.5 %, 31 MB**.
Tests: `tests/test_background.py` (7).

## 45. Will games see it? Connectivity check, game scanner, translator research (owner, 2026-12-12)
**Help ▸ "Will games see it?"** (`ui/pages/games_check.py`), two plain checks:
- **Check this computer** (`diagnostics/system_detect.py`, a separate process, i.e. checked the way a game would, so
  nothing of ours can make it look better): **USB** (does the system see a DualSense on USB: a charge-only cable
  stops here; macOS `ioreg`, Linux sysfs) → **input device** (hidapi) → **games via SDL** (SDL 2.32: recognised as
  a PS5 controller, touchpad, motion; most PC games, Steam, emulators) → **native layer** (macOS GameController; on
  Windows XInput, which never shows a DualSense by itself, explained as normal + what to do). Then 12 s "press any
  button": each layer reports the presses it sees. Every failing line carries one tip (another cable, a port on the
  computer not a hub, restart the controller, re-pair, close DS4Windows/HidHide/reWASD). SDL opened with "look,
  don't touch" hints (no rumble-mode switch, no player-light change); our output state is re-sent afterwards.
- **Check a game…** (`diagnostics/game_support.py`, read-only): pick a game folder/.exe/.app. Evidence from the files:
  PE imports (XInput, DirectInput, GameInput), bundled SDL2/SDL3 + its real version (Windows version resource / Mac
  framework Info.plist), libScePad, steam_api + ISteamInput, Mac GameController links (`otool -L`), the game naming
  the DualSense. Verdict: **works as-is** (ScePad, SDL ≥ 2.0.14 / SDL3, GameController, GameInput v2+) · **works
  through Steam** · **Xbox controllers only** (needs Steam Input/DSX) · **buttons may be mixed up** (DirectInput,
  SDL < 2.0.14) · **no controller support found**. SDL's own strings never count as the game's. Limits stated in the
  UI: runtime-loaded input can't be seen; it's a prediction with the evidence listed. Caps: 400 files, depth 5,
  256 MB searched per file in place (mmap).
- ⛔ **Fix found on the way: we were hiding the controller from games.** hidapi opens devices EXCLUSIVELY on macOS
  by default, so while DualHealth or the background tracker ran, SDL-based games saw **no controller**.
  `device.share_with_games()` (hidapi's `hid_darwin_set_open_exclusive(0)`, called before every open, app and
  tracker) fixes it. Measured (`tools/games_stress.py`, owner's controller): 25/25 checker runs saw it on every layer
  while we kept reading at 250 reports/s (longest gap 6 ms); with the old exclusive open SDL saw nothing.
- Tests: `tests/test_games_check.py` (31): every verdict on synthetic Windows programs (`tests/pe_builder.py` writes
  real PE32+ files with chosen imports), real Mac programs built with clang, the real SDL2 framework; garbage/empty/
  truncated/unreadable files, 3000-file folders (capped, < 10 s), symlink loops, 40-deep trees, a 1 GB file; ioreg
  parsing; the UI lines and presses. Real Windows SDL2.dll 2.32.10 → works as-is; 2.0.10 → buttons may be mixed up.
**Translator ("our own DSX"): researched, not built.** Verdict:
- **Windows: don't build it.** A game that only speaks XInput needs a *virtual Xbox pad*, i.e. a kernel driver.
  ViGEmBus (what DS4Windows uses) was retired and archived 2023-11-02 with no maintained successor found; shipping our
  own driver needs an EV certificate + Microsoft attestation signing and ongoing maintenance; anti-cheat stance on
  virtual pads/proxy DLLs is unpublished and varies per game (kernel anti-cheats may reject unknown drivers). x360ce's
  per-game proxy `xinput1_x.dll` avoids a driver but is exactly what anti-cheat flags. Steam Input already does this
  well and is free: point people to it (the scanner does). Sources: nefarius ViGEm end-of-life notice; Microsoft
  driver code-signing requirements (MS Learn, 2026-08); GameInput README + DualSense helper; SDL2 WhatsNew.
- **macOS: not needed.** Mac games use GameController.framework, which supports the DualSense natively (since 11.3).
  A virtual pad would need Apple-granted HID virtual-device/DriverKit entitlements.
- **Why some games "just work"** (bought or otherwise): they ship SDL ≥ 2.0.14 / SDL3, GameInput, Sony's libScePad,
  or Steam Input support — it's in the game's own files, which is exactly what the scanner reads.

## 46. Volume, centre return, more traps; plans for Windows, the Xbox translator, PS3/PS4 (owner, 2026-12-12)
- **Volume** (Settings ▸ Volume): Sounds and Music sliders, 0–100 %, **50 % default = the designed level**
  (gain = 2 × volume, so 100 % is +6 dB). Music glides to the new level; Sounds plays a tick on release; one settings
  write per drag (300 ms debounce). Keys `sound_volume`, `music_volume`.
- **Centre return** (`diagnostics/sticks.analyse_returns`, `tools/centre_return.py`): flick a stick to the edge and
  let go several times; each landing is measured. Same spot every time = a steady offset (recalibrate); different
  spots = a worn/slack centring spring (calibration can only aim at the average; deadzone or part replacement).
  Owner's controller, 2026-12-12 19:2x, hands off: left 0.4 % (fine); **right resting at 126/124 (~3 %)** although
  it verified at 128/128 right after "Keep permanently" (18:51), so the save held and the stick lands differently
  after being moved: run `tools/centre_return.py right` to confirm wear vs offset. Not in the UI yet.
- **Game scanner**: realistic layouts added: Steam library folders (`steamapps/common/…`, `steam_appid.txt`,
  `steam_api64.dll` → "Steam Input is the easy route"), Unity Input System (`Unity.InputSystem.dll` → works as-is),
  old Unity input (UnityPlayer + XInput → Xbox only), Rewired (→ works as-is), Unreal's `Binaries/Win64` depth.
- **Traps**: `tests/test_today_traps.py` (18): those layouts; shared access on macOS (flag really 0) and BOTH openers
  (app + tracker) going through `share_with_games`; volume default/scaling/clamp/one-write-per-drag; centre return
  (steady offset, scattered spring, healthy, too few flicks, held at the edge).

### ⛔ Windows phase: to do (can't be done on the Mac: no Windows, no games installed)
1. **Bluetooth on Windows and Mac**: every page, the Checkup, background tracking, the shared-access behaviour (the
   macOS fix is a no-op on Windows; check whether Windows HID opens block SDL games there too).
   Calibration writes need USB (firmware rule), so on Bluetooth they stay disabled with a clear message.
2. **Will games see it? on Windows**: the XInput line (should read "not visible (normal)" with no translator, and
   "a controller is there" with Steam Input/DSX running); USB layer via Windows PnP (currently skipped on Windows);
   run the checker with DS4Windows/HidHide/Steam each on and off.
3. **Check a game… on real games**: a Steam library with at least one each of: SDL game, XInput-only game, Unity
   Input System game, Unreal game, a PlayStation Studios port (libScePad), a GameInput game. Compare each verdict with
   what actually happens when playing; fix the rules where they're wrong. Keep a small table of results in the notes.
4. **Xbox translator (below)**, prototype and anti-cheat warning.
5. Packaging (PyInstaller): the checker runs as `python -m …` today; in a frozen app it needs its own entry point.
6. Re-run `tools/background_bench.py` on Windows (and with the 3D view in).

### Xbox-only games: the translator, corrected
Earlier I said "don't build it": that was about *shipping our own driver*. For a local, personal project it's very
doable: **ViGEmBus is retired but still installs and works** on Windows 10/11 (signed; it's what DS4Windows uses
today), and the Python package `vgamepad` drives it. Plan: read the DualSense as now → map to a virtual Xbox 360
pad (buttons, sticks, triggers, rumble back to the DualSense's motors) → optionally hide the real DualSense from games
with **HidHide** (still maintained) so games don't see two controllers. ~1 day to prototype. Rules: off by default,
one switch; never for games with kernel anti-cheat (Valorant/Vanguard, many online shooters): risk of a block or a
ban; Steam Input is still the zero-risk route for Steam games. On macOS it isn't needed (Mac games use Apple's
controller layer, which knows the DualSense).

### Other controllers (future)
| Controller | Effort | Notes |
|---|---|---|
| **PS4 DualShock 4** (CUH-ZCT1 0x05C4, CUH-ZCT2 0x09CC, wireless adapter 0x0BA0) | **small–medium** | Same family: USB report 0x01 / BT 0x11 (+CRC32), calibration feature report, output 0x05/0x11 for rumble + lightbar. Everything but adaptive triggers/haptics/mic; **stick calibration writes are not a known public API** → drift diagnosis + deadzone advice, no on-device fix. Best next step. |
| **PS3 DualShock 3** (0x0268) | medium | USB needs a "start sending" feature report (0xF4); pressure-sensitive buttons; Bluetooth pairing is awkward (needs the host address written over USB; on Windows the DsHidMini driver). **Owner: cable-only is fine.** |
| Bootleg / clone pads | varies | Often reuse Sony IDs with quirks (we already handle clones without calibration memory). Detect by firmware/feature replies; read-only support. |
| Xbox (XInput / GameController) | small for reading | Read via SDL (already a dependency) on both systems; no calibration API. |
- **Centre from flicks** (Sticks ▸ Fix ▸ "Centre from flicks · stick wanders after use";
  `ui/pages/landing_centre.py`; `tools/landing_live.py` runs it headless on the real controller, `--keep` saves +
  verifies). The user flicks each stick and lets go: 8 per stick, then up to two check rounds of 6. **Every landing
  is pooled**: each one is translated to what it would have read under the original values (output falls by
  Δcentre × 127.5 / span), and the centre is aimed at that long-run average. First version re-corrected from each
  4-flick round and chased the noise (owner's RY 126 → 130 overshoot); pooling fixed it. A check round that runs
  out (90 s) keeps what earlier rounds established; with no complete first round, nothing changes. Same Keep/Undo
  ending as the other calibrations. Owner's controller 19:51: right stick average landing 126.4/126.1 → 128.0/128.0
  (left already 128); independent 30 s flick check afterwards: X 128.0, Y −1 ± 1 counts except one outlier.
  `analyse_returns` now ignores the single most extreme landing once there are ≥ 6 (a flick not fully let go).
- ⛔ **Owner's note on instructions (2026-12-12): fingers aren't precise.** "Pull it down" may land diagonal or short
  of the edge. Design every hands-on step to tolerate that: count a push once past ~60 % in ANY direction, judge the
  result on what was measured (not on the asked direction), and say so in the instruction ("doesn't have to be
  exact"). The flick calibration and centre-return test already work this way; check the other wizards in the
  Windows phase. Owner's controller saved permanently 19:54 (right centre RX 2013→1994, RY 2115→2085); survived a
  restart; rests 128/128 left, 129/128 right; app internal check: all healthy, "calibration unchanged" (logged as
  the app's own change).

## 47. First Bluetooth test on the Mac (owner's controller, 2026-12-12 20:00–20:20)
- **"Connected but no input"**: after the first Bluetooth connection macOS listed the controller as connected and it
  answered feature reports (firmware, factory data), but sent no input reports to anyone (our app, SDL, even Apple's
  GameController reported battery 0 %). A PS-button restart + reconnect fixed it. → To do: the connection check
  should detect "answers but no reports for 3 s" and say exactly that (restart with PS 10 s, reconnect).
- ⛔ **Bug fixed: over Bluetooth the app froze after its first update.** The common section's report counter stays at
  1 over Bluetooth; the hub only refreshes when the counter changes. The real counter is the high nibble of the BT
  header byte (4 bits): `input_report.raw_seq`/`seq_modulo`; parse sets `seq` from it; reader, recorder and the
  internal check count gaps modulo 16 over Bluetooth (the internal check showed "−19400 % lost"). UI now 60 updates/s.
- Internal check is transport-aware: response good ≤ 45 ms over Bluetooth (owner's: 29–35 ms; USB 11 ms);
  calibration memory over Bluetooth = "needs the USB cable" (info), not "unreadable (clone?)".
- **Works over Bluetooth** (measured): report timing 15 ms (~67 Hz on this Mac), 0 % lost; motion sensor; Checkup
  hands-off grade A (both vibration motors; both adaptive-trigger motors 9/9 positions); lights: light bar colours and
  brightness, player LEDs, mute LED, mute switch; outputs restored. All four calibrations say "Plug in the USB cable".
- **Not over Bluetooth yet**: speaker/headphone/mic audio and HD haptics (audio travels in output report 0x32/0x34,
  not implemented) → Windows/Bluetooth phase. Calibration writes: USB only by firmware design.
- Fixture `tests/fixtures/bt_idle.bin` (60 real BT input reports, no identifiers); traps in test_today_traps.py.
- ⛔ **Correction: calibration DOES work over Bluetooth.** "USB only" was an assumption (Sony's tools use the cable).
  Bluetooth feature reports sent to the controller need a CRC32 in their last 4 bytes (seed 0x53, SET_REPORT|FEATURE);
  without it the controller ignores them and replies with zeros, which is what we'd seen. `DualSense._set_feature`
  adds it. Verified on the owner's controller over Bluetooth: read calibration, temporary write, nudge + restore, NVS
  query; the internal check's memory test now runs over Bluetooth too. App: Quick fine-tune, Centre from flicks and
  Restore an earlier calibration work over Bluetooth. Still cable-only: **Keep permanently** (a choice: a radio
  dropout mid-save is the one way to half-write the permanent memory), the corner wizard and range calibration
  (report 0x82, not yet tested over Bluetooth). Traps: CRC on the wire, temporary write OK / save refused over BT,
  fine-tune finishing over BT in the app.
- **Help ▸ "USB or Bluetooth?"** (`ui/pages/connection_compare.py`): live line ("Now: Bluetooth · 63 updates a
  second") + what works on each. For sharing the app (owner's brother).
- Games over Bluetooth: checker all good (SDL recognises it as a PS5 controller; Mac GameController), and SDL reads
  live motion data over Bluetooth.
- **Bluetooth audio / HD haptics on the Mac**: possible in principle, nothing in macOS blocks it: it's the app sending
  the controller's own Bluetooth audio reports (0x32 haptics, 0x34-ish audio with its own encoding). Only partly
  documented by reverse-engineering projects; a project of its own (research → prototype on the haptics report first,
  which is simpler than audio).
- **Bluetooth vs cable, same controller, hands off (20:29 BT / 20:32 USB, `tools/transport_compare.py`)**: left stick
  128.06/129.00 over Bluetooth vs 128.09/129.00 over USB: the same reading, so a calibration computed over Bluetooth
  equals one computed over the cable (BT is slower: 67 vs 253 reports/s, so it just takes longer to collect).
  The right stick read differently (130/126 → 129/131) because it was touched while plugging in: its own ±2-count
  play, not the connection. Flick test right after (13 flicks): X lands 128–129, Y 126–130, average ~128.6/128.3
  → centred on average, "healthy spring". The 20:25 watchdog "drifting again" came from ONE resting moment
  (130/126); `rest_watch.py` now needs ≥ 3 rests per stick before judging.

## 49. HD haptics over Bluetooth (prototype, 2026-12-12)
Research (sources read: SAxense, chiaki-ng PR #924 `dualsensebt.c`, DS5Dongle `audio.cpp`, nondebug descriptor dump,
Linux hid-playstation, SDL): over Bluetooth the haptic samples ride in output report **0x32 (142 B)**:
`[0x32][seq<<4][0x91 0x04 0x66 48 48 counter][0xD2 0x40][128 B int8 L,R @ 3 kHz][CRC32 LE]`, CRC = crc32 over
0xA2 + report (seed 0xEADA2D49). One report = 64 stereo frames = 21.333 ms, paced on an absolute clock, missed slots
skipped (never burst). Never over USB. The state report must not set HAPTICS_SELECT while streaming (we only set it
for classic rumble). Speaker audio over BT = reports 0x36/0x39 with Opus 48 kHz, 200-byte CBR frames (next step,
needs an Opus encoder). `haptics/bt.py` (build_report, to_blocks with anti-alias low-pass, BtHapticsPlayer),
`tools/bt_haptics_demo.py`, `tests/test_bt_haptics.py` (6: layout + CRC, sample format, no aliasing, steady pacing,
skip-not-burst after a stall, ends on silence). Carries over to Windows unchanged (same HID reports).
- **First live runs (owner's controller, Mac, Bluetooth)**: the stream plays (no write errors), but ~22 % of the
  reports are skipped: 395 sent of ~505 in 10.4 s (~38/s achieved vs 47/s needed). Single writes take 0.4 ms
  median but queue up to 26–100 ms: macOS keeps this DualSense's Bluetooth link in a slow mode (~66 input
  reports/s vs ~250 typical; 77/s with GameController active). Tried: latency-critical activity
  (NSProcessInfo, kept), one/two reports of lead, catch-up ≤ 5 periods, controller buffer 48 → 128 frames: no
  change, so the limit is the link's throughput, not our timing. Next: ask the owner what it felt like; try fitting
  more audio per report (0x33/0x34 with more blocks, if the firmware accepts it); test on Windows, where the link
  usually runs faster. chiaki-ng measured 0 late writes on an M2 Mac, so their link must have been in a faster mode.
- ✅ **20:44: HD haptics over Bluetooth WORK on the owner's controller** after a full power-off (hold PS 10 s):
  probe step A (report 0x32 with a state packet) turned the light bar green → 0x32 is delivered; left and right
  120 Hz buzzes felt on the right sides. Why the earlier rounds were silent: the Checkup's vibration test over
  Bluetooth sent classic rumble (HAPTICS_SELECT + compatible-vibration v2), which LATCHED the controller into
  classic-rumble mode; a PS-press reconnect didn't reset it, a full power-off did (matches chiaki-ng PR #924).
  Next: find a report that switches back without a restart (`tools/bt_haptics_unlatch.py`), and make the app never
  leave the pad latched after a rumble test on Bluetooth.
- **What silenced the first rounds: not the app.** With light-bar markers per step the owner felt every buzz after:
  a classic rumble + stop, the audio restore (speaker volume 0 / headphone path), and the full "Will games see it?"
  check (SDL + Apple GameController opening the pad). So the silent rounds were the half-working Bluetooth link
  (the orange-light state: answers feature reports, carries no input or output), cleared by a full power-off.
- **In the app**: Haptics page plays HD patterns over Bluetooth through `BtHapticsPlayer` (report 0x32), only when
  the link is delivering reports (≥ 20/s from hub stats); otherwise it says to restart the controller. Live from
  the app 20:5x: heartbeat + rain played, 0 write errors (~23 % of reports skipped on this Mac's slow link).
  FAQ + USB/Bluetooth table updated (HD haptics ✓ on both). Speaker audio over Bluetooth (Opus in 0x36/0x39) is next.

## 50. Speaker audio over Bluetooth (experimental, 2026-12-12)
`haptics/bt_audio.py`: libopus via ctypes (Homebrew's libopus on macOS; bundle for Windows), 48 kHz stereo, 10 ms
frames, CBR 160 kbit/s → exactly 200 B per frame (verified); report 0x39 (547 B) per DS5Dongle: config packet
0x91/0x06/0x7E + 3 × volume, haptics D2 40 + 128 B, speaker D3 C8 + 2 × 200 B Opus, CRC. Speaker routed first with
the normal state report (audio_path speaker, volume, preamp) and unrouted after. `tools/bt_speaker_demo.py` (three
soft notes). First live run (20:55, owner's controller on Bluetooth, link check 39 reports/2 s): 89 reports took
~9 s instead of 1.8 s, slowest write 240 ms: 547-byte writes go out at ~10/s on this Mac's slow link, so real-time
audio can't keep up here (needs ~50/s).
- 20:56 second run: the owner **heard the notes from the controller's speaker over Bluetooth**, quiet and broken
  up. So the format, Opus encoding, routing and CRC are right; the stutter is throughput: this Mac's link carries
  ~5–6 KB/s of output (0x32 at ~38/s, 0x39 at ~10/s) and real-time 160 kbit/s audio needs ~27 KB/s. Marked
  "experimental" in the USB/Bluetooth table. Options: test on Windows (faster links); try smaller Opus frames
  (the packet carries its own length byte; untested whether the firmware accepts < 200 B); a game in front may
  get macOS to speed the link up (GameController active raised input from 66 to 77/s).
- 20:59 lighter formats (`tools/bt_speaker_light.py`, `bt_audio.build_compact`): link cap measured at ~35 reports/s
  for 142 B and ~23/s for 206 B, and two writers don't raise it (34/s): ~5 KB/s, a link limit. Owner heard only the
  WHITE variant (0x32, 2 × 20 ms Opus frames of 60 B), choppy; GREEN (one 40 ms frame) jammed the link (2 s of
  sound took 10 s) and the light-bar changes after it didn't show; BLUE (0x33, 2 × 20 ms × 95 B) wasn't heard.
  Reading: the firmware plays 10 ms frames properly (every working implementation uses them); 20 ms frames play
  choppily, 40 ms ones stall. 10 ms frames need 50 reports/s even in the smallest report, above this link's ~35/s.
  **Verdict for this Mac: Bluetooth speaker stays "experimental"; use USB for sound.** Retest on Windows with the
  standard 0x39 format first (the link there is usually fast enough), then the compact one.

## 51. Bluetooth polish pass: review, fixes, traps (2026-12-12)

Prompted by the speaker experiment freezing the controller: the GREEN variant of `tools/bt_speaker_light.py` (Opus inside
report 0x32) jammed the link, the final restore never arrived, and the controller stayed white, ignoring buttons and
the 10 s PS hold, invisible on USB and Bluetooth, until the **reset hole** on the back. It came back healthy (68 reports/s).
Then a code review of everything Bluetooth (mine + an independent reviewer). Found and fixed:

| # | Where | Bug | Fix |
|---|---|---|---|
| 1 | haptics/bt_audio.py | `opus_encoder_ctl` is variadic; on Apple Silicon ctypes passed the value in a register, so **every setting was ignored** (VBR on, complexity 9, bitrate "max"); short packets were zero-padded, which a decoder reads as part of the packet | declare the fixed args; read every setting back (VBR must be 0 or it refuses); pad with `opus_packet_pad`; frame shape checked. Likely part of the choppy speaker; retest |
| 2 | bt_audio build_report / build_compact | a wrong-length frame silently RESIZED the report (bytearray slice assignment) and moved the CRC | length checks |
| 3 | haptics/bt.py | `play()` cleared a shared stop flag, so a run stuck in a slow write (stop waits 1 s) resumed alongside the new one; a jammed or vanished link was hammered to the end | a stop flag per run; abort on a 0.5 s write (`STALL_S`) or 5 failed writes (`MAX_ERRORS`); `stats["aborted"]` |
| 4 | reader.py | the 1 s rate window was only pruned when a report arrived: a stalled link kept showing its last rate forever (the Haptics gate trusted it) | prune in `stats()` too |
| 5 | ui/hub.py | "new report" was `seq != last`: over BT the counter is 4-bit, and minimised (4 Hz tick, ~66 reports/s) it matched half the time, so real updates were dropped | compare object identity |
| 6 | ui/pages/haptics.py, connection_compare.py | the old link's rate survived a reconnect (a half-working link looked ready; the table showed 250 on Bluetooth) | reset on connect/disconnect |
| 7 | ui/gamepad_nav.py | Left/Right never moved focus on most pages: the page's scroll area accepted the propagated arrow | arrows go to the focused widget only (sliders still take them) |
| 8 | calibrate_card.py, range_card.py | `keep.isVisible()` is False while the PAGE is hidden: a waiting Keep survived a disconnect and could "save" a result that was gone | `isHidden()`; pause state cleared on disconnect; a stale `_measured` ignored |
| 9 | landing_centre.py, fine_centre.py | `_paused` could stay True after a disconnect: the next run ignored every report, with no timeout | cleared on start and on disconnect |
| 10 | monitor/tracker.py | never read feature 0x05, so a fresh Bluetooth controller kept sending the short 0x01 report and nothing was recorded with the app closed | reads 0x05 on Bluetooth |
| 11 | health/recorder.py | checks ran every Nth REPORT (sized for 250/s): over BT motion ran at 13 Hz, a short fall went unseen | scheduled on the controller's clock (50 Hz / 10 Hz), report count only as a frozen-clock fallback. Live BT: ~48 checks/s |
| 12 | recorder.py, internals.link_check | 16 lost in a row wraps the 4-bit counter = counted as 0 | unwrapped with the controller's clock (learnt spacing) |
| 13 | diagnostics/sticks.py ReturnTracker | "still for 60 samples" = 0.9 s on BT, quick flicks missed | `ReturnTracker(rate_hz)`, 0.25 s on any link |
| 14 | diagnostics/internals.py | USB-only wording over BT ("try another cable", calibration "needs USB" as info) | BT wording; unreadable = watch |
| 15 | ui/internal_check.py | a stopped run's memory thread could finish the next run; a drop between nudge and restore said "nothing changed" | run numbers, join before restart, says to restart the controller if the test value may remain |
| 17 | ui/pages/sticks.py | (found by the full suite; since §48) circling the sticks for the range check also steered the app, walking focus onto the section bar and switching pages mid-check | `controller_busy()` is true while a stick check runs |
| 16 | tools/bt_speaker_*.py | no restore on error/jam: the white light | `tools/_bt_common.py` `bt_session()`: timed writes, stop on a jam, ALWAYS restore (speaker off, blue light) |

Traps: `tests/test_bt_polish_traps.py` (29) + the existing e2e range test now passes again. Full suite: 475 tests, all
pass (the huge-folder scan limit can trip while Blender hogs the CPU; it passes alone). Still open: the 3 older `tools/bt_haptics_*` experiments don't use
`bt_session()` yet (they only use small 0x32 reports, which never jammed). Never re-run the GREEN speaker variant.

## 52. Second controller (black, 58:10:31:DA:58:9F) diagnosed hands-off, beside the good white one (2026-12-12)

Setup: black on USB (suspect), white on Bluetooth (reference). Owner away; nobody touched either.
Tools: `tools/two_controller_watch.py` (read-only, both at once, per-second aggregates + events) and
`tools/raw_axis_probe.py` (temporarily remaps one axis's calibration to read the sensor's raw value; refuses unless
the permanent memory is LOCKED; restores and verifies). Data: `local/two_controller/` (not committed).

15-minute watch:
| | black (USB, 250/s) | white (BT, 65/s) |
|---|---|---|
| left stick at rest | 130 / 124 (1.9 % / 2.8 %), jitter 1 | 128 / 130, jitter 0–1 |
| right stick at rest | **X = 0** (fully left), Y 125 | 128 / 133 (Y 4.3 %) |
| spontaneous events | 3 jumps of right X to 40–59, plus small flickers in 70 of 901 s; gyro flat (no knock) | none |
| triggers, buttons, touch | clean | clean |
| internal check | link, response, memory, motion, firmware all good | (not run) |

Raw probe on the black controller: LX ≈ 2048, LY ≈ 2065, RY ≈ 2209 raw (normal, near their stored centres), but
**RX ≈ 90 raw of 4095** (noise ~3). Its stored calibration already has RL (left edge) = 90, against ~550 on healthy
axes: the axis was calibrated while already broken. Verdict: **hardware**. The right stick's X sensor (potentiometer
track/wiper, or its solder joints/flex) isn't reporting position, and it makes intermittent contact by itself (raw up to
~960). No calibration or deadzone can recover an axis that carries no position. Fix: replace the right stick module
(or reflow its joints / clean the track as a stopgap). The left stick's 2–3 % offset is ordinary and fine-tune fixable.

App gaps found and fixed: the internal check called this controller "all healthy" (a stuck axis is perfectly steady);
`inputs_check` now flags an axis resting > 45 counts out as **bad, hardware**. The Sticks page suggested a "133 %
deadzone" for it; `RestResult.stuck` now says hardware. Traps added. Still open: the history recorder only samples rest
near centre, so a stuck axis leaves no rest record (it should log a "stuck" event).

Side notes: the white controller rested at RY 133 the whole time (4.3 %; after the flick calibration it read ~128):
check again (Sticks ▸ Check drift) before recalibrating. It disconnected after ~12 min untouched with no prior gaps,
which looks like its idle power-off, not a link fault.

## 53. "Hardware or not?" on every result (owner request, 2026-12-12)

After a bad result, the question people actually have is whether they can fix it here, whether it's their setup, or
whether the controller needs a repair. `diagnostics/cause.py` answers it per result: **Fixable here** (calibration,
restart, setting), **Not the controller** (cable, Bluetooth, computer, another app), **Hardware** (worn, broken or
disconnected part: no setting fixes it), **Not sure yet** (moved, unfinished, a first weak result: repeat as told).
Rules come from real controllers: a stick resting > 35 % out = dead sensor (§52); a steady offset = calibration; heavy
jitter at rest = worn track; a spring landing somewhere different each time = wear, the same off-centre spot =
calibration (§46); short range = range calibration first, hardware only if it stays short afterwards; a trigger motor
that never moves = check other apps first (they can take the triggers over); bouncing contacts, a trigger that doesn't
return, a dead actuator, memory that doesn't hold, a frozen motion axis = hardware; lost reports / slow answers = setup.

Where it shows: every problem row of the internal check and the Checkup starts with its cause; both end with a
"Hardware or not?" row that names the parts needing a repair (or says none was found). Stored with the result in the
history (`hardware`, `causes`). The Sticks page (rest + range), Buttons (bounce), Triggers (range + motor) and Haptics
(actuators) add the cause line under hardware findings, and the Sticks badge reads "Sensor fault" for a dead axis.
Also fixed: the Overview's result rows spread apart with big gaps when there was spare height (now top-aligned).
Tests: `tests/test_hardware_or_not.py` (16). Live on the white controller (USB): "Nothing wrong found".

## 54. Re-running the speaker test that broke the controller, with the safety nets (2026-12-12 23:25)

New net first: `tools/_bt_common.py` now runs a watcher on the controller's own reports; no report for 0.35 s
(`SILENT_S`) stops all streaming and the restore waits until it's reporting again (trap added).

1. **Real format** (`bt_speaker_demo.py`, report 0x39, 547 B, two 10 ms Opus frames) with the fixed encoder (§51):
   owner: **"the sound was much better and it didn't break"**. The link is still ~5× too slow for it (1.7 s of
   sound took ~9 s to send, slowest write 225 ms), yet the controller kept reporting (longest gap 75 ms).
2. **WHITE** lighter variant (report 0x32, two 20 ms Opus frames): the controller went silent ~1 s in, the watcher
   stopped within 367 ms, and the controller **restarted by itself** and reconnected (no reset hole this time).

Conclusion: it was never the pacing. The lighter formats put Opus sound in reports the firmware isn't built for
(0x32 is the haptics report), and they crash it. GREEN froze it on the first run, WHITE restarted it now. The safety
code can only stop sending; it can't undo a report the firmware already choked on. `bt_speaker_light.py` now refuses
unless `--unsafe` (trap). The app text now says what's true: Mac Bluetooth speaker "tested once" with the real format,
and the app's own sound tests use the cable. Still to do: make report 0x39 fit the Mac's link (send every other
report with longer frames, if the firmware accepts 20 ms frames in 0x39), and a Windows retest.

## 55. Pre-handover audit before the owner's eye test (2026-12-12, late)

Docs audit (every .md, items checked against the code), screenshots of all 10 pages in light and dark, the full test
suite, and the internal check twice on the real controller over Bluetooth ("Nothing wrong found").
Fixed now: Triggers switches its effects off when you leave the page (UX audit P2-19; a running motor test stops);
the hub says **"No data: hold PS 10 s"** when connected but nothing arrives for 3 s (the orange-light half-working
Bluetooth link, §47); the "more below" fade at the bottom of scrolling pages melts into the sides instead of reading as
a grey box; a Help question "Is it broken, or can the app fix it?" (§53); README status/tools, CREDITS (all
dependencies and fonts), and this file's header. Traps added.

Open, in order of value (the full audit lists the rest; none blocks the eye test):
- Recorder: log a "stuck axis" event (§52) so History flags a dead stick, not just the live checks.
- Centre-return (flick) test in the Sticks page UI (§46), today only `tools/centre_return.py`.
- Battery: show time-to-full (`battery.time_to_full_s` exists, unused); the warranty reminder and "original vs
  ours" battery card promised by the register sheet (§21.1/§23) aren't built: build or drop the promise.
- UX audit P2 leftovers: Esc/Cancel in the calibration flows, motor ramp, unified verdict words, Overview chips as
  links, shortcuts in a hint; BT-only limits shown before clicking (range calibration).
- Bluetooth: fit report 0x39 to the Mac's link; range calibration over BT (untested, gated); the 3 old bt_haptics
  tools onto `bt_session()`.
- Housekeeping: roll up minute rows older than ~90 days; one owner for begin_recording.
- Docs: early sections still carry pre-§47 "BT untested" lines (the header now says later wins); `docs/protocol.md`
  was planned and never made; the UX audit file's statuses aren't updated.
- Later phases: Windows (list in §46), PS4/PS3, Xbox translator, packaging (.app, icon, PyInstaller), the second
  controller's repair, SVG Repo icon licence before any public release.

## 56. Minimised and closed: does tracking carry on? (owner question, 2026-12-12, late)

Checked without the controller (simulator for the read rate; the real app with an empty data folder for closing).
Scripts were scratch files, not kept.

**Minimised (simulator, 250 reports/s):** front 241/s (start-up), minimised at 30/60/90/120 s **250/s every time**,
restored 250/s. Activity level went to AWAY as designed (§44); thread priorities stayed at 31, so macOS App Nap did
not throttle it. This is the unbundled `python -m` app. ⚠️ **Re-check after packaging as a .app** (App Nap targets
bundled apps; §31 showed throttling drops 0.7–13 % of reports). If it then drops, hold an
`NSProcessInfo.beginActivityWithOptions_reason_` activity (UserInitiatedAllowingIdleSystemSleep, 0x00EFFFFF) while a
controller is connected, the same way `haptics/bt.py` does for streaming.

**Closing (real app, background tracking on, temp data folder, no login item written):**

| How it closed | closeEvent | app.lock after | Tracker after | Tracker sees app open |
|---|---|---|---|---|
| Red button (window close) | ran | removed | alive (same pid) | no → takes over |
| Quit (Cmd+Q path, `app.quit()`) | ran | removed | alive | no → takes over |
| SIGTERM (killed) | **did not run** | left behind | alive | no (stale lock detected by pid + start time) |

So tracking survives every way of closing. A kill skips the tidy close: up to the last minute of app-side history is
lost and lights/trigger effects aren't put back. Logout sends macOS's quit event (the Cmd+Q path), not SIGTERM.

**Design reminders:** closing the window quits the app (no tray / menu-bar icon yet, §Phase 4). After that, only the
background tracker records, and only if **Settings → Track in the background** is on. **It was OFF on the owner's
Mac at this check.** Still to verify on hardware: app closes → tracker re-opens the real controller and the history
continues the same battery run.

## 57. Controller navigation got stuck on the Buttons page (owner, 2026-12-13)

**Problem:** navigating with R1, the Buttons page swallowed every press (each one is a test), so R1 could never leave it.
**Fix (`ui/gamepad_nav.py`):** on the Buttons page a **tap** of L1/R1 is still a test; **holding L1 or R1 alone for
1 s** goes to the previous/next page (one page per hold; holding both is a test, not a move). A running Checkup or
calibration stays locked as before. Hint on the page: "Hold L1 or R1 to change page." Tests:
`tests/test_gamepad_hold_to_leave.py` (6); nav, sizes and polish tests re-run: 58 passed.

**Sound question, same day:** settings had sounds and music on (volume 50 %). The app plays on the Mac's default
output, which was **Jump Desktop Audio** (owner on remote desktop), so it is only heard if Jump Desktop streams
audio. Music also plays only while the app is the window in front (§44). The output stream was opened and checked
(silence). The device is picked at app start, so switching outputs later needs an app restart.

## 58. Settings that always stick, and 60 fps everywhere (owner, 2026-12-13)

**Settings.** Every switch already saved on change; four gaps closed:
- `storage/jsonfile.py`: writes are now **durable** (fsync before the rename) with a per-process temp name (app and
  tracker never share one). Every write also refreshes `<name>.bak`; a damaged or missing file falls back to that
  **last good copy** instead of resetting to defaults (the damaged file is still kept as `.corrupt-<time>`).
- Volume sliders saved 0.3 s after dragging stopped, so closing straight away lost the change: now flushed when the
  page is left and when the app closes (`SettingsPage.shutdown`).
- Light/dark lived in macOS preferences (QSettings), apart from everything else: now `theme` in `settings.json`,
  carried over once from the old preference. Scratch folders (`DSH_DATA_DIR`: tests, tools) never read the real one.
- `tests/conftest.py` gives every test run a scratch data folder, so no test can touch the owner's settings.
Tests: `tests/test_settings_persist.py` (damaged file, failed write, backup, theme, every switch + slider + theme
remembered across a restart with the app closed immediately).

**60 fps.** New `tools/frame_bench.py`: real visible window on the simulator with moving input, per page: frames
drawn, gaps between frames, paint time, event-loop stalls. The display runs at 200 Hz.
- Before: the ambient background was capped at **30 fps** on every page (Overview orbit too), so pages without their
  own live view sat at ~32 fps with constant 33 ms gaps; the window frame cost ~5–6 ms.
- Changes: ambient `FPS` 30 → **60**, with easing now time-based (same speed at any rate); background field + haze
  kept as one pixmap (an image drawn onto a pixmap was converted every frame); Overview orbit 33 → 16 ms;
  **PreciseTimer** on every animation and the hub's UI tick (coarse timers wobble ±5 %, which reads as judder).
- Tried and dropped: repainting only the moving parts of the background. The pages on top are see-through, so the
  partial region still repainted most widgets: no measurable gain, more code.
- After (4 s per page, steady): Overview 71 · Sticks 63 · Buttons 125 · Triggers 134 · Haptics 63 · Sound & light 59 ·
  Touch & motion 62 · History 66 · Help 64 · Settings 53–60 fps; gap p95 ≈ 17 ms everywhere; paint p50 4.5–5.7 ms,
  p95 ≤ 9.5 ms (budget 16.7). One-off spikes seen once each on Sound & light (79 ms) and Settings (53 ms stall);
  not reproduced: the re-run found the window covered on the owner's screen (macOS draws nothing then).
- Measured over Jump Desktop, on the Mac mini's G2411P. **Owner's eye test is the real check.**

## 59. Once installed, it never "goes back" (owner, 2026-12-13)

Audit of everything the app remembers. Already true: nothing deletes or trims history except the owner's own
**Delete history** (confirm, No is the default); controllers are keyed by their MAC, the same over USB and Bluetooth,
so the registration and the record follow the controller; the data folder (`~/Library/Application Support/
DualSenseHealth`) is outside the app, so updates and reinstalls keep it. Gaps closed:
- **Daily backups** (`storage/backup.py`): `backups/YYYY-MM-DD/` with `history.sqlite` (SQLite online backup, safe
  while the other process writes) and every JSON file. Made by whoever writes the history, at most once a day.
  Kept: 7 days + the first of each month for 12 months. "Delete history" also deletes the history copies.
- **Automatic restore:** a history file that is damaged ("not a database", "malformed", or failing `quick_check` at
  first open) is moved aside as `.corrupt-<time>` (never deleted) and the newest backup is restored. Locked files,
  permissions, a full disk never trigger this (`_damaged`). JSON files: main → `.bak` → newest daily backup → defaults.
- **Power cuts:** history `synchronous=FULL` (one write a minute, no measurable cost).
- **One identity:** the tracker fell back to `"unknown"` when it couldn't read the MAC, which would have split the
  record. It now uses the Bluetooth address (same MAC) or waits and retries; never a made-up id.
- **Updates:** `PRAGMA user_version` = 1. Rule from here: schema changes are additive only (new tables/columns),
  never a drop or rewrite. The §43 "roll up rows older than ~90 days" idea must aggregate, never discard.
Tests: `tests/test_history_safety.py` (10). Two old tests expected a damaged file to raise / show "couldn't be read";
updated to the new behaviour (kept aside, opens).

**Still a product decision (owner):** background tracking is **off by default** (§31). "Fully tracks once installed"
means it should be **on by default** (it also adds the login item). Not changed without the owner's yes.

## 60. PS4 / PS3 controller connected: say so (owner, 2026-12-13)

Not supported yet (no PS4/PS3 code exists; §46 plan stands). Until now such a pad was silently ignored and the app
kept "Looking for a controller…". Now `OTHER_SONY_PADS` (DS4 0x05C4 / 0x09CC, DS4 wireless adapter 0x0BA0, DS3 /
Sixaxis 0x0268) is checked when no DualSense is found: the line under the name says "PS4 controller: not supported
yet" (once), and goes back to looking when it's unplugged. Help → Connection names the model and says PS4/PS3 are
planned. A DualSense connected at the same time always wins. Tests: `tests/test_other_pads.py` (5). Not tried with a
real PS4/PS3 pad (none here); the product IDs are the standard ones from Linux hid-sony / hid-playstation.
- **Fixed after the final visual audit (N-1, 2026-12-13):** the line was clipped ("…not supported" lost "yet" at
  1280, cut mid-word at 930) and the veil still said "No controller found · plug in the cable". Now: line "PS4 pad: not
  supported" (fits 140 px), every hub status is elided with the full text as tooltip (`MainWindow._say`), and the veil
  reads `hub.other_pad`: "DualShock 4 (PS4) found · DualHealth works with the DualSense and DualSense Edge for now. PS4
  and PS3 are planned." Checked on screenshots at 1280×820 and 930×600.

## 61. Final visual audit (2026-12-13)
Report: `docs/ux-audit-2026-12-13.md` (screenshots `<local media folder>/ux-audit-final/`). New: P1 2 · P2 5 · P3 7.
Old audit: 6 fixed · 9 partly · 26 open. N-1 fixed (§60). Open P1: **N-2** range calibration reports a good result as
"No improvement" (`range_card.py:252`).

### §32.13 (strip / colourway part, session 16e, viewer)
- The strip's leg has no same-surface neighbour (its sides are the slot floor, a wall and the shell); the slot band
  continues only past its end. Strip normals: the seam's mean own->band rotation (~3 deg) is applied along the whole
  leg (slerp over u 0..0.9), the end closes on the band's boundary normals (same surface <= 15 deg; a coincident vertex
  <= 30 deg). A 37-deg filter (s16c) let the floor/walls tilt the end by up to 34 deg.
- Unlit tone = the core's live material sampled on the band proper (0.4-3 mm past the seam), ramping over u 0.92..1 to
  the band's boundary row (lighter, rougher); every colourway follows (30th's flat grey included).
- Metric (work/s16c/strip_meas.py): strip vs band only (view-normal match), the floor excluded. Default view now
  dE < 1.5 for all 10 colourways x studio/soft. Close-up: the band has a lighter patch 0.7-3 mm past the end that is
  NOT texture or FX; the strip end reads ~3-4 L darker than it (dE 2.7-3.8, end step 7.3/255 off, 9.9 on). Open.

**s18 (v8f candidate, not installed):** the L1/R1/trigger press reveals are closed in the model: static_depoke off (L1 42 -> 8) plus closure._view_patch (dark inner skin on the static back faces the void cameras see through the pressed seams, run after the cull, 0.3 mm sweep clearance): v8h -> v8f revealed L1 42 -> 0, R1 12 -> 1, triggers 42 -> 2. Open: a 4 px rest see-through at the core/L1/L2 junction (graze_left; holes 6 vs v7f 2). See PROGRESS session 18.

## 62. Final-audit fixes, round 1 (2026-12-13)
From `docs/ux-audit-2026-12-13.md`:
- **N-2 (P1) range verdict:** `range_card.range_verdict(before, after)`: a stick is fine when it reaches the edge
  (≥ 95 %) or lost ≤ 3 points; the whole run is "fixed" when both reach the edge, "better, not full yet" otherwise,
  "No improvement" only when one really got worse. Keep is the filled pill only after a good result; Undo after a bad.
- **N-3 (P2) flow card:** fine-tune / centre-from-flicks results say **Again** and repeat that same flow (`_again`);
  after Undo the card says "Back to the saved calibration" and fades away 4 s later (`close_quietly`); starting a
  drift or range check closes finished cards and disables the button on one still waiting for Keep (old P2-3 too).
- **N-4 (P2):** More ▸ Turn effects off now hides "Feel it?" and its answer.
- **N-5 (P2) status line:** battery first, then name or link; "Bluetooth" shortens to "BT" before anything is
  elided: "80–90% · charging · BT" fits at 930 and 1280. Hub messages are elided too, full text in the tooltip.
- **N-6 (P2) low battery:** under 20 % and not charging: "10–20% low", in the watch colour, tooltip "charge soon".
  Checked on screenshots, light and dark, 1280 and 930.
Tests: `tests/test_audit_final_fixes.py` (10).

### §32.13 (strip end, session 16g, viewer): the band's "lighter patch" is the core TEXTURE
- Cause (work/s16c/diag.py, p_texpath.js): the core's albedo/ORM texture has a lighter, rougher region right past
  the strip's end: albedo sRGB 62 / roughness G 153, against 47 / 115 for the band proper. It runs 0.5-4 mm on the
  centre line and covers only part of the strip's width (0.6 mm to one side it is already 47/115). It is not geometry:
  with every map removed the band is uniform (0.7-3 mm 181 vs 3-6 mm 185 /255), and flat shading leaves the patch.
  It is not lighting either: hiding the strip, or setting AO, clearcoat or envMapIntensity to 0, moves it 0.0. The
  only toggles that shrink it are removing the albedo map (212 vs 209) and removing the roughness map (28 vs 23).
- Fix (lights.js): `endTexels` raycasts the core END_TEX.mm (0.6/1.2/1.8 mm) past the end in END_TEX.n = 9 lateral
  lanes. `SlotLink.update` turns the lane texels into a per-vertex attribute `dsEnd` (linear albedo + roughness
  texel); `uDsSlotEnd` is now the core's live colour/roughness FACTORS. The strip shader (program key dsFade8g)
  ramps leg tone → `uDsSlotEnd * vDsEnd` over SLOT_END_U [0.95, 1] (~2.9 mm), so the end continues whatever the band
  shows there, lane by lane. A ramp of [0.9, 1] made the default view darker (studio far dE_all 3.88), so the shorter
  gradient was kept. info.slotLink.endLanes shows the lane tones (left `51/51/51/62/…`, right mirrored).
- Measured (g3, 10 colourways x studio/soft, band-only metric, 0 JS errors), e7 → g3: macro dE_end studio 3.82 →
  1.46, soft 2.74 → 0.94; far dE_end 1.40 → 1.29 / 1.11 → 0.91; far dE_all ≤ 1.49. LINE end step at macro, light
  off 7.3 → 3.0, light on 9.9 → 3.6 /255. All targets met. (g3 soft nova_pink far read 2.74 once; the g4 re-run
  gives 0.91, the same as every other colourway, which all share the same black core.)

## 63. Final-audit fixes, round 2 (2026-12-13)
- **Cancel (old P2-8):** both calibration cards show **Cancel** while something can be cancelled; **Esc** does the
  same on the page in front (`MainWindow._escape`). Nothing sent yet → just stops ("Nothing was changed"). Session
  open / temporary values written → the controller restarts with its saved calibration (Undo's tested path). Centre
  from flicks restores its own values. Not offered during the hands-off fine-tune / automatic re-centre (a few
  seconds, they end by themselves) or a permanent-save check.
- **What a calibration does (old P2-1):** one faint line on both cards, "Temporary until you press Keep. Unplugging
  undoes it.", hidden once saved.
- **Why it failed (old P2-5):** Triggers motor test, Haptics check and the drift check say the reason in the page's
  instruction line (`common.why`: first sentence of each non-good summary); details stay in the tooltip.
- **Bounce result (old P2-6a, N-12):** the explanation gets the height it needs (the drawing gives way); verdict
  uses the word ("Cross · bouncing").
- **Registration at 930×600 (N-7):** one short honest line ("Optional, about 30 seconds. Saved on this computer
  only."; it no longer promises the unbuilt battery comparison / warranty reminder), shorter detected-model note,
  sheet background 94 → 98 %. Checked on screenshots.
Tests: `tests/test_audit_final_fixes.py` now 16.

## 64. Hand-over on real hardware (owner's test, 2026-12-13 01:33)
Owner's controller on USB. App (session 11) closed 01:33:41 → tracker (session 12) recording from 01:33:44, **3 s
later**, 12 763 reports in 51 s (≈ 250/s), **0 dropped**, button presses recorded → app reopened 01:34:35 and took
the controller back at once (session 13, 15 010 reports/min, 0 dropped). No gap in the minutes. Daily backup and
`settings.json.bak` were created by the new code. **§31 "still to verify on hardware" is done.**

**Bug found and fixed:** the battery record split into two runs at the hand-back. `RESUME_S` was 20 s, but the holder
refreshes the run's `last_seen` only once a minute (flush): the tracker had held it 54 s without a flush, and the
reopened app read the run before the tracker's closing heartbeat landed. Now `RESUME_S = 80 s` (a minute + the switch)
and a process that resumes a run heartbeats at once. Test: `test_handover_back_after_under_a_minute_keeps_one_run`.
The one split already in the owner's history (runs 11/12, both "charging at full") was left as it is.

### §32.13 (model part, v8h, session 16f, 2026-12-13, Opus subagent)
- v8 = the v5 shells untouched; the TRIGGER is trimmed (closure._step_bay_trim, swept 0..23 deg, motion 20 deg).
- Root cause of the "0 at build time, crossings in the GLB" gap: the trim check ran in `bay`, but `wells` ran
  afterwards and added (a) a dark inner vis-skin JOINED to trigger_l2 (28 faces; it crossed back_shell at 17-20 deg)
  and (b) wells helpers (well_dark) in body_core_black that crossed both triggers at 0 deg. The liner itself was
  clear (step probe work/s16f/step_probe.py: core 0 after bay, 4 after wells). Nothing came from the export.
- Fixes (closure.py + build_config.json): `_depoke_swept` deletes a trigger's own skin faces that any static
  shell crosses or comes within 0.3 mm of over the trimmed swing (vis_skin.own_sweep_clear_mm), and wells helpers
  that a swept trigger crosses or comes within 0.3 mm of (wells.trigger_sweep_clear). Faces deleted: L2 41,
  R2 69. `_final_trigger_check` logs the crossings of the FINISHED geometry ("wells final trigger crossings").
  `_cull_visible` adds zfight_mm 0.05: a helper face < 0.05 mm behind a shell front face that is seen from outside
  is deleted (v8g: well_dark 0.01 mm behind base_core).
- Source of truth = the exported GLB (work/s16/sweep_mat.py), not the .blend.
- v8h (work/s16/v8h.glb, 16.3 MB): sweep_mat 0 crossings, all materials, 0..20 deg (1 deg steps) + 23; validator
  0 errors / 0 warnings; check_blender_glb --penetration on the 0.5-decimated copy PASS (v8g FAIL); identity vs v5:
  0 pure-helper px (v8g 3), 612 seam-mix px (accepted).
- Open: void. delta.py on v8g shows REAL reveals (not rest-pose changes): press L1 graze_front 42 px, press R1
  bumper_r_close 12, triggers_100 back_3q_low 39 (v7f: 0/1/0). The void test has not been run on v8h. Not installed.

### §32.13 (model part, v8h void diagnosis, session 16h, 2026-12-13, Opus subagent)
- v8h void (delta.py, revealed px v7f -> v8h): L1 0 -> 42, R1 1 -> 12, triggers 100 0 -> 42, buttons_all 16 -> 117;
  rest holes 2 -> 6. Same as v8g, so the s16f fixes did not cause or cure them.
- What shows through the moved seams is SHELL BACK FACES (void_test --ids): body_shell_white behind L1, back_shell
  behind R1 and in a thin slit above the trimmed trigger cap at 20 deg.
- Cause by ablation (resume from ckpt_liner, work/s16h/variant.sh): NOT the visible_cull, NOT the trigger swept depoke.
  The vis_skin DEPOKE of the static shells' skins removes the dark skin behind the thin L1/R1 seam lips (L1 42 -> 8,
  R1 10 -> 0 with it off). The trigger slit is unaffected by every switch tried (cull, sweep, depoke,
  trigger_keep_mm 0.55): it needs its own backing patch (or the vis_skin rays do not reach it).
- Code: vis_skin.static_depoke (closure._vis_skins), default True. Not installed; dualsense.glb is still v7f.

### §32.14 Circle (○) ghosting: a dark liner inside the cap (session 17, 2026-12-13, Opus subagent)
- Each face button node carries 4 primitives: face_button_1011, face_button_core (symbol body), face_button_glass
  (clear cap), well_dark (own skirt). The legitimate skirt lies OUTSIDE the cap (r 5.31-5.46 mm about the press axis)
  and is only seen when pressed. btn_circle's liner has 234 tris (v7f) / 301 (v8h) vs 76-121 for △ □ ✕, in 22/47
  loose fragments, many INSIDE the footprint (r 3.46-4.80, core r 4.78); 50 lie on the core side wall within
  0.002 mm. Ray test (work/s17/vis.py, 48 upper-hemisphere dirs, glass non-occluding): visible at rest ○ 67 tris /
  19.6 mm2, △ □ ✕ 0. It predates v8 (present in v7f and v8h), so it came from the earlier build steps, not 16f/h.
- Not z-fight alone: a polygonOffset on the liner changed flicker 1.21 → 1.18 %; geometry in front of the core is
  simply visible. Removing it (trim r < 1.03 R) → 0.157 %, identical to hiding ○'s liner entirely.
- Viewer rule (main.js trimCapLiners, test_view3d_caps.py): "no face-button liner inside its own cap". It also drops
  hidden in-footprint liner tris on △ □ ✕ (64/36/55; v8h 78/79/34) with no void change in any pose.
- Model rule to add for the next build: the same filter on export, so the GLB itself is clean.

**s18:** the same cap-liner rule is now in the model build (closure._trim_cap_liners, wells.cap_liner_trim, 1.03 x core radius): v8f GLB visible in-cap liner 0 on all four face buttons (s17/vis.py); trimCapLiners() stays as the safety net.

## 65. Every remaining audit item fixed (2026-12-13)
Owner: "fix all of your open minor things", plus room and symmetry for text, especially FAQ / Help. Done in parallel
by four helpers with fixed file ownership (brief: `notes-incoming/BRIEF.md`), the shared parts by the lead. Per-area
detail, one line per audit code: `notes-incoming/help.md`, `history_settings.md`, `sticks.md`, `testpages.md`.

**Shared (lead):**
- `design.ask()`: app-styled confirm with named buttons ("Keep permanently" / "Not now"), safe default (P2-9).
- Easing OutCubic → InOutSine (P3-1); outgoing page fades nearly as slowly as the new one arrives (P3-2).
- Only primary pills click (P3-14). Lit glyphs swell in over 70 ms and are softer (P3-4, P3-5).
- Contrast: light WATCH #B7791A → #9A6512 (4.9:1); inactive nav labels MUTED (P2-17).
- Slider handle 20 px with a 40 px row (P2-18).
- Reduce motion follows macOS unless chosen in the app, and also stops the press afterglow (P2-15).
- Overview chips that aren't good link to their page ("Sticks 5% off centre ›") (P2-20).
- Hints get a real width (N-9). The Help hint is the shortcut reference (P2-16, N-14).
- `prose()` text style at 118 % line height (150 % rendered as double spacing with Hind).
- Scroll fade only when there's really more below (N-10 ghost line).
- Checkup rumble starts at half strength (P2-19).
- `main_window` accepts pages without an action bar.
**Areas:** Help & FAQ rewritten into short paragraphs and steps, pairing steps shown once, a state word beside each
dot, Restart asks first, one primary action per row, charge-test countdown. Settings in two columns that fit from
1280×820, no duplicate Dark switch, 40 px hit areas; History empty state, severity words, one date format. Sticks:
dials never move, labelled range progress, Bluetooth limits shown before the click, fades, one instruction place.
Test pages: centred status, no jumps, messages fade after 6 s, ramped rumble, consistent Yes/No order, progress
dots, plain result words (good · worth a look · needs attention).

## 66. Hold L1/R1 made obvious (owner, 2026-12-13)
"Not obvious that L1/R1 need to be held … should stand out in a soft way, not in a corner." New `ui/hold_hint.py`:
a soft glass pill at the bottom centre of the stage, on the Buttons page only.
- **Tap** L1/R1 (a test): "Hold R1 to go to Triggers" for 2 s.
- **Hold**: "Keep holding R1 for Triggers", filling left to right in the accent tint; the page changes when full.
- **Arriving** on Buttons via L1/R1: the same reminder once.
Leaving Buttons dismisses it. `gamepad_nav._cue`, `MainWindow.neighbour()`. Tests: two more in
`tests/test_gamepad_hold_to_leave.py`. Screenshots: `<local media folder>/ux-fixes/lead/hold_*`.
Also fixed a test-order failure: `tests/conftest.py` now forces `QT_QPA_PLATFORM=offscreen` (a test that made the
QApplication before importing the driver got the real desktop, where focus moves are ignored).

### §32.13 / §32.14 addendum (session 19, 2026-12-13)
- §32.13: v8 consistency rule - every exported GLB must pass work/s19/extras_gate.py (trigger zone_deg[9] == band_edges[-1] ==
  motion.max_deg == TRIGGER_MAX_DEG; arm zones_deg[0] == motion.max_deg, 28.53 at 20 deg). Resuming from a checkpoint baked at
  another TRIGGER_MAX_DEG breaks it (v8f). v8i (full build) passes; NOT installed: rest see-through 6 px (core/L1/L2 hairline,
  glTF (-55, 0.8, -49) mm + mirror): a plug >= 0.3 mm from the L2 sweep / L1 travel and >= 0.2 mm from shells has no room.
- §32.14: the cap-liner rule now also runs on export (closure._trim_cap_liners); tests/test_view3d_caps.py accepts a GLB with
  the liners already trimmed (0 in-cap) or untrimmed (>= 20, removed by trimCapLiners on load).

## 67. Windows phase: on the owner's own PC, Windows 10 AND 11 (owner, 2026-12-13)
- Decision: no virtual machine on the Mac. On Apple silicon it could only run Windows 11 for ARM, which has no
  Bluetooth pass-through, no ViGEmBus (x64 only) and no real games, and only 42 GB is free on the Mac. The Windows
  phase (§46 list) is done on the owner's Windows PC.
- **The owner's PC runs Windows 10**, so the app must support **Windows 10 and 11**. Notes for that phase:
  - Python 3.12 and PySide6 (incl. QtWebEngine for the 3D view) support Windows 10 1809+; test on 10 first, 11 second.
  - Windows 10 ended mainstream support in Oct 2025, but many players still use it: keep it supported.
  - Toasts: pick a library that works on 10 and 11 (`windows-toasts` / `winotify` both target 10+).
  - Reduce motion: read SPI_GETCLIENTAREAANIMATION (stubbed in `theme.os_reduce_motion`).
  - The Bluetooth stack differs between 10 and 11 (pairing UI, HID over GATT): check pairing steps text for both.
  - ViGEmBus (Xbox translator) installs on both.
- Optional, not done (needs the owner's OK to push): GitHub Actions `windows-latest` runner for the simulator test
  suite on every push.

## 68. Windows handover package (2026-12-13)
`docs/WINDOWS_HANDOVER.md`: the starting point for the Windows phase. It covers:
- what works on the Mac, per feature, USB and Bluetooth;
- every OS-specific code path and its Windows status;
- Windows-only work;
- the test checklist for Windows 10 then 11;
- the order of work and the rules that carry over.
New: `tools/platform_check.py` (read-only check of this computer: OS/build, Qt, screens, the DualSense over hidapi
with reports per second, its audio device channels, libopus/SDL2/XInput, the data folder, start at login; `--json`).
`tools/windows/setup.ps1` (uv install + `uv sync` + the platform check + the fast tests). Pairing steps now name the
Windows 10 menu path too.

## 69. Git + CI (2026-12-13)
- Repo hygiene:
  - `.gitattributes`: LF everywhere, CRLF for .ps1/.bat/.cmd, binaries marked; one CRLF licence file normalised.
  - `.gitignore`: platform-check.json, *.tmp, *.corrupt-*, packaging output.
- Commits: four logical commits for the work of 2026-12-12/13, then pushed to `origin/main` (private repo).
  - The 3D session's work in progress was left uncommitted on purpose (ui/view3d, assets/model/*.glb,
    tools/model3d, tests/test_view3d_*, tests/js): it commits its own.
- CI: `.github/workflows/ci.yml`.
  - Lint (ruff on src) plus the fast tests on windows-2022 and windows-2025 on every push and pull request.
  - The full suite on Windows + macOS is manual (workflow_dispatch).
- **First CI run found a real Windows bug.** `HistoryStore._db()` left the connection open when a damaged file
  failed at `PRAGMA journal_mode`, and Windows refuses to rename an open file. The damaged history was never moved
  aside or restored from the backup. Now the handle is closed before re-raising. CI: 161 passed, 3 skipped on both
  Windows versions.
- Git LFS isn't used. The 3D models (~16–20 MB each, 14 versions) already make `.git` 176 MB. Recommendation for
  the 3D session: keep only the final model in git (or move *.glb to LFS before adding more); never rewrite history
  without the owner's OK.

### §32.16 v9c: hinge near the paddle top-rear breaks the bay trim (session 23, 2026-12-13, Opus subagent; OPEN)
- Owner v9b items: visible paddle corner removed by `hidden_cut` (now disabled), paddle clipping R1 (new hinge gl
  y 2.0, z -38.0 from work/s22/hinge_search.py: 0 R1/core crossings 0..24 deg), TRIGGER_MAX_DEG 20 -> 23, SONY
  texture 1002_baseColor 2048 + viewer anisotropy.
- Result: the s16 spin bay trim (closure._step_bay_trim) does not clear back_shell at this hinge (230 crossings left,
  83-100 at REST although the uncut paddle has 0). Rule candidate: a hinge within ~3 mm of the paddle surface makes
  the swept shell patches degenerate near the axis; validate any new hinge with a trim dry-run + sweep BEFORE the
  full chain.
- Free travel ahead of the motion (work/s22/freetravel.py, 0.5 mm): back_shell 13.5 deg, core 12.5 deg, both at the
  paddle top near the hinge (not the bay floor/back). 23 deg therefore depends on the trim removing that strip.

### §32.16 v9c triggers: hinge near the paddle top -> the bay trim needs a side-wall cut (session 24, 2026-12-13, Opus subagent)
- v9c hinge gl y 2.0, z -38.0 (2 mm above the paddle top), TRIGGER_MAX_DEG 23, trim sweep 26.
- Why the s22 v9c build failed the sweep (back_shell crossings at every angle, REST included): v8i is NOT an uncut
  reference; it was trimmed about the v8 hinge. The SOURCE paddle's outer top side pokes 0.2-0.6 mm into the bay's
  PLANAR side wall at rest (both triggers, mirrored; contact curve y -6.5..-1.6, |x| 9.9..11.2 mm hinge-relative;
  wall plane |x| = 11.139 + 0.190*y - 0.085*z, residual <= 0.043 mm; work/s23/trimdiag.py + sidefit.py). The old
  hinges removed it with the spin trim. About the new hinge the swing is TANGENT to that wall at r 2-6 mm, so the
  swept cutter there is ~0.05 mm deep (trim_deep 0.75 deg). It cannot remove the penetration, and its slivers broke
  the whole exact boolean: two passes hit the same 252 faces, faces 1690 -> 6504, 230 crossings left.
- Fix (closure._side_cut, build_config bay.side_cut): before the spin trim, remove |x| > min over -pad..trim_max of that
  wall plane, minus off_mm 0.15, for gl y >= -6.8 (the top strip behind the wall, i.e. hidden), using a heightfield
  cutter with flat dark caps. The spin trim then only meets the bay floor (y -18..-13, from 20 deg), as for v9b.
- The proof sits with the gates (silhouette v8i vs v9c = no visible paddle geometry removed): see PROGRESS session 24.
- RESULTS s25 (build #1, work/s23/v9c.glb, NOT installed): side_cut worked; crossings 0 vs every mesh incl. btn_l1/r1
  rest+pressed at 0-26 deg (strip_trigger_*.txt TOTAL 0; build: back_shell/body crossings after 0); sweep 0..26 clean;
  pixclip 0 (0/11.5/23/26); checker PASS (15 WARN); identity helper px 0; extras PASS (arm 30.042). FAILS: void revealed
  51 (v9b 70, gate 42; holes 83 vs v9b 41: triggers_100 12, buttons_all 10 face_close:8); silhouette v8i vs v9c 763 px
  xor-eroded (side 143-157 per cam; a solid ~11x13 px v8i-only patch at sideR y351-361 x473-485, lower paddle), vs
  v8i->v9b 5755. Untrimmed-source silhouette NOT run (no budget).

### §32.16 addendum: v9d trim pass >= 1 clipped below the paddle top (session 29, 2026-12-13, Opus subagent)
- Pass 1 of the swept bay trim re-used nearly the same patches as pass 0 and gouged L2's top 0.25 mm. Rule: trim passes >= 1
  only cut below gl hinge-rel y `trim_late_below_mm` (-3.5); the cutter is exact-INTERSECTed with a box (closure._clip_cutter_below).
- floor_relief (bay floor pushed along the motion) removes the lower-back spike but reveals helper geometry: identity
  pure-helper 12.7k px and void revealed 59 (v9c 0 / 51). Kept OFF until the relief is hidden from the identity cameras.
- Crossing gate for a 26-deg trim sweep = 0..24 deg (work/s29/guard.py); 2 back_shell residuals at 25 deg are by design.

### 32.17 v10 (s30): L2/R2 at 23 deg impossible without visible change; L1/R1 axis; evidence fail-closed
- L2/R2 (item 1) IMPOSSIBLE at 23 deg under spec §B -> NO build spent (0 of 3), NOT installed; dualsense.glb stays v9c
  (sha == work/s23/v9c.glb, 142571 glb / 150071 viewer tris). Proof (work/s30, on s26/src0.glb = ORIGINAL paddle + shell at
  the approved v9c hinge gl y 2, z -38): finescan.py (0.1 deg steps): the paddle's LOWER back (paddle-local y -17.4, below the
  hidden top strip) first crosses back_shell at 2.5 deg (L2 == R2); rest gap 0.110 mm -> MAX FEASIBLE ANGLE 2.4 deg.
  vis30.py / vis30b.py (embree ray escape, 1200-2000 dirs, poses 0..23): every lower-back conflict face is VISIBLE
  (shell 153 faces, paddle 125 faces; 0 below 0.5 % escape, 92 resp. 107 above 10 %, best ~45 % straight from below)
  -> no proven-hidden geometry can make room; floor_relief (v9d) and the swept trim (v9c spike) both cut visible geometry.
  Owner decision needed: (a) accept 2.4 deg, (b) accept a small visible change (v9c spike OR v9d back-plate scoop),
  (c) move the hinge (approved hinge would change), (d) an animated back-plate (not original).
- L1/R1 (item 2): the old axis averaged the cap's front+TOP normal (s20) -> 28.7-31.9 deg DOWN. bumper_axis.py: the finger
  face = the front cluster (342 mm2, normal (-+0.081, 0.073, -0.994)); ~vertical in reference bumper_l1_side_f1031.png ->
  axis [0, -0.073, 0.997] (4.2 deg below horizontal). bprobe.py (v9c geometry): 0 crossings vs the paddle 0..24 deg at 1.0
  and 1.2 mm, back_shell clearance 0.022 / 0.005 mm, new body_core_black contacts 61 (v9c axis 175, repo axis 220).
  common.py now [0, -0.073, 0.997], 1.0 mm (next build). The viewer reads ROOT extras.contract_overrides first (rig.js:142):
  patching only node extras changed NOTHING (pressed image 0 px diff) -> patch both (work/s30/v10a.glb = v9c + new axis
  in both places, 1.2 mm). Void on v10a: press_btn_r1 revealed 0 (v9c 1), press_btn_l1 0 (holes 7 vs 3), but buttons_all
  39 vs 26 -> TOTAL 63 > 51 FAILS. Evidence: media/dualsense3d/v10/l1r1_axis_v9c_vs_v10a.jpg (void-test close-ups).
- Evidence integrity (item 3): CONFIRMED the s29 bug: s29 below_v9d2.log + film.log say "3D ready: 150071" = v9c (v9d2 is
  143175 glb tris) -> media/dualsense3d/v9d/{floor_below.jpg, v9d_triggers_grey.mp4} (and probably spike_web.jpg, from
  st_v9d2 via a path) show v9c, NOT v9d2. FIX: widget.resolve() now fails CLOSED (a DUALSENSE3D_MODEL name not in the
  model folder -> no model, no "3D ready" line). work/s30/evid.sh CAND TAG LOG -- cmd: links _v10_TAG.glb, runs, checks the
  single "3D ready: N" != installed 150071 (SAME_GEOM_OK=1 for extras-only candidates), removes the link. tricount.py =
  glb tris (viewer adds ~7500 runtime tris).
- NEXT: owner picks the L2/R2 option. L1/R1: shrink the buttons_all reveal (try 1.0 mm on the new axis, or a 10-15 deg
  axis) with evid.sh + void until TOTAL <= 51, then one FULL build (common.py) and the §E gates; §F deliverables after install.


**32.17 cont. (s31, owner option a).** Back plate 100 % original; the paddle gets ONE smooth relief
(`closure._paddle_relief`, config `polish.bay.paddle_relief`): exact boolean with a cutter = the static surfaces ahead of
the paddle rotated back over the full sweep (24 deg + pad) + 0.3 mm, smin rim blend 1.2 mm, 0.6 mm edge dip, cut faces
in the paddle material, r >= 6 mm (top edge = a cylinder about the hinge). Required depth is large by nature (the plate
sits 0.11 mm behind the paddle, 23 deg at r 18 mm = 7.2 mm of arc): 7.5 mm arc at the tip. The owner's R1 "clipping":
0 R1 pixels inside any shell (rest, v9c pressed, v10a pressed); v9c's 32-deg-down press slides the bumper's lower edge
over the trigger top (paddle -266 px, 0.063 mm apart, no crossing) and widens the dark slot (+188 px); the inward axis
uncovers the trigger top instead (+975 px). Not installed in s31 (cap); build 1/3 running, see PROGRESS s31.

## 70. Windows phase, day 1: setup, platform check, first Windows bugs (owner's PC, Windows 10, 2026-12-13)
PC: Windows 10 Pro 22H2 (build 19045), AMD64, 32 GB; two 1920×1080 screens at 100 % (144 Hz G2411P, 60 Hz Dell
P2219H); Python 3.12.16, PySide6/Qt 6.12.1, Qt WebEngine importable. Portuguese Windows (device names below).
Agent work on branch `windows-phase` (identity M). The agent's terminal ran **as Administrator**; from here every
hardware test and the app run as the owner's normal user, never elevated (owner).

**Platform check** (`tools/platform_check.py`, no ✗):
- Controller (owner's white CFI-ZCT1W) on USB: opens, firmware, MAC, calibration read; **262 reports/s**.
- Controller audio on USB: "Altifalantes (DualSense Wireless Controller)" 4 out and "Auscultadores com Microfone
  (DualSense…)" 2 in, under MME (44.1 kHz, names cut to 31 characters), DirectSound, **WASAPI (48 kHz)**, WDM-KS.
- XInput 1.4 present. libopus missing (expected, §71). Default output: the Realtek speakers.
- Also on this PC: Steam (running), **DSX starts at login** (Run key; kept closed until checklist F).

**Windows bugs found and fixed** (each with a test, `tests/test_windows_traps.py` unless named):
| # | Bug | Fix |
|---|---|---|
| 1 | SDL2 never found: `PYSDL2_DLL_PATH=""` stopped pysdl2-dll from pointing at its own copy; the Mac had used Homebrew's | bundled copy first, system copy as fallback, on both systems (owner, §71) |
| 2 | Every tool crashed when its output went to a pipe or file (cp1252 can't print ✓); CI hid it with PYTHONUTF8=1 | UTF-8 streams on import (Windows only) |
| 3 | Reduce motion always "off" on Windows | SPI_GETCLIENTAREAANIMATION ("Show animations", Windows 10 and 11) |
| 4 | Stopping tracking killed the tracker on the spot (TerminateProcess), losing its minute | waits ≤ 4 s for it to save and exit (Windows only; from the open app it ends at once, nothing to save) |
| 5 | `background_bench.py` imported the Unix-only `resource` | psutil; a trap keeps Unix-only imports out |
| 6 | Mic message named macOS settings | Windows 10 / 11 paths (Mac text word for word as before) |
| 7 | **Speaker → mic test would fail**: speaker taken from MME, mic from DirectSound (MME's cut name had lost "DualSense"); one duplex stream can't span host APIs | host APIs ranked WASAPI → DirectSound → MME → WDM-KS, mic on the output's host API, first that opens at 48 kHz. Now both WASAPI 48 kHz. Mac: first match, as before |
| 8 | libopus lookup could never find a DLL (Python 3.8+ doesn't search PATH for a bare name) | `dualsense_health/native/` first, then beside a frozen exe, then the system |
| 9 | Nothing kept tests from writing the real `HKCU\…\Run` (on the Mac HOME is scratch) | conftest points autostart at a scratch key; the Windows registry round trip now runs (it was skipped) |
| 10 | "Will games see it?" cable line skipped on Windows | SetupAPI (present USB devices): sees 054C:0CE6 |
| 11 | 4K auto-scale restart used os.execv, which on Windows returns to the shell and splits paths with spaces | child process on Windows, execv elsewhere |
| 12 | `test_symlink_loops_and_deep_trees_never_hang` built a ~260-character path: failed whenever pytest's temp folder number grew a digit | one-letter folder names, still 40 deep |

Checked and fine: Windows display scaling never doubles the app's 4K scale (Qt reports logical pixels); Steam is
detected as a possible conflict (process names right); the XInput line says "not visible (normal)" with no
translator.

**Full test suite on Windows 10** (first run, on main's code before the fixes above, 14:19–15:50, **1 h 30 min**,
while the agent also built and tested on the same PC): **706 passed, 5 failed, 10 skipped** (721).
- `test_games_check::test_huge_folder_is_capped_and_fast`: 65 s against a 30 s limit under load; **passes alone**
  (the known timing-sensitive one).
- 4 × `test_view3d_release` / `test_view3d_state`: **real Windows failures in the 3D session's tests**: they read
  the viewer's files with `read_text()` (cp1252 on Windows) and a JS file holds a UTF-8 character. All 71 pass with
  PYTHONUTF8=1 (CI sets it, which hid this). Fix for the 3D session: `read_text(encoding="utf-8")` in
  test_view3d_colourways / _release / _state / _studio (35 calls) and `ui/view3d/demo.py:1280`. Not edited here
  (their files). The viewer itself reads through Qt and is fine.
- Same class of bug in the app's own JSON reads (settings, controllers, notices): harmless for our files (json.dumps
  writes ASCII) but a hand edit in Notepad was taken for damage; now read as UTF-8, BOM tolerated (§71).
- The test process grew to ~4 GB over the run (many app windows in one process); fine on 32 GB, worth a look.

## 71. Windows phase, day 1 continued: packaging, background review, wording, data safety (2026-12-13)
**Packaging (no installer yet).** `packaging/windows/DualHealth.spec` + `tools/windows/build.ps1` (PyInstaller in its
own `packaging` dependency group). One windowed `DualHealth.exe` with three roles (`dualsense_health/launch.py`):
the app, `--tracker`, `--games-check`; control.start, the login item (the exe, not pythonw, when frozen), the Games
page and `running_pid()` use it. Ships only the two models the viewer loads (a test keeps the lists in step).
First build: **632 MB** (Qt WebEngine ~300 MB; translations 54 MB and QML/Quick3D are trim candidates, owner: later).
Smoke test: the exe runs on the simulator (97 MB); `--games-check` printed all four layers through a pipe on the
real controller; `--tracker` with tracking off exits in ~1 s.
**opus.dll (owner):** no vcpkg/VS build tools. At 7C take a prebuilt 64-bit libopus from conda-forge (`libopus`
win-64) or MSYS2 (`mingw-w64-x86_64-opus`), check version and hash, BSD-3 text into CREDITS.md, ask before adding.

**Tracker:** opts out of Windows power throttling (SetProcessInformation ProcessPowerThrottling, execution speed;
Windows 10 accepts it; `DSH_ALLOW_THROTTLING=1` for the 7D comparison). **Watchdog** (all systems): open but no
usable report for 5 s → close like an unplug and reopen (re-reads 0x05 on Bluetooth). **Log off / shut down**
(Windows): a hidden top-level window saves the minute and closes the battery run with handover on WM_ENDSESSION,
before Windows ends the process; the app runs its normal close from a native event filter (Qt calls exit() and the
process dies, so closeEvent never ran), and on aboutToQuit. To confirm with a real log off in 7D.

**Background on Windows, expected differences (code review, to measure in 7D):**
1. A covered window (or one behind a fullscreen game) stays BEHIND, not AWAY: Qt on Windows marks only minimised
   windows "not exposed". If BEHIND costs > ~2 % of one core while a fullscreen game covers it → Windows-only
   "fullscreen window covers ours → AWAY".
2. Log off lost the last minute (fixed above).
3. From source, the tracker is two processes: uv's `python.exe`/`pythonw.exe` are 46 KB launchers. Add both for
   memory. The packaged exe is one.
4. Run-key programs start late after log on: measure; > ~15 s → Task Scheduler "at log on".
5. **Writes on the reader thread:** the minute write, battery writes, events and the **daily backup** all run on the
   reader thread (the tracker's only thread); SQLite may wait up to 5 s on a lock. Windows' HID buffer holds 32
   reports (128 ms at 250/s). Measured here (SSD, suite running): minute write median 0.4 ms / max 0.9 ms; daily
   backup of a 9 MB history (3 months × 4 h/day) 23 ms, ~2.5 ms per MB, so ~50 MB would pass 128 ms. Not changed
   yet; in 7D check whether drops line up with minute boundaries. The clean fix, if needed: a small writer thread.
6. Sleep/resume: History and battery use wall time, so a long sleep ends a run honestly; the watchdog covers a handle
   that goes quiet.

**Wording.** Help, FAQ and the USB/Bluetooth table read true on Windows; the Windows columns hold only measured facts
(USB ~260/s), the rest "to be measured". PlayStation buttons are words everywhere (Cross, Circle, Square, Triangle).
Hind has no ✕ ○ □ △ (nor ▸ ✓ → ● ＋): in a real Windows window Segoe UI Symbol fills them in, but **off-screen Qt on
Windows draws empty boxes**, so screenshots from tools/screens.py show boxes that the real app doesn't. Shortcut
hints: "⌘M / ⌘1–8 / ⌘," on the Mac, "Ctrl+…" elsewhere (`ui/keys.key_text`).

**7E data safety (scratch folder, `tools/data_safety_check.py`, also a test):** settings.json cut off mid-write,
controllers.json zeroed, history.sqlite header overwritten → all three came back with their content (theme, music,
volume; the nickname; history from the daily backup plus the new session), damaged copies kept as `.corrupt-<time>`;
`backups/2026-12-13/` made with history + JSON. 6/6.

**The Mac, change by change:** Windows only: reduce motion, the cable check, throttling, session end, the registry
guard, UTF-8 output, the graceful stop wait, the 48 kHz audio check. Provably unchanged on the Mac (tests pin it):
audio device order, the 4K restart (execv), the Mac's mic / game-folder / table texts. Changed on the Mac on purpose
(owner): SDL bundled first (verify on the Mac), shortcut text ⌘, Cross/Circle words, the watchdog, the Windows
columns' "to be measured".

## 72. Hands-on tests say when you're doing it wrong (owner, 2026-12-13, from the Windows PC)
"Human error cannot precisely send to the same corner, and the test doesn't say if a stick went the wrong way."
Audit of every hands-on test. Already fine:
- centre from flicks (per-stick counts);
- range calibration (labelled "2 of 4 circles");
- drift check and steadiness ("moved → retest");
- trigger range (says "only reached X of 255");
- touchpad (coverage);
- Checkup (live coverage, missing buttons by name);
- Buttons page (untested stay dim).
Fixed:
- **Corner wizard** (`calibrate_card`): each stick is judged on its own.
  - A flick counts once that stick passes 60 % of its travel in a wide 135° wedge around the named corner
    (`flick_status`); the card shows "Left ✓ done · Right …".
  - A stick that went elsewhere is named and asked again ("The right stick went to the bottom-right. Flick it to
    the top-left (it doesn't have to be exact)").
  - The wizard waits for the second stick ("Now the right stick too").
  - It used to count ANY stick past 63 % in ANY direction.
  - The firmware only needs each stick to spring back from four sides, so precision isn't required, but a missed
    stick or a repeated side was silently accepted.
- **Range check** (`sticks`): live "Left 64% · Right 88%" while circling, "Both sticks went all the way round. Press
  Done." Under 90 % coverage the badge is "Range · retest" with "Not all the way round", not "worth a look" (which
  read like a weak stick).
- **Bounce test**: live "Tap Cross about 20 times. 12"; "Tap only one button" when it hears two.
  - Verdict on the contact only (bounces, impossibly short presses), never on tapping exactly 20.
  - Fewer than 10 taps = "not enough to judge", a retest (`diagnostics.buttons.chatter_summary`, `MIN_TAPS`).
- **Motor check** (Triggers): a trigger pressed past 40 during the hands-off check → "Motor · retest", "L2 was
  pressed during the check".
- **Haptics check**: resting vibration over 15 mg (held or moving; a table reads ~3) → "retest", "The controller
  wasn't still".
Tests: `tests/test_hands_on_feedback.py` (9). To confirm on hardware (Windows PC, 7B): TOUCH_LIMIT 40 and
REST_MAX_MG 15 against real readings.

## 73. Minimal top, plain background, no hint text, clean theme switch (owner, 2026-12-13)
- **Sound when switching light/dark** crackled. Restyling every widget held Python for ~50 ms, and the audio
  callback (Python, latency "low" ≈ 10–20 ms) underran. Two fixes:
  - `sound/mixer.LATENCY_S = 0.08`: it rides out such a stall, and a click is still instant to the ear.
  - `MainWindow.toggle_theme` restyles 30 ms after the click, so the click's sound starts cleanly first; the
    settings write happens after the visible change.
- **Background**: the blue light pools (haze) and the dust are removed. Only the flowing lines stay, in neutral ink.
  The Overview orbit's blue glow and dot are neutral too. Cheaper as well: no haze image, no 120 dots.
- **Navigation**: the section bar is replaced by one dropdown (`ui/page_menu.py`).
  - A glass pill at the top centre ("STICKS ⌄") opens a list of every page, with Help and Settings after a
    hairline.
  - The top right keeps only light/dark.
  - Same API as the old bar, so L1/R1 (sections only), Ctrl/⌘ 1–8 and `go()` are unchanged.
  - Input in the list: mouse; keyboard (Up/Down/Enter/Esc); controller (Options opens, D-pad moves, Cross opens a
    page, Circle closes).
  - An open list takes the controller on every page, even Buttons.
- **Bottom-left hint text removed** ("reads too AI"). Its content moved to where it's needed:
  - tooltips on Check drift / Check actuators / Check motors / Check motion;
  - the Buttons counter starts as "PRESS EVERY BUTTON ONCE";
  - the FAQ gets "Are there keyboard shortcuts?";
  - the controller-navigation answer is updated;
  - Ctrl/⌘M is in the Sounds row;
  - "works alongside Steam…" was already an FAQ.
  Passing messages (History's "Saved …") use the soft pill at the bottom centre (`MainWindow.toast`). The page
  `hint` labels still exist (tests and tools read them); the window just doesn't show them.
Tests: `tests/test_page_menu.py` (6). `test_sizes` is updated (the narrow window keeps full page names now).
Screenshots: `<local media folder>/ux-fixes/menu/`.

## 74. Sticks centred; menu without the dot; centring tool (owner, 2026-12-13)
- Sticks:
  - The dials sat high: a 190 px slot under them was reserved for the instruction/flow card even at rest.
  - Now the slot is one line (52 px) at rest and is mirrored by a spacer above (`top_pad`, + the chip row), so the
    dial itself sits in the vertical middle and is bigger.
  - When a flow card opens, slot and spacer grow together (animated with motion on), so the dials shrink in place.
    On short windows the spacer gives way first (DIALS_MIN 300).
  - Sized from the visible (viewport) height via an event filter, since the page's own height can exceed it.
  - Result chips still never move the dials.
- Menu: the current-page dot is removed; the highlight alone marks it.
- `tools/centre_check.py`: the content centre vs the page centre, every page × sizes. Before this round it flagged
  Sticks (+98 px at 930×600), Touch & motion (−40), Buttons (−36), and Help/Settings top-aligned on big screens.
- Tests updated: `test_fix_sticks_round` checks centred + "only shrinks, never pushed down"; one-place-for-the-
  instruction is now measured relative to the dials.

### §32.17 addendum (s33): relief "scratches" were cutter UVs, fixed post-export
The v10 `_paddle_relief` boolean faces inherit the cutter's UVs (~600x the paddle texel density, whole-atlas span), so
three.js squeezes the white-shell albedo + normal map into streaks and the exported TANGENTs are garbage. Not z-fight,
not normals, not original grain (orig paddle albedo uniform [38,38,48]). Fix = work/s33/fixuv.py on the exported GLB:
planar-project relief-only vertices into one uniform paddle patch of the same atlas (same material, colourway-safe) and
recompute tangents. Rule: any boolean that adds VISIBLE faces must set their UVs (project from the source surface or a
uniform patch) and the tangents; check with uv-density ratio new/old faces (must be ~0.05-5, not 1e5).

### 32.18 Controller light profiles: engine + viewer + demos (session 34, 2026-12-13, Opus subagent)
Owner: "add these options, since this will all be in the app for the person to decide and test." Integration
note for the app session: **docs/3d/LIGHT_PROFILES.md** (API, per-tick OutputState mapping, send rates,
lightbar_setup once per connection, persistence, what needs a real controller).
- **Engine** `src/dualsense_health/lights/profiles.py` (pure, deterministic): `evaluate(profile, t) -> LightFrame`
  (lightbar_rgb, player_leds_mask, player_brightness_level 0..2, mute_led 0/1/2); `LightFrame.output_fields()` ->
  OutputState kwargs; `LightDriver` (rate-gated + dedup), `frame_rate_hint` (0 static / 30 slow smooth / 60 edges);
  to_dict/from_dict with validation. Lightbar: steady, breathe, pulse, blink (duty, 2-colour alternate), cycle
  (hue or colour list), fade_out, off. Player LEDs: static mask, player 1-5, all_on, off, sweep, blink + low/medium/
  high. Mute: off/on/pulse. Presets: ps5_default, pairing, charging, low_battery, rainbow, stealth, sunset, focus,
  ps5_player_2/3/4 (basis per preset in the note).
- **Player masks** from Linux hid-playstation `dualsense_set_player_leds()`: P1 00100, P2 01010, P3 10101,
  P4 11011, P5 11111 (symmetric: unaffected by the §33.4 bit-order assumption).
- **Brightness byte** (byte 42): 0 high / 1 medium / 2 low per community drivers: UNVERIFIED, isolated in
  `PLAYER_BRIGHTNESS_BYTES`.
- **Payload** (state.py): + `player_brightness` (0..2, default 2) and `light_anim` (animation stream: no cross-fade).
  `StateAdapter.light_anim`, `widget.update_from(..., light_anim=)`.
- **Viewer**: lights.js `Light.set(c, instant)` for animation streams (a blink stays a blink; user colour changes
  keep the 150 ms fade), `LED_LEVELS = [0.18, 0.45, 1.0]` (estimate). rig.js: `SmoothAnalog` no longer keeps the
  loop at full rate for renderLag after a payload whose analog values didn't change (`Track.changes`): before it,
  any payload stream (e.g. a 30 Hz breathe) rendered at 60 fps. Measured (native demo): static 0 fps; breathe 30 Hz
  send -> 21.7 fps; sunset cycle 19.7; 3 Hz blink 5.9 (edges only); pulse 28.8 (before the rig fix: 60 / 59.3 /
  27.8 / 56.6).
- **Native demo**: G / Shift+G presets, V lightbar mode, B LED brightness, O off; `--light-preset`,
  `--cycle-light-presets`, `--light-profiles-record`, `--light-profiles-shots` (demo_light_profiles.py).
- **Web demo** (work/play_v10): "Controller lights" panel (preset, colour, mode, speed, LED preset, 5-bit custom mask,
  brightness, mute; collapsible), `js/lightprofiles.js` = demo-only JS port; `test_js_parity` runs it under node
  (every preset + mode variant, 428 instants each: masks/levels exact, RGB within ±1). lights.js/rig.js re-copied.
- Evidence: <local media folder>/dualsense3d/lights_v10/ (light_profiles_cycle.mp4 + .json, record.log, stills/
  player_leds_sheet.png, web/*.png). Model untouched (157,221 tris incl. non-indexed; web counter 149,856 indexed).

### 32.19 Final optimisation check + package clean-up + implementation package (session 35)
Package clean-up + final perf gate + implementation package (session 35, 2026-12-13, Opus subagent). Backup GLBs (v1-v9c, sdf_v0, _v6_candidate, _v6g_test; 8 tracked, 6 untracked) moved to ~/side-projects/dualsense-3d-src/archive/model_backups/ (README); demo.py/demo_lights.py/demo_light_profiles.py moved to src/dualsense_health_dev/view3d/ (not shipped; run: uv run python -m dualsense_health_dev.view3d.demo, new --final [JSON] --soak S gate). Wheel 209.2 MB -> 15.9 MB (sdist 209.2 -> 15.8), only dualsense.glb + CREDITS.md ship; no reference/, media, pycache or dev package. New test test_view3d_release::test_package_ships_only_what_the_3d_view_needs. Tests: 214 passed (view3d_* + light_profiles + audio_lights). Perf numbers: docs/handoff/DUALSENSE_3D_PACKAGE.md section 5 (raw: ~/side-projects/dualsense-3d-src/work/perf_final_20261213). Playable demo: JS/colourways/vendor byte-identical to the app, label -> v10f, launcher serves sha 7ff011cd; Playwright re-check NOT run (playwright module not installed in any reachable Python). Package: docs/handoff/DUALSENSE_3D_PACKAGE.md (+ README), copy <local media folder>/dualsense3d/DUALSENSE_3D_PACKAGE.md. Nothing committed: the app session commits the moves (package section 10). No pyproject change needed.

## 75. UX exploration and its fixes (2026-12-13, evening)
Report: `docs/ux-explore-2026-12-13.md`. Every page and flow was explored at 4 sizes in both themes: 33 findings
(P1 2, P2 16, P3 15), no crashes, no tracebacks, no Qt warnings. Fixed in parallel by three helpers (brief:
`notes-incoming/BRIEF-explore.md`; per-finding detail: `notes-incoming/explore-shell.md`, `explore-flows.md`,
`explore-pages.md`):
- **P1:**
  - Help answers scroll into view; the USB/Bluetooth answer is a third shorter.
  - A steady stick that rests off centre says "Steady · rests 5 % low" with a pointer to Fix (it used to say
    "Drift · good"), the same line the Overview chip uses (2.5 %).
- **Frame:**
  - The action row is centred at the bottom; the menu label and list are centred.
  - ACCENT is neutral ink everywhere (only GOOD/WATCH/BAD keep colour).
  - One message pill (toast + hold cue).
  - L1/R1 from Help/Settings go to History/Overview.
  - Ctrl+1–9 = Overview…Help, Ctrl+, = Settings.
  - The offline/PS4 veil and the registration sheet fully hide the page.
  - Auto-scale from 1.25 on QHD, never on top of OS scaling.
- **Pages:**
  - One quiet idle line under each hero; no reserved top line.
  - Haptics capsules labelled and filled live.
  - Triggers: bigger glyphs, reserved rows, "start point".
  - History: a centred 1100 px page with each dot fixed to its text; Export at the end of the page.
  - Checkup result: "Grade A · 2 skipped".
  - Buttons: one column; the parts still to press pulse and show their name on hover.
  - Touch: a tilt dial beside the pad.
- **Flows:**
  - Card button rows centred as a group; the "Temporary" badge is gone (the footnote says it).
  - Help/Settings centred vertically.
  - Volume folded into the Sounds/Music rows; "Show data folder".
  - Help reordered by need.
  - Shorter wording; the wrong-flick message names both sticks.
- **Sound & light** (#17) was not touched: a ready note for the Windows session is in `explore-pages.md`.

## 76. Owner's polish before the 3D session (2026-12-13, late)
- **Hover is visible.** Secondary pills fill with a soft tint and their outline turns to ink; primary pills get a
  soft halo. Menu rows get a clear tint.
- **Sticks "focus" kept.** The owner liked the dials stepping back when a fix card opens, so it's kept on purpose.
  - At rest the dials are as big as the window allows.
  - Opening a card shrinks them smoothly (`_focus` 0→1, animated); closing it restores them exactly.
  - This replaces explore #6's "never change size".
- **Background lines** are a bit more present (alpha ~0.085–0.09, was 0.04–0.05), still neutral and subtle (PS3
  waves).
- **Page list is frosted glass.** It grabs the page behind as it opens, blurs it (repeated smooth down-scaling) and
  adds a translucent veil, a sheen and a fine edge. There is no solid colour any more.
- **Overview "Signal … Hz" is calm.**
  - The rate is smoothed (EMA), rounded to 10 Hz (5 under 100), and changes at most every 2 s; a state change shows
    at once.
  - The healthy threshold depends on the link: USB > 200, Bluetooth > 40.

## 77. Hand-over to the 3D session (next session starts fresh)
State of the app on `main` at this point:
- §56–§76 cover everything since the Mac phase. The Windows work is on the `windows-phase` branch: USB parity done
  on Windows 10, Bluetooth in progress, 690 reports/s. It merges `main` regularly and renumbers its notes after §77.
- The 3D package is ready: `docs/handoff/DUALSENSE_3D_PACKAGE.md`, from the 3D session, which owns `ui/view3d/` and
  the light profiles in `src/dualsense_health/lights/`.
  - The Overview orbit (`widgets/glyphs.OrbitView`) is the placeholder the 3D view replaces.
  - Keep its slot behaviour: the status chips stay centred under it, and nothing re-flows while a Checkup runs.
- Design rules to keep:
  - minimal, centred, symmetric;
  - one dropdown for navigation;
  - no hint text;
  - neutral ink, colour only for status;
  - one quiet idle line under each hero;
  - action row centred at the bottom;
  - nothing jumps; messages fade;
  - plain words (good · worth a look · needs attention · retest);
  - text with room to breathe (`prose()`).
- Tools to check work: `tools/centre_check.py` (centring), `tools/frame_bench.py` (fps), `tools/screens.py`,
  `tools/platform_check.py`.
- Open items:
  - The Sound & light note goes to the Windows session (#17).
  - Audio device re-read after a controller restart: verify on the Mac (Windows already re-reads).
  - Windows: Bluetooth speaker, range calibration over Bluetooth, background measurements (7D), games (F),
    packaging.

## 78. Windows 10, USB parity (checklist 7B, owner's controller, 2026-12-13)
(§72 is the Mac session's hands-on feedback fixes.) Owner's white CFI-ZCT1W on the cable, Steam and DSX fully
closed, everything run **as the owner's normal user** (checked: not elevated; started through Explorer from the
agent's elevated terminal). The hands-off checks were run by the agent: the real app driven from a script, or the
headless tools; the owner did the hands-on parts in the app.

| | Windows 10 | Mac (§28.3, §31, §47, §64, §27) |
|---|---|---|
| Input reports (History minutes) | **15 009–15 036 / min = 250/s, 0 dropped** in every minute (~12 min) | 15 010 / min, 0 dropped |
| Report timing (internal check) | every 4.05 ms ± 0.11, 0 % lost | 4.05 ms ± 0.11 |
| Command response | **9.3–9.5 ms** (3 runs) | 11.3–11.8 ms |
| Internal check | all healthy, 3/3; motion 1.04 g, gyro offset 0.04 °/s | all healthy |
| Checkup, hands-off | **grade A**, 6.4 s, outputs restored (2/2) | A, ~6.5 s |
| Sticks at rest / drift | L 129·129, R 128·127; drift 1.6 % / 1.8 % "good", jitter 0 | L 128·129 |
| Range / full travel | 0–255 on all four axes; Range · good both | same |
| Buttons | **all 19**, PS too (Game Bar didn't take it) | all 19 |
| Triggers | 255 both; motors 9/9 positions each | 9/9 |
| Touch | covered 100 %, two fingers, click | — |
| Motion / steadiness | good / good (hand-held: needed a second try) | — |
| Quick fine-tune | 1.6 → 0.0 %, 1.8 → 0.0 %, "Temporary" | same flow |
| Undo / Esc mid-wizard (controller restart) | off USB in 0.05 s, **back in 2.2 s**, saved calibration back (drift re-measured 1.6/1.8 %) | ~2 s |
| Esc while measuring | "Cancelled. Nothing was changed.", no restart | same |
| Centre from flicks → **Keep permanently** (owner's choice) | L 1.6 → 0.0 %, R 1.2 → 0.1 %, **"Saved + verified"** after the restart | verified (§46) |
| Rumble (IMU) | L 182–197, R 182–227 mg, rest 3–8 mg | 118–159 mg per side, rest ≈ 4 |
| **HD haptics, WASAPI 48 kHz (#15)** | **L 19–28 / R 55–60 mg**, "HD haptics respond" | ≈ 14 / 58–62 mg |
| Lights, mute LED, mute switch | all steps accepted and restored; status bit follows mic mute | same |
| Speaker | chime heard by the owner | heard |
| **Speaker → mic loopback** | **1000 Hz exact, SNR 67 / 56 / 59 dB** (first real numbers on any system) | never measured (mic permission) |
| Headphones | **untested: no wired headphones** | — |

Not done yet: the 4-corner wizard → Keep and range calibration → Keep (waiting for §72's wizard fixes), and
headphones. Covered by measurement instead of by hand (owner): trigger effects (same output report as the motor
test), the bounce test (app logic on reports that arrive with 0 drops).

**Bug found and fixed: the speaker → mic check failed on Windows** ("Unanticipated host error", with a stale
"WDM-KS" message). The loopback plays and records on a worker thread; a WASAPI *callback* stream (sd.play, playrec)
only starts on a thread with COM initialised, and PortAudio does that only for its own threads. Reproduced silently
(volume 0): fails on a worker, starts after CoInitializeEx; a blocking-write stream did not fail, nor MME. Fix:
`haptics.audio.audio_thread()` around the worker's audio (COM set up and balanced; no-op elsewhere). The app's own
sounds (MME, PC speakers) and HD haptics (main thread) were not affected. **Rule for new code:** any thread of ours
that starts audio runs inside `audio_thread()`.

**Also found:**
- A hand-held "hands-off" check can come out wrong: one haptics run gave "HD haptics weak" because the resting
  measurement read 17 mg (the controller wasn't still). Part of the gaps list behind §72.
- `sounddevice`'s callback sets the shape of a NumPy array, which NumPy 2.5 deprecates: harmless warnings in tests
  today; a future NumPy could break it (watch sounddevice updates).
- Status chips (`ui/design.py` Chip) become top-level windows for a moment when created without a parent; Windows
  logs "Unable to set geometry … ChipClassWindow" four times at start-up. Not yet fixed (owner told).
- The platform check's 262/s counts the reports already waiting in the buffer; the real rate is 250/s.
- Windows-only fixes from this session: §70, §71 and above. Mac suite on the branch: 778 passed; the one real
  failure (ULONG is 8 bytes on macOS) fixed with fixed-size fields.

## 79. libopus on Windows (owner's OK, 2026-12-13)
For the speaker over Bluetooth (§50) Windows needs its own libopus. Owner's rules: no vcpkg or VS build tools; a
prebuilt 64-bit build from a reputable packager of the official source; check version and hash; licence in CREDITS.
- Both candidates ship the latest upstream, **Opus 1.6.1** (Xiph, released 2026-01-14): conda-forge `libopus`
  1.6.1 (no hash or file list on its page) and **MSYS2 `mingw-w64-x86_64-opus` 1.6.1-2 (chosen)**: published
  package SHA256 `fae981c5…2154fd8c04`, matched by the download.
- `native/libopus-0.dll`, 500 KB, x64, imports only KERNEL32.dll and msvcrt.dll (both part of Windows: nothing else
  to ship), reports "libopus 1.6.1"; DLL SHA256 `e602e0f7…42acc4`, pinned by a test. BSD-3-Clause text in
  `native/LICENSE-opus.txt`, source and hashes in CREDITS.md and `native/README.md`.
- No code change: `bt_audio` already looks in `native/` for `libopus-0.dll`; the PyInstaller spec ships `native/`
  (a test runs its `package_files()`). Platform check: "✓ libopus (Bluetooth speaker): found".

## 80. Windows audit and stress, before Bluetooth (2026-12-13)
Owner: "audit everything, stress test it to see if Windows fails on things the Mac didn't, create traps; if all is
okay and the calibration is stable, move on to Bluetooth." Everything run as the owner's normal user, controller on
USB, flat and hands off.

**Restore an earlier calibration (7B):** restored the pre-Keep values temporarily (read back identical; 0.8 / 1.1 %
off), Undo → restart → today's saved values back, value for value.

**Stress on the real controller** (`scratchpad stress_hw.py`, checkups, internals, games):
| | Result |
|---|---|
| open / read / close ×50 | 0 failures, ~110 ms each, no handle leak |
| reading during 200 feature reads + 1500 output reports | 250/s, **0 dropped** |
| calibration: 20 reads; 10 temporary nudge + restore | identical; 10/10 exact |
| controller restart ×8 (Undo's path) | back in **1.81–1.83 s**, saved calibration intact, no handle leak |
| internal check ×20 (+×10 after the fixes) | all healthy; response 9.07–9.37 ms (Mac 11.25–11.69) |
| hands-off Checkup ×10 (+×5) | grade A every time, outputs restored, both sticks "centred" |
| games checker ×10 beside the app's reader | all layers good; our reading 250/s, longest gap 16 ms |
| controller sound after restarts | **failed 40/40 before the fix; 40/40 after** |
Calibration stable: rest L 127.0/128.0, R 128.7/129.0 (±0, 10 s), "centred" in every Checkup since the Keep.

**Found and fixed (each with traps that fail without the fix):**
1. **Controller sound dead after any restart or replug until the app restarted** (Windows). Windows brings the
   controller's sound devices back **8–12 s after the controller** (HID 1.8 s) and **renumbers** them (#5 → #6,
   #15 → #20 seen); PortAudio's list, read once, then opens nothing. Fix: a real USB connect marks the list stale;
   the next pick checks the best device and, if it no longer opens, re-reads PortAudio (the app's music stream is
   closed and reopened around it); meanwhile the tests say "still starting… try again in a few seconds". Verified
   in the real app: right after Undo the message, 15 s later HD haptics respond on the new device number. Windows
   only: **Mac to check whether a replug has the same problem.**
2. **A JSON file saved by Notepad as "ANSI" crashed the app and the tracker at start** (the §71 UTF-8 read raised
   UnicodeDecodeError). Now UTF-8, then cp1252 (the edit is kept; next save writes UTF-8), else kept aside and the
   backup used. Traps: ANSI / BOM / UTF-8 open as written; invalid bytes, UTF-16, torn, zeros → backup.
3. **From source, a tracker started by the app quit at once** (Windows): the venv's python.exe is a launcher that
   runs the real Python as a child; the pidfile held the launcher's pid. The tracker accepts its parent's pid.
   (Packaged exe and login start unaffected; the bug predates this branch.)
4. A test ran platform_check, which opened the real controller and read the real Run key: `--no-hardware`.
5. The logoff window's `stop()` could raise in the tracker's cleanup (untyped PostMessageW): typed, never raises.
6. Build script and messages still asked for `opus.dll`: one list `bt_audio.WINDOWS_OPUS`, shipped name first.
7. Two tracker tests waited with a fixed 50 ms sleep: they join the thread (32/32 ×3 at 100 % CPU).
8. The aboutToQuit tidy close also ran on the Mac though decided for Windows: Windows only now.
Also: `tools/games_stress.py` crashed on Windows in its macOS-only last part (gated).

Audit (independent review of every change on the branch) found nothing wrong in: session end (hidden window,
handshake, Qt filter), power throttling, SetupAPI, reduce motion, audio_thread COM balance, host-API picking,
libopus loading, the PyInstaller spec, autostart quoting, launch roles, the 4K restart, encodings.
Right-hand rumble read 62–70 mg in the later runs (182–227 mg earlier today; left ~160–190 throughout). Checked:
not the code. This morning's code (93f07ff, before every fix) reads the same 67 mg on the same table now; the
vibration mode is fixed by the firmware. The IMU sits nearer the left motor and the reading depends on how the
controller lies (§28.3). Verdict "good" (13–16× resting) on a hard flat table, twice. The old-code run said
"worth a look" only because the rest was noisy (11 mg vs 4–5): the §72 rest-quality gap.

## 81. Windows 10, Bluetooth (checklist 7C, owner's controller, 2026-12-13)
Paired with the in-app Windows 10 steps (`troubleshoot.connection.pairing_steps`, verbatim). App and tools run as
the normal user; Steam and DSX closed. The full test suite ran in the background during these checks, so timing
numbers here are provisional (re-measured on a quiet PC in 7D).

| | Windows 10, Bluetooth | Windows USB (§78) | Mac Bluetooth |
|---|---|---|---|
| Report | 0x31, 78 bytes, all distinct (no repeats, sequence steps all 1) | 0x01 | 0x31 |
| Reports / s | **~690**, 0 lost (app's LinkStats: 697/s) | 250 | ~66 |
| Gap between reports | median 1.25 ms, p99 ~4 ms, max 25–28 ms | 4.0 ms | ~15 ms |
| Command response (internal check ×3) | **5.4–5.9 ms**, slowest 28 ms | 9.1–9.2 ms | — |
| Checkup hands-off ×2 | grade A, outputs restored | grade A | |
| Internal check ×3 | all healthy (temporary calibration write/restore works over BT) | all healthy | |
| Motors (Haptics check) | 214–228 / 133–147 mg, good | ~160–190 / 62–70 | |
| HD haptics (Haptics check) | **72 / 143 mg**, 0 of 92 packets skipped (after the fix below) | 15–28 / 44–60 | works |
| HD patterns (Sweep, Rain) | 470 / 42 mg; 0 of 432 skipped, worst 2.3 ms late | | |
The Mac session explains the Mac's ~66/s as a macOS Bluetooth link-mode limit; Windows on this PC runs the link
about ten times faster, so the cross-platform numbers differ by design, not by fault.

**Found and fixed:** the Haptics page's check played its HD step through the USB audio device only. Over Bluetooth
there is none, so nothing moved and it said "HD haptics weak" (4 / 6 mg = resting). Shared code since the first
snapshot, so the Mac had it too. Now `_check_hd()` uses the pattern buttons' `BtHapticsPlayer` (report 0x32) on
Bluetooth, USB audio otherwise. The Checkup uses classic rumble only: unaffected.

**Speaker over Bluetooth** (`tools/bt_speaker_demo.py`, standard format, libopus 1.6.1 from `native/`): three soft
notes heard by the owner; 89 audio reports, 0 late, slowest write 0.7 ms; light and speaker restored, reporting
normally after (longest gap 32 ms).

**Hands-on inputs over Bluetooth** (owner pressing, raw reports logged): all 15 buttons incl. PS, mute, touchpad
click, L3/R3; D-pad N/E/S/W; L2 and R2 to 255; sticks 0–255 on every axis (right X peaked at 251); touch across
x 20–1900, y 23–982 with two fingers. Same as USB.

**Quick fine-tune → Undo over Bluetooth:** fine-tune worked (left 1.7 % → 0.0 %, temporary). Undo's restart then
took the controller off the PC: it reconnected to **the Mac it was also paired with** (owner). Re-paired to the PC
(remove + add in Bluetooth settings); calibration read back == saved, value for value: the temporary change was
dropped as Undo should. The Mac will likely need to pair it again. **Fixed:** the card waited on "Restarting the
controller…" forever. Over Bluetooth, after 8 s it now says: press PS; if it's paired with another computer it may
have connected there, pair it again here. It still finishes normally if the controller comes back. USB unchanged.
Trap: both transports, with and without the controller returning (fails without the fix).

**Classic rumble latch:** a normal close stops the motors at once (3.4 mg after). A crash (no cleanup) leaves them
buzzing, and the controller stops them by itself **~5 s** after the last report (380 mg until 4.2 s, 4 mg from
6.2 s). Nothing stays latched.

**Noted:**
- At ~690/s the Bluetooth sequence counter (4 bits) wraps every ~23 ms: a dropout of 16+ reports in a row is
  invisible to the "lost" count (at 250/s on USB its 8-bit counter covers ~1 s). The sensor timestamp could catch
  it; to look at with the timing tests (7D).
- The left stick rests at 127/126 over Bluetooth (drift "1.8 % off centre", good) against 127/128 over USB
  ("centred"). To compare directly on the cable.

### §72 retests on Windows (USB, owner's hands, 2026-12-13)
- **Corner wizard:** a stick pushed the wrong way on purpose → the warning appeared (§72 fix confirmed). Results
  twice: left 0.8 %, right 1.6 % (the right didn't improve; "7.5 % off" before once = a thumb still on it). Worse
  than the saved calibration (Checkups "centred" both), so **Undo**; calibration == saved after. Keep → save →
  verify was already proven with Centre from flicks (§78), same save code. Once the wizard card vanished without a
  Keep (calibration == saved); not reproduced with a 2 s screen capture running.
- **Range calibration → bug found and fixed.** Still moving the sticks when the circling ended, the automatic
  re-centre averaged the moving thumbs in (only its last 0.4 s had to be still), wrote centres off by up to 700
  (RX 2004 → 1317, RY 2085 → 2538; sticks at rest 148/164 and 170/93), then waited on "Re-centring… thumbs off"
  forever (its 25-count limit never met again, no cancel). Temporary only: permanent memory LOCKED; a replug restored
  the saved values exactly. Fix (`ui/pages/fine_centre.py`, also Quick fine-tune): the whole window must be still; a
  rest >12 counts off is a thumb, never corrected; after 15 s it puts back its starting values and says so; the range
  card then says the centre wasn't re-tuned. `tests/test_recentre_guard.py` (6, all fail without the fix).
- **Retest with the fix**, moving the sticks on purpose after the circling: re-centred to 128·128 on both, no hang;
  range 101 % both. **Kept** (owner): saved, restarted, values read back (LX 1996 LY 2076 RX 1993 RY 2074; edges
  LL 557 LT 673 RL 542 RT 723 LR 3492 LB 3473 RR 3458 RB 3473), range check good, hands-off Checkup ×3 grade A,
  both sticks "centred".

### Windows picks the controller as a sound device (owner, 2026-12-13)
"Windows assumed it's a sound output right after connecting." The Kernel-PnP log shows why: plugged into a USB port
Windows hadn't seen it on, the controller gets **new** sound devices (10 s after the plug), and Windows then made it
the default **microphone** and **calls speaker** (Core Audio read: speaker Realtek, microphone / calls speaker / calls
microphone = DualSense). Two changes, never touching Windows' settings:
- **The app's own sounds can't end up on the controller.** `sound.mixer.pick_output` already skipped the controller,
  but its fallback took the first output, "Microsoft Sound Mapper", which plays on Windows' default, i.e. the
  controller when Windows picked it. Aliases (Sound Mapper, Primary Sound Driver) are now skipped.
- **The app says so**, once, 15 s after a USB connect (`diagnostics/windows_audio.py`, read-only Core Audio via
  ctypes): "Windows made the controller your PC's microphone. If you didn't mean that, change it in Windows' Sound
  settings." Again only if Windows' choice changes. Seen in the real app.

### Bluetooth reconnect: one stored computer, saved only by a normal power-off (owner, 2026-12-13)
Owner: "Windows shows it as paired but PS only blinks; the only fix is remove device and pair again." Feature 0x09
holds the controller's MAC (bytes 1–6), its class (7–9, 0x002508 gamepad) and **the one computer it reconnects to**
(bytes 10–15, little-endian). Read after the problem: `1C:F6:4C:49:1A:65`, not this PC (`8C:88:2B:44:E2:86`), i.e.
the Mac. Re-paired → 0x09 = this PC; held PS 10 s (normal off) + PS → reconnected by itself; then Undo's restart
over Bluetooth → dropped (HidBth "went out of range", 20:20:09) and came back by itself, streaming ~650/s.
**Cause:** a fresh pairing is only stored at a normal power-off; our restart before that loses it and the controller
falls back to the previous computer (twice today). Windows lists it as "paired" (Windows remembers it; only "Remove
device" is offered because the controller starts the connection). Undo stays a restart (works with a stored
pairing). Wording: pairing steps gain "4. Turn it off once (hold PS 10 seconds), then press PS" and "reconnects only
to the last computer it was paired with"; the Undo hint covers the blinking case.

**Will games see it? (Windows, Bluetooth, Steam closed):** input device good; SDL "recognised as a PS5 controller"
with touchpad and motion (SDL 2.32.10); XInput "not visible (normal)" with the translator tip. Live button test and
the Steam-open pass: checklist F.
**Translator:** not built. Researched in §45/§46 (ViGEmBus is retired but still installs; `vgamepad` drives it);
deferred by the owner until after the checklist. The FAQ now asks "Does it work with Steam Input, DSX or DS4Windows?
Yes…" (side by side, not a replacement).

### Background tracker on Windows: the black window (owner, 2026-12-13)
After "Background tracking" was switched on, the tracker was gone twice with no log and no crash record. Cause: the
switch started it DETACHED; from source, `.venv\Scripts\python.exe` is a launcher, and the real Python it starts got a
NEW, visible console window ("…\.venv\Scripts\python.exe"). Closing that window kills the process outright (old
flags: 1 visible window; repro below). Fix: `control.windows_flags()` = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP; the
login start already used pythonw. Also new: `tracker.log` (every start / skip / stop / error, last 200 lines). Checked:
started by the switch's code it survives the starting script and an app open + close, takes the controller over when
the app closes (CPU 1–3 % of one core, 23 MB), and `control.stop()` with no app open lets it save and log "stopped
normally". Not caused by the test suite (tests only stop their own children).
Bluetooth rate: macOS keeps the link in a ~15 ms slot (~66/s); Windows with this adapter gives ~1.25 ms (~690/s);
same full report, nothing lost; the app window costs ~1.4 % of the PC at that rate.

### Bluetooth lost count and checklist D (2026-12-13)
History logged ~150,000 lost a minute out of ~37,000 received for one fresh Bluetooth link (20:18–20:19). The 4-bit
counter is unwrapped with the controller's clock; at Windows' ~690/s, 16 reports are only 23 ms, and a controller
clock that leaps ahead was read as hundreds of losses. Now (recorder._bt_step/_bt_unwrap, internals.link_check) a jump is only
unwrapped when it is 100 ms+ AND, over the session, the controller's clock hasn't run more than 0.1 s ahead of the
computer's (a running, slowly decaying total; a single step's computer time can't be used: a reader that fell behind
reads a backlog in one burst, the Mac's throttled-tracker case, and a per-step check missed real losses there, caught
by test_losing_16_bluetooth_reports_in_a_row_is_still_counted after the merge). The learnt spacing can't go under
0.5 ms. The Mac (16 reports ≈ 240 ms) keeps its 16-lost unwrap. The two bad minutes in the owner's History were
set to 0 lost (backup: history-backup-before-bt-fix-2026-12-13.sqlite beside it).
Checklist D done: hand-overs 0–1 s with no gap and one battery run; login start proven by running the Run-key command
as the normal user (the owner preferred not to sign out); tracker over Bluetooth 3 min: 116,200 reports, 2 lost.
Gotcha for tools: `control.stop()` is the Settings switch turned OFF (it clears the setting and the login item); to
restart a tracker, call `control.start()` afterwards.
UI note from the merge (for the UI pass, 7G): on Windows the menu pills' "⌃" (Audio ⌃, Lights ⌃) draws as an empty
box, though the same font draws it in a plain painter; pre-existing. Main reintroduced ✕ ○ in the Settings row and the
Help hint; the Windows branch keeps the words (Cross, Circle) from 684ffd2 (the app's fonts lack those symbols).

### Range calibration over Bluetooth works (owner's controller, Windows, 2026-12-13)
Never tried on any system before (the Mac gated it as untested). The range commands (report 0x82) were the one
calibration path still sent without the Bluetooth CRC; with it (`_set_feature`), over Bluetooth, permanent memory
LOCKED throughout: range begin acknowledged (83 01 02 01), 20 s of circling (6,184 reports, 0–255 every axis), range
end acknowledged (83 01 02 02). It took effect, temporarily: left end-points moved by 1–8, right by up to 128 (RR
3458 → 3586, RT 723 → 696); centres untouched; reach afterwards 0–255 on all four axes. Undo = restart over Bluetooth:
back by itself, all 12 values equal to the saved calibration. (The right stick rests at RY ~131 with the saved
calibration too: the stick, not the test.)
App: `device.BT_RANGE_ON = {"win32"}` / `bt_range_ok()`: range calibration over Bluetooth on Windows (temporary, with
Undo); Keep says to plug in the cable first (`range_card.KEEP_NEEDS_CABLE`) instead of asking and then refusing. The
centre wizard (0x82 centre steps) stays on the cable: not tried over Bluetooth. Mac: unchanged; the Mac session adds
"darwin" after trying it on its slower link. Traps in test_bt_polish_traps.py. Open: does a temporary range survive
plugging the cable in (so Keep can follow without redoing it)? Not tested.


## 82. A gaming evening over Bluetooth, L1, and the known-issues record (Windows, 2026-12-13)

**eFootball, 3 matches, tracker over Bluetooth (session 27).** Everything was recorded: triggers reached 255, the left
stick reached the edge, no spikes, battery went from 60 to 40 % (History estimates ~6.5 h a charge). Match 1 lost up
to 4 %/min (~3,000 reports): the PC's Bluetooth was busy (Discord voice). Matches 2 and 3 lost 96 and 192.
History's 30-day verdict: **L1 bad** (13 bounces in 627 presses, 13 impossibly short), R2 and Cross watch, and 10
hard knocks (watch).

**Is L1 really worn?** A light-guided stress test (white ready, blue tap, red hands off, green next) took 89 L1 taps
and found 1 re-press at 1.2 ms plus one 5.0 ms blip, with 0 reports lost. R1 as a control: 112 taps, 0 bounces.
Mild early wear, confirmed. Not a false alarm. Remember that at ~690 reports/s, Windows Bluetooth sees sub-5 ms blips
that the Mac's ~66/s cannot (§81). "Impossibly short" counts depend on the report rate.

**The owner's two ideas, built as shared logic (no UI yet: the Mac UI session's; hand-over in
docs/notes-incoming/known_issues_and_light_cues.md):**
- *Known issues* (`health/issues.py`, tables `issues` and `issue_log`, additive). It is a per-controller, dated
  record fed by tracking (hourly, off the reading thread), Checkup, the internal check and every page test. One key
  per problem across sources: play notices, the bounce test confirms, a clean test or a kept calibration resolves.
  Once resolved, an issue reopens only on evidence after the fix. Retests are never recorded. 22 core tests and 8
  real-page tests in the simulated app.
- *Light-bar cues* (`diagnostics/light_cues.py`). They are optional (off by default) and offered only on a
  controller whose light bar a person confirmed in Sound & light (a later No locks them again). They are never used
  in the internal check. The light is always put back afterwards.

## 83. Bluetooth taken for USB when Windows says "unknown" (2026-12-14)

The owner played a match over Bluetooth; History said USB. Right after the controller reconnected (00:52), hidapi
reported bus type 0 ("unknown"), and the code read anything but 2 as USB. The tracker therefore never read feature
0x05, the controller stayed on its short 0x01 report, and Windows padded it to the 78-byte report size. Read with the
USB layout, the sticks came out right (same bytes) but buttons, triggers and battery were garbage (fake Cross bounces).
Fix: `device.transport_of()` decides an unknown bus by the path (the Bluetooth HID service IDs 0x1124 / 0x1812), used in
discovery, the tracker and the platform check (3 traps). The 49 bad minutes, one false knock and their battery run
were removed after a backup (`history-backup-before-usb-label-fix-2026-12-14.sqlite`).

## 84. Release infrastructure: logs, one window, welcome, licences, uninstall, installer (2026-12-14)

An audit of the whole repo for what a shippable app still lacked, besides the Xbox translator. Built:
- **Error log** (`applog.py`): `<data>/logs/<role>.log`, rotating, ~2 MB max. It holds tracebacks from every thread,
  Qt warnings (repeats capped) and stray stderr, and faulthandler for native crashes. A fatal error stops rumble and
  trigger effects first.
- **One app window** (`ui/single_instance.py`): a second launch brings the first forward and quits. Checked as the
  owner's user.
- **Welcome notice and About** (`about.py`): the words and the once-per-version flag. Traps keep the promises true
  (no network client, nothing on by default, no drivers). The screens are the Mac UI's.
- **Licences**: DualHealth is MIT. `THIRD_PARTY_NOTICES.md` covers Qt under LGPL-3.0 (dynamically linked and
  replaceable) and the official LGPL/GPL texts. `tools/collect_licenses.py` bundles all 52 licence files, and the exe
  has version details (checked in a real build).
- **Uninstall**: `DualHealth.exe --uninstall [--remove-data]` stops the tracker, removes the login entry, and refuses
  while the app is open. The app repairs a login entry that points at a moved program. `storage/wipe.everything()`
  is the in-app "delete everything".
- **Installer** (`packaging/windows/DualHealth.iss`): per user, no admin. Uninstalling asks whether to keep the
  history. CI builds it (by hand or on a v* tag), smoke-tests the exe and uploads the installer with its SHA-256. CI
  also lints the tests now, and the fast tests run on macOS too.
- **Docs**: `PRIVACY.md`, plus install, uninstall and licence sections in the README.

Still open: code signing, trying the installer on a real PC, the macOS .app, the icon licence and the "DualSense" in
the project name, the Mac UI screens, and the Xbox translator, which will need its own notice and a new
WELCOME_VERSION.

## 85. The Xbox translator (owner: "we are mostly done", 2026-12-14)

The DualSense appears to Xbox-only (XInput) games as a virtual Xbox 360 pad, and the game's rumble comes back to the
DualSense's motors. Code is in `translator/`:
- `xusb` maps the controls. Positions, not names: Cross→A, Circle→B, Square→X, Triangle→Y. Options→Start,
  Create and the touchpad click→Back, PS→Guide, Mute→nothing. The D-pad keeps its diagonals, the sticks are raw with
  Y flipped and symmetric, and the triggers stay analog.
- `vigem` is a ctypes binding to `native/ViGEmClient.dll` (MIT, vendored unmodified from vgamepad 0.2.0, SHA256 in
  `CREDITS.md`). **vgamepad itself is never a dependency:** its sdist runs the ViGEmBus installer during pip install
  on a PC without the driver. DualHealth only uses ViGEmBus when it is already there (DSX installed 1.17.333 on the
  owner's PC), and a trap forbids any driver install.
- `engine` handles the safety: a disconnect, or 0.25 s without reports, sends a neutral pad (no stick left held in
  the game), and stopping turns the game's rumble off.
- `app` follows the setting, carries rumble to the window's thread, and runs only while the app is open (§99: on Windows
  the background tracker now runs it, window open or closed).
- `notice` holds the words to accept before first use: the driver, anti-cheat, two controllers, privacy. It is off
  by default and never runs on the simulator.

**On the owner's controller (USB, normal user, `tools/xbox_translator_check.py 40 --rumble`):** PASS.
- The pad showed up as player 1 in XInput slot 0. Every button except PS (not pressed, to avoid the Game Bar)
  arrived, sticks reached ±32767 both ways, and LT/RT reached 255.
- 9,159 XInput reads, 51 (0.6 %) caught between two updates, 0 failed updates.
- At rest the pad read ≈ 1 % off centre (games' deadzones cover it).
- 9 rumble requests reached the translator, ending at (0, 0). The pad was unplugged and the lights restored.
- The very first plug-in failed once with 0xE0000007 (the device wasn't up in time). Three more tries all worked, so
  that error is now retried up to three times.

Still open:
- the screens (switch plus notice, Mac UI session);
- HidHide, to hide the real DualSense from games that would see two controllers (a driver: ask the owner first);
- running from the background tracker as well (done in §99, awaiting the Windows run);
- real games (an XInput-only game, plus one with anti-cheat just to see the warning matter);
- Bluetooth (same code path; only USB tried).

## 86. Xbox translator stress test and traps (owner: "stress test it… so we can develop it quickly on mac", 2026-12-14)

The owner wants Xbox-only games to work too, including ones not run through Steam, where Steam Input can't help (§45).

**Bugs the traps and the stress test found, now fixed:**
- **The Mac app would crash at start.** `translator/vigem.py` built its rumble callback type with
  `ctypes.WINFUNCTYPE` at import time, which is Windows-only, and the main window imports the translator on every
  system. The type is now built on first use. A trap imports the app with `WinDLL`/`WINFUNCTYPE` removed and
  `sys.platform = darwin`; it fails on the old code. The translator tests now run in CI's macOS job.
- **Rumble flood.** A game can ask for rumble every frame or faster, and each request went straight to the
  controller from the driver's thread. Over Bluetooth that many output reports risks the 12-12 jam. Now the
  driver's thread only records the request. `engine.pump()` sends it from the window's thread, every 15 ms, at most
  `RUMBLE_HZ` (30) times a second and only on change. Measured: 2,100 requests in 3 s → 22 updates/s, the
  controller still sending ~650 reports/s, worst write 0.6 ms.
- **Crash on unplug (access violation, first Bluetooth run, during 25 unplug/replug cycles after a rumble flood).**
  ViGEmClient's rumble listener is a detached thread that `unregister_notification` doesn't wait for: when the target
  is removed, the thread reads the target one last time and may call the callback. It wouldn't reproduce in five
  isolated variants, so it is a rare race. Fix: with a listener, the target and the callback are never freed (a few
  dozen bytes per switch-off), plus a 50 ms settle before the client goes. A trap checks this. 75 cycles across three
  Bluetooth runs since, no crash.
- **The scanner and computer check** now name the Xbox translator for Xbox-only games, on Steam or not.

**Real controller, Bluetooth, `tools/xbox_translator_stress.py 30` (final run 03:20): PASS.**
- **Seen by:** XInput 1.4, 1.3, 9.1.0, 1.2 and 1.1 (older and DRM-free builds use 1.3 / 9.1.0); the Xbox 360 HID
  device (DirectInput / Raw Input games); SDL ("Xbox 360 Controller"). Windows.Gaming.Input listed 1 gamepad
  (information only: from a script it lists nothing reliably).
- **Play, 30 s:** every control reached XInput. 4,603 changes, **0 states the DualSense never sent**. Report →
  game latency **0.5 ms median, 1.1 ms p99, 4 ms worst**. SDL saw A and full left stick.
- **Feed cut 1 s while holding stick + ✕** (a Bluetooth freeze without a disconnect): the game let go after 250 ms
  and got the held state back after.
- **Unplug/replug:** 25 cycles, 15 ms median. Nothing left plugged in, lights and rumble restored.

**Measuring lessons:**
- SDL's default raw-input path gives input only to the window in front. A background tool sees the pad but no input,
  so the tool uses SDL's XInput path (`SDL_JOYSTICK_RAWINPUT=0`). A real game has its window in front: confirm once
  in a real SDL game.
- `time.monotonic()` ticks every 15.6 ms on Windows before Python 3.13: use `perf_counter` for latency.
- Record a change before handing it to the pad, or a fast reader sees it "before it was sent".

**Still open:** a real Xbox-only game (and one SDL game with its window in front), a USB run of the stress tool, the
switch/notice screens (Mac UI), HidHide (ask first), running with the app closed.

## 87. One controller, not two (HidHide), the translator's screens, and drivers on request (owner, 2026-12-14)

- **HidHide** (`translator/hidhide.py`): hides the real DualSense from games while the translator runs, so they see
  one controller.
  - DualHealth never installs it. Its control device `\\.\HidHide` works without admin rights (README: "the
    configuration utility runs in the least privileged mode"); the IOCTLs come from `Shared/HidHideIoctlContract.h`.
  - Released HidHide 1.5.230 (May 2024) has only a *persistent* hide list. The newer per-process "session" list
    (the driver drops it when the process exits) exists in source but is unreleased; it's used if present.
  - So the safety is ours:
    - DualHealth goes on the allowed list first, and hides nothing if refused.
    - A journal is written before any change; only DualHealth's own entries are removed, and hiding is switched off
      only if DualHealth switched it on.
    - A crashed app's hiding is taken back at the next app start, by the background tracker (checked every second),
      and by the uninstaller.
  - Re-hidden on reconnect (USB and Bluetooth are different Windows devices). Shown again before the pad is
    unplugged, on switch-off and at close. Tests never reach the real driver (`DSH_NO_HIDHIDE`).
  - Installer checked but **not installed** (v1.5.230, signed by Nefarius, SHA256 `f4bbbcb8…7605f6`). The owner:
    optional, nobody should need a pile of installs.
- **Drivers only on request** (owner): the notice lists what the translator needs and what's already on the PC:
  - ViGEmBus is required; without it "Turn it on" is disabled.
  - HidHide is optional.
  - Each missing one gets a button that opens the maker's official download page.
  - A person who never uses the translator never needs either. DualHealth downloads and installs nothing.
- **Screens:** `ui/translator_sheet.py` (the notice, a full-page sheet like the registration one; "Not now" is the
  default, Enter/Esc/○ decline) and a Windows-only "Xbox translator" row in Settings ▸ This app. The Mac agent
  polishes them (notes-incoming §6).
- **Xbox One / Series:** no separate translator is needed. XInput exposes the same buttons, sticks and triggers for
  every Xbox pad since the 360. Trigger rumble and the Share button aren't in XInput, and ViGEmBus only emulates
  the 360 (and DS4).
- Quick USB check (hands off): XInput matched the DualSense on 555/555 reads; the pad unplugged cleanly.
- Fixed on the way: Esc didn't close the notice (the window's Esc shortcut took it first).

## 88. HidHide on the real driver: two bugs the fake couldn't show (2026-12-14)

The owner installed HidHide 1.5.230 (no restart). Tested on USB as the normal user, hands off, with a scratch data
folder. The "outside program" was a separate PowerShell process opening the DualSense.
- **Not attached until the device restarts.** HidHide only joins a device that starts after it's installed. Before
  the replug, the DualSense's driver stack was only `\Driver\HidUsb`: hiding was accepted and did nothing. After a
  replug it's `\Driver\HidHide, \Driver\HidUsb`.
  - Now `hidhide.not_attached()` reads DEVPKEY_Device_Stack `{540B947E-8B40-45BC-A8A2-6A0B894CBDA2} 14`.
  - The app then shows `notice.HIDE_REPLUG` ("unplug and replug it, or restart the PC") instead of claiming the
    controller is hidden.
- **The allowed-list name must be the resolved file.** uv's Python is reached through a junction
  (`cpython-3.12-…` → `cpython-3.12.16-…`). GetModuleFileNameW gives the junction name; HidHide matches the real
  one. So hiding also hid the DualSense from DualHealth, and a reconnect would have cut the translator off.
  - Now `own_image()` uses GetFinalPathNameByHandleW(VOLUME_NAME_NT).
  - As a safety net, after every hide `can_still_see()` checks that DualHealth can still open the controller. If it
    can't, everything is taken back at once (`notice.HIDE_BLOCKED_US`); the translator keeps running.
- **Real results after the fix:**
  - Hidden: the outsider is blocked (access denied, 5), while DualHealth reads 20/20 reports.
  - Shown: the outsider opens it again, and the lists and journal are empty.
  - Crash: a killed process leaves the controller hidden; `recover_quietly` restores everything.
  - The session list isn't in 1.5.230, as expected.
- **Measuring lesson:** in Windows PowerShell 5.1, `0xC0000000` is a negative Int32, so the P/Invoke cast failed
  and a careless script printed "OPENED" anyway. The first outsider results were wrong because of it. Use
  `[uint32]3221225472`, and treat any error output as a failure.
- Not yet tried on the real driver: Bluetooth, the app's own switch (the full window), Steam's view.

## 89. When is HidHide needed? Measured (2026-12-14)

`tools/hidhide_need_check.py`, USB, hands off.
- **Setup:** a game stand-in (a copy of Python HidHide wasn't told about) counts what a game finds while the
  translator runs. Steam was running.

| Phase | XInput pads | DualSense a game can open | SDL controllers (SDL defaults) |
|---|---|---|---|
| translator off | 0 | 1 | 1 (DualSense) |
| on, not hidden | 1 | 1 | **2** (DualSense + Xbox 360) |
| on, hidden | 1 | **0** | 1 (Xbox 360) |
| shown again / off | 1 / 0 | 1 | 2 / 1 |

- **Xbox-only (XInput) games** see exactly one pad either way, because the DualSense isn't an XInput device.
  HidHide isn't needed for them.
- **Games that also read the DualSense** see two controllers without HidHide, so every press arrives twice. That
  covers SDL games (SDL reads a DualSense directly through HIDAPI), native-DualSense games, DirectInput/raw-HID
  games, and Steam Input. With HidHide they see one.
- So HidHide is **optional but recommended**, and the notice can say exactly that. Real games (Forza Horizon 6
  from the Xbox app, Street Fighter 6 with Steam Input off) are still to confirm it.
- **Mac: none of this applies.** There's no translator there; Mac games read the DualSense natively.

## 90. "Does this game need the translator, or HidHide?" in the Games check (owner, 2026-12-14)

The owner's framing: DualHealth's tracker, history and calibrations never need HidHide. HidHide is only about the
Xbox translator, and the translator is only for games that don't understand a PlayStation controller. Steam Input
games, SDL games and native PlayStation games don't need it at all.

- **What the Games check now adds** (Windows only, a third paragraph under the verdict; `Report.translator`,
  `.hidhide`, `.advice`):
  - **Xbox-only (XInput) games**, the "pirated copy" case: translator needed, HidHide not needed. The game can't
    see the DualSense (measured in §89).
    - If it also uses DirectInput or an old SDL: HidHide "maybe".
    - If it's a Steam game: translator **not needed**, because Steam Input (on by default for PlayStation pads)
      already translates it. The owner caught this with eFootball. Using both gives two Xbox controllers.
  - **Native, SDL and Steam Input games:** translator not needed. HidHide only matters if someone turns the
    translator on anyway (for Xbox prompts, say).
  - **DirectInput-only games:** translator optional, and HidHide needed with it.
  - **Can't tell:** try the translator if the DualSense is ignored; use HidHide only if presses count twice.
- **Traps found on the owner's real games** (the scanner was wrong before this; fixed, tests in
  `tests/test_game_translator_advice.py`, 30 of which fail on the old scanner):
  - The Steamworks SDK (`steam_api*.dll`, Steamworks.NET, Facepunch, GameMaker's `Steamworks_x64.dll`) names the
    DualSense and Steam Input in every Steam game. eFootball and Gekishin Squadra read "native" because of it. These
    files are now only used to tell that it's a Steam game.
  - Built-in browsers (libcef, Awesomium in Garry's Mod) use controller APIs for web pages. Anti-cheat,
    redistributable and crash-reporter files aren't the game either. All are skipped.
  - Forza Horizon 6 (Xbox app): `forzahorizon6.exe` is encrypted, so the old verdict came from a small helper DLL
    using DirectInput: "HidHide needed", which was wrong. An unreadable main program over 8 MB now gives "Can't read
    the game's program" (with an Xbox-app tip), unless there's strong evidence such as a bundled SDL3.
- **The owner's games now:**
  - eFootball: Xbox-only, but from Steam, so translator not needed (Steam Input does it).
  - Castle Crashers, Gekishin Squadra, Garry's Mod: Steam Input.
  - Stardew Valley, Electoral Carnage, How Many Dudes?: native.
  - Elden Ring: native (`eldenring.exe` calls PlayStation's pad library).
  - Street Fighter 6: native (`StreetFighter6.exe` names the DualSense).
  - Forza Horizon 6: can't tell. A real test will settle it.
- So HidHide is a niche extra: its honest use is "the translator is on for a game that can also see the DualSense".

## 91. Audit: wording made plain and consistent with what we measured (2026-12-14)

The owner's conclusion: HidHide is for very specific cases. Most games work with the translator alone, or don't need
a translator at all (Steam Input, native PlayStation support). Wording is UI, so it must be simple.
- **Notice (NOTICE_VERSION 2, so it's shown again once):**
  - The lead now says Steam games don't need the translator.
  - The point "One controller, not two" became **"If a game shows two controllers"**: most games see only the Xbox
    one, and the optional HidHide is for the few that also see the DualSense.
  - The HidHide needs line now reads "Optional, rarely needed".
  - The anti-cheat point is unchanged here; the Mac branch has the owner's "not tested yet" version.
- **Status lines are calm** (no "may see two controllers" alarm when HidHide is missing), the replug line is plain,
  and the jargon is gone ("would have hidden the DualSense from DualHealth too").
- **Games check:** the xinput tip and the advice contradicted each other. The tip said "turn on the translator, from
  Steam or not" while the advice said Steam doesn't need it. Now a Steam game's tip says Steam Input (on by default),
  and a non-Steam game's tip names the translator. The advice is one short line per game.
- **New traps** (all fail on the old wording):
  - the tip and the advice never contradict;
  - no jargon (XInput, DirectInput, SDL, DLL, driver…) in anything a person reads about the translator;
  - every line stays short; HidHide is never presented as needed;
  - **no notice text is cut off** at 1280 × 820 or 1280 × 720.
- **Found by a screenshot, not a test:** the longer HidHide point was clipped at 1280 × 720. It's shortened now, and
  the clipping test proves it catches the long version.

## 92. Final audit of the translator work (2026-12-14)

An independent read of all ~1,600 lines found real bugs; each is fixed with a trap in `tests/test_audit_fixes.py`
(11 fail on the old code):
1. **The person's own HidHide setup:** if they had entries with hiding *off*, switching on turned hiding on, and
   switching off left it on, so their devices stayed hidden from every program. Now hiding goes back off if
   DualHealth turned it on.
2. **The game's "stop rumbling" could be lost:** it arrived between pump reading and clearing the request, so the
   DualSense kept rumbling. The read and clear now happen under one lock.
3. **A held button could stay released after a freeze:** the "last sent" state was updated outside the pad's lock
   while two threads updated the pad. Compare, send and remember now happen under one lock.
4. **A damaged journal crashed the window,** at start and at switch-off. A journal that isn't a proper record now
   counts as no journal, and recovery at start catches everything.
5. **An old journal kept a dead app's pid;** the running app now takes it over.
6. **Removing a listener mutated the list the reader thread was walking.** The hub now has copy-on-write
   `add_listener`/`remove_listener` (the Buttons page's bounce check used the same pattern). The first version of
   the fix compared with `is`, which never matches a bound method; a test caught it, and it now compares with `==`.
7. **The Games check skipped folders above the game:** a library under `…\Redist\…` scanned as empty. Only folders
   inside the game count now.
- **Polish:**
  - one cached kernel32 set-up instead of three;
  - `own_image()` cached;
  - `pefile` presence checked without importing it;
  - outdated comments fixed (timer 15 ms, Settings ▸ This app, the wrong settings comment).
- **Weight:**
  - With the translator off, the ViGEm library isn't loaded, its timer is off, and pefile isn't loaded.
  - With it on: +0.6 % of one core and 5 µs per update (i5-12600K).
  - The app is about 110 MB and starts in 2.4 s.
  - The tracker is 17 MB and about 1 % of one core.
- **Real driver rechecked after the refactor:** hide, show and recovery all behave as in §88, and the need check
  as in §89.
- **Windows support:**
  - Windows 10 1809+ and Windows 11, 64-bit Intel/AMD: Qt 6 needs Windows 10 1809+, and ViGEmBus and HidHide need
    10 or 11.
  - Not Windows 7, 8 or 8.1: Python 3.12 and Qt 6 don't run there.
  - Not 32-bit, and not ARM: the vendored ViGEmClient.dll is x64.
  - Windows 11 isn't tested yet.

## 93. Light while someone plays: the background sweep (2026-12-14, the owner playing eFootball)

All measured at low priority, with no controller tests while the owner played.
- **Background tracker** (app closed): a separate process, no UI, reading in 100 ms batches. 15–17 MB and 1.7 %
  of one core during a match. It steps aside while the app is open (checked once a second). Closing the window
  quits the app completely; there's no tray icon. The translator then switches off and HidHide shows the DualSense
  again.
- **The open app, by state** (Overview):

| State | Before | After |
|---|---|---|
| in front | 19 % | 15 % |
| another app in front | **17 %** | **6 %** |
| minimised | 1 % | 1 % |

- **Why "another app in front" was heavy:** the Overview's OrbitView ring kept repainting at 60 fps (it only
  stopped when minimised). It now runs at 15 fps when another app is in front.
- **Windows never tells an app its window is covered** (macOS does: "not exposed"). So a full-screen game over the
  open app counted as "visible, behind". `activity.covered_by_fullscreen()` now treats an app in front that fills
  the same screen as AWAY. It's rechecked every 2 s while another app is active, on Windows only, and only while
  DualHealth's window is visible and not in front.
  - Checked live: eFootball full screen → covered = True.
  - Tests in `tests/test_background_weight.py` (4, all fail on the old code).
- **For the Mac agent:** the 3D view (view3d/widget.py on mac-overview-3d) pauses only when minimised or hidden. It
  should also follow `activity()`:
  - pause on AWAY (this now includes a full-screen game on Windows);
  - throttle on BEHIND.
  - It's also a Chromium (QtWebEngine) renderer, so measure its memory and CPU; on weak PCs OrbitView may be the
    better default.

## 94. Stress test and research: what else keeps the app light (2026-12-14)

**Leak stress test (3 min, 43 rounds of every page, every background state, the translator notice):** memory
108 → 118 MB and flat, threads and handles flat. A first run showed 109 → 825 MB. That was an artefact: the tool
pumped events by hand, and Qt only runs its deferred deletes (`deleteLater`) from a real event loop. So every
page-switch snapshot (design.FadeStack) piled up. With the app's real event loop: no leak. Use a QEventLoop in any
future leak test.

**The translator never slows in the background.** It's a hub listener and runs on the reader thread for every
report. The background levels (§44, §93) only change the UI timer.

**Research, and what came of it:**
- **High-resolution timers cost power** ([timeBeginPeriod, Microsoft](https://learn.microsoft.com/en-us/windows/win32/api/timeapi/nf-timeapi-timebeginperiod):
  a higher resolution "can prevent the CPU power saving modes from being entered"). Qt runs PreciseTimer on that
  path and coarse timers on ordinary, coalescable ones ([QTBUG-98316](https://bugreports.qt.io/browse/QTBUG-98316)).
  - The hub's UI timer was precise even at 4 Hz while minimised. Now it's CoarseTimer below 30 Hz, and precise
    again in front or while recording.
  - CPU % is unchanged (1 %); the gain is deeper CPU sleep. **Measured with `powercfg /energy` (admin, 30 s, the
    app minimised and run as the normal user):**
    - Old code: python.exe asked for a **1.0 ms** system clock (stack: winmm ← Qt6Core).
    - With only the coarse UI timer: still 1.0 ms.
  - A probe with tiny Qt programs showed Qt asks for it only while a precise timer is *running*. No timers, coarse
    timers only, a precise timer that was stopped, or a finished animation: no request.
  - A trace of everything started while AWAY found the culprit: the Overview's "Signal 250 Hz" chip re-runs
    `fade_in` whenever the number changes (every 2–3 s), and every QPropertyAnimation runs Qt's precise animation
    clock.
    - Fix: `design.fade_in` shows the widget as it ends up, without animating, while AWAY.
    - **After: no timer request at all; Windows keeps its default 15.6 ms.**
  - The background tracker makes no request either (checked in the same report).
  - Note: Qt makes any `QTimer.singleShot` under 2 s precise. One-shots are harmless, but a repeating chain of them
    would bring the 1 ms clock back.
  - The other precise timers (button glow, trigger fill, haptics, ambient, OrbitView) run only while animating,
    and are stopped or never started while AWAY.
- **EcoQoS / Efficiency mode** ([Microsoft devblog](https://devblogs.microsoft.com/performance-diagnostics/introducing-ecoqos/)):
  deliberately not used.
  - The app process hosts the reader thread, which records health and feeds the translator. Throttling it would
    add input lag in games and drop reports.
  - The tracker already opts out of throttling (§71) for the same reason; on the Mac, throttling dropped up to
    13 % of reports (§31).
- **Repaint advice** ([pythonguis](https://pythonguis.com/faq/creating-a-new-widget-very-heavy-paintevent)): never
  call update() from paintEvent, and stop idle timers. Checked: no paintEvent calls update(), and animation timers
  stop when settled.
- **Startup imports** (`-X importtime`):
  - App: 1.17 s, of which ~0.3 s is numpy plus sounddevice for the sound engine (needed at start for the opening
    bloom).
  - Tracker: 0.25 s, with no Qt, numpy or sound.
  - Python 3.15's `lazy import` (PEP 810) could trim this later; not worth a hand-rolled change now.

## 95. macOS optimising pass: AWAY, timers, App Nap, the 3D view (2026-12-14)

Brief: `docs/notes-incoming/mac_optimising_brief.md` (from §93/§94). Everything measured on this Mac mini M4 with the
simulator (250 reports/s), a real cocoa window and the real event loop, the whole process tree (the app and
QtWebEngineProcess). No controller was connected, so the reader numbers come from the simulator (see App Nap below).
Tool: `tools/mac_bench.py` (drives the window for real: minimise, Finder in front; samples CPU, context switches and,
if `sudo -n powermetrics` works, wake-ups/s). Results: `bench.md` next to this work (`<local media folder>/dualsense-mac-optimise/`).

**1. AWAY on macOS: no gap.** The real window was put through each situation and Qt reported `exposed = False`
every time, so `activity.compute()` gives AWAY with no AppKit code:
- minimised to the Dock, `hide()`
- fully covered by another window
- another app's native full-screen Space (a game or video in full screen)
- (another Space the window isn't on is the same occlusion as the full-screen case)

Behind a normal window that leaves part of ours visible: BEHIND, as intended. Tests mock the OS answers
(`tests/test_mac_optimising.py`).

**2. Wake-ups while AWAY.** With the window minimised the main thread is idle 99.7 % of a 6 s `sample`. What was
still firing: 5 pages' polling timers (SticksPage 250 ms, Calibrate/Range cards 200 ms ×4, Overview presence
poll 500 ms), about **26 Python timer fires/s**, all on pages nobody sees. They now register with
`activity().park_while_away(timer)`: stopped on AWAY, restarted on return with one catch-up fire (a light cue that is
following a test keeps its timer, `unless=`). **After: 0.1 fires/s besides the hub's 4 Hz.** Honest result: CPU and
total wake-ups barely move in the simulator (5.9 → 5.6 %, ≈295 → ≈296/s), because the reader thread's 250 wake-ups/s
and its parsing dominate. They can't be reduced: every report must be read. The hub's AWAY timer is already coarse
(§94). No animations or precise timers run while AWAY.

**3. App Nap.** Measured first: the simulator reader, the app minimised for 5 minutes (before any change): **250.0
reports/s every 30 s, 0 dropped, CPU flat 5.8 %**. macOS didn't nap a process with a visible-but-minimised window
in that time, so the simulator can't show the hazard. The simulator is a time.sleep loop, not the HID driver, and §31
showed that real HID reads were throttled (0.7–13 % lost) under a background priority. **Decision: hold an
activity while a controller is connected** (`appnap.py`: `NSProcessInfo.beginActivity` with
`NSActivityUserInitiatedAllowingIdleSystemSleep`: not latency-critical, so timers stay coalescable and the Mac can still
sleep). Taken after `reader.start()`, released on disconnect and on shutdown (`hub.py`), so an idle app with no
controller can still be napped. Measured cost of holding: none (AWAY wake-ups ≈295 either way). **Not verified with a real
controller**: needs a 5-minute minimised run on the owner's pad with the reader stats (dropped/rate) shown in
the minute summary.

**4. The 3D view.**
- It already stopped on BEHIND and AWAY via `main_window._on_activity`, but as a hard pause on BEHIND (a frozen
  controller on a second screen). Now `view.set_activity(level)`:
  - **front**: the app's cap (60); **behind**: frame cap 20 and the page's wave lines held (`calm` command: they are
    a compositor animation, which a frame cap cannot slow; they were the real cost, see below); **away**: paused (no frames, no
    state pushes, rAF stopped, waves held).
  - **BEHIND now costs the same as the old pause (7.6 % vs 7.5 % of a core) with the controller still drawn live at 20 fps.**
- **The cost is the wave lines.** In FRONT the 3D page does not render while idle (0 frames/s measured). What
  burns **45 % of a core** with "someone was just there" is the page's wave layers sliding on the compositor at
  60 fps (`web/js/bg.js` notes ~0.65 % of a core per presented frame per second; 60 × 0.65 ≈ 39 %). After 90 s with nobody there (`ENGAGE_S`) FRONT idle
  is **10 %**. Possible follow-up (not done, visual change): run those layers at 30 fps or shorten ENGAGE_S.
- **Memory:** the renderer holds ~400 MB. After 5 minutes AWAY (`DISCARD_AFTER_MS`, VeryCoarse single-shot) the page
  is released with `setLifecycleState(Discarded)`: **872 → 433 MB** and one process fewer; reports kept
  arriving at 250/s. Returning reloads the page (`reveal=0`, settings replayed, `reloaded` signal): ready again in
  ~1.5 s, same picture (screenshots in the media folder). A view hidden on another page reloads when shown. Not done
  on BEHIND or short AWAY. `Frozen` (the cheaper state) frees nothing: 795 → 795 MB.
- On weak machines OrbitView is still the lighter default; this pass doesn't change the default.

**Files:** `ui/activity.py` (park_while_away), `ui/ambient.py`, `ui/pages/{sticks,calibrate_card,range_card}.py` (register
timers), `ui/view3d/widget.py` + `web/js/main.js` (set_activity, calm, discard/restore), `ui/main_window.py`,
`ui/widgets/hero3d.py` (a view born while away starts quiet), `ui/hub.py` + `appnap.py`, `tools/mac_bench.py`,
`tests/test_mac_optimising.py` (19; `test_overview_hero.py` updated: BEHIND now throttles).

## 96. Leak soak on the Mac, with a real event loop (2026-12-14)

`tools/mac_bench.py`'s child runs `app.exec()` (the app's own loop; commands arrive through a QSocketNotifier), so Qt's
deferred deletes run as in real use (§94). Each cycle: all 10 pages in turn (0.8 s each), back to Overview, then one of
minimise 9 s (long enough for the 3D release to fire, set to 6 s for the test) / minimise 2 s / another app in front 3 s,
then sampling after 4 s in front. 8–10 minutes, 27–34 cycles, about 10 3D releases and restores per run.
- **No loss:** 121–151 k reports in each run, **0 dropped**.
- **Memory:** `RSS` jumps around (macOS compresses idle pages: one run stepped 883 → 601 MB by itself, so RSS is not a
  leak gauge here). With `footprint` (`phys_footprint`, compressed pages included) over 8 min: thirds **908 / 936 / 931 MB**:
  the first minutes warm up, then flat (±50 MB cycle to cycle; 5.6 MB/min fitted slope across the run is the warm-up).
  Threads 65–73 throughout, still two processes after every restore: no renderer left behind by a release.
- **Discard/restore cycles:** with the release off, the same loop sat flat at ~590 MB RSS; with it on the tree swings
  between ~430 MB (released) and ~950 MB (back), without growing from cycle to cycle.
- Caveats: simulator, not a controller; 10 min is short: a multi-hour run would settle whether the 3D reload leaves
  anything behind. One caution for whoever reruns it: the bench `page` command takes names with spaces (the first soak
  hung on "Sound & light").

## 97. Stray windows, the theme-switch sound, and the PS to Xbox page (2026-12-14)

**Stray windows (owner: "for a split second multiple small windows open" on History and pop-ups).**
- A window spy on the real app (an app-wide event filter logging every top-level Show, with the code that caused
  it) found about 24 per History visit, plus 4 at startup.
  - `known_issues.IssueRow` called `setVisible(True)` on its "latest" line and Timeline toggle before the row had
    a parent.
  - `common.status_slot` did the same with its idle line.
- On Windows, a shown widget with no parent is briefly a real top-level window; the Mac draws nothing.
- Rule: before a widget is placed, only ever hide it.
- Traps: tests/test_no_stray_windows.py (issue cards, status slot, whole app plus every page). All fail on the old
  code.

**Theme-switch sound (owner: "gets stuck for a fraction", also with fast clicks).** Not solved yet; measured:
- A restyle takes 240–280 ms on this PC, but it does not hold the GIL. Another Python thread waited 16 ms at most.
- The mixer's callbacks during slow and fast theme switches (volume 0): 0 underflows, longest gap 44 ms (one block
  is 21 ms, the buffer 80 ms).
- So the sound engine never runs dry. Next: a listening test with the owner, to tell whether it's the Windows
  device restarting (the stream pauses when idle) or the 3D view.

**PS to Xbox page (owner: "it shouldn't be in Settings… on the dropdown, called PS to XBOX… with the button layout
of Xbox to test if all Xbox features are working").**
- `ui/pages/xbox.py`, listed after History on Windows only (`main_window.XBOX`). It's never veiled when no
  controller is connected.
- **Translator switch:** same notice-first rule and same live line and tones as before (§88).
- **New: a HidHide switch** ("Hide the DualSense from games"), backed by `AppTranslator.set_hide`, which existed
  but had no control.
  - Disabled with a download-page button when HidHide isn't installed. The button opens the maker's page only.
- **"Good to know":** the notice's points, plus "Steam games don't need it".
- **The games check,** next to the pad.
- **`widgets/xbox_pad.py`** draws the Xbox 360 pad from `xusb.from_state` (the exact report games get) and counts
  the 19 inputs tried.
  - A trigger counts from 200/255 and a stick from 60 % tilt, so drift or a light touch never counts.
  - Trap: every Xbox input is reachable from the DualSense.
- **Settings is the Mac's layout again on Windows:** the Windows-only spacing is gone.
- **Settings read-through fixes:**
  - "Ctrl+M (⌘M on a Mac)" showed ⌘ as a box on Windows; now `key_text` gives each system its own shortcut.
  - The FAQ's "(⌘ on a Mac)" is now "Cmd".
  - "Ctrl+1 to Ctrl+9 … Overview to Help" is now "in the order of the page list", since the new page shifts them.
  - The games-check tip says "PS to Xbox page" instead of "(Settings)".
**Round 2 (after the owner's review).**
- The page follows Settings: headings, row padding, group gaps and vertical centring.
- Hiding is **opt-in**: `notice.HIDE_DEFAULT` and the settings default are both off, and turning it on asks first.
- The notice's anti-cheat point is "your own choice", and `NOTICE_VERSION` is 3.
- Researched: Epic and the EA app have no Steam Input equivalent, so their Xbox-only games need the translator.
- The owner confirmed the theme switch freezes the whole app (sound and animations), which matches the
  240–280 ms restyle above. Handed to the Mac agent: owner_ui_notes_2026-12-14.md, item 11.
- Remaining UI and wording work on the page also went to the Mac agent (items 9–12 of the same file).

## 98. The PS4 translator: games can see a PS4 controller too (2026-12-14)

The owner asked for a PlayStation translator next to the Xbox one: "PS3, PS4 and PS5". It's a switch on the PS to Xbox
page: **Games see: Xbox / PS4**. It's off unless the translator is on, and Xbox is the default.

**Why only PS4.** ViGEmBus (the one driver we use, never installed by us) can present exactly two controllers: an
Xbox 360 pad and a DualShock 4. This comes from nefarius/ViGEmClient `include/ViGEm/Common.h`: `VIGEM_TARGET_TYPE` is
`Xbox360Wired` or `DualShock4Wired`. It has no PS3 and no PS5 target, and ViGEmBus is retired, so none is coming.
- A PS5 controller isn't needed anyway: games that support the DualSense read it directly.
- PC games that know the PS3 controller also know the PS4 one or Xbox.
- The PS4 mode is for games that know the PS4 controller but not the DualSense, which is common among PS4-era ports.

**How it works.**
- `translator/ds4.py` maps a ControllerState to ViGEm's `DS4_REPORT_EX`: 63 bytes, a real DS4 USB input report
  without its ID. The layout comes from the official header above.
  - The D-pad codes are the DualSense's own (0–7, 8 = none), and the sticks keep their direction (no Y flip, unlike
    Xbox).
  - Create maps to Share; Mute and the Edge paddles map to nothing.
  - Motion is passed through raw: same sensor scale.
  - The timestamp is converted from 0.33 µs to 5.33 µs units (÷16).
  - Touch y is scaled 1080 → 943.
  - Battery level, with the cable bit on USB.
  - A report counter keeps games seeing new reports.
- `vigem.VirtualPad(kind=DS4)` plugs it in, using `vigem_target_ds4_update_ex_ptr`.
  - The bundled ViGEmClient.dll is an older build, without `ds4_await_output_report`, so a game's output comes
    through the classic `vigem_target_ds4_register_notification` callback (large, small, DS4_LIGHTBAR_COLOR by value).
    The same keep-alive rule as §86 applies on unplug.
- The engine sends the game's rumble *and light-bar colour* to the DualSense, both rate-limited (RUMBLE_HZ) from the
  window thread.
  - When the translator stops, the person's own colour comes back, or the app's normal `DEFAULT_LIGHTBAR` if there
    was none.
  - A bug caught while writing its test: the game's first colour must never be remembered as "ours" (`_light_taken`).
- Switching Xbox ↔ PS4 while on unplugs one virtual pad and plugs in the other. It's a single listener, never two
  pads.
- **Our own virtual pad isn't "another controller".** It shows up as a real-looking 054C:05C4 "Wireless Controller",
  so without care, a dropped DualSense would make the app say "a PS4 controller is connected".
  - `device.is_virtual(path)` walks the Windows device tree (cfgmgr32). A virtual pad's bus node sits on `ROOT\…`
    (seen: HID → USB\VID_054C&PID_05C4 → ROOT\SYSTEM\0002); a real one sits on a USB port or Bluetooth.
  - `other_pads()` skips virtual pads, so DS4Windows and DSX ones don't count either.
  - Checked live: the owner's DualSense counts as real, the virtual DS4 as virtual.

**Checked on the owner's PC** (tools/ps4_translator_check.py, normal user, nothing sent to the real DualSense):
- Windows sees the virtual "Wireless Controller".
- Made-up states read back through HID like a game would: every button, the D-pad, sticks, triggers, motion and two
  fingers. All matched.
- Acting as a game, an output report 0x05 sent rumble 220/40 and light bar 255/64/0, and both came back.
- `--live`: the real DualSense at 250 reports/s for 4 s. 1,001 of 1,001 reached the virtual pad, with sticks and
  motion matching every time. The translator adds well under a millisecond.
- Unplugged cleanly every time, including after a killed process: ViGEm removes the pad when its handle closes.
- One tool bug found on the way: hidapi's `read(64, 0)` means *wait forever*. The live loop now reads non-blocking.

**Not done yet.**
- A real PS4-only game test.
- The games check still only advises about Xbox.
- The page's PS4 view: the Mac agent draws a PS4 pad and does the wording and spacing (owner_ui_notes item 13).

**Limits, said on the page.** A virtual PS4 controller has no adaptive triggers and no HD haptics: classic rumble
only. Anti-cheat is still the person's own choice (§97).

**§98, over Bluetooth (same day, the owner pressing every button).** `tools/ps4_translator_check.py --live --wait`:
- **PS4:** 16,987 of 16,987 reports reached the virtual pad (679/s on Bluetooth), every field matched, and the
  delay stayed under 0.02 ms.
  - A game saw Cross, Circle, Square, Triangle, L1, R1, L2, R2, L3, R3, the D-pad, a touchpad click and touch.
  - Create, Options and PS weren't in that run's list, though the owner says they pressed them. Checked:
    - a step-by-step count (read from the DualSense → in the PS4 report → seen by a game) had all three at every
      step (Create 822/822/901, Options 638/638/698, PS 488/488/540; the game's count is higher because the
      virtual pad repeats reports);
    - a 15 s rerun listed Share, Options and PS (10,199 of 10,199 reports, 0 mismatches).
    So the translator and the check are both fine. Those first presses most likely fell outside that run's 25 s
    window.
- **Xbox:** 16,866 reports (675/s). XInput showed 2,118 of the 2,125 distinct states sent; it's sampled, so it can't
  catch every one. Nothing was made up.
  - All 15 Xbox buttons came through, Back, Start and Guide included.
- `--wait` was added because the first run ended before the owner saw "go": the run now starts at the first press.

**§98, traps (owner: "an entire new mode", so it gets the Xbox traps and more).**
tests/test_ps4_translator_traps.py runs on fakes only: no driver, no HidHide, no controller.
- **The report.**
  - Our bytes are read back through ViGEm's own `DS4_REPORT_EX`, rebuilt field for field from the header with
    `_pack_ = 1`.
  - The header's DS4_BUTTONS values match ours.
  - All 16,384 button combinations, each with a D-pad direction: exactly the pressed bits, nothing else.
  - A garbage D-pad value means none; every stick and trigger value fits, including out-of-range ones; touch,
    motion, battery, timestamp and counter extremes never overflow.
- **The engine.**
  - A game cycling light-bar colours every millisecond is sent at most RUMBLE_HZ a second, and the last colour wins.
  - Light and rumble never go out from the driver's thread, and are ignored after stop.
  - A crashing light handler doesn't block stopping.
  - Five threads racing feed, light, rumble, pump and neutral never break.
  - A frozen controller lets go in time with a PS4 neutral report.
  - Start/stop 100 times leaves nothing plugged in.
  - **A switch racing the reader thread never sends a report to the wrong kind of pad**: reports now follow the
    pad's own `kind`, not the engine's.
- **The driver binding** (fake ViGEmClient):
  - every failure while plugging in a PS4 pad frees everything;
  - a PS4 pad takes whole 63-byte reports only (**new guard**: a short one would leave the last report's buttons
    held) and refuses an Xbox report;
  - crashing handlers never reach the driver, and the callback hands over rumble, then colour;
  - the §86 unplug order is kept for PS4 too;
  - a slow first plug is retried with a new PS4 target;
  - the Mac still starts with the PS4 parts.
- **In the app** (fake hub, the real Cloak over a fake HidHide):
  - the notice is needed first, and it never runs on the simulator;
  - at start it resumes in PS4 mode, and a disconnect gives a PS4 neutral report;
  - **50 flips while on leave one pad, one listener, and the person's own light-bar colour;**
  - an unknown kind in the settings file means Xbox;
  - HidHide keeps the DualSense hidden across a switch and shows it again after, and never hides our own virtual
    pad;
  - closing the app in PS4 mode unplugs, stops rumble, gives the light back and shows the DualSense.
- **`is_virtual`** over scripted Windows device trees:
  - true for our pad (as seen on the PC);
  - false for a DualSense on USB or on Bluetooth, for the tree's top node, for a ROOT bus deeper than we look, and
    when Windows can't say;
  - a dropped DualSense with our PS4 pad still plugged in means "looking", not "PS4 controller connected".
- **Found by the traps and fixed:** if switching to PS4 can't plug its pad in (four virtual slots in use), the
  translator ends off with plain words. Switching back to Xbox now brings it back on, because the person never
  turned it off.
- **The traps bite:** four deliberate breaks (no size guard, virtual pads counted, the light memory bug back, no
  recovery after a failed switch) were each caught by the matching trap.

**§98, what the app says it is.** The owner asked to re-read the app's description now that it is also a controller
adapter.
- Welcome (WELCOME_VERSION 3, so everyone sees it once): on Windows the lead adds "It can also let games that don't
  know the DualSense use it, as an Xbox or PS4 controller."
- The notice (NOTICE_VERSION 4, so people agree again):
  - titled "Controller translator", and its lead covers both modes;
  - ViGEmBus "makes the virtual Xbox or PS4 controller";
  - "the translated one" instead of "the Xbox one".
- FAQ "Using the translator (Xbox or PS4)":
  - it said "Settings ▸ Xbox translator", out of date since the page move;
  - it said "switch it off before playing" anti-cheat games, against the owner's "your own choice". Both fixed.
- Also updated: the README lead, the pyproject description, THIRD_PARTY_NOTICES, and LIMITATIONS (its translator
  entry still said "no screen yet" and "HidHide not done"). It now has a "can't be a PS3 or PS5" entry.
- Wording traps:
  - no user-facing text promises a PS3 or PS5 controller;
  - the notice covers both modes.

## 99. The translator keeps working after the window closes (owner, 2026-12-14, item 18)

The owner expected "if they play a game and then close the window, the controller still works". Until now closing the
window unplugged the virtual pad mid-game, and nothing said so. Built on the Mac with fakes; the first real run is the
owner's Windows test plan (`docs/notes-incoming/translator_background_test_plan.md`).

**Stage A (first commit).** Closing the window while the translator is on asks first (`ask_choice` in `ui/design.py`,
the same look as `ask()`): *Your game will lose its controller.* with *Close anyway* and *Keep the window open*
(Cancel, Esc and the dialog's close button all mean "don't close"). Quitting and Windows signing out never ask
(nobody could answer): they still go through `shutdown_once`.

**Stage B, the design: one long-lived owner of the virtual pad.** A ViGEm pad belongs to the process that plugged it
in and dies with it, so no protocol can move a pad between two processes without either a gap (unplug, then plug) or
two pads for a moment (plug, then unplug), and an XInput game bound to slot 0 notices both. So the pad does not move:

- **The background tracker owns the pad whenever the translator is wanted** (Windows, the switch on, notice accepted:
  `notice.wanted(cfg)`; the kind, Xbox or PS4, from `notice.kind()`), window open or closed. The window only asks
  (settings.json) and reads the tracker's words (`translator_state.json`). Opening or closing the window changes
  nothing a game can see: no second pad, no gap.
- **The tracker keeps reading the DualSense even while the window holds the lease** (Windows opens it shared), but
  records nothing then: the window records the history (`Tracker.record`), so history is never written twice.
- **Local mode, the fallback:** if no tracker can be started, or none answers for 10 s, the window plugs the pad in
  itself (as before) and claims `translator_local.lock`; the tracker keeps its hands off while that lock is held by a
  live process. Closing then asks: *Keep it running in the background / Close anyway / Keep the window open*.
- **Hand-over, only from local mode to the tracker** (the one place two pads can exist, for a moment, and HidHide is
  consistent): the window ensures a tracker, writes `translator_handover.json`, and keeps its own pad. The tracker
  sees the request, plugs its pad in (it ignores the window's lock while the request is live) and says
  `running + handover` in its state file; HidHide hiding waits. Only then the window unplugs its pad, undoes its
  HidHide entries, releases its lock and clears the request, and the tracker, at its next look (≤1 s), hides. If the
  tracker doesn't answer in 8 s the window keeps its pad, the request is withdrawn, and the window stays open with
  a plain message. There is no tracker-to-window hand-over: when the window opens, the tracker keeps the pad.
- **Stopping:** turn the switch off on the PS to Xbox page (the setting goes off; within ~1 s the tracker unplugs,
  turns the motors off, gives the light bar back and withdraws its state; the window then re-sends its own output).
  There is no tray or menu in the tracker. *Track in the background* off in Settings stops recording only; the
  translator-only tracker carries on and the line says so. `control.stop(everything=True)` (uninstall, delete
  everything) ends both. *Close anyway* switches the translator off (Windows), so the tracker doesn't bring it back.
- **Start at login:** `control.start_for_translator()` registers the start-at-login entry without switching
  background tracking on; `tracker.main` starts if `background_tracking or notice.wanted(cfg)`, and exits when
  neither is wanted. A translator left on comes back after a sign-in only if the notice is accepted (v5) and the
  setting is on.

**Files** (data folder, `translator/shared.py`, all written whole and swapped in): `translator_state.json` (the
tracker, ≥1 per second: running, kind, player, error, hidden, pending, hide_error, handover; fresh = < 4 s old by a live
process with the same start time, so a reused pid doesn't pass), `translator_local.lock` (the window's own pad),
`translator_handover.json` (the window asking the tracker to take over).

**Rumble and light from the tracker** (`monitor/translate.py`, `DeviceOutput`): the same engine, so the same
`RUMBLE_HZ` (30) limit, latest value wins, nothing sent when unchanged. Reports are built by the same planner as the
window's (`protocol/output_report.plan_reports`: the motor-stop report that releases haptics, the light-bar claim once
per connection), with `include_triggers=False`, so a rumble or colour report never switches off a trigger effect the
window is playing. Bluetooth care, the same numbers as `tools/_bt_common.py`: no write when the controller has been
silent 0.35 s, none for 2 s after a write took ≥ 0.5 s, and a "motors off" that couldn't go out is kept and sent when
it can (and forced at shutdown). The tracker's read waits at most 15 ms while translating, so a controller gone quiet
is let go of (neutral pad) within STALE_S and rumble is pumped on time.

**HidHide.** The tracker hides and shows with the same `Cloak` (journalled, the owner's entries only). While it is
translating it never "recovers" (its own journal is alive); a crash is undone at the next start of the tracker (first
tick, even with the window open), of the window, or by the uninstaller. The tracker and the window run the same
executable, so HidHide's allowed list covers both (the window still sees the DualSense): to be confirmed on Windows.

**Traps → tests** (`tests/test_translator_background.py`, `…_background_ui.py`, `test_translator_close.py`): when it
runs (accepted + on + Windows; an old notice doesn't count); kind and kind swap with never two pads; no driver:
one log line, retry every 10 s; every report reaches the pad and nothing is recorded by the tracker; the window
opening and closing around a translating tracker (same pad, `most == 1`); the DualSense dropping (neutral pad,
reconnect carries on with the same pad, the game's colour comes back but never its old rumble); quiet controller →
neutral; rumble flood ≤ RUMBLE_HZ + 3 per second; Bluetooth silent/slow-write/broken-write; stop and shutdown
forced; HidHide on/off, crash recovery, hand-over ordering; state-file freshness, dead process, reused pid; a stale
lock doesn't block; a Mac tracker is unchanged (no file, no engine); sign-in start only when accepted and on;
`control.stop` with and without the translator; window modes (asks, hands over, times out, falls back after 10 s).

**Cost.** Translator work per report on the Mac with a fake pad: ~10 µs (parse + build + pad update + pump) =
0.25 % of a core at 250 Hz, bound in a test at 5 %. A resting controller costs the driver nothing (one update, not
one per report). On Windows the driver calls add to that: the owner measures it with
`tools/background_bench.py --tracker` (test plan step 9).

**Words changed** (`NOTICE_VERSION` 4→5, so everyone reads it again): the notice's fourth point is now *After you close the
window* (it keeps working until you turn it off; a background helper holds the pad; nothing is sent anywhere), replacing
"Stays on this computer … runs only while DualHealth is open" (a fifth point no longer fits the 900×600 notice); the PS to Xbox page sub-lines
(`XBOX_SUB`, `PS4_SUB`) and the FAQ entry say it keeps working after the window closes, until you turn it off; README
and `docs/LIMITATIONS.md` say the same; the close dialog says what happens to the controller at the moment it matters.
The new strings are not in the catalogs yet (one translation pass later): `tests/test_i18n_catalogs.py` fails until then.

**Only Windows can answer:** that ViGEm removes a pad when its process is killed; the same-exe whitelist for
HidHide; a real game or the check tool seeing the pad across window open/close; Bluetooth rumble under load from the
tracker; start-at-login with only the translator on; the tracker's real CPU while a game runs.


## 100. The Compatibility page (owner, 2026-12-14, items 9, 9b, 12, 13, 15)

**Name.** "PS to Xbox" became **Compatibility** (the translator has a PS4 mode now, so the old name said too little). The
name is the page's menu entry and title (`main_window.XBOX = mark("Compatibility")`), and the notice, FAQ, game support
hint, README and `docs/LIMITATIONS.md` send people to "the Compatibility page". The file stays `ui/pages/xbox.py`; the
internal ids (`XBOX`, `XboxPage`, the settings keys) did not change.

**Layout** (fits 1280 × 820 without scrolling in both modes; `tests/test_xbox_page.py`, the fit audit's `xbox_states`):
left column TRANSLATOR (switch, Games see: Xbox / PS4), OPTIONAL (hide the DualSense, HidHide), WILL MY GAME NEED IT?;
right column WHAT GAMES SEE (the pad, then its count) and GOOD TO KNOW (Steam, Epic / EA app / other launchers, anti-cheat
as one block, each with a bold lead-in). The page is wider than Settings (1120 px, not 1040) because it has more to
say. The "two controllers" and "after you close the window" facts live where they belong now (the HidHide rows and the
switch's own line) instead of repeating as rows.
- The pad drawing has `PAD_AIR` = 26 px under it, as on the test pages.
- **PS4 pad** (`ui/widgets/ps4_pad.py`): drawn from `ds4.from_state` read back with `ds4.unpack`, so it is the 63 bytes a
  game gets. 21 inputs: 4 face buttons, L1 R1, L2 R2 (filled by depth), the d-pad's four directions, both sticks (cap follows),
  L3 R3, Share (the DualSense's Create), Options, PS, a touchpad click, and a finger on the touchpad (a dot where it is).
  Shares its pens and captions with the Xbox pad (`xbox_pad.PadBase`). Both pads are physical: always left to right.
- **The 2–4 px sideways shift** was the page scroll bar appearing in one mode and not the other (the content is
  centred, so a bar shifts it by half its width). Both modes now take the same room (one pad slot, reserved lines),
  and the page no longer scrolls at 1280 × 820 in either; a test pins the page's and the drawing's position in both.
- **HidHide** is looked for again whenever the window comes back to the front (`QApplication.applicationStateChanged`,
  and the window's own activation), not only when the page is shown: a person installs it from the maker's page in the
  browser and returns, and the switch is there. The page says: "Once HidHide is installed, DualHealth finds it by itself.
  The first time, you may need to replug the controller or restart." (`HIDE_JOINS`; `HIDE_REPLUG` still covers it live.)
- Not changed: hiding stays opt-in and asks first, the disabled switch plus "Get HidHide", `NOTICE_VERSION` 5.

**"DualHealth only reads your controller"** (item 12; no switch): a point on the welcome sheet ("Plays well with your
other tools"; `WELCOME_VERSION` 4) and a line under Settings ▸ Track in the background. On Windows both begin "Unless
you turn on Compatibility, …" because the translator is the one thing that writes to a (virtual) controller, and only
when the person turns it on. Still true: the tracker opens the controller shared and only reads; the open app writes
during a test or calibration the person starts. The welcome sheet closes its gaps a little on a window under 620 px so
the fourth point fits 900 × 600; the Settings tracker status line takes no room while it is empty.

**History** (item 15) fits 1280 × 820 whole on the Mac too (it was 6 px over with the pinned Export header and the
conclusion line): tighter head spacing and row padding. `test_history_fits_without_scrolling_at_1280` asserts 0 on every system.

**Translations.** 77 new strings in all 11 languages (1634/1634 each); stale entries (the old page's words, the old cue
lines) were removed; the glossaries have the new terms (Compatibility, light bar, translator, light cues, Share).
**Fit audit** (`tools/i18n_audit.py`): 12 languages × 1280 × 820 and 900 × 600, plus History with data; new views: the
Compatibility page's states (with its scroll range), the close-window question (both variants), and the cue menus.

## 101. DualHealth Lite (owner, 2026-12-15): the same app without the 3D controller

"For people who just want our features and not the aesthetics. Since we remove the 3D aspect, Lite doesn't need the
Overview at all." One codebase, two build flavours; for Mac and Windows. The full story is `docs/RELEASE_LITE.md`.

- **One switch:** `dualsense_health/edition.py` (`lite()`): a frozen build reads the `edition.txt` its spec wrote, from source
  `DSH_EDITION=lite`. Nothing else decides.
- **Pages:** no Overview; Lite opens on **Sticks** and gets a **Checkup** page (the Overview's chips, Checkup and Internals
  only, without the hero; the same `DashboardPage`, `make_hero()` gives it `ui/lite_hero.py`'s stand-in, which also keeps the
  "remembered light-bar colour comes back on connect" behaviour that lived in the hero). Ctrl+1.., L1/R1, the page menu,
  Help's questions and the smoke test follow `main_window.PAGES`.
- **Lights:** the light-bar row was already on Sound & light; **Lights ▸ Player lights / Mute light** are new there (both
  editions); `PLAYER_PATTERNS` moved to `lights/palette.py`.
- **No web engine:** Lite never imports `ui/widgets/hero3d.py`, `ui/view3d/widget.py` or QtWebEngine
  (`tests/test_lite_ui.py` imports the whole app with them unimportable and runs the pages and the intro).
- **Builds:** the Mac spec and `build.sh --lite`, the Windows spec / `.iss` (`/DLite=1`) / `build.ps1 -Lite`, CI on a tag
  (both flavours on one release). The Mac spec is now tracked: `*.spec` in `.gitignore` had hidden it, so
  `packaging/macos/DualHealth.spec` was never committed on mac-packaging.
- **Side by side:** shared data folder, tracker, login entry and window lock; `autostart.repair` leaves an entry that points
  at the other edition's program; see RELEASE_LITE.md for what the uninstallers do.
- **Measured (Mac):** `.app` 384 → 105 MB, `.dmg` 115 → 32 MB, running memory 943 → 221 MB.

## 102. DualHealth Lite on Windows: built, self-tested, measured (Windows PC, 2026-12-15)

The Mac agent wrote the Windows Lite build (§101, docs/RELEASE_LITE.md) without a Windows machine. On the owner's PC
(Windows 10 Pro 19045), as the normal user:

- **Builds:**
  - `tools\windows\build.ps1 -Lite` and the full build both succeed, with no changes to the build files;
  - **Lite: 164 MB folder; full: 625 MB.**
- **Contents:**
  - Lite has no QtWebEngine, no `ui\assets\model` and no `ui\view3d\web`;
  - it keeps the licences, ViGEmClient.dll and libopus-0.dll;
  - `edition.txt` says `lite`.
  - The biggest parts left are PySide6 (94 MB), numpy.libs (21 MB) and SDL2 (9 MB).
- **Self-tests** (`--smoke-test`, a scratch DSH_DATA_DIR):
  - Lite: `"ok": true`, edition lite, no Overview, no web engine, starts on Sticks;
  - the full app: `"ok": true`, 3D working, starts on the Overview;
  - both switch to German and back, and quit with code 0.
- **Memory** (simulator, window open, 25 s, private memory of every process the app started):
  - **Lite 92 MB in one process; full 581 MB in two.**
  - The Mac's Lite is 221 MB; Windows counts private memory (USS), so the two figures aren't directly comparable.
- **A bug found and fixed:** `launch.program_edition` looked for "dualhealth lite" with a space.
  - The Windows exe is `DualHealthLite.exe`. Run from `dist\DualHealthLite`, or copied anywhere outside the
    installer's "DualHealth Lite" folder, Lite was taken for the full app, so it read its own login entry as the
    other edition's and left it stale.
  - Spaces no longer count. Trap: `test_the_windows_lite_exe_is_lite_wherever_it_runs_from`, which fails without
    the fix.
- **Not done here (Inno Setup isn't installed on this PC, and installing it changes the system):**
  - building both installers (CI does it on a tag);
  - RELEASE_LITE.md's Windows checks 4, 5, 7 and 8: both installed side by side, one shared tracker and login entry,
    uninstalling one, SmartScreen.
  - They need both installers on this PC, so they're done with the owner after the first CI build.
- **Lint:** the Mac agent's tools break the 120-character limit, with a few unused imports and variables
  (`uv run ruff check tools`: about 40 findings, all in tools, none in src or tests). That cleanup is the Mac agent's.


## 103. Windows check of the Mac's overnight work (items 1–18, Lite): what broke on Windows and the fixes (2026-12-15)

The Mac agent built items 1–18 and Lite without a Windows PC. On the owner's PC, the full suite had 97 failures and
one group hung for over an hour. What they were:

- **A real Windows bug: settings saves failed, and a busy read could lose the settings.**
  - Since §99 the tracker reads settings.json every second. On Windows a file another process has open can't be
    replaced, and one being replaced can't be opened.
  - Measured with one thread saving and one reading: **1,748 of 2,466 saves failed** ("Access is denied").
  - Worse, a busy read was taken for a missing file. It fell back to the backup copy, or to the defaults, which the
    next save could write back over the person's settings.
  - Fix: `storage/jsonfile.busy_retry`. On Windows a PermissionError is retried for up to about a second, then
    raised (a read-only folder still fails). Same stress test after the fix: 0 failures.
  - Tests: `tests/test_jsonfile_busy.py` (an open handle, the stress loop, a busy read, a real permission error).
- **The same weakness in the translator's hand-over files** (`translator/shared.py`):
  - A busy `translator_state.json` read as "no tracker", so the window could plug in a second virtual pad, the thing
    §99 exists to prevent.
  - The tracker's every-second publish failed while the window had the file open.
  - Both now use `busy_retry`. `monitor/lease.py`'s lock is written in place, never swapped, so it's fine.
- **Tests started real background trackers.** Switching the translator on in a test made the app launch a real
  `python -m dualsense_health.monitor`.
  - A full run left **40** of them running. Each used a scratch data folder, but opened the real controller.
  - No virtual pad was left behind, the real login entry was never touched (tests use a scratch Run key, §70), and
    the owner's own tracker was never touched.
  - Fix: `tests/conftest.py` stands in for `control.subprocess`, so the app's own launch raises. The app already
    treats that as "no tracker", and the window keeps the translator. That cleared 20 translator / HidHide / PS4
    failures, which were really the stray tracker's doing.
- **Tests that hadn't followed the new code** (fine on the Mac only because they skip or take Mac paths there):
  - **The close dialog:** answered "choice 0", which on Windows is "Keep it running in the background". It now
    answers with the button's words.
  - **The wipe:** the stand-in for `control.stop` didn't take `everything=True`.
  - **Fake trackers and hub:** a bare `Tracker` needs its `translation` part, and the fake hub needs `connected`.
  - **The view controls:** they now walk bar, light, tilt, pill.
  - **Pretend-Mac bundle tests** (POSIX paths, `os.getuid`) skip off the Mac.
  - **Viewer files** are read as UTF-8 (Windows read them as cp1252).
- **Left for the Mac agent:**
  - **Translations:** the 10 new Lite strings are missing in the 11 languages, so `test_i18n_catalogs` fails (55
    cases).
  - **The Mac build file:** `packaging/macos/DualHealth.spec` was added on both mac-overview-3d (the early "hook"
    version) and mac-lite (the finished one). windows-phase keeps the mac-lite version.
- **The owner's start-at-login entry** was rewritten to point at a temporary copy the PC agent opened the app from
  (`autostart.repair`: the app follows itself). It isn't changed back without the owner's yes. It corrects itself
  the next time the owner opens DualHealth from their usual folder.
- **The full suite on Windows after the fixes** (6 groups):
  - 1,855 passed, 67 failed, 17 skipped, and no test trackers were left running.
  - `test_history_header` (8) and `test_traps::test_health_note_has_its_own_row` failed only because the PC was
    busy. They all pass when run on their own.
  - `test_i18n_catalogs` (44): the Lite strings, which the Mac agent translates.
  - `test_i18n_fit` (14): translated text is cut off with Windows fonts (the welcome sheet at 900 × 600, Arabic
    Settings, Bengali pills and Help rows). The older code fails the same way, so it isn't new. The detail for
    the Mac agent is in item 7 of `docs/notes-incoming/owner_ui_notes_2026-12-15_windows.md`.
- **After the Mac's 05:09 push** (guide, Turn off controller, pop-ups; merged, 6 groups):
  - `test_i18n_catalogs` passes now.
  - **One crash that only happens in a long run:** `test_translator_background_ui::test_keep_running_that_times_out…`
    crashes with an access violation inside `QApplication.processEvents()` (called from
    `TranslatorController._pump_events`). It happens only after `test_audio_lights`, `test_recorder`,
    `test_turn_off`, `test_guide`, `test_issues`, `test_explore_flows_sticks` and `test_game_translator_advice` have run
    in the same process, every time. With the file on its own, or with any one of those files before it, it passes.
    It's probably a Qt object an earlier test left behind getting an event. It isn't proven to be test-only: the real
    app runs this loop while the close question is open.
  - **One flaky test:** `test_turn_off::test_hub_a_failed_turn_off…` once saw no answer within its 2 s, after the audio
    and recorder tests. It passes alone and in pairs.
- **Looked at 2026-12-15 (Mac, fit round 2):**
  - The translator crash does not happen on the Mac: the same 8 files in the same order (258 tests) pass. It is
    Windows-only and not reproduced, so the cause is not proven. The wait in `keep_running_after_close` only pumps events
    so the window stays alive while it listens; in the test nothing waits for an event, so the test now stubs
    `_pump_events` (it stays real in the app, where it is needed). If the crash ever shows in the app, the next step
    is `QApplication.sendPostedEvents` + `gc.collect()` before the pump, to find which earlier test leaves an object.
  - The flaky `test_turn_off::test_hub_a_failed_turn_off…` waited 2 s for a worker thread. `wait_for` now waits up to
    10 s (it returns as soon as the answer is there), so a loaded machine no longer fails it.


## 104. Final release review: words and information (2026-12-15, version 0.1.0)
A read of every English string (tr / mark calls), the Help, guide, welcome and About text, the README and the user-facing
docs against the code. No feature was added.
- **Positioning:** DualHealth is all-in-one: a health checker (every part tested, History over time), a calibrator (stick
  centre and range) and, on Windows, Compatibility (PS5 to Xbox or PS4, HidHide). Said in the README, the welcome, About and
  a first Help answer ("What is DualHealth?"). The Mac says honestly that Compatibility is Windows only. Triggers are
  tested (range, both motors, effects), not calibrated: the app has no trigger calibration, so no text claims one.
- **Stale names fixed:** "Check internals" is the button "Internals only" (and a known issue's source is "the internal
  check"); "Does this computer see it?" is "Check this computer"; "DualSense Health" is "DualHealth"; "lightbar" is "light
  bar"; "we/us/ours" is "DualHealth"; "pad" is "controller"; "the owner's PC" no longer reaches users; "→" in menu paths is
  "▸". Internals only is 5 seconds everywhere. PS4/PS3 are "not supported yet", the Edge "recognised but not tested".
- **Help's USB/Bluetooth table:** the Windows columns were still "to be measured"; they now hold what §78 (USB) and §81
  (Bluetooth) measured. "Windows is tested next" is gone.
- **Mac welcome:** no longer mentions the Windows-only translator.
- **README / PRIVACY:** "no network code" was not true of the optional High-detail textures download (one file from GitHub,
  once, only if switched on); both now say so. The asset itself is not published yet (HD_TEXTURES.md): until it is, the
  switch answers "The sharper textures aren't published yet".
- **Privacy:** no local machine paths in tracked files (media folder placeholders in docs, `~/dualhealth-media` as the
  tools' default output folder).
- All edits are in the 11 catalogs; `tests/test_i18n_catalogs.py` and the fit audit (3 shards) pass.
