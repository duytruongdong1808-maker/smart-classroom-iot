# API Contract (single source of truth)

Status: DRAFT - to be locked by both members. Items marked PROPOSAL / TO VERIFY are not decided.

## 1. Telemetry (UNO #1 -> UNO #2 -> gateway)

| Field | Type | Unit / range | Nullable | Notes |
|---|---|---|---|---|
| `proto_version` | uint8 | >= 1 | no | ESP-NOW packet struct version |
| `node_id` | string | e.g. `uno_sensor_01` | no | |
| `sequence` | uint32 | monotonic per node | no | see section 8 |
| `sample_uptime_ms` | uint32 | ms | no | board monotonic clock, NOT UTC |
| `temperature` | float | deg C, -40..85 | yes (sensor error) | DHT20 |
| `humidity` | float | %, 0..100 | yes (sensor error) | DHT20 |
| `light_raw` | int | ADC raw, range TBD | yes | |
| `pir` | bool | | no | |
| `tinyml_prediction` | enum | `ACTIVE`, `IDLE`, `UNCERTAIN` | yes | null if inference unavailable |
| `tinyml_confidence` | float | 0..1 | yes | |
| `gateway_received_at` | string | ISO 8601 UTC | no | added by the gateway only, never by a board |

```json
{"proto_version":1,"node_id":"uno_sensor_01","sequence":1042,"sample_uptime_ms":3600123,
 "temperature":29.4,"humidity":61.0,"light_raw":2150,"pir":true,
 "tinyml_prediction":"ACTIVE","tinyml_confidence":0.91,
 "gateway_received_at":"2026-11-05T08:30:00Z"}
```

## 2. Device state report (UNO #2 -> gateway)

| Field | Type | Values |
|---|---|---|
| `node_id` | string | e.g. `uno_control_01` |
| `fw_version` | string | from `firmware/common/fw_version.h` |
| `mode` | enum | `AUTO`, `MANUAL` |
| `light` | enum | `ON`, `OFF` |
| `fan` | enum | `ON`, `OFF` |
| `last_command_id` | UUID or null | |
| `data_age_ms` | uint32 | age of latest sensor data |
| `sensor_stale` | bool | true if `data_age_ms` > max age |
| `uptime_ms` | uint32 | |

## 3. Commands (gateway -> UNO #2)

Envelope: `command_id` (UUID), `type`, `params`, `source` (`gateway_ui`, `coreiot`, `local_web`), `issued_at` (ISO 8601 UTC).

| `type` | `params` | Notes |
|---|---|---|
| `set_mode` | `{mode: AUTO or MANUAL}` | |
| `set_light_state` | `{state: ON or OFF}` | rejected in AUTO (`MODE_AUTO`) |
| `set_fan_state` | `{state: ON or OFF}` | rejected in AUTO (`MODE_AUTO`) |
| `set_temperature_threshold` | `{fan_on_c, fan_off_c}` | defaults 30 / 28; `fan_on_c > fan_off_c` |
| `set_automation_policy` | `{light_off_timeout_s}` | value range TBD |
| `set_sampling_interval` | `{interval_ms}` | OPTIONAL; forwarded to UNO #1 over ESP-NOW |

## 4. ACK (UNO #2 -> gateway)

| Field | Type | Values |
|---|---|---|
| `command_id` | UUID | matches the command |
| `status` | enum | `applied`, `rejected`, `timeout` |
| `reason` | enum or null | `MODE_AUTO`, `INVALID_PARAM`, `SENSOR_STALE`, `BUSY` (extend as needed) |
| `actual_state` | object | full state object (section 2) after execution |
| `ack_at_uptime_ms` | uint32 | |

Rule: a dashboard may show "done" only after an `applied` ACK whose `actual_state` matches the request.

## 5. Control state machine (UNO #2 is the only authority)

- MANUAL overrides AUTO logic. In AUTO the device applies thresholds and automation policy itself.
- PROPOSAL (team must confirm): in AUTO, `set_light_state` / `set_fan_state` are rejected with `MODE_AUTO`.
- CoreIOT rule chains may only send `set_temperature_threshold`, `set_automation_policy`, `set_mode`.
- Fail-safe: gateway lost -> UNO #2 keeps local control. Sensor data older than the configured max age (TBD) -> `sensor_stale = true`, show error, never treat stale data as fresh.

```mermaid
stateDiagram-v2
    [*] --> AUTO
    AUTO --> MANUAL: set_mode MANUAL
    MANUAL --> AUTO: set_mode AUTO
    AUTO --> AUTO: threshold or policy update
    AUTO --> AUTO: set_light_state / set_fan_state rejected MODE_AUTO
    MANUAL --> MANUAL: set_light_state / set_fan_state applied
    AUTO --> STALE: data age above max
    STALE --> AUTO: fresh data
```

## 6. Gateway HTTP endpoints

| Endpoint | Caller | Request -> Response |
|---|---|---|
| `POST /api/telemetry` | UNO #2 | telemetry (s1) -> `{ok}` |
| `POST /api/state` | UNO #2 | state (s2) -> `{ok}` plus pending commands (TO VERIFY: piggyback vs poll) |
| `GET /api/devices/latest` | Gateway UI | -> latest telemetry + state |
| `POST /api/commands` | Gateway UI | command without `command_id` -> `{command_id}` |
| `GET /api/commands/{id}` | Gateway UI | -> command status + ACK |
| `GET /api/health` | Gateway UI | -> `{status, uptime, mqtt_connected}` |

## 7. MQTT mapping to CoreIOT (TO VERIFY against CoreIOT docs before implementing)

| Purpose | Topic |
|---|---|
| Telemetry up | `v1/devices/me/telemetry` |
| Attributes | `v1/devices/me/attributes` |
| RPC request (down) | `v1/devices/me/rpc/request/+` |
| RPC response | `v1/devices/me/rpc/response/{id}` |

Auth: device token as MQTT username, no password.

## 8. Errors, timeouts, idempotency

| Topic | Rule |
|---|---|
| Command timeout | default 5 s, configurable; status `timeout` |
| Retry | gateway retries up to N times (TBD) with the same `command_id` |
| Idempotency | UNO #2 returns the stored ACK for a repeated `command_id`; no re-execution |
| Duplicate / old `sequence` | dropped and counted; a reboot is detected by `sample_uptime_ms` decreasing |

## 9. ESP-NOW constraints

- Payload <= 250 bytes; explicit `proto_version` in the packet struct.
- Fixed Wi-Fi channel shared with the AP.
