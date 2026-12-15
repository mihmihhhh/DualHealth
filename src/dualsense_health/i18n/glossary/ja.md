# Japanese (ja) glossary

## Voice and address
- Calm です/ます polite register, impersonal; no あなた unless the English says "you" as a subject that cannot be dropped.
- Status messages end in 。; button labels, tabs, chips and headings have no trailing 。 (noun or verb stem: 保存, 元に戻す, 開始).
- Full-width punctuation (、。：（）？) in Japanese text. No space between Japanese and Latin/digits, except before units that keep
  their space in the source (`{mg:.0f} mg`, `{hz:.0f} Hz`).
- Menu paths keep the source arrows (▸, ›, →) with a space on each side.
- Plurals: `other` only. Counters: 件 for items/problems, 回 for presses/flicks/runs, か所 for positions, 台 for devices.
- Mid-sentence question marks stay full width with a trailing space only where the source has one (e.g. 接続できませんか？ ヘルプを開く).

## Fixed terms
| English | Japanese |
|---|---|
| controller | コントローラー |
| stick / left stick / right stick | スティック / 左スティック / 右スティック |
| trigger / adaptive triggers | トリガー / アダプティブトリガー |
| trigger motor, actuator | トリガーのモーター, アクチュエーター |
| drift | ドリフト |
| deadzone | デッドゾーン |
| haptics / HD haptics | ハプティクス / HDハプティクス |
| vibration, rumble | 振動 |
| calibration / recalibrate | キャリブレーション / 再キャリブレーション |
| Keep / Keep permanently / Undo | 保存 / 永続保存 / 元に戻す |
| Fix (stick page) | 修正 |
| Quick fine-tune / Centre from flicks | クイック微調整 / フリックで中心設定 |
| range | 可動範囲 |
| battery | バッテリー |
| Checkup | 点検 |
| health check | ヘルスチェック |
| Check (verb, buttons) | チェック (ドリフトをチェック) |
| grade | 評価 |
| history | 履歴 |
| health notes | ヘルスノート |
| known issues | 既知の問題 |
| phantom inputs | 勝手な入力 |
| bounce / bouncing | チャタリング |
| hands off / thumbs off | 手を離す / 親指を離す |
| Xbox translator | Xbox変換機能 |
| Steam Input | Steam入力 |
| lightbar / side lights / player LEDs | ライトバー / サイドライト / プレイヤーLED |
| Hardware / Fixable here / Not the controller / Not sure yet | ハードウェア / ここで修正可能 / コントローラー以外 / 未判定 |
| Good / Worth a look / Needs attention | 良好 / 要確認 / 要対応 |
| Sound & light / Overview / Touch & motion / Settings / Help | サウンドとライト / 概要 / タッチとモーション / 設定 / ヘルプ |
| About (settings) | アプリについて |
| Will games see it? | ゲームに認識される？ |

## Controller buttons
- PS button → PSボタン; Create → クリエイトボタン; Options → オプションボタン; Mute → ミュートボタン;
  touchpad → タッチパッド ("Touchpad click" → タッチパッドを押す); D-pad → 方向ボタン (上/下/左/右).
- Face buttons: ✕ボタン, ○ボタン, □ボタン, △ボタン. L1 L2 R1 R2 L3 R3 stay Latin; L3/R3 gloss: 左/右スティックを押し込む.
- Kept Latin: DualHealth, DualSense, DualSense Edge, PlayStation, Xbox, Steam, HidHide, ViGEmBus, DSX, DS4Windows, reWASD,
  Bluetooth, USB, Windows, macOS, SDL, XInput, DirectInput, GameInput, units (ms, Hz, %, mm, dB, mA, g, °/s).
- "DualSense Health" (HidHide allow-list entry) stays as the literal app name.

## Rules applied
- Direction words in drift text: 上・左 (high and left) etc.; "to the top-right" → 右上へ.
- "stick" labels reuse {side}/{name} placeholders directly in front of スティック (no space).
- Nothing translated inside `{}`; `\n` line breaks kept; `%v` token in "{side}: %v" is preserved.

## Added with the Compatibility page (2026-12-14)
| English | ja |
|---|---|
| Compatibility (the page that was "PS to Xbox") | 互換性 |
| light bar | ライトバー |
| Xbox / PS4 translator | Xbox / PS4 変換機能 |
| light cues | ライトの合図 |
| Share (the PS4 pad's Create) | Share (kept: it is what a PS4 game prints) |
- The pad drawings (Xbox, PS4) are physical and stay left to right, also in Arabic. The page name is the same word in the
  menu, the page, the notice, Help and Settings.
- Lead-in of the three facts on that page is bold HTML (`<b>…</b>`): keep the tags, put the full stop where the language
  wants it. Adaptive triggers stay off in both modes: keep the term already used for them.

## Lite edition, guide, turn off (added with the final pass)
- edition → エディション; "DualHealth Lite" stays Latin; guide → ガイド ("How to use {app}" → {app}の使い方); topic → トピック.
- turn off (controller power) → 電源を切る ("Turn off controller" → コントローラーの電源を切る); turn on again → もう一度入れる.
- Bin (macOS) → ゴミ箱; full reset → 完全リセット; the pinhole → 背面のSONYの隣にある小さな穴 + 細いピン.
- Create location phrase → クリエイトボタン（タッチパッドの左にある小さなボタン）; short form {create} is supplied by the app.
