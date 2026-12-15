"""Which Settings rows grew a line in a language (Settings must fit 1280 x 820 without scrolling)?

    uv run python tools/i18n_budget.py de [1280x820]      # prints, per row that is taller than in English:
        the row's English and translated text, and the characters that fit on the lines English uses

Run it after a translation pass; shorten the printed texts until nothing is listed (or Settings stops scrolling).
Compares the rows of the real Settings page, built once in English and once in the language, row by row.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

if __name__ == "__main__":
    lang = sys.argv[1]
    size = sys.argv[2] if len(sys.argv) > 2 else "1280x820"
    code = (
        "import os,sys,tempfile,json\n"
        "os.environ.update(QT_QPA_PLATFORM='offscreen',DSH_NO_3D='1',DSH_SILENT='1',DSH_NO_HIDHIDE='1',"
        "DSH_REDUCED_MOTION='1',DSH_DATA_DIR=tempfile.mkdtemp())\n"
        "from dualsense_health.monitor import settings\n"
        "settings.save('intro',False); settings.save('welcome_seen',99)\n"
        "from dualsense_health.sim.driver import AppDriver\n"
        "from PySide6.QtWidgets import QLabel\n"
        "w,h=[int(x) for x in sys.argv[1].split('x')]\n"
        "d=AppDriver('healthy',size=(w,h)); p=d.page('Settings'); d.pump(0.5)\n"
        "rows=[]\n"
        "for r in p.rows:\n"
        "    labs=[l for l in r.findChildren(QLabel) if l.text().strip()]\n"
        "    rows.append({'x':r.mapTo(p,r.rect().topLeft()).x(),'h':r.height(),'texts':[l.text() for l in labs],\n"
        "                 'w':[l.width() for l in labs],'lines':[l.height() for l in labs]})\n"
        "print('@@'+json.dumps(rows)); sys.stdout.flush(); os._exit(0)\n"
    )

    def run(language):
        env = {**os.environ, "DSH_LANGUAGE": language}
        out = subprocess.run([sys.executable, "-c", code, size], env=env, capture_output=True, text=True).stdout
        return json.loads(out.split("@@")[-1])

    en, tr = run("en"), run(lang)
    import re

    def plain(t):
        return re.sub(r"<[^>]+>", "", t)

    for a, b in zip(en, tr, strict=False):
        if b["h"] > a["h"]:
            print(f"row +{b['h'] - a['h']}px  ({a['texts'][0][:30]!r})")
            for ta, tb, wa, la, lb in zip(a["texts"][1:], b["texts"][1:], a["w"][1:], a["lines"][1:], b["lines"][1:],
                                          strict=False):
                if lb > la:
                    print(f"    EN {plain(ta)[:110]}\n    {lang.upper()} {plain(tb)[:110]}   (width {wa}px, {la}px tall -> {lb}px)")
    print(f"column heights en/{lang}:", [sum(r["h"] for r in x if (r["x"] > 400) == side) for x in (en, tr)
                                       for side in (False, True)])
