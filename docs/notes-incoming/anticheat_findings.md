> **RESOLVED 2026-12-15. The findings are in docs/LIMITATIONS.md (anti-cheat line). The notice already reads "Anti-cheat: your own choice". The offline game tests (step 4) were never approved; they are not required for release.**

# Xbox translator and anti-cheat: what we know (2026-12-14)

Steps 1–3 of the Mac agent's anti-cheat task: inventory and public research only. **No game was launched and nothing
was tested.** Step 4 (offline-only tests) waits for the owner's OK, game by game.

## 1. Inventory (the owner's Steam libraries, read locally)

Steam lists 13 installed games, in two libraries (C: and D:). Anti-cheat was looked for by file and folder names
inside each game folder (EasyAntiCheat, BattlEye, Vanguard, Ricochet, PunkBuster, nProtect/GameGuard, Denuvo, …).

| Game | Anti-cheat on disk / publicly known | Offline mode? |
|---|---|---|
| ELDEN RING | Easy Anti-Cheat (EOS), `Game/EasyAntiCheat` | Yes: the title screen offers to start offline |
| eFootball | No files found; public reports say Denuvo Anti-Tamper since v3.0.0 (Aug 2023), and one reports Denuvo Anti-Cheat | Mostly online (login needed) |
| Street Fighter 6 | No anti-cheat files; Denuvo Anti-Tamper (DRM, May 2023), no client anti-cheat found | Yes: Arcade, Training, World Tour |
| DRAGON BALL GEKISHIN SQUADRA | No anti-cheat files found; nothing public found | No: online 4 v 4 only |
| Garry's Mod | VAC (Steam's own, server-side; no files) | Yes: single player |
| Castle Crashers, Stardew Valley, Feeding Frenzy 2, Spooky's Jump Scare Mansion, Electoral Carnage, How Many Dudes?, 3DMark Demo | None | Yes |

**Leftover folders:** a few MB each, not installed according to Steam: Helldivers 2 (GameGuard files), Splitgate 2
(MerlinAntiCheat), Marvel Rivals, Counter-Strike, FragPunk, Battlefront II, Jedi Survivor and others.

## 2. Public reports and statements

- **EA (Javelin anti-cheat) blocks input emulators on purpose.** An EA anti-cheat staff member wrote that
  "DS4Windows and other software emulators for input are not allowed", and that they update their blocks when the
  tools try to evade them. Players report the same in Battlefield 6 (the beta, Aug 2025, wouldn't start with
  DS4Windows running), FC 24, F1 24, WRC and Battlefield 2042. reWASD's virtual devices are blocked too.
  - None of these games is installed here, but **this is the only vendor with a clear statement.**
  - Sources: forums.ea.com "DS4Windows detected as cheat" (Battlefield); "Why is DS4Windows suddenly being flagged by
    anticheat" (WRC); "F1 24 not allowing DS4 and virtual controllers"; "EA Javelin anticheat – recent software
    blocks"; TweakTown, "Battlefield 6 beta won't open if DS4Windows is running" (Aug 2025).
- **Apex Legends (EA, EAC):** a player bug report asks EA to act on "input spoofing via ViGEmBus": using a
  keyboard and mouse as a virtual Xbox pad to get controller aim assist. This is the cheating worry behind the
  blocks. Source: forums.ea.com, Apex Legends bug reports.
- **Easy Anti-Cheat (Elden Ring):** no public statement or ban report about ViGEm or DS4Windows was found. Steam
  community guides (2022) use DS4Windows with Elden Ring. Elden Ring's "Inappropriate activity detected" message has
  appeared without cheating, for example after patch 1.05 (June 2022) and on Steam Deck in 2024. FromSoftware said
  the message can appear wrongly; reports said accounts weren't banned. Sources: Steam Elden Ring discussions;
  Siliconera and PCGamesN (2022); PC Gamer and VideoGamer (2024).
- **VAC (Garry's Mod):** Valve never says what VAC detects. There's no statement about virtual controllers; Steam
  Input itself is a virtual Xbox pad, made by Valve. Sources: developer.valvesoftware.com/wiki/VAC; Steam Support.
- **Street Fighter 6:** Denuvo *Anti-Tamper* (DRM against piracy, not anti-cheat), added 30 May 2023. Capcom
  enforces cheating through its terms of use. No reports about virtual controllers were found. Sources: GameSpot,
  DSOGaming, Prima Games (May–June 2023).
- **eFootball:** Denuvo since v3.0.0 (Aug 2023). GamingOnLinux lists Denuvo Anti-Cheat; nothing was found about
  virtual controllers. Sources: DSOGaming, multiplayer.it, GamingOnLinux.
- **Gekishin Squadra:** nothing public about its anti-cheat or controllers.
- **HidHide:** no report of an anti-cheat flagging HidHide itself was found.

**Honest gap:** for every installed game, "no reports found" means unknown, not safe. Anti-cheat vendors don't
publish lists, and a block can arrive with any update.

## 3. Risk table

| Game | Anti-cheat | Offline mode | What reports say | Risk (translator on) |
|---|---|---|---|---|
| ELDEN RING | Easy Anti-Cheat | Yes | Nothing about ViGEm; DS4Windows guides exist; false "inappropriate activity" flags happened | **Medium** online, **low** offline |
| eFootball | Denuvo (anti-tamper, maybe anti-cheat) | No (online) | Nothing found | **Medium** (unknown, online-only) |
| Street Fighter 6 | None found (Denuvo DRM only) | Yes | Nothing found | **Low** offline, low–medium ranked |
| DB Gekishin Squadra | Unknown | No | Nothing found | **Medium** (unknown, online-only) |
| Garry's Mod | VAC (server-side) | Yes | Nothing found | **Low** |
| Offline games (Stardew, Castle Crashers…) | None | Yes | n/a | **None** |
| EA games (Battlefield, FC, F1, Apex), not installed | Javelin / EAC | n/a | **Explicitly blocked** | **High**: don't |

## 4. Proposed testing (only with the owner's OK, one game at a time)

- **Order:** Garry's Mod (single player), then Street Fighter 6 (Training), then Elden Ring started **offline**.
- **Not tested at all:** eFootball and Gekishin Squadra. They're online-only, so the task's own rule (never
  online) excludes them.
- **For each test:** translator on, with HidHide on and then off. Check:
  - Does the game see the pad?
  - Does the anti-cheat warn, block or crash?
  - Does the game see one controller or two?

## 5. Proposed notice wording (notice.py not changed: waiting for the owner)

Current:
> **Not for games with anti-cheat**: Online games with strict anti-cheat (many shooters) may block a virtual
> controller or flag your account. Switch it off before playing them.

Proposed (matches what we know: one vendor blocks on purpose, the rest is unknown):
> **Online games may refuse it**: Some online games block virtual controllers on purpose. EA's games do
> (Battlefield, FC, F1, Apex), and others may treat one as cheating. Switch it off before playing online, unless
> you know the game allows it. Single-player and offline games are the safe place for it.

Shorter alternative, if space is tight at 900 × 600:
> **Online games may refuse it**: Some (EA's, for one) block virtual controllers; others may flag them. Switch it
> off before playing online.

If the title changes, update the tests that look for "anti-cheat" (tests/test_translator_ui.py and the Mac branch's
notice tests).
