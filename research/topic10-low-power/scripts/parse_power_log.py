"""Summarize [power] cycle records; times are reported, not measured current."""
import argparse
from collections import Counter, defaultdict
import math
import re
import statistics

from battery_life import estimate

LINE = re.compile(r"\[power\]\s+strategy=(\d+)\s+wake=(timer|pir|cold)\s+awake_ms=(\d+)\s+sleep_ms=(\d+)\s+wake_count=(\d+)(?!\d)(?:\s+requested_ms=(\d+)\s+idle_ms=(\d+)(?!\d))?")


def parse(lines):
    groups = defaultdict(list)
    for line in lines:
        match = LINE.search(line)
        if match:
            strategy, wake, awake, sleep, _, requested, idle = match.groups()
            # Legacy strategy 1 recorded its delay as sleep.
            if idle is None and int(strategy) == 1:
                idle, sleep = sleep, "0"
            groups[int(strategy)].append((wake, int(awake), int(sleep), int(idle or 0)))
    return dict(groups)


def summarize(rows):
    awake = sorted(row[1] for row in rows)
    total_awake = sum(awake) + sum(row[3] for row in rows)
    total = total_awake + sum(row[2] for row in rows)
    return {"count": len(rows), "mean_ms": statistics.mean(awake),
            "p95_ms": awake[math.ceil(0.95 * len(awake)) - 1],
            "causes": Counter(row[0] for row in rows),
            "duty": total_awake / total if total else None}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", help="serial log file")
    p.add_argument("--i-active-ma", type=float)
    p.add_argument("--i-sleep-ua", type=float)
    p.add_argument("--capacity-mah", type=float, default=2500)
    p.add_argument("--derating", type=float, default=0.8)
    a = p.parse_args()
    if (a.i_active_ma is None) != (a.i_sleep_ua is None):
        p.error("provide both current values")
    if a.i_active_ma is not None:
        try:
            estimate(1, 1, a.i_active_ma, a.i_sleep_ua, a.capacity_mah, a.derating)
        except ValueError as exc:
            p.error(str(exc))
    try:
        with open(a.log, encoding="utf-8", errors="replace") as f:
            groups = parse(f)
    except OSError as exc:
        p.error(str(exc))
    if not groups:
        p.error("no valid [power] records found")
    for strategy, rows in sorted(groups.items()):
        s = summarize(rows)
        causes = ", ".join(f"{name}={s['causes'][name]}" for name in ("timer", "pir", "cold"))
        duty = s["duty"]
        print(f"strategy={strategy} count={s['count']} mean_awake_ms={s['mean_ms']:.1f} p95_awake_ms={s['p95_ms']} wakes: {causes}")
        print("  effective_duty=" + (f"{duty:.2%}" if duty is not None else "undefined (zero total duration)"))
        if a.i_active_ma is not None and duty is not None:
            current, hours = estimate(1, duty, a.i_active_ma, a.i_sleep_ua, a.capacity_mah, a.derating)
            print(f"  estimated_I_avg_mA={current:.3f} life_hours={hours:.1f} life_days={hours / 24:.1f}")


if __name__ == "__main__":
    main()
