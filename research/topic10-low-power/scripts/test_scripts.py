import math
import subprocess
import sys

import pytest
from battery_life import estimate
from parse_power_log import parse, summarize


def test_estimate_and_validation():
    current, hours = estimate(10, 0.2, 80, 1000, 2500, 0.8)
    assert current == pytest.approx(2.58)
    assert hours == pytest.approx(2000 / 2.58)
    assert math.isinf(estimate(1, 0, 0, 0, 1, 1)[1])
    with pytest.raises(ValueError):
        estimate(1, 2, 80, 1000, 2500, 0.8)


def test_parse_and_summary():
    rows = parse(["noise", "[power] strategy=3 wake=timer awake_ms=100 sleep_ms=900 wake_count=1",
                  "[power] strategy=3 wake=pir awake_ms=200 sleep_ms=300 wake_count=2",
                  "[power] strategy=2 wake=cold awake_ms=20 sleep_ms=80 wake_count=0",
                  "[power] strategy=3 wake=bogus awake_ms=1 sleep_ms=2 wake_count=0"])
    s = summarize(rows[3])
    assert s["count"] == 2
    assert s["mean_ms"] == 150
    assert s["p95_ms"] == 200
    assert s["causes"] == {"timer": 1, "pir": 1}
    assert s["duty"] == pytest.approx(0.2)
    assert len(rows[2]) == 1


def test_log_cli(tmp_path):
    log = tmp_path / "serial.log"
    log.write_text("[power] strategy=3 wake=timer awake_ms=100 sleep_ms=900 wake_count=1\n")
    result = subprocess.run([sys.executable, "research/topic10-low-power/scripts/parse_power_log.py", str(log), "--i-active-ma", "80", "--i-sleep-ua", "1000"], capture_output=True, text=True, check=True)
    assert "effective_duty=10.00%" in result.stdout
    assert "estimated_I_avg_mA=8.900" in result.stdout


def test_actual_sleep_and_idle():
    rows = parse(["[power] strategy=3 wake=pir awake_ms=100 sleep_ms=200 wake_count=1 requested_ms=60000 idle_ms=0",
                  "[power] strategy=1 wake=timer awake_ms=100 sleep_ms=0 wake_count=1 requested_ms=900 idle_ms=900",
                  "[power] strategy=1 wake=timer awake_ms=100 sleep_ms=900 wake_count=2"])
    assert summarize(rows[3])["duty"] == pytest.approx(1 / 3)
    assert summarize(rows[1])["duty"] == 1
