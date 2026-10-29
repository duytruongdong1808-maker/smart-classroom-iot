import math
import pytest
from ai.tinyml.features import extract_features


def test_hand_computed_features_and_invalid_sample():
    rows = [dict(temperature=20 + i, humidity=40 + 2*i, light_raw=4095 if i % 2 else 0, pir=i % 2) for i in range(10)]
    result = extract_features(rows)
    assert result == pytest.approx([24.5, 49, .5, .5, .5, 1])
    rows[2]['humidity'] = ''
    result = extract_features(rows)
    assert result == pytest.approx([ (sum(range(20, 30))-22)/9, (sum(40+2*i for i in range(10))-44)/9, 5/9, math.sqrt(20)/9, 5/9, 9/8])


def test_requires_full_window_and_at_least_five_valid():
    rows = [dict(temperature=20, humidity=50, light_raw=100, pir=0) for _ in range(10)]
    assert extract_features(rows[:9]) is None
    for row in rows[:5]:
        row['temperature'] = ''
    assert extract_features(rows) is not None
    rows[5]['pir'] = ''
    assert extract_features(rows) is None
