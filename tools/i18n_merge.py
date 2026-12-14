"""Validate translation chunks and merge them into a language catalog.

    uv run python tools/i18n_merge.py de chunk1.json chunk2.json     # validate + merge (bad entries are skipped, listed)
    uv run python tools/i18n_merge.py de --check                      # what is missing / wrong in catalogs/de.json now

A chunk is {"English source": "translation"} (plural messages: {"one": ..., "other": ...} with the language's CLDR
categories).
Rejected: wrong or missing placeholders, a plural without exactly the language's categories, empty text,
changed HTML tags, a product name (DualSense, Xbox, ...) that disappeared, unknown keys. Warned: short UI strings
(<= 28 chars) that grew by more than 40 % (they sit in pills, chips and the menu where space is tight).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from dualsense_health.i18n import CATALOG_DIR, extract
from dualsense_health.i18n.languages import LANGUAGES
from dualsense_health.i18n.plural import CATEGORIES

PROTECTED = [
    "DualHealth",
    "DualSense",
    "PlayStation",
    "Xbox",
    "Steam",
    "HidHide",
    "ViGEmBus",
    "Bluetooth",
    "USB",
    "Windows",
    "macOS",
    "Mac",
]
TAG = re.compile(r"</?[a-zA-Z][^>]*>")
CJK = ("zh_CN", "ja")


def problems(code: str, key: str, msg, value) -> tuple[list[str], list[str]]:
    errs, warns = [], []
    if msg.plural:
        if not isinstance(value, dict) or set(value) != set(CATEGORIES[code]):
            return [f"plural needs exactly {sorted(CATEGORIES[code])}"], []
        texts = list(value.values())
    else:
        if not isinstance(value, str):
            return ["must be a string"], []
        texts = [value]
    for t in texts:
        if not isinstance(t, str) or not t.strip():
            errs.append("empty")
            continue
        got = extract.placeholders(t)
        want = msg.placeholders
        if (got != want) if not msg.plural else not got <= want:
            errs.append(f"placeholders {sorted(got)} != {sorted(want)}")
        if not msg.plural:
            if sorted(TAG.findall(t)) != sorted(TAG.findall(key)):
                errs.append("html tags changed")
            for name in PROTECTED:
                if re.search(rf"\b{name}\b", key) and name not in t:
                    errs.append(f"lost {name}")
        if len(key) <= 28 and not msg.plural:
            ratio = len(t) / max(1, len(key))
            if code not in CJK and ratio > 1.4 and len(t) > len(key) + 4:
                warns.append(f"short string grew {ratio:.1f}x ({len(key)}->{len(t)})")
    return errs, warns


def main(argv: list[str]) -> int:
    code = argv[0]
    if code not in LANGUAGES or code == "en":
        print("language must be one of", [c for c in LANGUAGES if c != "en"])
        return 2
    msgs = extract.messages()
    path = CATALOG_DIR / f"{code}.json"
    cat = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if "--check" in argv:
        bad = 0
        for k, m in msgs.items():
            if k not in cat:
                continue
            e, _ = problems(code, k, m, cat[k])
            bad += bool(e)
        missing = [k for k in msgs if k not in cat]
        stale = [k for k in cat if k not in msgs]
        print(f"{code}: {len(cat)} entries, {len(missing)} missing, {len(stale)} stale, {bad} invalid, of {len(msgs)}")
        return 0
    taken = rejected = 0
    for f in argv[1:]:
        chunk = json.loads(Path(f).read_text(encoding="utf-8"))
        for k, v in chunk.items():
            m = msgs.get(k)
            if m is None:
                print(f"  unknown key skipped: {k[:60]!r}")
                continue
            errs, warns = problems(code, k, m, v)
            if errs:
                rejected += 1
                print(f"  REJECTED {k[:60]!r}: {'; '.join(errs)}")
                continue
            for w in warns:
                print(f"  warn {k[:40]!r}: {w}")
            cat[k] = v
            taken += 1
    path.write_text(json.dumps(dict(sorted(cat.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{code}: merged {taken}, rejected {rejected}; now {len(cat)}/{len(msgs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
