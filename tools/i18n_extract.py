"""Write/refresh the language pack's working files from the source.

    uv run python tools/i18n_extract.py            # report counts and per-language coverage
    uv run python tools/i18n_extract.py --todo de  # write tools/_i18n_todo/de.json: the keys de still lacks

Catalogs live in src/dualsense_health/i18n/catalogs/<code>.json ({"English": "Translation"}; plural messages map to
{"one": ..., "other": ...} with the language's CLDR categories).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from dualsense_health.i18n import CATALOG_DIR, extract
from dualsense_health.i18n.languages import LANGUAGES
from dualsense_health.i18n.plural import CATEGORIES


def coverage(msgs, code):
    try:
        cat = json.loads((CATALOG_DIR / f"{code}.json").read_text(encoding="utf-8"))
    except OSError:
        cat = {}
    have = 0
    for k, m in msgs.items():
        v = cat.get(k)
        if m.plural:
            have += isinstance(v, dict) and all(v.get(c) for c in CATEGORIES[code])
        else:
            have += isinstance(v, str) and bool(v)
    return have


def main(argv):
    msgs = extract.messages()
    print(
        f"{len(msgs)} messages ({sum(1 for m in msgs.values() if m.plural)} plural), "
        f"{len(extract.dynamic_sites())} dynamic tr() sites"
    )
    for code in LANGUAGES:
        if code != "en":
            n = coverage(msgs, code)
            print(f"  {code:6} {n}/{len(msgs)}  {100 * n // max(1, len(msgs))}%")
    if "--todo" in argv:
        code = argv[argv.index("--todo") + 1]
        file = CATALOG_DIR / f"{code}.json"
        cat = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
        out = {k: ({"one": k, "other": m.plural} if m.plural else k) for k, m in msgs.items() if k not in cat}
        d = Path(__file__).parent / "_i18n_todo"
        d.mkdir(exist_ok=True)
        (d / f"{code}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"wrote {len(out)} to tools/_i18n_todo/{code}.json")


if __name__ == "__main__":
    main(sys.argv[1:])
