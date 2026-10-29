from pathlib import Path
import re
import pytest
from ai.tinyml.training.train import split_sessions


def test_session_split_has_no_leakage(tmp_path):
    paths = [tmp_path / f'session_{i}.csv' for i in range(24)]
    for path in paths:
        path.write_text(f'session\n{path.stem}\n')
    groups = split_sessions(paths)
    assert all(groups)
    assert set.union(*(set(group) for group in groups)) == set(paths)
    assert all(not set(groups[i]) & set(groups[j]) for i in range(3) for j in range(i))
    paths[0].write_text(f'session\n{paths[1].stem}\n')
    with pytest.raises(ValueError, match='unique'):
        split_sessions(paths)


def test_generated_header():
    root = Path(__file__).resolve().parents[2]
    header = (root / 'firmware/uno-sensor/include/tinyml_model.h').read_text()
    for symbol in ['TINYML_MODEL_AVAILABLE', 'TINYML_N_FEATURES', 'TINYML_N_CLASSES', 'g_tinyml_model', 'g_tinyml_model_len', 'g_feature_mean', 'g_feature_std', 'TINYML_ARENA_SIZE']:
        assert symbol in header
    assert re.search(r'#define TINYML_MODEL_AVAILABLE\s+1', header)
    assert 'alignas(16) const unsigned char g_tinyml_model[]' in header
    model = (root / 'ai/tinyml/model/model_int8.tflite').read_bytes()
    array = header.split('g_tinyml_model[] = {', 1)[1].split('}', 1)[0]
    assert bytes(int(x, 16) for x in re.findall(r'0x[0-9a-f]{2}', array)) == model


def test_windows_do_not_cross_gaps_or_reboots(tmp_path):
    import csv
    from ai.tinyml.training.train import windows
    path = tmp_path / 'session.csv'
    times = list(range(10)) + list(range(100, 110)) + list(range(10))
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['uptime_ms', 'temperature', 'humidity', 'light_raw', 'pir', 'label'])
        writer.writeheader()
        for t in times:
            writer.writerow(dict(uptime_ms=t * 1000, temperature=25, humidity=60, light_raw=1000, pir=0, label='IDLE'))
    x, y = windows([path])
    assert len(x) == len(y) == 3
