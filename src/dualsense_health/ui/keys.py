"""Shortcut text in the platform's own names (§71). The keys are bound once as "Ctrl+…" (QShortcut), which Qt maps
to ⌘ on the Mac; only the words shown to people differ: "⌘M" there, "Ctrl+M" on Windows and Linux."""

from __future__ import annotations

import sys


def key_text(keys: str, platform: str | None = None) -> str:
    """'Ctrl+M' → '⌘M', 'Ctrl+1–8' → '⌘1–8', 'Ctrl+,' → '⌘,' on macOS; unchanged elsewhere."""
    if (platform or sys.platform) == "darwin":
        return keys.replace("Ctrl+", "⌘")
    return keys
