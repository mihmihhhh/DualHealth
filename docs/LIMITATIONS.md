# Limitations and known problems

What DualHealth **can't** do, what is **known to go wrong**, and what has **not been explored deeply enough** to trust
yet. It is written so nobody, user or developer, mistakes a guess for a measurement. The section numbers (§) point to
the evidence in `PROJECT_NOTES.md`.

Each item carries one tag:

- **Impossible**: the controller, the protocol or the operating system doesn't allow it. No amount of code fixes it.
- **Known problem**: it happens today; a workaround may exist.
- **Not explored**: never tested, tested on one setup only, or an open question.
- **Caveat**: it works, but read the numbers with this in mind.

Last reviewed 2026-12-15, after the incoming-notes pass. Keep it up to date: when something here is solved, move it to the "Solved"
list at the end rather than deleting it.

---

## The big picture

- **Only two controllers have ever been tested**: the owner's healthy white DualSense (CFI-ZCT1W, V1, firmware
  0x0110002A) and one faulty black one. Every threshold, every "normal" number and every firmware observation comes
  from them. Other units, other revisions and other firmware may behave differently. *Not explored* (§25.2, §52)
- **Software can't press buttons or move sticks.** Every hands-on test needs a person, and a person can do it
  wrong. The simulator is a model of the controller, not its firmware. *Impossible* (§27)
- **Many thresholds are educated guesses** tuned on one controller: drift, jitter, circularity, bounce, impact,
  actuator strength, Checkup grade weights, battery health. They are marked "to tune" in the code. *Caveat*
  (§25.5, §25.10, §39, §42, §76)
- **Bluetooth and USB see different amounts of detail**, and so do macOS and Windows (see the next section). The same
  controller can look slightly different depending on how and where it's connected. *Caveat* (§47, §81)

## Connection: USB and Bluetooth

- **The report rate depends on the cable, the radio and the OS.** USB gives about 250 reports a second on both
  systems. Bluetooth gives about 66/s on the Mac and about 690/s on Windows 10 with the owner's adapter. Anything
  counted per report (short presses, gaps, rest samples) differs between them. *Caveat* (§47, §81)
- **macOS keeps this DualSense's Bluetooth link slow**: about 5 KB/s going to the controller, roughly 23–35
  reports a second depending on size. Our timing changes made no difference, so it is a limit of the link. It is
  why the speaker over Bluetooth can't play in real time on the Mac and why HD haptics skip there. *Impossible on
  this Mac* (§49, §50)
- **Lost-report counting over Bluetooth is an estimate.** The packet counter has only 4 bits; at 690/s it wraps
  every ~23 ms, so 16 or more lost in a row can't be seen from the counter alone. The app uses the controller's own
  clock to fill the gap, with safety checks. Before that fix, two minutes showed 150,000 "lost". *Caveat* (§47, §51,
  §81)
- **"Connected but no input"**: sometimes, with an orange light, the controller answers but sends no input and
  accepts no output, to any app. Only a full power-off (hold PS for 10 s) clears it. The app detects 3 s of silence
  and says so. *Known problem, workaround in place* (§47, §49, §55)
- **The controller remembers only one computer.** A new pairing is saved only at a normal power-off. If the
  controller restarts before that, for example after an Undo, it goes back to the previous computer: Windows still
  says "paired" while PS only blinks. The fix is to remove the device and pair again. The app can't prevent this;
  its steps warn about it. *Impossible to avoid* (§81)
- **Undo over Bluetooth restarts the controller**, and it may reconnect to another computer it knows (it went to the
  owner's Mac). The app stops waiting after 8 s and explains. *Known problem, mitigated* (§81)
- **A busy PC radio loses real reports.** With Discord voice running during a match, up to 4 % a minute was lost.
  That is the radio, not the controller. *Caveat* (§82)
- **Bluetooth adds a few milliseconds of delay and jitter**, accepted as a documented exception to "Bluetooth =
  wired". *Caveat* (§22.4)
- **An untouched Bluetooth controller switched itself off after ~12 minutes** (most likely its own idle power-off).
  Whether that timeout can be read or changed on a PC is unknown. *Not explored* (§52)
- **Reading the full Bluetooth report means switching the controller into its long report mode.** Whether that
  disturbs Steam Input or games that expect the short report was never tested. *Not explored* (§19.3, handover 7F)

## Sticks and calibration

- **Permanent calibration only over the USB cable, by choice.** A radio drop in the split second of a save is the
  one way to half-write the controller's permanent memory. Temporary calibration works over Bluetooth. *Design
  limit* (§25.8, §43, §47)
- **Range calibration over Bluetooth is proven on Windows only.** On the Mac it stays locked until tested there.
  Whether a temporary range survives plugging the cable in (so you can Keep it without redoing it) is unknown.
  *Not explored* (§81)
- **The 4-corner centre wizard has never been tried over Bluetooth** and stays cable-only. *Not explored* (§81)
- **Calibration can't fix hardware.** A dead sensor track (the black controller's right stick read ~90 of 4095) or a
  worn spring that lands somewhere new each time can only be helped by a deadzone or a new part. *Impossible* (§46,
  §52, §53)
- **The centring spring never lands in exactly the same place.** It depends on the direction you let go from (about
  ±2–2.5 %). One reading can't prove drift, and calibration can only aim at the average. *Caveat* (§25.7, §46, §47)
- **Range calibration also moves the centre.** The app runs a fine centre afterwards. *Caveat* (§25.11)
- **The hands-off fine-tune centres on wherever the stick last stopped**, so it carries that bias. The corner wizard
  or "centre from flicks" is better. *Caveat* (§30)
- **A held or moving controller ruins a hands-off check.** The app asks for a retest when it notices, but it can't
  always notice. *Caveat* (§72, §80)
- **A dead or stuck stick axis leaves no trace in History**, because History only samples the stick near the centre.
  The live checks catch it. *Known problem* (§52, §55)
- **On Windows the corner wizard once gave a worse centre than the saved one** (it was undone), and once its card
  vanished without a Keep. Neither was reproduced. *Known problem, unexplained* (§81)
- **Unknown**: whether a firmware update resets your calibration (the app re-checks on every connect), and what the
  firmware does if the app quits mid-calibration (a restart clears it). *Not explored* (§25.9, §43)
- **A software deadzone or recentre that games use would need a virtual controller driver.** Not built.
  *Impossible without a driver* (§15, §29)
- **The centre-return wear test exists only as a developer tool**, not in the app. *Gap* (§46)

## Buttons and triggers

- **Trigger resistance can't be measured.** The controller has no force sensor. The app checks where the motor arm
  says it is and asks "did you feel it?". *Impossible* (§2, §16.6)
- **"Impossibly short" presses depend on the report rate.** At ~690/s (Windows Bluetooth) the app sees blips under
  5 ms that the Mac's ~66/s can't. A Windows report may flag a button sooner. The owner's L1 was flagged and a
  stress test confirmed mild early wear. *Caveat* (§34.1, §82)
- **The trigger arm's reported position depends on direction**, and the status bits are not fully mapped. Some
  effects (Bow, Galloping, Machine) are firmware leftovers that may disappear. *Caveat / not explored* (§25.6, §29)
- **Another app can take over the triggers** (a game, DSX). A motor that doesn't move means "check other apps
  first", not necessarily a fault. *Caveat* (§30, §53)
- **Unknown**: whether trigger status changes when a game (not the app) applies effects, which would allow checking
  the motors passively during play. *Not explored* (§19.4)
- **The digital L2/R2 click happens early** (analog ~12–20), not at the end of travel. That's normal. *Caveat*
  (§27.1)
- **PS is left out of Checkup** because on PCs it can open overlays. *Caveat* (§42)

## Haptics and rumble

- **Over Bluetooth, HD haptics use a reverse-engineered path** (report 0x32 at 3 kHz) instead of the USB audio
  device (48 kHz). It works, but it isn't Sony's documented route. *Caveat* (§16.5, §49)
- **On the Mac's slow link, Bluetooth HD haptics skip ~22 % of reports.** On Windows, 0 skipped. *Caveat on the Mac*
  (§49, §81)
- **If the app crashes, the rumble keeps buzzing for ~5 s** until the controller stops it. A normal close stops it
  at once. *Known behaviour* (§81)
- **Motor checks feel the vibration through the motion sensor**, so readings depend on how the controller lies and
  can vary a lot (the same motor read 182–227 mg and later 62–70 mg on one day). Each side is compared with its own
  resting baseline. *Caveat* (§28.3, §72, §80)
- **The haptic motors' coils can't be checked directly**, and vibration that a game drives can't be seen. *Impossible*
  (§18.5, §39)

## Speaker, microphone and headphones

- **Microphone over Bluetooth: not done.** *Not explored* (§22.2, §47)
- **Headphones: never tested on any system** (no wired headphones to hand), and not done over Bluetooth at all.
  Whether the plug-detect bits are valid over Bluetooth is unknown. *Not explored* (§33.4, §47, §78)
- **Speaker over Bluetooth on the Mac can't play in real time**: 1.7 s of sound took ~9 s and broke up, because of
  the slow link. *Impossible on this Mac* (§50, §54)
- **Speaker over Bluetooth on Windows works** in a developer tool. The app's own sound tests still use the cable.
  *Caveat* (§54, §81)
- **The microphone loopback was never measured on the Mac.** Without microphone permission macOS hands the app
  silence with no error. On Windows it measured cleanly (SNR 56–67 dB). *Not explored on the Mac* (§33.3, §78)
- **On a PC the mute button does nothing by itself.** The computer has to mirror it to the LED and the mic.
  Whether the firmware acts on its own is unverified. *Not explored* (§33.2)
- **On Windows the controller's sound devices come back 8–12 s after the controller** and get new numbers. The app
  waits and says "still starting". Whether the Mac does the same after a replug is unchecked. *Known behaviour,
  handled on Windows* (§77, §80)
- **On a new USB port, Windows may make the controller your default microphone and speaker.** The app warns but
  never changes Windows settings. *Known behaviour* (§81)
- **Interface sounds pick their output at start**, so switching outputs needs an app restart. *Known problem* (§57)

## Lights

- **Lights can't be read back. A person has to look.** The previous light state can't be read either, so "put it
  back" means Sony's defaults when the app hadn't set anything. That's also why the light-bar cues need a person to
  confirm the lights first. *Impossible* (§33.1, §33.3, §82)
- **The player-LED order and brightness values come from the community** and were never checked by eye. *Not
  explored* (§33.1, §33.4)

## Motion and touch

- **The accelerometer tops out at about 4 g**, so hard knocks above that are clipped. Knocks are logged from 3.5 g.
  *Caveat* (§39)
- **Phantom-input detection relies on the controller being still**, with a threshold measured on one controller.
  *Caveat* (§34.2)
- **Motion checks done while the controller moves give "retest".** *Caveat* (§39, §78)

## Battery

- **The controller reports only 11 levels** (about 10 % steps, ±5 %), so the app shows a range. No finer value was
  found. Cell health and cycle count can't be read at all. *Impossible* (§18.2, §39)
- **Time spent on a PS5, with the app and tracker closed, or on the cable is invisible**, so battery estimates need
  several sessions before they're confident. *Caveat* (§18.3, §34.3)
- **There is no official Sony battery-life figure.** Reference values are community numbers (V1 ≈ 6–10 h). *Caveat*
  (§18.4)
- **Drain depends on what games do with haptics and lights, which the app can't see**, so comparisons are
  approximate. *Caveat* (§18.5)
- **Not built yet**: the "original vs now" battery card, the warranty reminder, and time-to-full. *Gap* (§55, §63)

## History, tracking and the background

- **Background tracking is off by default.** Closing the window quits the app, but the background helper (the tracker,
  if you switched tracking on, and the translator, if it is on) keeps running without a window. There is no tray or
  menu-bar icon yet, so the helper is invisible; switch it off in Settings (tracking) or on the Compatibility page
  (translator). *Gap* (§31, §56, §99)
- **If the app is killed, up to the last minute of history is lost.** A crash from an error now stops rumble and
  trigger effects at once and is written to the log (§84); a forced kill (Task Manager) still can't clean up.
  *Known problem* (§56, §84)
- **macOS may slow a background tracker down** (0.7–13 % lost when it ran as a low-priority background process).
  The packaged app hasn't been re-checked. *Not explored* (§31, §56)
- **Very large histories could make the daily backup cause lost reports on Windows** (a small input buffer, and the
  backup runs on the same thread). This only matters at ~50 MB or more. *Risk* (§71)
- **No roll-up of old minutes yet.** A year of 24/7 tracking is ~200 MB. *Gap* (§55, §59)
- **A real Windows sign-out and sign-in was never done.** The start-at-login command was run by hand instead.
  *Not explored* (§71)
- **Turn off controller works over Bluetooth only** (a cable keeps the controller on). On the Mac it needs Bluetooth
  permission and says so if it times out. On Windows the call was checked on a real PC (the radio is found and Windows
  accepts the request, with no administrator rights), but not yet with a real controller switching off. *Not explored*
- **Backup & sync (0.1.4) keeps one history, never two.** The snapshot goes to the person's own iCloud Drive / OneDrive
  (off by default) and the newest one wins on restore; two histories are never merged. If two computers back up to the
  same folder, the other one's file is kept next to it as `DualHealth-backup-other-computer.zip`, not overwritten.
  Restore also keeps what was on the computer as a safety copy (`backups/safety/`, the last 3). *By design*
- **Backup & sync was tested with scratch folders only**, never against a real iCloud Drive or OneDrive. The Mac
  iCloud placeholder (`.DualHealth-backup.zip.icloud` → `brctl download`) and macOS's "DualHealth would like to access
  files in iCloud Drive" prompt are untested; Windows folder detection is tested with faked environment variables.
  *Not explored*
- **Restoring while a controller is connected** keeps recording into the restored history (the open session's rows
  continue under the new data). Harmless, but not a clean break. *Known quirk*

## Platforms

- **Windows 11 has not been tested yet.** DualHealth was tested on Windows 10. In theory it should work on Windows 11 too
  (same APIs, and CI runs on Windows Server 2025, the Windows 11 generation), but its Bluetooth stack and pairing
  screens differ, so this is unconfirmed. *Not explored* (§67)
- **Still open on Windows 10**: headphones; uninstall and reinstall; games and coexistence (Steam Input, DSX,
  DS4Windows, HidHide); the UI pass (60 fps, display scaling, dark/light, reduced motion). *Not explored* (handover §7)
- **Packaging**: the Windows build is large (~630 MB) and isn't signed (SmartScreen will warn: More info ▸ Run anyway;
  Microsoft Defender may also flag an unsigned PyInstaller app as a false positive: the README says how to check the
  SHA-256 and allow it). The installer is built by CI; it has not been tried on a clean real PC. The Mac app is built by
  CI and ad-hoc signed, but not notarised, so on macOS 15 and later the first open needs System Settings ▸ Privacy &
  Security ▸ Open Anyway (right-click ▸ Open only works on macOS 14; README, docs/RELEASE_MAC.md). Both stay this way
  until the owner buys the Apple and Microsoft certificates. Only one edition (full or Lite) should be installed at a
  time. *Gap* (§71, §84)
- **Windows draws a few symbols as empty boxes** (the menu pill's "⌃"), so Windows uses the words Cross/Circle
  instead of ✕ ○. *Known problem* (§71, §81)
- **No firmware updates**: the app never flashes firmware, and there is no Sony updater on the Mac. *By design* (§14)

## Other controllers

- **DualSense V2 (CFI-ZCT2W): untested.** Telling V1 and V2 apart rests on one data point. V2 reportedly has a
  different Bluetooth chip and one microphone. *Not explored* (§16.1, §41)
- **DualSense Edge: recognised, not tested.** It was never tested with a real Edge. Its profiles may reshape the
  sticks before the app sees them, and trigger stops shorten travel (not a fault). *Not explored* (§16.6, §60)
- **PS4 and PS3 controllers: "not supported" message only**, never tried with a real pad. *Not explored* (§46, §60)
- **No clone or fake check.** Clones without calibration memory are handled read-only. *Not explored* (§30, §46)
- **Xbox and other pads: not supported.** *Not explored* (§46)

## Games, Steam, DSX and the translator (Xbox or PS4)

- **Windows' XInput never sees a DualSense by itself.** XInput-only games need Steam Input, DSX or a translator.
  *Impossible without a virtual pad* (§45, §81)
- **The translator (Xbox or PS4), on the Compatibility page, is built and tested, but young.** It has run on one
  controller and one PC, not yet in a real game.
  - It needs the ViGEmBus driver already installed (retired but still working; DualHealth never installs it).
  - It keeps working after you close the window, until you turn it off on the Compatibility page: the background
    tracker holds the virtual pad (it starts with Windows while the translator is on, §99). If that helper can't
    start, the window runs it itself and asks before closing. Turning *Track in the background* off stops
    recording only, never the translator.
  - Games that also read the DualSense may show two controllers: the optional HidHide hides it (§87–90).
  - Games with kernel anti-cheat may block a virtual pad or flag an account: using it with them is the person's
    choice. EA's games (Battlefield, FC, F1, Apex) are reported to block virtual pads on purpose. No game has been
    tried with anti-cheat running. *Not explored / risk*
  - Tested over USB and Bluetooth (Xbox: every XInput version, DirectInput, SDL; PS4: read back through Windows'
    HID layer, live, every input). *Not explored / risk: no real game yet* (§85, §86, §98)
- **The PS4 mode can't be a PS3 or PS5 controller.** ViGEmBus presents only Xbox 360 and PS4 pads. PS5 games read
  the DualSense directly anyway, and PC games that know the PS3 pad also know the PS4 one. A virtual PS4 pad has no
  adaptive triggers or HD haptics. *Impossible with this driver* (§98)
- **"Check a game…" is a prediction from the game's files.** Input code loaded at runtime can't be seen, and it
  hasn't been checked against real games. *Caveat* (§45)
- **Running tests while a game or Steam drives the controller makes them fight over it.** The tracker only reads,
  so it's safe. Coexistence with Steam Input, DSX, DS4Windows, reWASD and HidHide is untested. *Caveat / not
  explored* (§19.3, handover 7F)

## Safety: things that have hung a controller

- **Speaker audio sent in the wrong report froze a controller** (white light, no buttons, not even the 10 s PS
  hold) until the **reset hole on the back, next to the SONY logo**, was pressed. That tool now refuses to run
  without an explicit unsafe flag. *Known hazard* (§51, §54)
- **The app's safety code can only stop sending.** It can't undo a report the firmware already choked on. Three
  old developer experiments still lack the safety wrapper. *Known risk* (§51, §55)
- **The internal check only nudges memory temporarily, never permanently.** If the link drops mid-check, it says
  to restart the controller. *Caveat* (§39, §43)

## The app and its tests

- **The full test suite is slow** (25–90 min) and can hang when every file runs in one go. Each file passes on its
  own. A few timing tests fail under load. *Known problem* (§70)
- **The 3D controller (Full edition only; Lite has none) is close to the real thing, not identical.** It runs in
  the app's built-in web view. Metal parts can look a little darker than the model's own render, and a weak PC may
  prefer the flat 2D drawing. *Caveat* (§32, §77)
- **Before any public release**: confirm the icon licence (SVG Repo) and check the use of "DualSense" in the project
  name. DualHealth is MIT-licensed, with every third-party licence bundled. *Gap* (§41, §55, §84)
- **Small windows scroll.** At 930 × 600 the History page still scrolls inside the page (its charts need room),
  and the Sticks and Triggers drawings get smaller. Nothing is cut off. *Caveat*

---

## Solved (kept so nobody re-investigates)

- Temporary calibration over Bluetooth works (CRC seed 0x53). Earlier notes said USB only. (§47)
- Classic rumble does **not** latch the controller. That was the half-working link. (§49, §81)
- HD haptics over Bluetooth on Windows: 0 % skipped. (§81)
- Range re-centre on Windows once wrote centres off by up to 700 and hung. It is now fixed with a stillness check
  and a 15 s limit. (§81)
- On macOS the app used to hide the controller from games. It now opens it shared. (§45)
- The Windows tracker died when its console window was closed. It now runs with no window. (§81)
- The app → tracker hand-over used to split battery runs. (§64, §71)
- Bluetooth "lost" counts of ~150,000 a minute. (§81)
- A Bluetooth controller taken for USB when Windows briefly said "unknown", so a whole match was misread. (§83)
- Errors vanished in the windowless app; the app could open twice. Now logged, and one window only. (§84)
