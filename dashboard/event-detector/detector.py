"""Incremental rule-based event detector."""
import argparse
import json
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def db_path(value=None):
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
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)

def stamp(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')

class Detector:
    def __init__(self, path=None, high=30, low=28, critical=35, offline=30, fan=1800, dark=60):
        self.path = db_path(path)
        self.high, self.low, self.critical = high, low, critical
        self.offline, self.fan, self.dark = offline, fan, dark
        if low >= high or critical < high or min(offline, fan, dark) < 0:
            raise ValueError('Invalid thresholds')

    def run_once(self, now=None):
        now = now or datetime.now(timezone.utc)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path, timeout=5) as con:
            con.row_factory = sqlite3.Row
            con.execute('PRAGMA journal_mode=WAL')
            con.execute('PRAGMA busy_timeout=5000')
            con.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, type TEXT, severity TEXT, start_ts TEXT, end_ts TEXT, value REAL, status TEXT, node_id TEXT, details TEXT)')
            con.execute('CREATE INDEX IF NOT EXISTS events_start_ts_idx ON events(start_ts)')
            con.execute('CREATE INDEX IF NOT EXISTS events_node_id_idx ON events(node_id)')
            con.execute('CREATE TABLE IF NOT EXISTS detector_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            con.execute('BEGIN IMMEDIATE')
            saved = con.execute("SELECT value FROM detector_state WHERE key='state'").fetchone()
            state = json.loads(saved[0]) if saved else {'cursors': {}, 'nodes': {}, 'occupied': False, 'controls': {}}
            opened = {(r['type'], r['node_id']): dict(r) for r in con.execute("SELECT * FROM events WHERE status='OPEN'")}
            def open_event(kind, node, ts, value, severity, details):
                key = (kind, node)
                if key not in opened:
                    cur = con.execute('INSERT INTO events(type,severity,start_ts,value,status,node_id,details) VALUES(?,?,?,?,?,?,?)', (kind, severity, stamp(ts), value, 'OPEN', node, json.dumps(details)))
                    opened[key] = {'id': cur.lastrowid, 'value': value}
            def close(kind, node, ts):
                event = opened.pop((kind, node), None)
                if event:
                    con.execute("UPDATE events SET status='CLOSED', end_ts=? WHERE id=?", (stamp(ts), event['id']))
            def dark_update(ts):
                for node, control in state['controls'].items():
                    if state['occupied'] and control['light'] == 'OFF':
                        control['dark_since'] = control.get('dark_since') or stamp(ts)
                        start = parse(control['dark_since'])
                        if (ts - start).total_seconds() > self.dark:
                            open_event('OCCUPIED_BUT_LIGHT_OFF', node, start + timedelta(seconds=self.dark), 1, 'INFO', {'threshold_seconds': self.dark})
                    else:
                        control['dark_since'] = None
                        close('OCCUPIED_BUT_LIGHT_OFF', node, ts)
            def fan_update(node, control, ts):
                if control.get('fan_since'):
                    start = parse(control['fan_since'])
                    duration = (ts - start).total_seconds()
                    if duration > self.fan:
                        open_event('FAN_RUNNING_TOO_LONG', node, start + timedelta(seconds=self.fan), duration, 'WARNING', {'threshold_seconds': self.fan})
            rows = []
            for table, column in [('telemetry', 'gateway_received_at'), ('device_state', 'reported_at')]:
                if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                    rows.extend((parse(row[column]), table, dict(row)) for row in con.execute(f'SELECT * FROM {table} WHERE id > ?', (state['cursors'].get(table, 0),)))
            rows.sort(key=lambda x: (x[0], x[1], x[2]['id']))
            for ts, table, row in rows:
                node = row['node_id']
                state['cursors'][table] = max(state['cursors'].get(table, 0), row['id'])
                key = table + ':' + node
                last = state['nodes'].get(key)
                if last and (ts - parse(last)).total_seconds() > self.offline:
                    open_event('NODE_OFFLINE', node, parse(last) + timedelta(seconds=self.offline), (ts - parse(last)).total_seconds(), 'CRITICAL', {'source': table, 'threshold_seconds': self.offline})
                close('NODE_OFFLINE', node, ts)
                state['nodes'][key] = stamp(ts)
                dark_update(ts)
                if table == 'telemetry':
                    temp = row['temperature']
                    event = opened.get(('HIGH_TEMPERATURE', node))
                    if temp is not None:
                        if event and temp > event['value']:
                            event['value'] = temp
                            con.execute('UPDATE events SET value=?, severity=? WHERE id=?', (temp, 'CRITICAL' if temp >= self.critical else 'WARNING', event['id']))
                        if temp >= self.high:
                            open_event('HIGH_TEMPERATURE', node, ts, temp, 'CRITICAL' if temp >= self.critical else 'WARNING', {'unit': 'C'})
                        elif temp <= self.low:
                            close('HIGH_TEMPERATURE', node, ts)
                    state['occupied'] = bool(row['pir']) or row['tinyml_prediction'] == 'ACTIVE'
                    dark_update(ts)
                else:
                    control = state['controls'].setdefault(node, {})
                    fan_update(node, control, ts)
                    control['light'] = row['light']
                    if row['fan'] == 'ON':
                        control['fan_since'] = control.get('fan_since') or stamp(ts)
                        fan_update(node, control, ts)
                    else:
                        control['fan_since'] = None
                        close('FAN_RUNNING_TOO_LONG', node, ts)
                    dark_update(ts)
            for key, last in state['nodes'].items():
                table, node = key.split(':', 1)
                elapsed = (now - parse(last)).total_seconds()
                if elapsed > self.offline:
                    open_event('NODE_OFFLINE', node, parse(last) + timedelta(seconds=self.offline), elapsed, 'CRITICAL', {'source': table, 'threshold_seconds': self.offline})
            con.execute("INSERT INTO detector_state(key,value) VALUES('state',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(state),))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db')
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--interval', type=float, default=float(os.getenv('DETECTOR_INTERVAL', '5')))
    for name, default in [('high', 30), ('low', 28), ('critical', 35), ('offline', 30), ('fan', 1800), ('dark', 60)]:
        parser.add_argument('--' + name, type=float, default=float(os.getenv('DETECTOR_' + name.upper(), str(default))))
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error('--interval must be positive')
    detector = Detector(args.db, args.high, args.low, args.critical, args.offline, args.fan, args.dark)
    while True:
        detector.run_once()
        if args.once:
            break
        time.sleep(args.interval)

if __name__ == '__main__':
    main()
