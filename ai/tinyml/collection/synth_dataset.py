"""Generate reproducible synthetic sessions, never real sensor observations."""
import csv
from pathlib import Path
import random

OUT = Path(__file__).resolve().parents[1] / 'dataset' / 'synthetic'


def main():
    rng = random.Random(205)
    OUT.mkdir(parents=True, exist_ok=True)
    for index in range(24):
        label = 'ACTIVE' if index % 2 else 'IDLE'
        session = f'SYNTHETIC_{index:02d}'
        hard = index % 6 < 2
        temp = rng.uniform(24, 31)
        humidity = rng.uniform(48, 75)
        light = rng.uniform(500, 2100) + (500 if label == 'ACTIVE' and not hard else 0)
        with (OUT / f'{session}.csv').open('w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['uptime_ms', 'temperature', 'humidity', 'light_raw', 'pir', 'label', 'session'])
            for i in range(100):
                t = temp + i * (0.012 if label == 'ACTIVE' and not hard else 0.001) + rng.gauss(0, .12)
                h = humidity + rng.gauss(0, 1.2)
                l = max(0, min(4095, light + rng.gauss(0, 180)))
                pir = int(rng.random() < ((.55 if not hard else .22) if label == 'ACTIVE' else (.04 if not hard else .20)))
                values = [f'{t:.2f}', f'{h:.2f}', str(round(l)), str(pir)]
                if rng.random() < .035:
                    values[rng.randrange(3)] = ''
                w.writerow([i * 2000, *values, label, session])


if __name__ == '__main__':
    main()
