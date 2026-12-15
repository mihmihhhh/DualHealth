"""Find every translatable string in the source: the literal first argument of `tr()`, `trn()` and `mark()`.

Used by tools/i18n_extract.py (writes the key list) and the tests (catalog completeness, placeholders).
`messages()` returns {key: Message}; a plural message's key is its singular form.
"""

from __future__ import annotations

import ast
import string
from dataclasses import dataclass, field
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]
CALLS = {"tr", "trn", "mark", "store"}


@dataclass
class Message:
    key: str
    plural: str | None = None  # the English plural form of a trn() message
    where: list[str] = field(default_factory=list)

    @property
    def placeholders(self) -> set[str]:
        return placeholders(self.key) | (placeholders(self.plural) if self.plural else set())


def placeholders(text: str) -> set[str]:
    out: set[str] = set()
    try:
        for _lit, name, _spec, _conv in string.Formatter().parse(text):
            if name:
                out.add(name.split(".")[0].split("[")[0])
    except ValueError:
        pass
    return out


def _call_name(node: ast.Call) -> str:
    f = node.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _skip(path: Path) -> bool:
    return "i18n" in path.relative_to(PKG).parts[:1]


def scan_file(path: Path, root: Path = PKG) -> tuple[list[tuple[str, str | None, str]], list[str]]:
    """([(key, plural, 'file:line')], [dynamic call sites 'file:line'])"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found, dynamic = [], []
    rel = path.relative_to(root).as_posix()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _call_name(node) not in CALLS or not node.args:
            continue
        first = node.args[0]
        where = f"{rel}:{node.lineno}"
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            dynamic.append(where)
            continue
        plural = None
        if _call_name(node) == "trn":
            second = node.args[1] if len(node.args) > 1 else None
            if isinstance(second, ast.Constant) and isinstance(second.value, str):
                plural = second.value
        found.append((first.value, plural, where))
    return found, dynamic


def messages(root: Path = PKG) -> dict[str, Message]:
    out: dict[str, Message] = {}
    for path in sorted(root.rglob("*.py")):
        if _skip(path):
            continue
        found, _ = scan_file(path, root)
        for key, plural, where in found:
            m = out.setdefault(key, Message(key, plural))
            m.plural = m.plural or plural
            m.where.append(where)
    return out


def dynamic_sites(root: Path = PKG) -> list[str]:
    out: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if not _skip(path):
            out += scan_file(path, root)[1]
    return out
