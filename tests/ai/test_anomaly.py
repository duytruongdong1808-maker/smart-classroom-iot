from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import sys

HERE = Path(__file__).resolve().parents[2] / 'ai' / 'anomaly-detection'
sys.path.insert(0, str(HERE))
import worker
import evaluate


def test_worker_skips_when_history_is_too_short(tmp_path, capsys):
    path = tmp_path / 'empty.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE telemetry (node_id TEXT, gateway_received_at TEXT, temperature REAL, humidity REAL, light_raw INTEGER, pir INTEGER)')
    assert worker.run_once(path, tmp_path / 'model.joblib') == 0
    assert 'Skipping training' in capsys.readouterr().out


def test_worker_only_writes_scores_and_is_idempotent(tmp_path):
    path = tmp_path / 'gateway.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE telemetry (id INTEGER PRIMARY KEY, node_id TEXT, gateway_received_at TEXT, temperature REAL, humidity REAL, light_raw INTEGER, pir INTEGER)')
        db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, type TEXT)')
        db.execute("INSERT INTO events VALUES (1, 'example')")
        start = datetime(2020, 1, 1, tzinfo=timezone.utc)
        for i in range(35):
            for j in range(3):
                ts = (start + timedelta(minutes=i, seconds=j*2)).isoformat().replace('+00:00', 'Z')
                db.execute('INSERT INTO telemetry (node_id,gateway_received_at,temperature,humidity,light_raw,pir) VALUES (?,?,?,?,?,?)', ('node', ts, 25+i*.05+j*.1, 60+j, 1000+i*4+j, j % 2))
        before = (db.execute('SELECT * FROM telemetry').fetchall(), db.execute('SELECT * FROM events').fetchall())
    model = tmp_path / 'model.joblib'
    assert worker.run_once(path, model) == 35
    assert worker.run_once(path, model) == 0
    with sqlite3.connect(path) as db:
        assert before == (db.execute('SELECT * FROM telemetry').fetchall(), db.execute('SELECT * FROM events').fetchall())
        assert db.execute('SELECT count(*) FROM anomaly_scores').fetchone()[0] == 35
        assert {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")} == {'telemetry', 'events', 'anomaly_scores'}


def test_evaluate(tmp_path):
    path = tmp_path / 'metrics.json'
    result = evaluate.run(path)
    assert path.exists()
    assert all(0 <= result[key] <= 1 for key in ('precision', 'recall', 'f1'))


def test_training_versions_differ_with_row_count(tmp_path):
    import pandas as pd
    import train
    frame = pd.DataFrame([{feature: float(i) for feature in train.FEATURES} for i in range(31)])
    first = train.fit(frame.iloc[:30], tmp_path / 'first.joblib')
    second = train.fit(frame, tmp_path / 'second.joblib')
    assert first['version'] != second['version']
    assert first['version'].startswith('isolation-forest-v1-')
