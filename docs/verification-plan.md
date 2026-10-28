# Verification Plan

Owners: M1 = embedded/edge AI, M2 = gateway/platform. Gate assignments are PROPOSED (see roadmap). No measurements recorded yet.

| Code | Owner | Demo shows | Evidence | Metric | Gate |
|---|---|---|---|---|---|
| T04 | M1 | UNO #1 outputs prediction + confidence | serial log, video | TinyML F1 on session-independent test data; inference time | 4 |
| T05 | M1 | collection -> train -> export pipeline | dataset description, notebook output | dataset size, class balance | 3 |
| T06 | M1 | UNO #1 -> UNO #2 over ESP-NOW | log | packet delivery rate | 2 |
| T07 | M1 | on-device web control | screenshot, video | command success rate | 3 |
| T08 | M2 | two-way gateway with ACKs | log, video | end-to-end latency; command success rate; gateway recovery after network loss | 2 |
| T09 | M1 | anomaly scores written to own table | DB dump, screenshot | precision/recall on labeled anomalies | 4 |
| T10 | M2 | Gateway UI control + status | screenshot, video | command success rate | 3 |
| T11 | M2 | CoreIOT dashboard | screenshot, JSON export | telemetry latency | 3 |
| T12 | M2 | rule chain changes thresholds/mode | rule chain export, log | rule action latency | 4 |
| T13 | M2 | alert notification | screenshot of message | alert latency | 4 |
| T14 | M1 | OTA update and rollback | log, video | OTA success/recovery | 4 |
| N06 | M1 + M2 | events table, Streamlit view | screenshot, DB | event persistence after Streamlit restart | 5 |
| N07 | M2 | self-hosted ThingsBoard | screenshot | data visible end to end | 5 |
