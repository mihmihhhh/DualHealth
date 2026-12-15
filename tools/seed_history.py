"""Write ~30 days of realistic synthetic history into a SQLite file (for screenshots and demos).

Usage: uv run python tools/seed_history.py /tmp/dsh-hist/history.sqlite [--days 30] [--fresh] [--id AA:BB:...]

The story it tells: the left stick is steady (about 2.5 % off centre); the right stick creeps from 1.3 % to about
5 % over the month; battery runtime falls from ~8.2 h to ~6.7 h; Cross starts to bounce in the last week; Circle
registers two phantom presses while the controller lies still; one stick spike; one stuck button.

`--calm` tells a quieter story for the README pictures: both sticks steady, the right one only a little higher, no
bouncing, no phantom presses, no stuck button.

It refuses to write into the real data folder unless --real is given.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from dualsense_health.storage.history import HistoryStore
from dualsense_health.storage.paths import data_dir

DEFAULT_ID = "A4:C1:38:5B:7E:21"
PRODUCT_ID = 0x0CE6
BUTTONS = ["cross", "circle", "square", "triangle", "l1", "r1", "l2", "r2", "dpad_up", "dpad_down", "dpad_left",
           "dpad_right", "options", "create", "l3", "r3"]
WEIGHT = [9, 5, 3, 3, 4, 4, 6, 8, 2, 2, 2, 2, 1, 0.5, 1, 1]


def real_data_dir() -> Path:
    saved = os.environ.pop("DSH_DATA_DIR", None)
    try:
        return data_dir().resolve()
    finally:
        if saved is not None:
            os.environ["DSH_DATA_DIR"] = saved


def minute_data(rng: random.Random, progress: float, in_hand: bool, level: int, last_week: bool,
                calm: bool = False) -> dict:
    """One synthetic minute. progress 0..1 across the month."""
    reports = rng.randint(14800, 15000)
    d: dict = {"reports": reports, "dropped": rng.choices([0, 1, 2, 5], [90, 6, 3, 1])[0], "transport": "bt",
               "presses": {}, "chatter": {}, "short": {}, "spikes": 0,
               "moving": round(rng.uniform(0.35, 0.95), 3) if in_hand else round(rng.uniform(0.0, 0.02), 3),
               "rest": [None, None], "reach": [None, None], "trig_max": [0, 0], "battery": level, "charging": 0}
    if in_hand:
        for _ in range(rng.randint(0, 22)):
            b = rng.choices(BUTTONS, WEIGHT)[0]
            d["presses"][b] = d["presses"].get(b, 0) + 1
        if last_week and not calm and d["presses"].get("cross") and rng.random() < 0.08:
            d["chatter"]["cross"] = 1
        d["trig_max"] = [rng.choice([0, 255, 255, 200]), rng.choice([0, 255, 255, 230])]
        d["reach"] = [
            [rng.randint(0, 40), rng.randint(215, 255), rng.randint(0, 40), rng.randint(215, 255)],
            [rng.randint(0, 45), rng.randint(210, 255), rng.randint(0, 45), rng.randint(215, 255)],
        ]
    # rest points exist whenever the stick was untouched for a second: often in hand, always on the table
    if not in_hand or rng.random() < 0.55:
        n = rng.randint(40, 600)
        left_pct = 2.5 + rng.gauss(0, 0.35)
        right_pct = 1.3 + (0.9 if calm else 3.8) * progress + rng.gauss(0, 0.4)
        for i, pct in enumerate((left_pct, right_pct)):  # left rests a little low, right low and to the left
            off = max(0.0, pct) * 1.275
            x = round(128 + off * (0.35 if i == 0 else -0.6) + rng.gauss(0, 0.5))
            y = round(128 + off * (0.94 if i == 0 else 0.8) + rng.gauss(0, 0.5))
            d["rest"][i] = {"x": x, "y": y, "n": n, "iqr": rng.choices([0, 1, 1.5], [70, 25, 5])[0]}
    return d


def seed(path: Path, cid: str, days: int, seed_value: int = 7, calm: bool = False) -> dict:
    rng = random.Random(seed_value)
    path.parent.mkdir(parents=True, exist_ok=True)
    store = HistoryStore(path)
    now = time.time()
    start_day = (datetime.fromtimestamp(now) - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0,
                                                                                   microsecond=0)
    store.touch_controller(cid, PRODUCT_ID, start_day.timestamp())
    totals = {"sessions": 0, "minutes": 0, "events": 0, "runs": 0}
    phantom_days = set() if calm else {days - 9, days - 3}
    for di in range(days):
        day = start_day + timedelta(days=di)
        if rng.random() < 0.22 and di not in phantom_days and di < days - 1:
            continue  # a day without play
        weekend = day.weekday() >= 5
        t0 = day.replace(hour=rng.randint(10, 14) if weekend else rng.randint(18, 20),
                         minute=rng.randint(0, 59)).timestamp()
        length_min = int(rng.uniform(150, 280) if weekend else rng.uniform(100, 210))
        t_end = min(t0 + length_min * 60, now - 120)
        if t_end - t0 < 600:
            continue
        progress = di / max(1, days - 1)
        sid = store.begin_session(cid, "tracker", "bt", t0)
        runtime_h = 8.2 - 1.5 * progress + rng.gauss(0, 0.25)  # one full charge, hours
        step_s = runtime_h * 3600 / 10
        level = rng.randint(8, 10)
        run = store.start_run(cid, "discharge", "bt", t0, level)
        next_drop = t0 + rng.uniform(0.3, 1.0) * step_s
        ts = t0
        n_min = int((t_end - t0) // 60)
        in_hand = True
        for _ in range(n_min):
            ts += 60
            if rng.random() < 0.06:
                in_hand = not in_hand  # a stretch in hand, then a stretch on the table
            while ts >= next_drop and level > 1:
                store.add_transition(run, next_drop, level, level - 1)
                level -= 1
                next_drop += step_s * rng.uniform(0.9, 1.1)
            row = minute_data(rng, progress, in_hand, level, di >= days - 7, calm)
            store.add_minute(cid, sid, ts, row)
            totals["minutes"] += 1
        store.run_seen(run, ts, level)
        store.end_run(run, ts, "depleted" if level <= 1 and rng.random() < 0.3 else "offline")
        store.end_session(sid, ts)
        totals["sessions"] += 1
        totals["runs"] += 1
        if di in phantom_days:
            store.add_event(cid, t_end + 1800, "phantom", {"input": "button", "button": "circle"})
            totals["events"] += 1
        if di == days - 12 and not calm:
            store.add_event(cid, t0 + 3000, "spike", {"axis": "ry", "value": 255})
            totals["events"] += 1
        if di == days - 5 and not calm:
            store.add_event(cid, t0 + 5400, "stuck", {"button": "r2", "held_s": 240})
            totals["events"] += 1
    store.close()
    return totals


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", type=Path, nargs="?", help="SQLite file to write")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--id", default=DEFAULT_ID, help="controller id (MAC) to seed")
    ap.add_argument("--fresh", action="store_true", help="delete the file first if it exists")
    ap.add_argument("--calm", action="store_true", help="a quieter story (no bounce, phantom or stuck button)")
    ap.add_argument("--real", action="store_true", help="allow writing into the real data folder")
    args = ap.parse_args()
    if args.path is None:
        ap.error("give a path, for example /tmp/dsh-hist/history.sqlite")
    path = args.path.expanduser().resolve()
    real = real_data_dir()
    if (path == real or real in path.parents) and not args.real:
        sys.exit(f"Refusing to write into the real data folder ({real}). Pass --real if you mean it.")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not args.fresh:
            sys.exit(f"{path} exists. Use --fresh to replace it.")
        for suffix in ("", "-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)
    totals = seed(path, args.id, args.days, calm=args.calm)
    print(f"wrote {path}: {totals}")


if __name__ == "__main__":
    main()
