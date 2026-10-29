import argparse
import csv
import json
import os
from pathlib import Path
import random

os.environ.setdefault('TF_CPP_MIN_LOG_LEVEL', '2')
os.environ.setdefault('TF_NUM_INTRAOP_THREADS', '1')
os.environ.setdefault('TF_NUM_INTEROP_THREADS', '1')
import numpy as np
import tensorflow as tf
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from ai.tinyml.features import extract_features

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / 'model'
SEED = 42


def split_sessions(paths):
    paths = sorted(paths)
    random.Random(SEED).shuffle(paths)
    if len(paths) < 6:
        raise ValueError('at least six sessions are required')
    seen = set()
    for path in paths:
        with path.open(newline='', encoding='utf-8') as f:
            sessions = {row['session'] for row in csv.DictReader(f)}
        if len(sessions) != 1 or not next(iter(sessions), '') or seen & sessions:
            raise ValueError(f'{path}: expected one unique, nonempty session per file')
        seen.update(sessions)
    ntest = max(1, len(paths) // 5)
    return paths[2 * ntest:], paths[ntest:2 * ntest], paths[:ntest]


def windows(paths):
    x, y = [], []
    for path in paths:
        with path.open(newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
        times = [int(row['uptime_ms']) for row in rows]
        gaps = [b - a for a, b in zip(times, times[1:]) if b > a]
        median = float(np.median(gaps)) if gaps else 0
        segment_start = 0
        for i in range(1, len(rows)):
            gap = times[i] - times[i - 1]
            if gap < 0 or gap > 3 * median:
                segment_start = i
            if i - segment_start < 9:
                continue
            window = rows[i-9:i+1]
            labels = {r['label'] for r in window}
            if len(labels) != 1 or not labels <= {'ACTIVE', 'IDLE'}:
                continue
            features = extract_features(window)
            if features is not None:
                x.append(features)
                y.append(int(window[-1]['label'] == 'ACTIVE'))
    if not x:
        raise ValueError('no valid labeled windows')
    return np.asarray(x, dtype=np.float32), np.asarray(y, dtype=np.int32)


def run(dataset):
    random.seed(SEED)
    np.random.seed(SEED)
    tf.keras.utils.set_random_seed(SEED)
    groups = split_sessions(list((ROOT / 'dataset' / dataset).glob('*.csv')))
    (x, y), (vx, vy), (tx, ty) = map(windows, groups)
    mean, std = x.mean(axis=0), x.std(axis=0)
    std[std < 1e-6] = 1
    x, vx, tx = [(a - mean) / std for a in (x, vx, tx)]
    if len(set(y)) != 2:
        raise ValueError('training sessions must include both labels')
    model = tf.keras.Sequential([tf.keras.layers.Input((6,)), tf.keras.layers.Dense(16, activation='relu'),
                                 tf.keras.layers.Dense(8, activation='relu'), tf.keras.layers.Dense(2, activation='softmax')])
    model.compile(optimizer='adam', loss='sparse_categorical_crossentropy', metrics=['accuracy'])
    model.fit(x, y, validation_data=(vx, vy), epochs=30, batch_size=32, verbose=0)
    pred = np.argmax(model(tx, training=False).numpy(), axis=1)
    converter = tf.lite.TFLiteConverter.from_keras_model(model)
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    converter.representative_dataset = lambda: ([row.reshape(1, 6)] for row in x[:500])
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    converter.inference_input_type = tf.int8
    converter.inference_output_type = tf.int8
    data = converter.convert()
    MODEL.mkdir(parents=True, exist_ok=True)
    (MODEL / 'model_int8.tflite').write_bytes(data)
    interpreter = tf.lite.Interpreter(model_content=data)
    interpreter.allocate_tensors()
    inp, out = interpreter.get_input_details()[0], interpreter.get_output_details()[0]
    scale, zero = inp['quantization']
    quant = np.clip(np.round(tx / scale + zero), -128, 127).astype(np.int8)
    ipred = []
    for row in quant:
        interpreter.set_tensor(inp['index'], row.reshape(1, 6))
        interpreter.invoke()
        ipred.append(int(np.argmax(interpreter.get_tensor(out['index']))))
    ops = sorted({op['op_name'] for op in interpreter._get_ops_details() if op['op_name'] != 'DELEGATE'})
    allowed = {'FULLY_CONNECTED', 'RELU', 'SOFTMAX', 'QUANTIZE', 'DEQUANTIZE', 'RESHAPE'}
    if not set(ops) <= allowed:
        raise ValueError(f'unsupported operations: {ops}')
    metrics = {'dataset': dataset.upper(), 'seed': SEED, 'sessions': [[p.name for p in group] for group in groups],
               'mean': mean.tolist(), 'std': std.tolist(), 'ops': ops}
    for name, prediction in [('float', pred), ('int8', ipred)]:
        metrics[name] = {'accuracy': accuracy_score(ty, prediction), 'macro_f1': f1_score(ty, prediction, average='macro', labels=[0, 1], zero_division=0), 'confusion_matrix': confusion_matrix(ty, prediction, labels=[0, 1]).tolist()}
        print(f"{name} accuracy={metrics[name]['accuracy']:.4f} macro F1={metrics[name]['macro_f1']:.4f} confusion_matrix={metrics[name]['confusion_matrix']}")
    print('TFLite ops:', ', '.join(ops))
    (MODEL / 'metrics.json').write_text(json.dumps(metrics, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--dataset', choices=['synthetic', 'raw'], required=True)
    run(parser.parse_args().dataset)
