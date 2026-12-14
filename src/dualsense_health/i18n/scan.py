"""Find user-visible text that was not routed through `tr()`: a string literal (or an f-string, or a "…" + x
concatenation) handed straight to a Qt/UI sink such as `QLabel(...)`, `setText(...)`, `setToolTip(...)`, `Pill(...)`,
`drawText(...)`.

`unwrapped(paths)` returns ['file:line: sink("text…")'] for the offenders. Deliberate exceptions live in
`tests/i18n_allow.txt` as `file|snippet|reason` (the snippet is a substring of the offending text).
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]

SINKS = {
    "setText",
    "setToolTip",
    "setPlaceholderText",
    "setWindowTitle",
    "setAccessibleName",
    "setAccessibleDescription",
    "setStatusTip",
    "setTitle",
    "setWhatsThis",
    "QLabel",
    "label",
    "hint",
    "Pill",
    "Chip",
    "prose",
    "set_prose",
    "help_prose",
    "toast",
    "_say",
    "say",
    "ask",
    "addAction",
    "QAction",
    "addItem",
    "addItems",
    "set_html",
    "set_plain",
    "SettingRow",
    "PlainRow",
    "_sub",
    "_title",
    "_heading",
    "menu_pill",
    "verdict_badge",
    "clear_badge",
    "drawText",
    "RoundButton",
    "QMessageBox",
    "setInformativeText",
    "setDetailedText",
}
_TAG = re.compile(r"<[^>]*>|&\w+;|\{[^}]*\}")
_WORD = re.compile(r"[A-Za-z]{2,}")
WRAPPERS = {"tr", "trn", "mark"}


def _texty(s: str) -> bool:
    return bool(_WORD.search(_TAG.sub(" ", s)))


def _name(call: ast.Call) -> str:
    f = call.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _offending(node: ast.AST) -> str | None:
    """The literal text inside an argument that is not wrapped, or None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value if _texty(node.value) else None
    if isinstance(node, ast.JoinedStr):
        text = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
        return text if _texty(text) else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return _offending(node.left) or _offending(node.right)
    if isinstance(node, ast.IfExp):
        return _offending(node.body) or _offending(node.orelse)
    return None  # a call (incl. tr()), a name, an attribute: not a literal


def _allowed(path: str, text: str, allow: list[tuple[str, str]]) -> bool:
    return any(path.endswith(f) and snip in text for f, snip in allow)


def load_allow(file: Path) -> list[tuple[str, str]]:
    out = []
    if file.exists():
        for line in file.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                parts = line.split("|")
                if len(parts) >= 3 and parts[2].strip():
                    out.append((parts[0].strip(), parts[1].strip()))
    return out


def unwrapped(paths: list[Path], allow: list[tuple[str, str]] | None = None, root: Path = PKG) -> list[str]:
    allow = allow or []
    out: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        rel = path.relative_to(root).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or _name(node) not in SINKS:
                continue
            args = [*node.args, *(k.value for k in node.keywords if k.arg in (None, "text", "title", "tip", "message"))]
            for a in args:
                text = _offending(a)
                if text and not _allowed(rel, text, allow):
                    out.append(f"{rel}:{node.lineno}: {_name(node)}({text[:60]!r})")
    return out
