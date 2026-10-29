import json
import sqlite3
from datetime import datetime, timedelta, timezone
import pytest
from detector import Detector, stamp
import queries
from seed_demo_db import seed

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)

def sensor(db, seconds, temp=26, pir=0, prediction='IDLE', interval=None):
    with sqlite3.connect(db) as con:
        con.execute('INSERT INTO telemetry(node_id, temperature, pir, tinyml_prediction, sampling_interval_ms, gateway_received_at) VALUES (?,?,?,?,?,?)', ('sensor', temp, pir, prediction, interval, stamp(BASE + timedelta(seconds=seconds))))

def control(db, seconds, fan='OFF', light='ON'):
    with sqlite3.connect(db) as con:
        con.execute('INSERT INTO device_state(node_id, fan, light, reported_at) VALUES (?,?,?,?)', ('control', fan, light, stamp(BASE + timedelta(seconds=seconds))))

def run(db, now=0, **kwargs):
    Detector(db, **kwargs).run_once(BASE + timedelta(seconds=now))

def rows(db, kind):
    with sqlite3.connect(db) as con:
        con.row_factory = sqlite3.Row
        return [dict(row) for row in con.execute('SELECT * FROM events WHERE type=? ORDER BY id', (kind,))]

def test_temperature_hysteresis_peak_and_restart(db):
    sensor(db, 0, 30); sensor(db, 2, 35); sensor(db, 4, 29)
    run(db, 4); run(db, 4)
    event, = rows(db, 'HIGH_TEMPERATURE')
    assert (event['status'], event['severity'], event['value']) == ('OPEN', 'CRITICAL', 35)
    sensor(db, 6, 28); run(db, 6)
    event, = rows(db, 'HIGH_TEMPERATURE')
    assert event['status'] == 'CLOSED' and event['end_ts'] == stamp(BASE + timedelta(seconds=6))
    assert json.loads(event['details'])['unit'] == 'C'

def test_offline_sensor_and_control_resume(db):
    sensor(db, 0); control(db, 0)
    run(db, 30); assert rows(db, 'NODE_OFFLINE') == []
    run(db, 31); run(db, 32)
    assert len(rows(db, 'NODE_OFFLINE')) == 2
    sensor(db, 35); control(db, 35); run(db, 35)
    assert all(row['status'] == 'CLOSED' for row in rows(db, 'NODE_OFFLINE'))

def test_replay_gap_creates_closed_offline(db):
    sensor(db, 0); sensor(db, 31); run(db, 31)
    event, = rows(db, 'NODE_OFFLINE')
    assert event['status'] == 'CLOSED' and event['start_ts'] == stamp(BASE + timedelta(seconds=30))

def test_fan_duration_uses_rows_and_closes_on_off(db):
    control(db, 0, 'ON'); control(db, 1800, 'ON'); run(db, 1800, offline=9999)
    assert rows(db, 'FAN_RUNNING_TOO_LONG') == []
    control(db, 1801, 'ON'); run(db, 1801, offline=9999); run(db, 1801, offline=9999)
    assert len(rows(db, 'FAN_RUNNING_TOO_LONG')) == 1
    control(db, 1900, 'OFF'); run(db, 1900, offline=9999)
    assert rows(db, 'FAN_RUNNING_TOO_LONG')[0]['status'] == 'CLOSED'

def test_fan_gap_crossing_then_off(db):
    control(db, 0, 'ON'); control(db, 11, 'OFF'); run(db, 11, fan=10)
    assert rows(db, 'FAN_RUNNING_TOO_LONG')[0]['status'] == 'CLOSED'

@pytest.mark.parametrize('pir,prediction', [(1, 'IDLE'), (0, 'ACTIVE')])
def test_dark_occupied_open_close(db, pir, prediction):
    sensor(db, 0, pir=pir, prediction=prediction, interval=60000); control(db, 0, light='OFF')
    sensor(db, 60, pir=pir, prediction=prediction, interval=60000); run(db, 60, offline=9999)
    assert rows(db, 'OCCUPIED_BUT_LIGHT_OFF') == []
    sensor(db, 61, pir=pir, prediction=prediction, interval=60000); run(db, 61, offline=9999)
    control(db, 62, light='ON'); run(db, 62, offline=9999)
    assert rows(db, 'OCCUPIED_BUT_LIGHT_OFF')[0]['status'] == 'CLOSED'

def test_dark_close_on_unoccupied(db):
    sensor(db, 0, pir=1, interval=60000); control(db, 0, light='OFF'); sensor(db, 61, pir=0)
    run(db, 61, offline=9999)
    assert rows(db, 'OCCUPIED_BUT_LIGHT_OFF')[0]['status'] == 'CLOSED'

def test_detector_preserves_other_tables(db):
    sensor(db, 0, 31); control(db, 0)
    with sqlite3.connect(db) as con:
        before = {t: con.execute(f'SELECT * FROM {t}').fetchall() for t in ['telemetry', 'device_state', 'anomaly_scores']}
    run(db)
    with sqlite3.connect(db) as con:
        assert before == {t: con.execute(f'SELECT * FROM {t}').fetchall() for t in before}
        assert {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")} == set(before) | {'events', 'detector_state'}

def test_empty_queries_and_read_only(tmp_path):
    path = tmp_path / 'missing.db'
    for name, columns in queries.COLUMNS.items():
        frame = getattr(queries, name)(path)
        assert list(frame.columns) == columns and frame.empty
    assert list(queries.event_stats(path).columns) == ['type', 'count', 'mean_duration_seconds', 'open_count']
    assert list(queries.nodes(path).columns) == ['node_id']
    assert not path.exists()
    sqlite3.connect(path).close()
    assert queries.events(path).empty

def test_queries_filter_and_stats(db):
    sensor(db, 0, 30); sensor(db, 10, 28); sensor(db, 20, 31); control(db, 0)
    run(db, 20, offline=9999)
    frame = queries.events(db, start_ts=BASE + timedelta(seconds=5), types=['HIGH_TEMPERATURE'], statuses=['OPEN'], node_ids=['sensor'], severities=['WARNING'])
    assert len(frame) == 1 and str(frame.start_ts.dtype) == 'datetime64[ns, UTC]'
    stats = queries.event_stats(db, types=['HIGH_TEMPERATURE']).iloc[0]
    assert (stats['count'], stats['mean_duration_seconds'], stats['open_count']) == (2, 10, 1)
    assert queries.events(db, types=[]).empty
    assert len(queries.telemetry(db, node_id='sensor', limit=2)) == 2
    assert len(queries.device_state(db, limit=1)) == 1
    assert set(queries.nodes(db).node_id) == {'sensor', 'control'}

def test_seed_all_rules(tmp_path, capsys):
    path = tmp_path / 'demo.db'
    seed(path)
    with sqlite3.connect(path) as con:
        counts = dict(con.execute('SELECT type,count(*) FROM events GROUP BY type'))
    assert set(counts) == {'HIGH_TEMPERATURE', 'NODE_OFFLINE', 'FAN_RUNNING_TOO_LONG', 'OCCUPIED_BUT_LIGHT_OFF'}
    assert 'HIGH_TEMPERATURE:' in capsys.readouterr().out
    with pytest.raises(ValueError): seed(path)


def test_slow_sensor_offline_threshold(db):
    sensor(db, 0, interval=60000)
    sensor(db, 60, interval=60000)
    run(db, 210)
    assert rows(db, 'NODE_OFFLINE') == []
    run(db, 211)
    event, = rows(db, 'NODE_OFFLINE')
    assert event['start_ts'] == stamp(BASE + timedelta(seconds=210))


def test_stale_occupancy_does_not_open_dark_event(db):
    sensor(db, 0, pir=1, interval=2000)
    control(db, 0, light='OFF')
    control(db, 61, light='OFF')
    run(db, 61, offline=9999)
    assert rows(db, 'OCCUPIED_BUT_LIGHT_OFF') == []
