import sys
from pathlib import Path
import sqlite3
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'dashboard' / 'event-detector'))

@pytest.fixture
def db(tmp_path):
    path = tmp_path / 'test.db'
    with sqlite3.connect(path) as con:
        con.execute('CREATE TABLE telemetry (id INTEGER PRIMARY KEY, node_id TEXT, sequence INTEGER, sample_uptime_ms INTEGER, temperature REAL, humidity REAL, light_raw INTEGER, pir INTEGER, tinyml_prediction TEXT, tinyml_confidence REAL, sampling_interval_ms INTEGER, low_power INTEGER, battery_mv INTEGER, wake_count INTEGER, awake_ms INTEGER, gateway_received_at TEXT)')
        con.execute('CREATE TABLE device_state (id INTEGER PRIMARY KEY, node_id TEXT, fw_version TEXT, mode TEXT, light TEXT, fan TEXT, fan_on_c REAL, fan_off_c REAL, light_off_timeout_s INTEGER, last_command_id TEXT, data_age_ms INTEGER, sensor_stale INTEGER, espnow_rx INTEGER, espnow_lost INTEGER, ip TEXT, rssi INTEGER, uptime_ms INTEGER, reported_at TEXT)')
        con.execute('CREATE TABLE anomaly_scores (id INTEGER PRIMARY KEY, marker TEXT)')
        con.execute("INSERT INTO anomaly_scores(marker) VALUES ('unchanged')")
    return path
