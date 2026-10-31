"""Store gateway data in SQLite."""

import json
import sqlite3
from datetime import datetime, timezone
from .config import db_path


TELEMETRY_FIELDS = (
    'node_id', 'sequence', 'sample_uptime_ms', 'temperature', 'humidity',
    'light_raw', 'pir', 'tinyml_prediction', 'tinyml_confidence',
    'sampling_interval_ms', 'gateway_received_at',
)


def now():
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc).isoformat(
        timespec='milliseconds'
    ).replace('+00:00', 'Z')


class Connection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


class Storage:
    def __init__(self, path=None):
        self.path = path or db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS telemetry (
                    id INTEGER PRIMARY KEY, node_id TEXT, sequence INTEGER,
                    sample_uptime_ms INTEGER, temperature REAL, humidity REAL,
                    light_raw INTEGER, pir INTEGER, tinyml_prediction TEXT,
                    tinyml_confidence REAL, sampling_interval_ms INTEGER,
                    gateway_received_at TEXT
                );
                CREATE TABLE IF NOT EXISTS device_state (
                    id INTEGER PRIMARY KEY, node_id TEXT, fw_version TEXT,
                    mode TEXT, light TEXT, fan TEXT, fan_on_c REAL, fan_off_c REAL,
                    light_off_timeout_s INTEGER, last_command_id TEXT,
                    data_age_ms INTEGER, sensor_stale INTEGER, espnow_rx INTEGER,
                    espnow_lost INTEGER, ip TEXT, rssi INTEGER, uptime_ms INTEGER,
                    reported_at TEXT
                );
                CREATE TABLE IF NOT EXISTS commands (
                    command_id TEXT PRIMARY KEY, type TEXT, params TEXT,
                    source TEXT, issued_at TEXT, status TEXT, reason TEXT,
                    actual_state TEXT, ack_at TEXT, deliveries INTEGER,
                    last_delivered_at TEXT
                );
                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY, ts TEXT, type TEXT, message TEXT,
                    channel TEXT, delivered INTEGER, latency_ms INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_telemetry_ts
                    ON telemetry(gateway_received_at);
                CREATE INDEX IF NOT EXISTS idx_telemetry_node ON telemetry(node_id);
                CREATE INDEX IF NOT EXISTS idx_state_ts ON device_state(reported_at);
                CREATE INDEX IF NOT EXISTS idx_state_node ON device_state(node_id);
                CREATE INDEX IF NOT EXISTS idx_commands_ts ON commands(issued_at);
                CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts);
            """)
        self.duplicates = 0

    def connect(self):
        """Open a configured SQLite connection."""
        c = sqlite3.connect(self.path, timeout=5, factory=Connection)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA journal_mode=WAL')
        c.execute('PRAGMA busy_timeout=5000')
        return c

    def insert(self, table, data):
        """Insert a row into a gateway table."""
        keys = list(data)
        placeholders = ','.join('?' for _ in keys)
        sql = f"INSERT INTO {table} ({','.join(keys)}) VALUES ({placeholders})"
        with self.connect() as c:
            c.execute(sql, list(data.values()))

    def telemetry(self, data):
        """Handle a telemetry sample."""
        data = dict(data)
        data.pop('proto_version')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            last = c.execute("""
                SELECT sequence, sample_uptime_ms FROM telemetry
                WHERE node_id = ? ORDER BY id DESC LIMIT 1
            """, (data['node_id'],)).fetchone()
            if (last and data['sample_uptime_ms'] >= last['sample_uptime_ms']
                    and data['sequence'] <= last['sequence']):
                self.duplicates += 1
                return False
            data['gateway_received_at'] = now()
            keys = list(data)
            placeholders = ','.join('?' for _ in keys)
            sql = f"INSERT INTO telemetry ({','.join(keys)}) VALUES ({placeholders})"
            c.execute(sql, list(data.values()))
        return data

    def rows(self, table, limit=1):
        """Return the newest rows from a gateway table."""
        order = 'issued_at DESC, rowid DESC' if table == 'commands' else 'id DESC'
        with self.connect() as c:
            rows = c.execute(
                f'SELECT * FROM {table} ORDER BY {order} LIMIT ?', (limit,)
            ).fetchall()
        return [self.convert(table, row) for row in rows]

    @staticmethod
    def convert(table, row):
        """Convert a database row to its API representation."""
        d = dict(row)
        if table == 'commands':
            d.pop('last_delivered_at')
            for k in ('params', 'actual_state'):
                if d[k] is not None:
                    d[k] = json.loads(d[k])
        elif table == 'telemetry':
            # Older databases may contain additional columns. Expose only the
            # current contract without altering historical data on disk.
            d = {key: d[key] for key in TELEMETRY_FIELDS}
            d['proto_version'] = 2
            d['pir'] = bool(d['pir'])
        elif table == 'device_state':
            d.pop('id')
            d.pop('reported_at')
            d['sensor_stale'] = bool(d['sensor_stale'])
        elif table == 'alerts':
            d['delivered'] = bool(d['delivered'])
        return d

    def command(self, command_id):
        """Handle a command."""
        with self.connect() as c:
            row = c.execute(
                'SELECT * FROM commands WHERE command_id=?', (command_id,)).fetchone()
        return self.convert('commands', row) if row else None
