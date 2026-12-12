"""Interface sounds and ambient music, synthesised in code (synth.py) and mixed on the computer's output (mixer.py)."""

from .mixer import play, player

__all__ = ["play", "player"]
