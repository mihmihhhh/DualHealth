"""The fit audit as tests: every language fits every screen (tools/i18n_audit.py, one process per language and size).

A language may have no issue English does not have (English is the baseline: a handful of deliberate ones, usually 0).
Run in parallel because each process builds the real window on the simulator and walks every page, sheet, menu and
dialog: 1280 x 820 and 900 x 600 for all 12 languages, plus History with a month of recorded data (`--seeded`).
Marked slow (about 30 window builds): `pytest -m "not slow"` leaves it out.
"""

import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from dualsense_health.i18n.languages import LANGUAGES

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parents[1]
# (language, size, "" = every view | "seeded" = History with data)
RUNS = [(c, s, "") for s in ("1280x820", "900x600") for c in LANGUAGES] + [(c, "1280x820", "seeded") for c in LANGUAGES]
# DSH_FIT_SHARD="i/n": only every n-th language (English, the baseline, always): n of these in parallel on one machine
_SHARD = os.environ.get("DSH_FIT_SHARD", "")
if _SHARD:
    _i, _n = (int(v) for v in _SHARD.split("/"))
    _langs = {c for k, c in enumerate(c for c in LANGUAGES if c != "en") if k % _n == _i} | {"en"}
    RUNS = [r for r in RUNS if r[0] in _langs]


def _run(job):
    lang, size, mode = job
    out = Path(tempfile.mkdtemp(prefix="dsh-fit-")) / "r.json"
    env = {**os.environ, "DSH_LANGUAGE": lang}
    p = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "i18n_audit.py"), "--lang", lang, "--size", size, "--json", str(out),
         *(["--seeded"] if mode else [])],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
    )
    if not out.exists():
        return {"crash": (p.stderr or p.stdout)[-600:]}
    return json.loads(out.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def results():
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as pool:
        return dict(zip(RUNS, pool.map(_run, RUNS), strict=True))


def _key(i):
    if i["kind"] == "overlap":  # English overlaps by a few px where a short window scrolls (Settings, 900 x 600): any
        return (i["view"], i["kind"], "")  # overlap on a view where English has one is the same flaw, not a new one
    return (i["view"], i["kind"], i["path"].split(" x ")[0])


@pytest.mark.parametrize("lang,size,mode", RUNS)
def test_language_fits_every_screen(results, lang, size, mode):
    r = results[(lang, size, mode)]
    assert "crash" not in r, r.get("crash")
    base = results[("en", size, mode)]
    assert "crash" not in base, base.get("crash")
    known = {_key(i) for i in base["issues"]}
    new = [i for i in r["issues"] if _key(i) not in known]
    assert not new, f"{lang} {size} {mode}: {len(new)} new issues, e.g.\n" + "\n".join(
        f"  {i['view']} {i['kind']} {i['text']!r}: {i['detail']}" for i in new[:8]
    )
    scrolled = [k for k, v in r["scrolls"].items() if v and not base["scrolls"].get(k)]
    assert not scrolled, f"{lang} {size}: pages that scroll only in this language: {scrolled}"


def test_settings_never_scrolls_at_1280_by_820(results):
    for lang in LANGUAGES:
        if (lang, "1280x820", "") in results:  # (a shard has only its own languages)
            assert not results[(lang, "1280x820", "")]["scrolls"].get("page:Settings"), lang
