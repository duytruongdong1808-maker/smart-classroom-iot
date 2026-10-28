# API Contract

**DRAFT - to be locked by both members**

All fields and behavior in this document are DRAFT - to be locked by both members.

## Telemetry JSON

Fields: `node_id`, `sequence`, `sample_uptime_ms`, `temperature`, `humidity`, `light_raw`, `pir`, `tinyml_prediction`, `tinyml_confidence`, `device_state`, and `gateway_received_at`. The Gateway sets `gateway_received_at`.

## Commands: Gateway to UNO #2

HTTP JSON commands contain `command_id`, `type`, `value`, and `issued_at`. The `type` is one of `set_mode`, `set_light`, `set_fan`, `set_temperature_threshold`, or `set_sampling_interval`.

The ACK contains `command_id`, `status` (`applied`, `rejected`, or `expired`), `actual_state`, and `reason`.

UNO #2 is the only final decision-maker for light and fan state. Priority: local MANUAL > remote MANUAL command > AUTO. CoreIOT RuleChain should send configuration changes and should not fight AUTO logic.

## SQLite

Enable WAL mode. Draft tables:

- `telemetry`: telemetry records.
- `commands`: commands and acknowledgments.
- `events`: `type`, `severity`, `start`, `end`, and `value`; owned by `dashboard/event-detector`.
- `anomaly_scores`: owned by `ai/anomaly-detection`.

N06 events are rule-based only and are never written by the T09 AI worker.
