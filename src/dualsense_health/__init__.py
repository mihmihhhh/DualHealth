"""DualSense Health: diagnostics, calibration and long-term health tracking for the PS5 DualSense."""

__version__ = "0.1.4"


def _utf8_output() -> None:
    """Windows writes through the old code page (cp1252) when output goes to a pipe or a file, and a tool printing
    ✓ crashed there (§70). Switch such streams to UTF-8. A console window and macOS are UTF-8 already; pythonw has
    no streams at all."""
    import sys

    if sys.platform != "win32":
        return
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if stream is None or encoding == "utf8" or not hasattr(stream, "reconfigure"):
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):  # a stream that can't change: leave it as it is
            pass


_utf8_output()
