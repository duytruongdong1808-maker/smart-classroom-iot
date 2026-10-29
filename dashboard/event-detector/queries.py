"""Read-only pandas queries for the dashboard."""
import sqlite3
import pandas as pd
from detector import db_path

COLUMNS = {
    'events': 'id type severity start_ts end_ts value status node_id details'.split(),
    'telemetry': 'id node_id sequence sample_uptime_ms temperature humidity light_raw pir tinyml_prediction tinyml_confidence sampling_interval_ms low_power battery_mv wake_count awake_ms gateway_received_at'.split(),
    'device_state': 'id node_id fw_version mode light fan fan_on_c fan_off_c light_off_timeout_s last_command_id data_age_ms sensor_stale espnow_rx espnow_lost ip rssi uptime_ms reported_at'.split(),
}
TIMES = {'events': ['start_ts', 'end_ts'], 'telemetry': ['gateway_received_at'], 'device_state': ['reported_at']}

def _read(table, path, start, end, filters, limit=None):
    columns = COLUMNS[table]
    clauses, params = [], []
    ts = TIMES[table][0]
    if start is not None:
        clauses.append(f'julianday({ts}) >= julianday(?)'); params.append(str(start))
    if end is not None:
        clauses.append(f'julianday({ts}) <= julianday(?)'); params.append(str(end))
    for key, values in filters.items():
        if values is not None:
            values = [values] if isinstance(values, str) else list(values)
            if not values:
                clauses.append('0')
            else:
                clauses.append(f"{key} IN ({','.join('?' for _ in values)})"); params.extend(values)
    sql = f'SELECT {", ".join(columns)} FROM {table}'
    if clauses: sql += ' WHERE ' + ' AND '.join(clauses)
    sql += f' ORDER BY {ts} DESC, id DESC'
    if limit is not None:
        if limit < 0: raise ValueError('limit must be nonnegative')
        sql += ' LIMIT ?'; params.append(limit)
    try:
        with sqlite3.connect(db_path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5) as con:
            con.execute('PRAGMA busy_timeout=5000')
            frame = pd.read_sql_query(sql, con, params=params)
    except (sqlite3.OperationalError, pd.errors.DatabaseError):
        frame = pd.DataFrame(columns=columns)
    for column in TIMES[table]:
        frame[column] = pd.to_datetime(frame[column], utc=True, errors='coerce')
    return frame

def events(db_path=None, start_ts=None, end_ts=None, node_ids=None, types=None, severities=None, statuses=None):
    return _read('events', db_path, start_ts, end_ts, {'node_id': node_ids, 'type': types, 'severity': severities, 'status': statuses})

def event_stats(db_path=None, start_ts=None, end_ts=None, node_ids=None, types=None, severities=None, statuses=None):
    frame = events(db_path, start_ts, end_ts, node_ids, types, severities, statuses)
    columns = ['type', 'count', 'mean_duration_seconds', 'open_count']
    if frame.empty: return pd.DataFrame(columns=columns)
    frame['duration'] = (frame['end_ts'] - frame['start_ts']).dt.total_seconds().where(frame['status'] == 'CLOSED')
    frame['is_open'] = frame['status'] == 'OPEN'
    return frame.groupby('type', as_index=False).agg(count=('id', 'size'), mean_duration_seconds=('duration', 'mean'), open_count=('is_open', 'sum'))[columns]

def telemetry(db_path=None, start_ts=None, end_ts=None, node_id=None, limit=5000):
    return _read('telemetry', db_path, start_ts, end_ts, {'node_id': node_id}, limit)

def device_state(db_path=None, start_ts=None, end_ts=None, limit=5000):
    return _read('device_state', db_path, start_ts, end_ts, {}, limit)

def nodes(db_path=None):
    frames = [_read(t, db_path, None, None, {})[['node_id']] for t in COLUMNS]
    return pd.concat(frames, ignore_index=True).dropna().drop_duplicates().sort_values('node_id').reset_index(drop=True)
