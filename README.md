# Smart Classroom IoT

HCMUT HK261 IoT course project (team of 2). Environment monitoring and energy management for a classroom using two OhStem Yolo UNO (ESP32-S3) boards, a PC gateway, and CoreIOT (ThingsBoard-based). Status: skeleton only - nothing is implemented or verified yet.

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

| Component | Steps |
|---|---|
| Firmware | TODO - board definition and flash size unverified; see [hardware](docs/hardware.md) |
| Gateway | TODO |
| Dashboard | TODO |
| ThingsBoard | TODO - see `thingsboard/README.md` |

Copy `.env.example` to `.env` (never commit it).

## Branching

`m1/<topic>` / `m2/<topic>`, PR into `main`. See [contributing](docs/contributing.md).

## Docs

[api-contract](docs/api-contract.md) | [database-schema](docs/database-schema.md) | [architecture](docs/architecture.md) | [verification-plan](docs/verification-plan.md) | [roadmap](docs/roadmap.md) | [hardware](docs/hardware.md) | [open-questions](docs/open-questions.md) | [ai-usage](docs/ai-usage.md) | [contributing](docs/contributing.md)
