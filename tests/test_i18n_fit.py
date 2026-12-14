"""The fit audit as tests: every language fits every screen (tools/i18n_audit.py, one process per language and size).

A language may have no issue English does not have (English is the baseline: a handful of deliberate ones, usually 0).
Run in parallel because each process builds the real window on the simulator and walks every page, sheet, menu and
dialog: 1280 x 820 for all 12 languages, 900 x 600 for the riskiest four (German, Polish, Russian, Arabic).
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

ROOT = Path(__file__).resolve().parents[1]
RUNS = [(c, "1280x820") for c in LANGUAGES] + [(c, "900x600") for c in ("en", "de", "pl", "ru", "ar")]


def _run(job):
    lang, size = job
    out = Path(tempfile.mkdtemp(prefix="dsh-fit-")) / "r.json"
    env = {**os.environ, "DSH_LANGUAGE": lang}
    p = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "i18n_audit.py"), "--lang", lang, "--size", size, "--json", str(out)],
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
        return dict(zip(RUNS, pool.map(_run, RUNS)))


def _key(i):
    return (i["view"], i["kind"], i["path"].split(" x ")[0])


@pytest.mark.parametrize("lang,size", RUNS)
def test_language_fits_every_screen(results, lang, size):
    r = results[(lang, size)]
    assert "crash" not in r, r.get("crash")
    base = results[("en", size)]
    assert "crash" not in base, base.get("crash")
    known = {_key(i) for i in base["issues"]}
    new = [i for i in r["issues"] if _key(i) not in known]
    assert not new, f"{lang} {size}: {len(new)} new issues, e.g.\n" + "\n".join(
        f"  {i['view']} {i['kind']} {i['text']!r}: {i['detail']}" for i in new[:8]
    )
    scrolled = [k for k, v in r["scrolls"].items() if v and not base["scrolls"].get(k)]
    assert not scrolled, f"{lang} {size}: pages that scroll only in this language: {scrolled}"


def test_settings_never_scrolls_at_1280_by_820(results):
    for lang in LANGUAGES:
        assert not results[(lang, "1280x820")]["scrolls"].get("page:Settings"), lang
