# API Contract (single source of truth)

Status: LOCKED v1 (2026-10-29). Changes need both members' agreement and a bump of `proto_version` (ESP-NOW) or a new endpoint (HTTP).

## 0. Constants

| Name | Value |
|---|---|
| Sensor sampling interval (default) | 2000 ms (range 1000..600000) |
| UNO #2 state report / command poll interval | 1000 ms |
| Sensor data max age (`sensor_stale`) | max(10000 ms, 2.5 x the sensor's `sampling_interval_ms`) so a 60 s low-power sensor is not stale between reports |
| Node offline (gateway) | no state report for 10 s |
| Command timeout | 5 s after `issued_at` |
| Command redelivery | if no ACK 1.5 s after a delivery, redeliver; max 3 deliveries |
| Fan thresholds (defaults) | `fan_on_c` 30.0, `fan_off_c` 28.0 |
| `light_off_timeout_s` (default / range) | 60 / 10..3600 |
| TinyML uncertainty cut-off | top-class probability < 0.6 -> `UNCERTAIN` |

## 1. Telemetry (UNO #1 -> UNO #2 -> gateway)

ESP-NOW struct: `TelemetryPacket` in `firmware/common/packets.h`. UNO #2 converts it to JSON and posts it unchanged in meaning.

| Field | Type | Unit / range | Nullable | Notes |
|---|---|---|---|---|
| `proto_version` | int | 1 | no | |
| `node_id` | string | `uno_sensor_01` | no | |
| `sequence` | int | monotonic per node | no | kept in RTC memory across deep sleep |
| `sample_uptime_ms` | int | ms | no | since cold boot, includes deep-sleep time; NOT UTC |
| `temperature` | float | deg C, -40..85 | yes | null when DHT20 read fails |
| `humidity` | float | %, 0..100 | yes | |
| `light_raw` | int | 12-bit ADC 0..4095 (higher = brighter) | yes | |
| `pir` | bool | | no | |
| `tinyml_prediction` | enum | `ACTIVE`, `IDLE`, `UNCERTAIN` | yes | null if inference unavailable |
| `tinyml_confidence` | float | 0..1 | yes | |
| `sampling_interval_ms` | int | | no | |
| `low_power` | bool | | no | true when sent by the Topic 10 `lowpower` build |
| `battery_mv` | int | mV | yes | null when 0 / unknown |
| `wake_count` | int | | no | deep-sleep wake-ups since cold boot (0 in `dev` build) |
| `awake_ms` | int | ms | no | awake time of the previous duty cycle (0 in `dev` build) |
| `gateway_received_at` | string | ISO 8601 UTC | no | added by the gateway only, never by a board |

```json
{"proto_version":1,"node_id":"uno_sensor_01","sequence":1042,"sample_uptime_ms":3600123,
 "temperature":29.4,"humidity":61.0,"light_raw":2150,"pir":true,
 "tinyml_prediction":"ACTIVE","tinyml_confidence":0.91,"sampling_interval_ms":2000,
 "low_power":false,"battery_mv":null,"wake_count":0,"awake_ms":0}
```

## 2. Device state report (UNO #2 -> gateway)

| Field | Type | Values |
|---|---|---|
| `node_id` | string | `uno_control_01` |
| `fw_version` | string | `FW_VERSION` from `firmware/common/fw_version.h` |
| `mode` | enum | `AUTO`, `MANUAL` |
| `light` | enum | `ON`, `OFF` |
| `fan` | enum | `ON`, `OFF` |
| `fan_on_c` / `fan_off_c` | float | current thresholds |
| `light_off_timeout_s` | int | current policy |
| `last_command_id` | string or null | UUID |
| `data_age_ms` | int or null | age of latest sensor packet; null if none received yet |
| `sensor_stale` | bool | true if `data_age_ms` is null or above the max age in section 0 |
| `espnow_rx` | int | ESP-NOW telemetry packets received |
| `espnow_lost` | int | packets missing according to `sequence` gaps |
| `ip` | string | UNO #2 IP (for the local web UI link) |
| `rssi` | int | Wi-Fi RSSI dBm |
| `uptime_ms` | int | |

## 3. Commands (gateway -> UNO #2)

Envelope: `command_id` (UUID v4 string), `type`, `params` (object), `source` (`gateway_ui`, `coreiot`, `local_web`), `issued_at` (ISO 8601 UTC).

| `type` | `params` | Validation |
|---|---|---|
| `set_mode` | `{"mode": "AUTO"\|"MANUAL"}` | |
| `set_light_state` | `{"state": "ON"\|"OFF"}` | rejected in AUTO with `MODE_AUTO` |
| `set_fan_state` | `{"state": "ON"\|"OFF"}` | rejected in AUTO with `MODE_AUTO` |
| `set_temperature_threshold` | `{"fan_on_c": float, "fan_off_c": float}` | 15 <= off < on <= 45 else `INVALID_PARAM` |
| `set_automation_policy` | `{"light_off_timeout_s": int}` | 10..3600 else `INVALID_PARAM` |
| `set_sampling_interval` | `{"interval_ms": int}` | 1000..600000; forwarded to UNO #1 as `ConfigPacket` |

The gateway validates the same rules before queuing (HTTP 422), UNO #2 validates again (it is the authority).

## 4. ACK (UNO #2 -> gateway)

| Field | Type | Values |
|---|---|---|
| `command_id` | string | matches the command |
| `status` | enum | `applied`, `rejected` (`timeout` is set by the gateway only) |
| `reason` | enum or null | `MODE_AUTO`, `INVALID_PARAM`, `UNKNOWN_TYPE` |
| `actual_state` | object | full state object (section 2) after execution |
| `ack_at_uptime_ms` | int | |

Rule: a dashboard may show "done" only after an `applied` ACK whose `actual_state` matches the request.
Idempotency: UNO #2 remembers the last 16 `command_id`s with their ACK and re-sends the stored ACK for a repeat without re-executing.

## 5. Control state machine (UNO #2 is the only authority)

- AUTO: fan ON when `temperature >= fan_on_c`, OFF when `temperature <= fan_off_c` (hysteresis, keeps state in between). Light ON while occupied: `pir` true or `tinyml_prediction == ACTIVE` seen within the last `light_off_timeout_s`; OFF after that.
- MANUAL: outputs change only through `set_light_state` / `set_fan_state`; thresholds and policy may still be updated.
- In AUTO, `set_light_state` / `set_fan_state` are rejected with `MODE_AUTO`.
- CoreIOT rule chains may only send `set_temperature_threshold`, `set_automation_policy`, `set_mode`; the gateway refuses other types from `source = coreiot`.
- Fail-safe: gateway lost -> UNO #2 keeps local control (AUTO logic, local web UI). Sensor data stale in AUTO -> fan forced OFF, light keeps its state until the timeout, LCD shows `STALE`. Never treat stale data as fresh.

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

## 6. Gateway HTTP endpoints (port 8000)

All JSON. Timestamps ISO 8601 UTC with `Z`.

| Endpoint | Caller | Request -> Response |
|---|---|---|
| `POST /api/telemetry` | UNO #2 | telemetry (s1) -> `{"ok": true}`; duplicates/old `sequence` -> `{"ok": true, "duplicate": true}` |
| `POST /api/state` | UNO #2 | state (s2) -> `{"ok": true, "commands": [envelope, ...]}` (pending commands piggybacked; each delivery counted) |
| `POST /api/ack` | UNO #2 | ACK (s4) -> `{"ok": true}` |
| `GET /api/devices/latest` | Gateway UI | -> `{"telemetry": {...}\|null, "state": {...}\|null, "online": bool, "last_seen_at": str\|null}` |
| `GET /api/telemetry?limit=60` | Gateway UI | -> `{"items": [telemetry, ...]}` newest first, limit <= 1000 |
| `POST /api/commands` | Gateway UI / CoreIOT bridge | `{"type", "params", "source"}` -> 202 `{"command_id", "status": "pending"}`; 422 on invalid |
| `GET /api/commands/{id}` | Gateway UI | -> command row (below) or 404 |
| `GET /api/commands?limit=50` | Gateway UI | -> `{"items": [command row, ...]}` newest first |
| `GET /api/alerts?limit=20` | Gateway UI | -> `{"items": [alert row, ...]}` newest first |
| `GET /api/health` | Gateway UI | -> `{"status": "ok", "uptime_s", "mqtt_connected": bool, "db_ok": bool, "version"}` |
| `GET /` | browser | Gateway UI static files (`gateway/ui/`) |

Command row: `{"command_id", "type", "params", "source", "issued_at", "status": "pending"|"delivered"|"applied"|"rejected"|"timeout", "reason", "actual_state", "ack_at", "deliveries"}`.

Alert row: `{"id", "ts", "type", "message", "channel", "delivered": bool, "latency_ms"}`.

## 7. MQTT mapping to CoreIOT (ThingsBoard device API)

| Purpose | Topic |
|---|---|
| Telemetry up (telemetry + state fields flattened) | `v1/devices/me/telemetry` |
| Client attributes (`fw_version`, `ip`, thresholds) | `v1/devices/me/attributes` |
| RPC request (down) | `v1/devices/me/rpc/request/+` |
| RPC response | `v1/devices/me/rpc/response/{id}` |

Auth: device access token as MQTT username, no password. Host/port from `.env` (`COREIOT_HOST`, `COREIOT_MQTT_PORT`).
RPC `method` = command `type`, `params` = command params. The gateway queues it with `source = coreiot` and answers the RPC with the final command row (or `timeout`) once known.

## 8. Errors, timeouts, idempotency

| Topic | Rule |
|---|---|
| Command timeout | 5 s after `issued_at` with no ACK -> gateway sets `timeout` |
| Redelivery | same `command_id`, see section 0 |
| Idempotency | UNO #2 returns the stored ACK for a repeated `command_id`; no re-execution |
| Duplicate / old `sequence` | gateway drops it (`duplicate: true`) and counts it; a reboot is detected by `sample_uptime_ms` decreasing, after which sequences are accepted again |

## 9. ESP-NOW constraints

- Payload <= 250 bytes (static_assert in `packets.h`); explicit `proto_version`.
- UNO #2 is on the Wi-Fi AP, so ESP-NOW uses the AP channel. UNO #1 finds it by scanning for `WIFI_SSID` at cold boot (cached in RTC memory in the low-power build) or uses `ESPNOW_CHANNEL` from `secrets.h` when non-zero.
- UNO #1 sends unicast to `CONTROL_MAC` from `secrets.h`, or broadcast when it is all zero. UNO #2 accepts telemetry only for `proto_version == 1`.
- UNO #2 sends `ConfigPacket` to the MAC it last received telemetry from. The low-power UNO #1 listens for 30 ms after each send.

## 10. UNO #2 local web (T07)

| Endpoint | Response |
|---|---|
| `GET /` | HTML page: status, AUTO/MANUAL, light/fan on/off; works without the gateway |
| `GET /api/status` | `{"state": s2, "telemetry": s1 or null}` |
| `POST /api/command` | `{"type", "params"}` -> ACK (s4); `source = local_web`, `command_id` generated on the board |
| `POST /update` | OTA firmware upload (multipart), header `X-OTA-Token: <OTA_AUTH_TOKEN>` |

## 11. TinyML features (T04 / T05)

Shared by `ai/tinyml` (Python) and `firmware/uno-sensor` (C++). Window = last 10 samples (ring buffer, oldest dropped). Until the window is full, inference is skipped (`tinyml_prediction` null).

| # | Feature | Definition |
|---|---|---|
| 0 | `temp_mean` | mean temperature in window (deg C) |
| 1 | `hum_mean` | mean humidity (%) |
| 2 | `light_mean` | mean light_raw / 4095 |
| 3 | `light_std` | population std of light_raw / 4095 |
| 4 | `pir_ratio` | fraction of samples with pir = 1 |
| 5 | `temp_slope` | (last temp - first temp) / (n - 1), deg C per sample |

Invalid samples (sensor error) are skipped; if fewer than 5 valid samples remain, inference is skipped.
Inputs are standardised with `(x - mean) / std` using the arrays exported in `tinyml_model.h`. Output: softmax over `[IDLE, ACTIVE]`.

Exported header `firmware/uno-sensor/include/tinyml_model.h` must define:
`TINYML_MODEL_AVAILABLE` (0/1), `TINYML_N_FEATURES` (6), `TINYML_N_CLASSES` (2), `alignas(16) const unsigned char g_tinyml_model[]`, `const unsigned int g_tinyml_model_len`, `const float g_feature_mean[6]`, `const float g_feature_std[6]`, `TINYML_ARENA_SIZE`.
