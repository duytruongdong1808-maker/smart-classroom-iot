"""Score completed minute windows; only anomaly_scores is written."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import joblib
from train import FEATURES, MODEL, connect, database_path, fit, windows


def run_once(path, model_path=MODEL):
    with connect(path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS anomaly_scores (id INTEGER PRIMARY KEY, ts TEXT, node_id TEXT, window_end_ts TEXT, score REAL, is_anomaly INTEGER, model_version TEXT, features TEXT)')
        db.execute('CREATE INDEX IF NOT EXISTS idx_anomaly_ts ON anomaly_scores(ts)')
        db.execute('CREATE INDEX IF NOT EXISTS idx_anomaly_node ON anomaly_scores(node_id)')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_anomaly_node_window ON anomaly_scores(node_id, window_end_ts)')
        db.execute('CREATE INDEX IF NOT EXISTS idx_anomaly_window ON anomaly_scores(window_end_ts)')
        frame = windows(db)
        bundle = joblib.load(model_path) if model_path.exists() else fit(frame, model_path)
        if bundle is None or frame.empty:
            return 0
        model = bundle['model']
        scores = model.decision_function(frame[FEATURES])
        predictions = model.predict(frame[FEATURES])
        ts = datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
        before = db.total_changes
        for (_, row), score, prediction in zip(frame.iterrows(), scores, predictions):
            features = json.dumps({key: float(row[key]) for key in FEATURES})
            db.execute('INSERT OR IGNORE INTO anomaly_scores (ts,node_id,window_end_ts,score,is_anomaly,model_version,features) VALUES (?,?,?,?,?,?,?)', (ts, row['node_id'], row['window_end_ts'], float(score), int(prediction == -1), bundle['version'], features))
        count = db.total_changes - before
        print(f'Wrote {count} anomaly scores', flush=True)
        return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--db', type=Path, default=database_path())
    args = parser.parse_args()
    while True:
        try:
            run_once(args.db)
        except Exception as exc:
            print(f'Anomaly worker: {exc}', flush=True)
            if args.once:
                raise
        if args.once:
            break
        time.sleep(60)
