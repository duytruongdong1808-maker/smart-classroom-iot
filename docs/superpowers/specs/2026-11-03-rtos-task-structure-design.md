# RTOS task structure for uno-sensor and uno-control

Date: 2026-11-03
Status: approved in chat, awaiting spec review

## Goal

Make the firmware structure readable from `main.cpp`, in the same style as the
course labs: `setup()` creates every FreeRTOS task with `xTaskCreate*`, `loop()`
stays empty. Runtime behaviour must not change.

Non-goals: new features, new mutexes, changing protocol, timing constants,
stack sizes, priorities or cores of existing tasks.

## Current state

- uno-sensor: one Arduino super-loop (`loop()` in `src/main.cpp`): read sensors,
  TinyML, ESP-NOW send, wait, `delay(samplingInterval())`. No tasks.
- uno-control: `loop()` acts as the control task. Three tasks are created inside
  module `*Begin()` functions: `gateway` (`gateway.cpp`), `web` (`web_ui.cpp`),
  `configSender` (`espnow_rx.cpp`). `main.cpp` does not show them.

## Shared pattern

- Each module keeps its `xxxBegin()` for queues, mutexes and hardware init.
  Modules no longer create tasks; they export the task function
  (`void xxxTask(void *)`) in their header.
- `setup()` calls the `*Begin()` functions, then creates all tasks in one block,
  then calls `vTaskDelete(NULL)` to delete Arduino's `loopTask` (an empty
  `loop()` would otherwise keep running at priority 1 on core 1).
- `loop()` is empty.

## uno-sensor

| Task | Body | Stack | Prio | Core |
|---|---|---|---|---|
| `sensorTask` | build `TelemetryPacket` (msg_type, proto, node_id, sequence, uptime, interval) → `sensorsRead` → `[sample]` log → `tinymlSample` → `collectSample` (COLLECT_MODE only) → `xQueueSend(telemetryQueue, &packet, portMAX_DELAY)` → `vTaskDelay(pdMS_TO_TICKS(samplingInterval()))` | 8192 | 1 | 1 |
| `radioTask` | `xQueueReceive(telemetryQueue, &packet, portMAX_DELAY)` → status LED on (not in COLLECT_MODE) → `radioSend` → `radioWait` → LED off | 4096 | 1 | 1 |

- `telemetryQueue`: 4 × `TelemetryPacket`, created in `setup()` in `main.cpp`.
- Blocking send keeps today's back-pressure: if `radioWait()` re-joins the
  channel, sampling waits and no sequence numbers are skipped.
- `radioSend()` / `radioWait()` / `radioBegin()` are called only from
  `radioTask`, in the current order. `espnow_tx.cpp` is unchanged.
- The tasks live in `src/main.cpp` (single use, no new files).
- Accepted change: each cycle is about 80 ms shorter, because radio work
  overlaps the next sampling delay.

## uno-control

| Task | Source | Stack | Prio | Core |
|---|---|---|---|---|
| `controlTask` | current `loop()` body moved verbatim into `for (;;)` in `src/main.cpp`, still ending with `vTaskDelay(1)` | 8192 | 1 | 1 |
| `gatewayTask` | current `worker` in `gateway.cpp`, renamed and exported | 8192 | 1 | 0 |
| `webTask` | current `webWorker` in `web_ui.cpp`, renamed and exported; still calls `setupWeb()` and `otaSetup()` first | 12288 | 1 | 0 |
| `espnowConfigTask` | current `configSender` in `espnow_rx.cpp`, renamed and exported | 4096 | 3 | no affinity (`xTaskCreate`) |

- `controlTask` remains the only task that calls `controlCommand`,
  `controlUpdate`, `outputsUpdate` and `espnowProcess`. No new locks.
- `espnow_rx.cpp`: drop the `configTask` handle and `xTaskNotifyGive` /
  `ulTaskNotifyTake`. `espnowConfigTask` blocks on
  `xQueueReceive(configQueue, mac, portMAX_DELAY)` and then drains any further
  queued MACs as today. `queueConfigSender()` only does `xQueueSend(..., 0)`.
- Queues and mutexes are still created in `espnowBegin()`, `gatewayBegin()`,
  `webBegin()`, which `setup()` calls before creating the tasks.
- OTA health (`otaLoopBegin`, `otaWifiChanged`, `otaCheckHealth`) and WiFi
  reconnect stay in `controlTask` unchanged.

## Error handling

No new error paths. `xTaskCreate*` return values are not checked today and
are not checked after the change (allocation failure at boot is not a case
the current code handles either).

## Testing

Automated (agents):
- `pio run -e dev` and `pio run -e collect` in `firmware/uno-sensor`.
- `pio run -e dev` and `pio run -e ota` in `firmware/uno-control`.
- `python -m pytest tests` still passes.

On hardware (user), with a temporary, uncommitted log of
`uxTaskGetStackHighWaterMark(NULL)` per task and `ESP.getFreeHeap()` about one
minute after boot:
1. Every task has at least 1 KB of stack headroom.
2. 10-minute run: telemetry `seq` is continuous at uno-control, `lost` does not grow.
3. CoreIOT telemetry and RPC, web UI status and commands, gateway link work as before.
4. An OTA update still logs `[ota] mark valid` after 30 s connected.
5. Collect mode: `collect_serial.py` still parses the CSV output.

## Delivery

Two independent Codex agents, each in its own git worktree: one for
`firmware/uno-sensor`, one for `firmware/uno-control`. No shared files.
Claude reviews both diffs, builds, merges, and the user runs the hardware checks
before the change is considered done.
