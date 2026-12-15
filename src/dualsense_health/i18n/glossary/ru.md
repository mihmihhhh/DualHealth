# Russian (ru) glossary

## Voice
- Address form: **вы** (lowercase), calm and plain. Buttons use short imperative verbs ("Сохранить", "Оставить", "Сбросить"); status lines use nouns/participles, often impersonal.
- Sentence case, no exclamation marks, no hype. Dash "—" only where Russian needs it.
- Quotes: «ёлочки». Ellipsis stays "…". "ё" is written "е" (normal UI practice).
- Counts that must agree with a number use the plural forms one / few / many / other (one = 1, 21; few = 2-4, 22-24; many = 0, 5-20, 25...; other = fractions, same wording as few).
  Where the noun would be awkward, the sentence is rephrased with a colon ("Нужно: {n}") so the form does not matter.

## Fixed terms
| English | Russian |
|---|---|
| controller (the device) | геймпад |
| stick | стик (Left stick: «Левый стик»; adjective-less slot: «Стик слева») |
| left / right (side words) | слева / справа ("Left"/"Right" capital: «Слева»/«Справа»); directions «вверху», «внизу», «вверху слева» |
| trigger / adaptive trigger | триггер / адаптивный триггер |
| drift | дрейф |
| deadzone | мертвая зона |
| haptics / HD haptics | тактильная отдача, short «отдача» / HD-отдача |
| vibration / rumble | вибрация / вибромотор (the motor) |
| actuator | актуатор |
| calibration / calibrate | калибровка / калибровать (Recalibrate = «Перекалибровать») |
| centre | центр |
| checkup | проверка |
| health check | диагностика |
| Check internals / Internals | Тест внутреннего / Внутреннее |
| known issue | известная проблема |
| Keep (make a calibration permanent) | Оставить (Keep permanently = «Оставить навсегда») |
| Undo | Отменить |
| Cancel | Отмена |
| Restore | Восстановить |
| Fix (tab) | Исправить |
| Hardware (cause category) | Железо |
| Fixable here / Not the controller / Not sure yet | Исправимо здесь / Не геймпад / Пока неясно |
| battery / charging | батарея / зарядка |
| history | История |
| touchpad | тачпад |
| mute button / Mute | кнопка микрофона / Микрофон |
| lightbar | световая полоса |
| side lights / Player LEDs / Mute LED | Боковой свет / Индикаторы игрока / LED микрофона |
| Light cues | Подсказки светом |
| Xbox translator | переводчик Xbox |
| clone | копия |
| firmware | прошивка |
| pair (Bluetooth) | сопрягать |
| page | страница |
| prompts (button hints) | подсказки кнопок |
| flick | рывок |

## Navigation names (keep identical everywhere)
Обзор · Отдача (Haptics page) · Касание и движение · История · Справка · Настройки · Стики · Триггеры · Кнопки · Звук и свет (Аудио / Свет) · О программе.

## Controller buttons
✕ ○ △ □ are named «Крест», «Круг», «Квадрат», «Треугольник» in lists and prose. L1 L2 R1 R2 L3 R3, PS, Create, Options stay as printed. D-pad is «крестовина» (in the button list: «Крестовина ↑ ↓ ← →»).

## Kept in English
Product names (DualHealth, DualSense, PlayStation, Xbox, Steam, HidHide, ViGEmBus, Bluetooth, USB, Windows, macOS/Mac, GitHub, DSX, DS4Windows, reWASD), units (ms, Hz, %, mm, dB, mA, mg, g, °/s, MB), key names (Ctrl, Esc, Enter, Tab, ⌘).

## Known source quirks (not fixable by translation)
- `{side}` in the actuator strings and `{name}` in the "{name} stick …" strings on the Sticks page are passed untranslated ("Left"/"Right") by the code; the Russian text puts them in a slot that tolerates this ("{side}: актуатор слабый", "Стик {name}: …").
- "low" / "high" are shared by battery confidence, LED brightness and the stick resting position; Russian uses «низкая» / «высокая» and the rest-position line is phrased "{where}: {pct} %".

## Added with the Compatibility page (2026-12-14)
| English | ru |
|---|---|
| Compatibility (the page that was "PS to Xbox") | Совместимость |
| light bar | световая полоса |
| Xbox / PS4 translator | переводчик Xbox / PS4 |
| light cues | подсказки светом |
| Share (the PS4 pad's Create) | Share (kept: it is what a PS4 game prints) |
- The pad drawings (Xbox, PS4) are physical and stay left to right, also in Arabic. The page name is the same word in the
  menu, the page, the notice, Help and Settings.
- Lead-in of the three facts on that page is bold HTML (`<b>…</b>`): keep the tags, put the full stop where the language
  wants it. Adaptive triggers stay off in both modes: keep the term already used for them.

## Added with Lite, the guide and Turn off (2026-12-15)
| English | ru |
|---|---|
| edition (Lite / full) | версия (DualHealth Lite stays as written) |
| guide / topics | руководство / темы |
| Turn off controller / Turn off | Выкл. геймпад (the Settings pill; the full «Выключить геймпад» does not fit at 900x600) / Выключить |
| full reset (the pin hole) | полный сброс; «маленькое отверстие на задней стороне, рядом с SONY» |
| Bin (macOS) | Корзина |
| Create location phrase | Create (маленькая кнопка слева от тачпада) |
- Player lights keeps the catalog UI label «Огни игрока» in the page name only where already used; prose in new strings says «индикаторы игрока» (glossary term). Mute light = «LED микрофона».
