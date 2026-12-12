"""DO NOT USE (§54): they crash the controller.

Lighter speaker formats for slow Bluetooth links (§50). Each variant plays the same three notes; the light bar
shows which variant is playing.

  WHITE  report 0x32 (142 B), two 20 ms Opus frames of 60 B (24 kbit/s) → 40 ms per report, 25 reports/s
  GREEN  report 0x32 (142 B), one 40 ms Opus frame of 120 B (24 kbit/s) → 40 ms per report, 25 reports/s
  BLUE   report 0x33 (206 B), two 20 ms frames of 95 B (38 kbit/s)      → 40 ms per report, 25 reports/s
This Mac's link was measured at ~35 small (142 B) or ~23 medium (206 B) reports a second.
CAUTION: an unfamiliar format jammed the controller on 2026-12-12 (GREEN; froze it until the reset hole).
Always restores the light and speaker after, and stops if the link jams (tools/_bt_common.py).
Usage: uv run python tools/bt_speaker_light.py [WHITE] [GREEN] [BLUE]   (default: all three)
"""

from __future__ import annotations

import sys
import time

import numpy as np
from _bt_common import bt_session, say

from dualsense_health.haptics import bt_audio as ba
from dualsense_health.protocol.output_report import PATH_SPEAKER, SPEAKER_PREAMP_SONY, OutputState

VARIANTS = (  # light, report id, size, frame samples, frame bytes, frames per report
    ("WHITE", (255, 255, 255), 0x32, 142, 960, 60, 2),
    ("GREEN", (0, 255, 0), 0x32, 142, 1920, 120, 1),
    ("BLUE", (0, 0, 255), 0x33, 206, 960, 95, 2),
)


def notes() -> np.ndarray:
    out = []
    for f in (523.25, 659.25, 783.99):
        t = np.arange(int(0.45 * ba.RATE)) / ba.RATE
        out.append(0.45 * np.sin(2 * np.pi * f * t) * np.minimum(1, t / 0.01) * np.exp(-t * 3))
        out.append(np.zeros(int(0.1 * ba.RATE)))
    mono = np.concatenate(out)
    return np.stack([mono, mono], axis=1)



def main() -> None:
    # These formats put sound inside reports the controller isn't built for. Re-run on 2026-12-12 with every safety
    # net on: WHITE took the controller off Bluetooth within ~1 s (it restarted by itself); GREEN froze it earlier
    # (reset hole). Proven harmful: refused unless asked for explicitly. The real format (bt_speaker_demo.py) is fine.
    if "--unsafe" not in sys.argv:
        raise SystemExit("Refused: these lighter speaker formats crash the controller's firmware (§54). "
                         "Use tools/bt_speaker_demo.py. (--unsafe overrides; expect a restart or a reset-hole fix.)")
    sys.argv.remove("--unsafe")
    sound = notes()
    with bt_session() as link:
        pick = [a.upper() for a in sys.argv[1:]]
        for name, colour, rid, size, frame, fbytes, per in [v for v in VARIANTS if not pick or v[0] in pick]:
            enc = ba.OpusEncoder(frame, fbytes)
            frames = ba.to_frames(np.zeros((frame * 4, 2)), enc) + ba.to_frames(sound, enc) + \
                ba.to_frames(np.zeros((frame * 4, 2)), enc)
            enc.close()
            link.state(OutputState(audio_path=PATH_SPEAKER, speaker_volume=0x64, speaker_preamp=SPEAKER_PREAMP_SONY,
                                   lightbar=colour))
            period = per * frame / ba.RATE
            start = time.perf_counter()
            late = 0
            for k in range(0, len(frames) - per + 1, per):
                due = start + (k // per) * period
                while time.perf_counter() < due:
                    time.sleep(0.002)
                if time.perf_counter() - due > period:
                    late += 1
                link.write(ba.build_compact(rid, size, link.seq, k, frames[k:k + per]))
                link.seq = (link.seq + 1) & 0x0F
            took = time.perf_counter() - start
            say(f"{name}: {len(frames) // per} reports, should take {len(frames) * frame / ba.RATE:.2f} s, "
                f"took {took:.2f} s, late {late}")
            link.state(OutputState(lightbar=(0, 0, 0)))
            time.sleep(1.5)

if __name__ == "__main__":
    main()
