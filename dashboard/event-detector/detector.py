"""Incremental rule-based event detector."""
import argparse
import json
import os
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Thresholds:
    """Temperature thresholds in degrees Celsius and durations in seconds."""

    high: float = 30
    low: float = 28
    critical: float = 35
    offline: float = 30
    fan: float = 1800
    dark: float = 60


def db_path(value=None):
    """Resolve the database path against the repository root."""
    value = value or os.getenv('SQLITE_PATH')
    env = ROOT / '.env'
    if not value and env.exists():
        for line in env.read_text(encoding='utf-8').splitlines():
            key, sep, val = line.partition('=')
            if sep and key.strip() == 'SQLITE_PATH':
                value = val.strip().strip("\"'")
                break
    path = Path(value or './data/classroom.db').expanduser()
    return path if path.is_absolute() else ROOT / path


def parse(value):
    """Parse an ISO timestamp as UTC."""
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def stamp(dt):
    """Format a datetime as an ISO UTC timestamp with milliseconds."""
    return dt.astimezone(timezone.utc).isoformat(
        timespec='milliseconds'
    ).replace('+00:00', 'Z')


class Detector:
    """Poll gateway rows and persist rule state together with events."""

    def __init__(self, path=None, high=30, low=28, critical=35,
                 offline=30, fan=1800, dark=60):
        self.path = db_path(path)
        self.thresholds = Thresholds(high, low, critical, offline, fan, dark)
        if low >= high or critical < high or min(offline, fan, dark) < 0:
            raise ValueError('Invalid thresholds')

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=5)
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('PRAGMA busy_timeout=5000')
        return con

    def _ensure_schema(self, con):
        con.execute('''
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY, type TEXT, severity TEXT,
                start_ts TEXT, end_ts TEXT, value REAL, status TEXT,
                node_id TEXT, details TEXT
            )
        ''')
        con.execute('''
            CREATE INDEX IF NOT EXISTS events_start_ts_idx ON events(start_ts)
        ''')
        con.execute('''
            CREATE INDEX IF NOT EXISTS events_node_id_idx ON events(node_id)
        ''')
        con.execute('''
            CREATE TABLE IF NOT EXISTS detector_state (
                key TEXT PRIMARY KEY, value TEXT NOT NULL
            )
        ''')

    def _load_state(self, con):
        saved = con.execute(
            "SELECT value FROM detector_state WHERE key='state'"
        ).fetchone()
        state = json.loads(saved[0]) if saved else {
            'cursors': {}, 'nodes': {}, 'occupied': False, 'controls': {}
        }
        opened = {
            (row['type'], row['node_id']): dict(row)
            for row in con.execute("SELECT * FROM events WHERE status='OPEN'")
        }
        return state, opened

    def _new_rows(self, con, state):
        rows = []
        sources = [('telemetry', 'gateway_received_at'),
                   ('device_state', 'reported_at')]
        for table, column in sources:
            exists = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            if exists:
                cursor = state['cursors'].get(table, 0)
                result = con.execute(f'SELECT * FROM {table} WHERE id > ?',
                                     (cursor,))
                rows.extend((parse(row[column]), table, dict(row))
                            for row in result)
        rows.sort(key=lambda item: (item[0], item[1], item[2]['id']))
        return rows

    def _open_event(self, con, opened, kind, node, ts, value, severity,
                    details):
        key = (kind, node)
        if key not in opened:
            cursor = con.execute('''
                INSERT INTO events
                    (type, severity, start_ts, value, status, node_id, details)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (kind, severity, stamp(ts), value, 'OPEN', node,
                  json.dumps(details)))
            opened[key] = {'id': cursor.lastrowid, 'value': value}

    def _close_event(self, con, opened, kind, node, ts):
        event = opened.pop((kind, node), None)
        if event:
            con.execute('''
                UPDATE events SET status='CLOSED', end_ts=? WHERE id=?
            ''', (stamp(ts), event['id']))

    def _check_dark(self, con, state, opened, ts):
        """Open after occupied and light OFF exceed the row-time limit.

        Close at the triggering row time when occupancy ends or light turns ON.
        """
        occupied_at = state.get('occupied_at')
        fresh = occupied_at and (ts - parse(occupied_at)).total_seconds() <= state.get('occupancy_limit', 10)
        for node, control in state['controls'].items():
            if state['occupied'] and fresh and control['light'] == 'OFF':
                control['dark_since'] = control.get('dark_since') or stamp(ts)
                start = parse(control['dark_since'])
                if (ts - start).total_seconds() > self.thresholds.dark:
                    self._open_event(
                        con, opened, 'OCCUPIED_BUT_LIGHT_OFF', node,
                        start + timedelta(seconds=self.thresholds.dark),
                        1, 'INFO',
                        {'threshold_seconds': self.thresholds.dark},
                    )
            else:
                control['dark_since'] = None
                self._close_event(con, opened, 'OCCUPIED_BUT_LIGHT_OFF',
                                  node, ts)

    def _check_fan(self, con, opened, node, control, ts):
        """Open after continuous fan ON exceeds the state-row time limit.

        The state handler closes the event at the row time when fan turns OFF.
        """
        if control.get('fan_since'):
            start = parse(control['fan_since'])
            duration = (ts - start).total_seconds()
            if duration > self.thresholds.fan:
                self._open_event(
                    con, opened, 'FAN_RUNNING_TOO_LONG', node,
                    start + timedelta(seconds=self.thresholds.fan),
                    duration, 'WARNING',
                    {'threshold_seconds': self.thresholds.fan},
                )

    def _handle_telemetry(self, con, state, opened, row, ts):
        """Open high temperature at high, close at low, and track its peak.

        The telemetry gateway_received_at timestamp sets open and close times;
        peak values at or above critical promote severity to CRITICAL.
        """
        node = row['node_id']
        temp = row['temperature']
        event = opened.get(('HIGH_TEMPERATURE', node))
        if temp is not None:
            if event and temp > event['value']:
                event['value'] = temp
                severity = (
                    'CRITICAL' if temp >= self.thresholds.critical else 'WARNING'
                )
                con.execute('''
                    UPDATE events SET value=?, severity=? WHERE id=?
                ''', (temp, severity, event['id']))
            if temp >= self.thresholds.high:
                severity = (
                    'CRITICAL' if temp >= self.thresholds.critical else 'WARNING'
                )
                self._open_event(con, opened, 'HIGH_TEMPERATURE', node, ts,
                                 temp, severity, {'unit': 'C'})
            elif temp <= self.thresholds.low:
                self._close_event(con, opened, 'HIGH_TEMPERATURE', node, ts)
        state['occupied'] = (
            bool(row['pir']) or row['tinyml_prediction'] == 'ACTIVE'
        )
        state['occupied_at'] = stamp(ts)
        state['occupancy_limit'] = max(10, 2.5 * (row.get('sampling_interval_ms') or 0) / 1000)
        self._check_dark(con, state, opened, ts)

    def _handle_state(self, con, state, opened, row, ts):
        """Update fan and light rules using the reported_at row timestamp."""
        node = row['node_id']
        control = state['controls'].setdefault(node, {})
        self._check_fan(con, opened, node, control, ts)
        control['light'] = row['light']
        if row['fan'] == 'ON':
            control['fan_since'] = control.get('fan_since') or stamp(ts)
            self._check_fan(con, opened, node, control, ts)
        else:
            control['fan_since'] = None
            self._close_event(con, opened, 'FAN_RUNNING_TOO_LONG', node, ts)
        self._check_dark(con, state, opened, ts)

    def _check_offline(self, con, opened, table, node, last, current, interval=0):
        """Open after silence exceeds the limit; a resumed row closes it.

        Historical gaps compare row timestamps; current silence uses wall time.
        The event starts at the last row time plus the offline threshold.
        """
        elapsed = (current - parse(last)).total_seconds()
        limit = max(self.thresholds.offline, 2.5 * interval / 1000) if table == 'telemetry' else self.thresholds.offline
        if elapsed > limit:
            self._open_event(
                con, opened, 'NODE_OFFLINE', node,
                parse(last) + timedelta(seconds=limit),
                elapsed, 'CRITICAL',
                {'source': table, 'threshold_seconds': limit},
            )

    def _save_state(self, con, state):
        con.execute('''
            INSERT INTO detector_state(key, value) VALUES('state', ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
        ''', (json.dumps(state),))

    def run_once(self, now=None):
        """Process new rows and current silence in a single transaction."""
        now = now or datetime.now(timezone.utc)
        with self._connect() as con:
            self._ensure_schema(con)
            con.execute('BEGIN IMMEDIATE')
            state, opened = self._load_state(con)
            intervals = state.setdefault('intervals', {})
            for ts, table, row in self._new_rows(con, state):
                node = row['node_id']
                state['cursors'][table] = max(
                    state['cursors'].get(table, 0), row['id']
                )
                key = table + ':' + node
                last = state['nodes'].get(key)
                if last:
                    self._check_offline(con, opened, table, node, last, ts, intervals.get(key, 0))
                self._close_event(con, opened, 'NODE_OFFLINE', node, ts)
                state['nodes'][key] = stamp(ts)
                if table == 'telemetry':
                    intervals[key] = row.get('sampling_interval_ms') or 0
                self._check_dark(con, state, opened, ts)
                if table == 'telemetry':
                    self._handle_telemetry(con, state, opened, row, ts)
                else:
                    self._handle_state(con, state, opened, row, ts)
            for key, last in state['nodes'].items():
                table, node = key.split(':', 1)
                self._check_offline(con, opened, table, node, last, now, intervals.get(key, 0))
            self._save_state(con, state)


def main():
    """Run the detector once or poll continuously."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db')
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--interval', type=float,
                        default=float(os.getenv('DETECTOR_INTERVAL', '5')))
    defaults = Thresholds()
    for name in ('high', 'low', 'critical', 'offline', 'fan', 'dark'):
        default = getattr(defaults, name)
        parser.add_argument(
            '--' + name, type=float,
            default=float(os.getenv('DETECTOR_' + name.upper(), str(default))),
        )
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error('--interval must be positive')
    detector = Detector(args.db, args.high, args.low, args.critical,
                        args.offline, args.fan, args.dark)
    while True:
        detector.run_once()
        if args.once:
            break
        time.sleep(args.interval)


if __name__ == '__main__':
    main()
