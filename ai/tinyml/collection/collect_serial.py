"""Capture labeled collect-mode CSV records without treating log lines as data."""
import argparse
import csv
from pathlib import Path
import re
import serial

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ['uptime_ms', 'temperature', 'humidity', 'light_raw', 'pir', 'label', 'session']


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', required=True)
    p.add_argument('--baud', type=int, default=115200)
    p.add_argument('--label', choices=['ACTIVE', 'IDLE'], required=True)
    p.add_argument('--session', required=True)
    args = p.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', args.session):
        p.error('session must contain only letters, digits, underscores or hyphens')
    path = ROOT / 'dataset' / 'raw' / (args.session + '.csv')
    path.parent.mkdir(parents=True, exist_ok=True)
    with serial.Serial(args.port, args.baud, timeout=1) as port, path.open('a', newline='', encoding='utf-8') as out:
        writer = csv.writer(out)
        if out.tell() == 0:
            writer.writerow(FIELDS)
        while True:
            line = port.readline().decode('utf-8', errors='replace').strip()
            fields = next(csv.reader([line])) if line else []
            if len(fields) != 6 or fields[0] != 'csv':
                continue
            try:
                int(fields[1])
                for value in fields[2:5]:
                    if value:
                        float(value)
                if fields[5] not in ('0', '1', ''):
                    continue
            except ValueError:
                continue
            writer.writerow(fields[1:] + [args.label, args.session])
            out.flush()


if __name__ == '__main__':
    main()
