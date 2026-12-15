"""The Windows installer script compiles: Inno Setup's preprocessor reads any line that starts with "#" as a directive,
so a Pascal character constant such as #13#10 at the start of a line stops the build ("Unknown preprocessor
directive", the v0.1.0 tag build). Keep #13#10 at the end of the line before it."""

from __future__ import annotations

import re
from pathlib import Path

ISS = Path(__file__).resolve().parents[1] / "packaging" / "windows"


def test_no_line_starts_with_a_character_constant():
    for iss in ISS.glob("*.iss"):
        bad = [n for n, line in enumerate(iss.read_text(encoding="utf-8").splitlines(), 1) if re.match(r"\s*#\d", line)]
        assert not bad, f"{iss.name}: line(s) {bad} start with #<digit>, which the preprocessor reads as a directive"
