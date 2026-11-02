# Database Schema

SQLite, WAL mode, one shared DB (`SQLITE_PATH`, default `./data/classroom.db`). Schema: v2 (2026-10-30). Timestamps are ISO 8601 UTC text (`2026-11-05T08:30:00.123Z`). Existing databases remain readable; extra historical columns stay on disk and are excluded from telemetry API responses and dashboard queries.

| Table | Writer (owner) | Columns |
|---|---|---|
| `telemetry` | gateway (`gateway/storage`) | id INTEGER PK, node_id, sequence, sample_uptime_ms, temperature REAL NULL, humidity REAL NULL, light_raw INT NULL, pir INT, tinyml_prediction TEXT NULL, tinyml_confidence REAL NULL, sampling_interval_ms INT, gateway_received_at |
| `device_state` | gateway | id INTEGER PK, node_id, fw_version, mode, light, fan, fan_on_c, fan_off_c, light_off_timeout_s, last_command_id NULL, data_age_ms NULL, sensor_stale INT, espnow_rx, espnow_lost, ip, rssi, uptime_ms, reported_at |
| `commands` | gateway | command_id TEXT PK, type, params (JSON text), source, issued_at, status, reason NULL, actual_state (JSON text) NULL, ack_at NULL, deliveries INT, last_delivered_at NULL |
| `alerts` | gateway (T13) | id INTEGER PK, ts, type, message, channel, delivered INT, latency_ms INT NULL |
| `events` | N06 event detector only | id INTEGER PK, type, severity (`INFO`/`WARNING`/`CRITICAL`), start_ts, end_ts NULL, value REAL NULL, status (`OPEN`/`CLOSED`), node_id, details (JSON text) NULL |
| `anomaly_scores` | T09 worker only | id INTEGER PK, ts, node_id, window_end_ts, score REAL, is_anomaly INT, model_version, features (JSON text) |

Rules:
- Each writer creates its own tables with `CREATE TABLE IF NOT EXISTS` on start, so start order does not matter.
- N06 and T09 never write into each other's tables; neither writes gateway tables. Everyone may read every table.
- Every connection sets `PRAGMA journal_mode=WAL` and `PRAGMA busy_timeout=5000`.
- Index all timestamp columns (`gateway_received_at`, `reported_at`, `issued_at`, `ts`, `start_ts`, `window_end_ts`) and `node_id` where present.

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
    ALERTS {
        int id PK
        string ts
        string type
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
