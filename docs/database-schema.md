# Database Schema

SQLite, WAL mode, one shared DB (`SQLITE_PATH`), single FastAPI backend. Status: DRAFT.

| Table | Writer (owner) | Key columns |
|---|---|---|
| `telemetry` | gateway (`gateway/storage`) | id, node_id, sequence, sample_uptime_ms, temperature, humidity, light_raw, pir, tinyml_prediction, tinyml_confidence, gateway_received_at |
| `device_state` | gateway | id, node_id, fw_version, mode, light, fan, last_command_id, data_age_ms, sensor_stale, uptime_ms, reported_at |
| `commands` | gateway | command_id, type, params, source, issued_at, status, reason, actual_state, ack_at |
| `events` | N06 event detector only | id, type, severity, start_ts, end_ts, value, status (OPEN or CLOSED), node_id |
| `anomaly_scores` | T09 worker only | id, ts, node_id, score, is_anomaly, model_version |

Rules:
- N06 and T09 never write into each other's tables; neither writes gateway tables.
- Schema changes go through the owner of `gateway/storage` (Member 2).
- Index all timestamp columns (`gateway_received_at`, `reported_at`, `issued_at`, `start_ts`, `ts`).

```mermaid
erDiagram
    TELEMETRY {
        int id PK
        string node_id
        int sequence
        string gateway_received_at
    }
    DEVICE_STATE {
        int id PK
        string node_id
        string mode
        string last_command_id
        string reported_at
    }
    COMMANDS {
        string command_id PK
        string type
        string status
        string issued_at
    }
    EVENTS {
        int id PK
        string type
        string status
        string node_id
    }
    ANOMALY_SCORES {
        int id PK
        string ts
        string node_id
        float score
    }
    COMMANDS ||--o{ DEVICE_STATE : "last_command_id"
```
