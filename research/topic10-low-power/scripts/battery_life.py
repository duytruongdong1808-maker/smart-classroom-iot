"""Estimate battery life from a two-state, fixed-period duty cycle."""
import argparse
import math


def estimate(interval_s, active_s, active_ma, sleep_ua, capacity_mah, derating):
    if not all(math.isfinite(x) for x in (interval_s, active_s, active_ma, sleep_ua, capacity_mah, derating)):
        raise ValueError("values must be finite")
    if interval_s <= 0 or active_s < 0 or active_s > interval_s:
        raise ValueError("interval must be positive and at least the active time")
    if active_ma < 0 or sleep_ua < 0 or capacity_mah <= 0 or not 0 < derating <= 1:
        raise ValueError("currents must be nonnegative, capacity positive, and derating in (0, 1]")
    average = (active_ma * active_s + sleep_ua / 1000 * (interval_s - active_s)) / interval_s
    life_hours = capacity_mah * derating / average if average else math.inf
    return average, life_hours


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--intervals", type=float, nargs="+", default=[1, 10, 60, 300], metavar="SECONDS")
    p.add_argument("--active-s", type=float, default=0.2)
    p.add_argument("--i-active-ma", type=float, default=80)
    p.add_argument("--i-sleep-ua", type=float, default=1000)
    p.add_argument("--capacity-mah", type=float, default=2500)
    p.add_argument("--derating", type=float, default=0.8, help="usable capacity fraction")
    p.add_argument("--plot", help="save PNG (requires matplotlib)")
    a = p.parse_args()
    try:
        rows = [(t, *estimate(t, a.active_s, a.i_active_ma, a.i_sleep_ua, a.capacity_mah, a.derating)) for t in a.intervals]
    except ValueError as exc:
        p.error(str(exc))
    print("interval_s  I_avg_mA  life_hours  life_days")
    for t, current, hours in rows:
        print(f"{t:10.1f}  {current:8.3f}  {hours:10.1f}  {hours / 24:9.1f}")
    if a.plot:
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            p.error("--plot requires matplotlib")
        rows.sort()
        fig, ax = plt.subplots()
        ax.plot([r[0] for r in rows], [r[2] / 24 for r in rows], marker="o")
        ax.set_xscale("log")
        ax.set(xlabel="Interval (s)", ylabel="Estimated life (days)")
        ax.grid(True, which="both")
        fig.tight_layout()
        fig.savefig(a.plot)
        plt.close(fig)


if __name__ == "__main__":
    main()
