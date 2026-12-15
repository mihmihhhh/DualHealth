# Hindi (hi) glossary

## Voice and address
- आप-form, calm and plain. Mostly impersonal or polite imperatives (दबाएँ, चुनें, लगाएँ); no तुम/तू, no exclamation marks.
- Common English loanwords in Devanagari where Hindi UIs use them (कंट्रोलर, बैटरी, कैलिब्रेशन, वाइब्रेशन, रीस्टार्ट, सेव, टेस्ट)
  instead of Sanskritised terms. Product names stay Latin: DualHealth, DualSense, PlayStation, Xbox, Steam, HidHide,
  ViGEmBus, Bluetooth, USB, Windows, macOS/Mac, SDL, XInput, DirectInput, GameInput, DSX, DS4Windows, reWASD.
- Sentence endings use the danda । in statements; labels, chips and pills have none. Digits stay 0-9; units stay (ms, Hz, %, mm, dB, mA, g, °/s).
- Plurals: `one`, `other` (CLDR hi: 0 and 1 are `one`). Plural nouns that take no inflection ("{n} दिन") use the same wording in both forms.
- Direction words are invariant oblique forms so they fit any noun: बाएँ / दाएँ ("बाएँ स्टिक", "दाएँ ट्रिगर"), never बायाँ/दायाँ.
  "{side}" values: Left = बाएँ, Right = दाएँ. Where text needs "to the right": दाईं ओर, ऊपर-बाईं ओर; corners: ऊपर-बाएँ कोने etc.

## Fixed terms
| English | Hindi |
|---|---|
| controller | कंट्रोलर |
| stick / left stick / right stick | स्टिक / बाएँ स्टिक / दाएँ स्टिक |
| trigger / adaptive triggers | ट्रिगर / अडैप्टिव ट्रिगर |
| trigger motor, actuator | ट्रिगर मोटर, एक्चुएटर |
| drift | ड्रिफ्ट |
| deadzone | डेडज़ोन |
| haptics / HD haptics | हैप्टिक्स / HD हैप्टिक्स |
| vibration, rumble | वाइब्रेशन (Rumble in the Haptics test: रंबल) |
| calibration / recalibrate | कैलिब्रेशन / दोबारा कैलिब्रेट करें |
| Keep / Keep permanently / Undo | रखें / स्थायी रखें / पूर्ववत करें |
| Fix (stick page) | ठीक करें |
| Quick fine-tune / Centre from flicks | क्विक फ़ाइन-ट्यून / फ़्लिक से केंद्र |
| centre / off centre | केंद्र / केंद्र से हटकर |
| range | रेंज |
| battery | बैटरी |
| Checkup | चेकअप |
| health check | हेल्थ चेक |
| check (verb, buttons) / test | जाँचें / टेस्ट |
| grade | ग्रेड (letters A–F stay Latin) |
| history | इतिहास |
| health notes | हेल्थ नोट |
| known issues | ज्ञात समस्याएँ |
| phantom inputs | फ़ैंटम इनपुट |
| bounce / bouncing | बाउंस |
| hands off / thumbs off | हाथ हटाएँ / अंगूठे हटाएँ |
| Xbox translator | Xbox ट्रांसलेटर |
| lightbar / side lights / player LEDs | लाइट बार / साइड लाइट / प्लेयर LED |
| Hardware / Fixable here / Not the controller / Not sure yet | हार्डवेयर / यहीं ठीक होगा / कंट्रोलर की समस्या नहीं / अभी पक्का नहीं |
| Good / Worth a look / Needs attention | अच्छा / देखने लायक / ध्यान दें |
| Overview / Haptics / Touch & motion / History / Help / Settings | ओवरव्यू / हैप्टिक्स / टच और मोशन / इतिहास / मदद / सेटिंग |
| Sound & light | साउंड और लाइट |
| About (settings) | जानकारी |
| Will games see it? | क्या गेम इसे देखेंगे? |
| Internals | अंदरूनी हिस्से |
| Track in the background | बैकग्राउंड में ट्रैक करें |

## Controller buttons
- Face buttons are written as the printed symbols ✕ ○ □ △. L1 L2 R1 R2 L3 R3, PS, Create, Options stay Latin ("PS बटन" is not used; just "PS").
- Touchpad → टचपैड ("Touchpad click" → टचपैड क्लिक); Mute → म्यूट; D-pad stays "D-pad" (D-pad ऊपर/नीचे/बाएँ/दाएँ).
- L3/R3 gloss: बाएँ/दाएँ स्टिक को दबाएँ.

## Rules applied
- Placeholders, `\n`, `{{ }}` and the `%v` token in "{side}: %v" are copied exactly; nothing inside `{}` is translated.
- Menu paths keep the source arrows (▸ → ›) with spaces; menu names use the glossary terms above (e.g. "सेटिंग ▸ जानकारी").
- Devanagari runs longer than English on short labels; where a label is a pill/chip the shortest natural wording was chosen
  (e.g. "ठीक", "रखें", "ऊपर"), and a few labels still exceed 1.3x because the natural loanword is longer.

## Added with the Compatibility page (2026-12-14)
| English | hi |
|---|---|
| Compatibility (the page that was "PS to Xbox") | संगतता |
| light bar | लाइट बार |
| Xbox / PS4 translator | Xbox / PS4 ट्रांसलेटर |
| light cues | लाइट संकेत |
| Share (the PS4 pad's Create) | Share (kept: it is what a PS4 game prints) |
- The pad drawings (Xbox, PS4) are physical and stay left to right, also in Arabic. The page name is the same word in the
  menu, the page, the notice, Help and Settings.
- Lead-in of the three facts on that page is bold HTML (`<b>…</b>`): keep the tags, put the full stop where the language
  wants it. Adaptive triggers stay off in both modes: keep the term already used for them.

## Added with Lite edition, in-app guide, Turn off controller (2026-12-15)
| English | hi |
|---|---|
| guide (in-app, "How to use {app}") | गाइड (title: "{app} का उपयोग"); Topics = विषय |
| edition / DualHealth Lite | एडिशन / DualHealth Lite (product name kept) |
| turn off (controller) | बंद करें / कंट्रोलर बंद करें (turn on again = दोबारा चालू करें) |
| Bin (macOS Trash) | ट्रैश ("ट्रैश में डालें") |
| full reset / reset hole | पूरा रीसेट / SONY के पास वाला छोटा छेद (SONY stays Latin) |
| Create location phrase | Create (टचपैड के बाईं ओर का छोटा बटन) |
| pair | पेयर करें |
