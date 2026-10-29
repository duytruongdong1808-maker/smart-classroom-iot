"""Features shared with the sensor firmware, in contract order."""
import math


def extract_features(samples):
    if len(samples) != 10:
        return None
    valid = []
    for row in samples:
        try:
            t, h, light, pir = (float(row[k]) for k in ("temperature", "humidity", "light_raw", "pir"))
            if not all(math.isfinite(x) for x in (t, h, light, pir)):
                continue
            if not (-40 <= t <= 85 and 0 <= h <= 100 and 0 <= light <= 4095 and pir in (0, 1)):
                continue
            valid.append((t, h, light / 4095, pir))
        except (ValueError, TypeError, KeyError):
            continue
    if len(valid) < 5:
        return None
    n = len(valid)
    light_mean = sum(r[2] for r in valid) / n
    return [sum(r[0] for r in valid) / n, sum(r[1] for r in valid) / n,
            light_mean, math.sqrt(sum((r[2] - light_mean) ** 2 for r in valid) / n),
            sum(r[3] for r in valid) / n, (valid[-1][0] - valid[0][0]) / (n - 1)]
