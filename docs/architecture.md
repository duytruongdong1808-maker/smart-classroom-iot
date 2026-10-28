# Architecture

```mermaid
flowchart LR
    U1["UNO 1 sensor: DHT20, light, PIR, TinyML"] -- ESP-NOW --> U2["UNO 2 control: LCD, LED, fan, web, OTA"]
    U2 -- "HTTP JSON, two-way" --> GW["PC Gateway: FastAPI + SQLite :8000, Gateway UI T10"]
    GW -- "MQTT telemetry / RPC" --> CI["CoreIOT"]
    GW --> DB[(SQLite)]
    DB --> ST["Streamlit :8501"]
    DET["event-detector N06"] --> DB
    AD["anomaly worker T09"] --> DB
    GW -.-> TB["ThingsBoard CE N07, port TBD"]
```

- Data flow: UNO #1 -> ESP-NOW -> UNO #2 -> HTTP -> gateway -> MQTT -> CoreIOT; gateway also feeds N06/N07.
- Control flow: CoreIOT / Gateway UI / local web -> UNO #2 -> LED/fan. UNO #2 is the single owner of final device state.

| Process | Port | Owner |
|---|---|---|
| Gateway API + UI (T08, T10) | 8000 | M2 |
| Streamlit (N06) | 8501 | M2 |
| Event detector (N06) | - | M1 |
| Anomaly worker (T09) | - | M1 |
| ThingsBoard CE (N07) | TBD (ThingsBoard default, TO VERIFY) | M2 |

## Overlap matrix

| Pair | Function | Process | Table | Evidence |
|---|---|---|---|---|
| T07 vs T10 | on-device local web vs PC gateway UI | UNO #2 vs gateway | - | separate URLs/screenshots |
| T10 vs N06 | command/control UI vs read-only analytics | gateway vs Streamlit | `commands` vs `events` | separate demos |
| N06 vs T09 | rule-based events vs ML scores | detector vs worker | `events` vs `anomaly_scores` | separate logs |
| T04 vs T09 | on-device classification vs gateway anomaly detection | UNO #1 vs worker | telemetry field vs `anomaly_scores` | F1 vs precision/recall |
| T04 vs T05 | inference on device vs data/training pipeline | firmware vs `ai/tinyml` | - | model run vs dataset + evaluation |
| T12 vs N06 | CoreIOT rule chain vs local detector | CoreIOT vs worker | - | rule chain export vs events |
| T13 vs N06 | notification delivery vs event detection | alert sender vs detector | - | alert latency vs event log |
| T11 vs N06 vs N07 | CoreIOT dashboard vs Streamlit vs self-hosted ThingsBoard | three separate | - | three screenshots |

N06 detection is purely rule-based and must not consume T09 output. Initial rules: `HIGH_TEMPERATURE` (open >= 30 C, close <= 28 C, hysteresis), `NODE_OFFLINE`, `FAN_RUNNING_TOO_LONG`, `OCCUPIED_BUT_LIGHT_OFF`.
