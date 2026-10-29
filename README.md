# Smart Classroom IoT

HCMUT HK261 IoT course project (team of 2). Environment monitoring and energy management for a classroom using two OhStem Yolo UNO (ESP32-S3) boards, a PC gateway, and CoreIOT (ThingsBoard-based). Status: all software components are implemented; firmware builds, Python tests pass and the gateway + UIs run end to end against a simulator. Nothing has been verified on the real boards, CoreIOT, Telegram/SMTP or Docker yet (see [verification plan](docs/verification-plan.md)).

```mermaid
flowchart LR
    U1["UNO 1 sensor"] -- ESP-NOW --> U2["UNO 2 control"]
    U2 -- HTTP JSON --> GW["PC Gateway :8000"]
    GW -- MQTT --> CI["CoreIOT"]
    GW --> DB[(SQLite)]
    DB --> ST["Streamlit :8501"]
```

## Tech codes

| Code | Topic | Owner |
|---|---|---|
| T04 | TinyML inference on UNO #1 | M1 |
| T05 | Data collection / training / export | M1 |
| T06 | ESP-NOW | M1 |
| T07 | On-device web server | M1 |
| T08 | Two-way gateway | M2 |
| T09 | Gateway AI (anomaly detection) | M1 |
| T10 | Gateway UI | M2 |
| T11 | CoreIOT dashboard | M2 |
| T12 | CoreIOT rule chain | M2 |
| T13 | Alert notifications | M2 |
| T14 | OTA | M1 |
| N06 | Event detector + Streamlit | M1 / M2 |
| N07 | Self-hosted ThingsBoard | M2 |

## Layout

`firmware/` (M1), `ai/` (M1), `dashboard/event-detector/` (M1), `gateway/` (M2), `coreiot/` (M2), `dashboard/streamlit/` (M2), `thingsboard/` (M2), `tests/`, `docs/`, `evidence/` (shared).

## Getting started

Python 3.12, from the repo root (Windows PowerShell shown):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r gateway/requirements.txt -r dashboard/requirements.txt -r ai/requirements.txt pytest pytest-asyncio
```

| Component | Run | Notes |
|---|---|---|
| Firmware UNO #2 | `pio run -d firmware/uno-control -e dev -t upload` | copy `include/secrets.example.h` to `secrets.h` first; OTA: `-e ota` ([README](firmware/uno-control/README.md)) |
| Firmware UNO #1 | `pio run -d firmware/uno-sensor -e dev -t upload` | `-e collect` for TinyML data, `-e lowpower` for Topic 10 ([README](firmware/uno-sensor/README.md)) |
| Gateway + UI (T08, T10) | `.venv\Scripts\python -m gateway.app` | open http://localhost:8000 |
| Simulator (no boards) | `.venv\Scripts\python tools/uno_simulator.py` | stands in for UNO #1 + #2 |
| Event detector (N06) | `.venv\Scripts\python dashboard/event-detector/detector.py` | |
| Streamlit (N06) | `.venv\Scripts\python -m streamlit run dashboard/streamlit/app.py --server.port 8501` | read-only |
| Anomaly worker (T09) | `.venv\Scripts\python ai/anomaly-detection/worker.py` | |
| TinyML pipeline (T05) | `.venv\Scripts\python -m ai.tinyml.training.pipeline --dataset synthetic` | regenerates `firmware/uno-sensor/include/tinyml_model.h` |
| ThingsBoard (N07) | see [thingsboard/README.md](thingsboard/README.md) | needs Docker |
| CoreIOT (T11-T13) | see [coreiot/README.md](coreiot/README.md) | import rule chain + dashboard |
| Tests | `.venv\Scripts\python -m pytest tests research/topic10-low-power/scripts -q` | |

Wiring: [docs/hardware.md](docs/hardware.md). Topic 10 (Low-Power Design) research: [research/topic10-low-power](research/topic10-low-power/README.md).

Copy `.env.example` to `.env` (never commit it).

## Branching

`m1/<topic>` / `m2/<topic>`, PR into `main`. See [contributing](docs/contributing.md).

## Docs

[api-contract](docs/api-contract.md) | [database-schema](docs/database-schema.md) | [architecture](docs/architecture.md) | [verification-plan](docs/verification-plan.md) | [roadmap](docs/roadmap.md) | [hardware](docs/hardware.md) | [open-questions](docs/open-questions.md) | [ai-usage](docs/ai-usage.md) | [contributing](docs/contributing.md)
