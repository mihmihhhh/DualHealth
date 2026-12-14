"""Fidelity shots, same pose for both targets.   fidshots.py app|proto OUTDIR [viewer args after --]
Shots: <name> = (colourway, pose); pose is a master preset name (front, studio) or a camera spec (pos,target in metres,
master frame) converted to the prototype's frame (model x,y,z -> x,-z,y, cm).  Writes OUTDIR/<kind>-<name>.png."""
from __future__ import annotations

import math
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench  # noqa: E402

CWS = ["white", "midnight_black", "cosmic_red", "volcanic_red", "cobalt_blue", "starlight_blue", "nova_pink",
       "galactic_purple", "sterling_silver", "anniversary_30th"]
# proto preset names for the master presets
PROTO_PRESET = {"front": "front", "right_grip": "right_grip"}
CAMS = {  # master-frame close-ups: pos, target (metres)
    "lightbar": ([0.0, 0.10, -0.10], [0.0, 0.0, -0.05]),
    "pads": ([0.075, 0.115, -0.02], [0.03, 0.0, -0.02]),
}


def proto_cam(pos, tgt):  # the master's `camera` command has world-up = the face normal (viewer +Z)
    p = [pos[0] * 100, -pos[2] * 100, pos[1] * 100]
    t = [tgt[0] * 100, -tgt[2] * 100, tgt[1] * 100]
    p = [t[i] + (p[i] - t[i]) * 1.45 for i in range(3)]   # the page frames the model ~1.45x further away than the camera pose says (front: 0.33 m = 48 cm)
    return "look " + " ".join(f"{x:.4f}" for x in p + t + [0, 0, 1])


def main() -> None:
    kind, out = sys.argv[1], Path(sys.argv[2]).expanduser()
    extra = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    what = os.environ.get("FID_SET", "all")  # all | front | cams
    out.mkdir(parents=True, exist_ok=True)
    os.environ["Q3D_POS"] = "1500,100"
    if kind == "proto":
        extra = ["--host", "window", *extra]
    proc = bench.start_child(kind, extra)
    send = lambda s, t=0.4: (bench.CMD.write_text(s), time.sleep(t))  # noqa: E731
    try:
        time.sleep(26 if kind == "app" else 8)
        shot = "snap" if kind == "app" else "shot"
        jobs = []
        if what in ("all", "front"):
            for cw in CWS:
                jobs += [(f"{cw}-front", cw, "front"), (f"{cw}-34", cw, "right_grip")]
        if what in ("all", "cams", "front"):
            pass
        if what in ("all", "cams"):
            for nm in CAMS:
                jobs += [(f"{nm}", os.environ.get("FID_CAM_CW", "cosmic_red"), nm)]
        only = os.environ.get("FID_ONLY")
        if only:
            jobs = [j for j in jobs if j[0] in only.split(",")]
        variants = [v for v in os.environ.get("FID_VAR", "").split(";")] or [""]
        jobs = [(f"{n}{'_v' + str(vi) if len(variants) > 1 else ''}", cw, pose, v) for vi, v in enumerate(variants) for n, cw, pose in jobs]
        for name, cw, pose, var in jobs:
            for kv in var.split():
                send("prop " + kv.replace("=", " "), 0.3)
            send(f"cw {cw}", 1.2)
            if pose in CAMS:
                pos, tgt = CAMS[pose]
                if kind == "app":
                    import json
                    send("run camera " + json.dumps({"pos": pos, "target": tgt}), 1.5)
                else:
                    send(proto_cam(pos, tgt), 1.0)
            else:
                send(f"preseti {pose}" if kind == "app" else f"preseti {PROTO_PRESET[pose]}", 1.8)
            send(f"{shot} {out / f'{kind}-{name}.png'}", 1.6)
    finally:
        send("quit", 0.6)
        proc.kill()
    print("done", out)


main()
