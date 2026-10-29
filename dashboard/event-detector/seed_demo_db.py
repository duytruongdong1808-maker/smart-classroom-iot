"""Create a synthetic six-hour gateway database and detect its events."""
import argparse
import math
import sqlite3
from datetime import datetime, timedelta, timezone

from detector import Detector, db_path, stamp


def _create_gateway_tables(con):
    con.execute('''
        CREATE TABLE IF NOT EXISTS telemetry (
            id INTEGER PRIMARY KEY, node_id TEXT, sequence INTEGER,
            sample_uptime_ms INTEGER, temperature REAL, humidity REAL,
            light_raw INTEGER, pir INTEGER, tinyml_prediction TEXT,
            tinyml_confidence REAL, sampling_interval_ms INTEGER,
            low_power INTEGER, battery_mv INTEGER, wake_count INTEGER,
            awake_ms INTEGER, gateway_received_at TEXT
        )
    ''')
    con.execute('''
        CREATE TABLE IF NOT EXISTS device_state (
            id INTEGER PRIMARY KEY, node_id TEXT, fw_version TEXT, mode TEXT,
            light TEXT, fan TEXT, fan_on_c REAL, fan_off_c REAL,
            light_off_timeout_s INTEGER, last_command_id TEXT,
            data_age_ms INTEGER, sensor_stale INTEGER, espnow_rx INTEGER,
            espnow_lost INTEGER, ip TEXT, rssi INTEGER, uptime_ms INTEGER,
            reported_at TEXT
        )
    ''')
    con.execute('''
        CREATE TABLE IF NOT EXISTS commands (
            command_id TEXT PRIMARY KEY, type TEXT, params TEXT, source TEXT,
            issued_at TEXT, status TEXT, reason TEXT, actual_state TEXT,
            ack_at TEXT, deliveries INTEGER, last_delivered_at TEXT
        )
    ''')
    con.execute('''
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY, ts TEXT, type TEXT, message TEXT,
            channel TEXT, delivered INTEGER, latency_ms INTEGER
        )
    ''')
    con.execute('''
        CREATE INDEX IF NOT EXISTS commands_issued_at_idx
        ON commands(issued_at)
    ''')
    con.execute('CREATE INDEX IF NOT EXISTS alerts_ts_idx ON alerts(ts)')


def _insert_samples(con, start):
    for i in range(1081):
        ts = stamp(start + timedelta(seconds=20 * i))
        hot = 120 <= i < 150 or 600 <= i < 635
        occupied = 300 <= i < 320
        if not 450 <= i < 455:
            con.execute('''
                INSERT INTO telemetry (
                    node_id, sequence, sample_uptime_ms, temperature,
                    humidity, light_raw, pir, tinyml_prediction,
                    tinyml_confidence, sampling_interval_ms, low_power,
                    battery_mv, wake_count, awake_ms, gateway_received_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                'uno_sensor_01', i, i * 20000,
                36 if hot else 26 + math.sin(i / 35),
                60 + 4 * math.sin(i / 50), 1200, int(occupied),
                'ACTIVE' if occupied else 'IDLE', .9, 20000, 0, None, 0, 0,
                ts,
            ))
        con.execute('''
            INSERT INTO device_state (
                node_id, fw_version, mode, light, fan, fan_on_c, fan_off_c,
                light_off_timeout_s, last_command_id, data_age_ms,
                sensor_stale,
                espnow_rx, espnow_lost, ip, rssi, uptime_ms, reported_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            'uno_control_01', '1.0.0', 'AUTO',
            'OFF' if occupied else 'ON', 'ON' if 700 <= i < 805 else 'OFF',
            30, 28, 60, None, 1000, 0, i, 0, '192.168.1.2', -50,
            i * 20000, ts,
        ))


def seed(path):
    """Populate an empty demo DB, detect events, and print counts by type.

    The gateway tables have the documented schema; the detector creates events
    and detector_state. This function returns None.
    """
    path = db_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as con:
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('PRAGMA busy_timeout=5000')
        _create_gateway_tables(con)
        telemetry_exists = con.execute(
            'SELECT 1 FROM telemetry LIMIT 1'
        ).fetchone()
        state_exists = con.execute(
            'SELECT 1 FROM device_state LIMIT 1'
        ).fetchone()
        if telemetry_exists or state_exists:
            raise ValueError(
                'Demo database already contains gateway data; '
                'choose a new --db path'
            )
        sources = [('telemetry', 'gateway_received_at'),
                   ('device_state', 'reported_at')]
        for table, col in sources:
            con.execute(
                f'CREATE INDEX IF NOT EXISTS {table}_ts_idx ON {table}({col})'
            )
            con.execute(
                f'CREATE INDEX IF NOT EXISTS {table}_node_idx '
                f'ON {table}(node_id)'
            )
        start = datetime.now(timezone.utc) - timedelta(hours=6)
        _insert_samples(con, start)
    Detector(path).run_once()
    with sqlite3.connect(path) as con:
        counts = con.execute('''
            SELECT type, count(*) FROM events GROUP BY type ORDER BY type
        ''')
        for kind, count in counts:
            print(f'{kind}: {count}')


def main():
    """Parse the demo database path and seed it."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default='./data/demo.db')
    seed(parser.parse_args().db)


if __name__ == '__main__':
    main()
