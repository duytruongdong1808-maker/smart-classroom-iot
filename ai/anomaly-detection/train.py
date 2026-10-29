"""Fit an Isolation Forest on completed historical telemetry windows."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3

import joblib
import pandas as pd
from sklearn.ensemble import IsolationForest

ROOT = Path(__file__).resolve().parents[2]
MODEL = Path(__file__).resolve().parent / 'model' / 'isolation_forest.joblib'
FEATURES = ['temperature_mean', 'temperature_std', 'humidity_mean', 'humidity_std',
            'light_mean', 'light_std', 'pir_ratio', 'sample_count']
MIN_WINDOWS = 30
VERSION = 'isolation-forest-v1'


def database_path():
    value = os.environ.get('SQLITE_PATH')
    env = ROOT / '.env'
    if not value and env.exists():
        for line in env.read_text(encoding='utf-8').splitlines():
            key, sep, val = line.partition('=')
            if sep and key.strip() == 'SQLITE_PATH':
                value = val.strip().strip('"\'')
                break
    path = Path(value or 'data/classroom.db')
    return path if path.is_absolute() else ROOT / path


def connect(path):
    db = sqlite3.connect(path, timeout=5)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA busy_timeout=5000')
    return db


def windows(db):
    try:
        df = pd.read_sql_query('SELECT node_id, gateway_received_at, temperature, humidity, light_raw, pir FROM telemetry', db)
    except pd.errors.DatabaseError as exc:
        if 'no such table' in str(exc):
            return pd.DataFrame(columns=['node_id', 'window_end_ts', *FEATURES])
        raise
    if df.empty:
        return pd.DataFrame(columns=['node_id', 'window_end_ts', *FEATURES])
    df['time'] = pd.to_datetime(df['gateway_received_at'], utc=True, errors='coerce', format='mixed')
    df = df.dropna(subset=['time', 'node_id'])
    df['end'] = df['time'].dt.floor('min') + pd.Timedelta(minutes=1)
    df = df[df['end'] <= pd.Timestamp.now(tz='UTC').floor('min')]
    grouped = df.groupby(['node_id', 'end']).agg(
        temperature_mean=('temperature', 'mean'), temperature_std=('temperature', 'std'),
        humidity_mean=('humidity', 'mean'), humidity_std=('humidity', 'std'),
        light_mean=('light_raw', 'mean'), light_std=('light_raw', 'std'),
        pir_ratio=('pir', 'mean'), sample_count=('pir', 'size')).reset_index()
    # Population standard deviation; a single valid sample has zero spread.
    for source, col in [('temperature', 'temperature_std'), ('humidity', 'humidity_std'), ('light_raw', 'light_std')]:
        counts = df.groupby(['node_id', 'end'])[source].count().to_numpy()
        grouped[col] = grouped[col].fillna(0) * ((counts - 1).clip(min=0) / counts.clip(min=1)) ** 0.5
    grouped = grouped.dropna(subset=FEATURES)
    grouped['window_end_ts'] = grouped['end'].dt.strftime('%Y-%m-%dT%H:%M:%S.000Z')
    return grouped


def fit(frame, path=MODEL):
    if len(frame) < MIN_WINDOWS:
        print(f'Skipping training: need {MIN_WINDOWS} windows, found {len(frame)}', flush=True)
        return None
    config = dict(n_estimators=100, contamination=0.05, random_state=42)
    model = IsolationForest(**config).fit(frame[FEATURES])
    digest = hashlib.sha256(json.dumps({'config': config, 'rows': len(frame)}, sort_keys=True).encode()).hexdigest()[:8]
    version = f"{VERSION}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{digest}"
    bundle = {'model': model, 'version': version}
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, path)
    print(f'Trained {version} on {len(frame)} windows', flush=True)
    return bundle


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', type=Path, default=database_path())
    args = parser.parse_args()
    with connect(args.db) as db:
        fit(windows(db))
