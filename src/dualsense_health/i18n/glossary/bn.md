# Bengali (bn) glossary

## Voice and address
- আপনি-form, calm and plain. Mostly polite imperatives (চাপুন, বেছে নিন, লাগান, সরান) or impersonal statements; never তুমি/তুই, no exclamation marks.
- Common English loanwords in Bengali script where Bangla UIs use them (কন্ট্রোলার, ব্যাটারি, ক্যালিব্রেশন, ভাইব্রেশন, রিস্টার্ট, সেভ, টেস্ট, ট্র্যাকিং)
  instead of coined words. Product names stay Latin: DualHealth, DualSense, DualSense Edge, PlayStation, Xbox, Steam, HidHide,
  ViGEmBus, Bluetooth, USB, Windows, macOS/Mac, SDL, XInput, DirectInput, GameInput, DSX, DS4Windows, reWASD.
- Suffixes on Latin names take a hyphen: "DualSense-এর", "Steam-এ", "Mac-এ", "Bluetooth-এ".
- Statements end with the danda । ; labels, chips and pills have none. Digits stay Western 0-9 everywhere; units stay (ms, Hz, %, mm, dB, mA, g, °/s, MB).
- Counts take the classifier -টি / -টা after the number ("{n}টি"), never a plural suffix. Plurals: `one`, `other` (CLDR bn); both forms use the same wording
  because the noun is not inflected after a number.
- Direction words use the invariant forms বাম / ডান ("বাম স্টিক", "ডান ট্রিগার"), never বাঁ/ডানদিকের. "{side}" values: Left = বাম, Right = ডান.
  Where text needs "to the right": ডান দিকে; "up/down/left/right": উপরে / নিচে / বামে / ডানে; corners: উপরের বাম কোণ etc.

## Fixed terms
| English | Bengali |
|---|---|
| controller | কন্ট্রোলার |
| stick / left stick / right stick | স্টিক / বাম স্টিক / ডান স্টিক |
| trigger / adaptive triggers | ট্রিগার / অ্যাডাপটিভ ট্রিগার |
| trigger motor, actuator | ট্রিগার মোটর, অ্যাকচুয়েটর |
| drift | ড্রিফট |
| deadzone | ডেডজোন |
| haptics / HD haptics | হ্যাপটিকস / HD হ্যাপটিকস |
| vibration / rumble | ভাইব্রেশন / রাম্বল (rumble pattern names in the Haptics test) |
| calibration / recalibrate | ক্যালিব্রেশন / আবার ক্যালিব্রেট করুন |
| Keep / Keep permanently / Undo | রাখুন / স্থায়ীভাবে রাখুন / আনডু |
| Fix (stick page) | ঠিক করুন |
| Quick fine-tune / Centre from flicks | কুইক ফাইন-টিউন / ফ্লিক থেকে কেন্দ্র |
| centre / off centre | কেন্দ্র / কেন্দ্র থেকে সরে |
| range | রেঞ্জ |
| battery | ব্যাটারি |
| Checkup | চেকআপ |
| health check | হেলথ চেক |
| check (verb on buttons) / test | চেক করুন / টেস্ট |
| grade | গ্রেড (letters A–F stay Latin) |
| history | ইতিহাস |
| health notes | হেলথ নোট |
| known issues | জানা সমস্যা |
| phantom inputs | ফ্যান্টম ইনপুট |
| bounce / bouncing | বাউন্স |
| hands off / thumbs off | হাত সরান / বুড়ো আঙুল সরান |
| Xbox translator | Xbox ট্রান্সলেটর |
| lightbar / side lights / player LEDs | লাইট বার / সাইড লাইট / প্লেয়ার LED |
| Hardware / Fixable here / Not the controller / Not sure yet | হার্ডওয়্যার / এখানেই ঠিক হবে / কন্ট্রোলারের সমস্যা নয় / এখনো নিশ্চিত নয় |
| Good / Worth a look / Needs attention | ভালো / দেখে নিন / মনোযোগ দিন |
| Overview / Haptics / Touch & motion / History / Help / Settings | ওভারভিউ / হ্যাপটিকস / টাচ ও মোশন / ইতিহাস / সহায়তা / সেটিংস |
| Sound & light | সাউন্ড ও লাইট |
| About (settings) | সম্পর্কে |
| Will games see it? | গেম কি এটি দেখতে পাবে? |
| Internals | ভেতরের অংশ |
| Track in the background | ব্যাকগ্রাউন্ডে ট্র্যাক করুন |

## Controller buttons
- Face buttons are written as the printed symbols ✕ ○ □ △ (also where English says Cross/Circle/Square/Triangle). L1 L2 R1 R2 L3 R3, PS, Create, Options stay Latin.
- Touchpad → টাচপ্যাড ("Touchpad click" → টাচপ্যাড ক্লিক); Mute → মিউট; D-pad stays "D-pad" (D-pad উপরে/নিচে/বামে/ডানে).
- L3/R3 gloss: বাম/ডান স্টিক চাপুন.

## Rules applied
- Placeholders, `\n`, `{{ }}` and the `%v` token in "{side}: %v" are copied exactly; nothing inside `{}` is translated.
- Menu paths keep the source arrows (▸ › →) with spaces; menu names use the glossary terms above (e.g. "সেটিংস ▸ সম্পর্কে").
- Bengali script is longer than English on short labels; where a label is a pill/chip the shortest natural wording was chosen,
  but many short strings still exceed 1.3x (merge tool warnings) because the natural loanword is longer.
- Left in English on purpose: "developed by M" (splash credit line), product/file/technical tokens (SDL, XInput, hidapi, CFI-ZCT1W, 0x32/0x34).

## Added with the Compatibility page (2026-12-14)
| English | bn |
|---|---|
| Compatibility (the page that was "PS to Xbox") | সামঞ্জস্য |
| light bar | লাইট বার |
| Xbox / PS4 translator | Xbox / PS4 ট্রান্সলেটর |
| light cues | আলোর সংকেত |
| Share (the PS4 pad's Create) | Share (kept: it is what a PS4 game prints) |
- The pad drawings (Xbox, PS4) are physical and stay left to right, also in Arabic. The page name is the same word in the
  menu, the page, the notice, Help and Settings.
- Lead-in of the three facts on that page is bold HTML (`<b>…</b>`): keep the tags, put the full stop where the language
  wants it. Adaptive triggers stay off in both modes: keep the term already used for them.

## Added with Lite, the in-app guide and Turn off controller (2026-12-15)
| English | bn |
|---|---|
| edition / DualHealth Lite | এডিশন / DualHealth Lite (name kept) |
| guide / topics / More in Help | গাইড / বিষয় / সহায়তায় আরও |
| Bin (Mac) / Move to the Bin | ট্র্যাশ / ট্র্যাশে সরান |
| Turn off controller / Turn off / Keep it on | কন্ট্রোলার বন্ধ করুন / বন্ধ করুন / চালু রাখুন |
| reset hole (full reset) | পেছনে SONY-র পাশের ছোট গর্ত; "full reset" = পূর্ণ রিসেট |
- Create is always followed by its place: "Create (টাচপ্যাডের বাম পাশের ছোট বোতাম)". Button names quoted from the UI use “…”.
