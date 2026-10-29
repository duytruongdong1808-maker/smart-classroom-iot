"""Evaluate artificial windows with injected faults, not real incidents."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import precision_recall_fscore_support, confusion_matrix
from train import FEATURES


def run(output=None):
    rng = np.random.default_rng(42)
    def normal(n):
        return np.column_stack([rng.normal(28, 1, n), rng.uniform(.1, .5, n), rng.normal(60, 4, n), rng.uniform(.3, 2, n), rng.normal(1500, 250, n), rng.uniform(40, 180, n), rng.uniform(0, .4, n), rng.integers(25, 32, n)])
    baseline = pd.DataFrame(normal(600), columns=FEATURES)
    model = IsolationForest(n_estimators=100, contamination=.05, random_state=42).fit(baseline)
    clean, faults = normal(200), normal(200)
    faults[:50, 0] += 12
    faults[50:100, 1] = 0
    faults[50:100, 5] = 0
    faults[100:150, 4] = 25
    faults[150:, 6] = .98
    truth = np.r_[np.zeros(200), np.ones(200)]
    pred = (model.predict(pd.DataFrame(np.vstack([clean, faults]), columns=FEATURES)) == -1).astype(int)
    precision, recall, f1, _ = precision_recall_fscore_support(truth, pred, average='binary', zero_division=0)
    metrics = {'dataset': 'SYNTHETIC injected anomalies', 'precision': precision, 'recall': recall, 'f1': f1, 'confusion_matrix': confusion_matrix(truth, pred).tolist()}
    path = output or Path(__file__).resolve().parent / 'metrics.json'
    path.write_text(json.dumps(metrics, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(metrics))
    return metrics


if __name__ == '__main__':
    run()
