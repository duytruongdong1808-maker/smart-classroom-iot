# RTOS Task Structure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> In this project the two tasks are executed by two Codex agents (codex-boss), one per worktree.

**Goal:** Every FreeRTOS task on both boards is created in `setup()` of `main.cpp`, `loop()` is empty, and runtime behaviour is unchanged.

**Architecture:** Modules keep `xxxBegin()` for queues/mutexes/hardware and export their task function; `main.cpp` creates all tasks in one block and then deletes Arduino's `loopTask`. uno-sensor's super-loop is split into `sensorTask` → `telemetryQueue` → `radioTask`. uno-control's `loop()` body becomes `controlTask`.

**Tech Stack:** Arduino-ESP32 on ESP32-S3 (YoloUNO), PlatformIO, FreeRTOS.

**Spec:** `docs/superpowers/specs/2026-11-03-rtos-task-structure-design.md`

## Global Constraints

- Do not change stack sizes, priorities or cores of existing tasks: gateway 8192/1/core 0, web 12288/1/core 0, config 4096/3/no affinity.
- New tasks: `controlTask` 8192/1/core 1, `sensorTask` 8192/1/core 1, `radioTask` 4096/1/core 1.
- No new mutexes, no new files, no protocol or timing-constant changes.
- `setup()` ends with `vTaskDelete(NULL);`, `loop()` is `void loop() {}`.
- Match existing style: 2-space indent, `static` file-local functions, short comments only where a reason is non-obvious.
- PlatformIO binary on this machine: `C:/Users/NITRO/.platformio/penv/Scripts/pio.exe` (use `pio` if on PATH).
- Firmware has no unit tests; the test gate for each task is a clean build of every env plus the greps listed in the task. Hardware checks are done by the user after merge.

## Review Focus

1. ESP-NOW receive callback firing before `espnowConfigTask` exists: `queueConfigSender()` must only `xQueueSend(configQueue, mac, 0)`, and the queue must already exist (created in `espnowBegin()`), so early packets are queued, not lost or crashing.
2. Radio channel re-scan inside `radioWait()`/`radioBegin()` taking seconds: `sensorTask` must block on the full queue (`portMAX_DELAY`), so `sequence` stays continuous (no skipped numbers counted as `lost`).
3. Sampling interval changed via config packet at runtime: `sensorTask` must call `samplingInterval()` every cycle (both for the packet field and the delay), never cache it.
4. COLLECT_MODE build: status LED code stays excluded and `collectSample()` still runs once per sample in `sensorTask`.
5. Web or gateway commands arriving while OTA is running: they still only reach `controlCommand()` through `controlTask` (`webProcessCommands()` and `gatewayCommand()` loop), never from `webTask`/`gatewayTask`.

---

### Task 1: uno-sensor — split super-loop into sensorTask and radioTask

**Files:**
- Modify: `firmware/uno-sensor/src/main.cpp` (only file)

**Interfaces:**
- Consumes (unchanged): `sensorsRead(TelemetryPacket&)`, `tinymlSample(TelemetryPacket&)`, `collectSample(const TelemetryPacket&)`, `radioSend(const TelemetryPacket&)`, `radioWait()`, `samplingInterval()`, `configBegin()`, `sensorsBegin()`, `radioBegin()`, `collectBegin()`.
- Produces: nothing used by other tasks.

- [ ] **Step 1: Baseline build**

Run in `firmware/uno-sensor`: `pio run -e dev` and `pio run -e collect`
Expected: both `SUCCESS`. If baseline fails, stop and report.

- [ ] **Step 2: Implement in `src/main.cpp`**

- `static QueueHandle_t telemetryQueue;` keep `static uint32_t sequence`.
- `static void sensorTask(void *)`: `for (;;)` doing exactly the current `loop()` packet build, `sensorsRead`, `[sample]` printf, `tinymlSample`, `#ifdef COLLECT_MODE collectSample`, then `xQueueSend(telemetryQueue, &packet, portMAX_DELAY);` then `vTaskDelay(pdMS_TO_TICKS(samplingInterval()));`.
- `static void radioTask(void *)`: `for (;;)` `xQueueReceive(telemetryQueue, &packet, portMAX_DELAY)`, LED HIGH (`#ifndef COLLECT_MODE`), `radioSend(packet)`, `radioWait()`, LED LOW (`#ifndef COLLECT_MODE`).
- `setup()`: keep current body, then
  `telemetryQueue = xQueueCreate(4, sizeof(TelemetryPacket));`
  `xTaskCreatePinnedToCore(sensorTask, "sensor", 8192, nullptr, 1, nullptr, 1);`
  `xTaskCreatePinnedToCore(radioTask, "radio", 4096, nullptr, 1, nullptr, 1);`
  `vTaskDelete(NULL); // loop() is unused; free loopTask`
- `void loop() {}`

- [ ] **Step 3: Verify**

Run: `pio run -e dev` and `pio run -e collect` → both `SUCCESS`.
Run: `grep -n "delay(samplingInterval" src/main.cpp` → no match.
Run: `grep -c "xTaskCreate" src/*.cpp` → only `main.cpp` has matches (2).

- [ ] **Step 4: Commit**

```bash
git add firmware/uno-sensor/src/main.cpp
git commit -m "refactor(uno-sensor): run sampling and radio as FreeRTOS tasks"
```

---

### Task 2: uno-control — create all tasks in main.cpp

**Files:**
- Modify: `firmware/uno-control/src/main.cpp`
- Modify: `firmware/uno-control/src/gateway.cpp:99` (`worker`), `:137` (task creation)
- Modify: `firmware/uno-control/include/gateway.h`
- Modify: `firmware/uno-control/src/web_ui.cpp:75` (`webWorker`), `:112`
- Modify: `firmware/uno-control/include/web_ui.h`
- Modify: `firmware/uno-control/src/espnow_rx.cpp:19,100-107,167`
- Modify: `firmware/uno-control/include/espnow_rx.h`

**Interfaces:**
- Produces (new exported declarations):
  - `void gatewayTask(void *)` in `gateway.h` (was `static void worker(void *)`)
  - `void webTask(void *)` in `web_ui.h` (was `static void webWorker(void *)`)
  - `void espnowConfigTask(void *)` in `espnow_rx.h` (was `static void configSender(void *)`)
- `gatewayBegin()`, `webBegin()`, `espnowBegin()` keep their names and still create queues/mutexes, but no longer call `xTaskCreate*`.

- [ ] **Step 1: Baseline build**

Run in `firmware/uno-control`: `pio run -e dev` and `pio run -e ota`
Expected: both `SUCCESS`. If baseline fails, stop and report.

- [ ] **Step 2: Export task functions, remove task creation from modules**

- gateway: rename `worker` → `gatewayTask`, drop `static`, declare in header, delete the `xTaskCreatePinnedToCore` line in `gatewayBegin()`.
- web: rename `webWorker` → `webTask`, drop `static`, declare in header, delete the `xTaskCreatePinnedToCore` line in `webBegin()`. Body (incl. `setupWeb()`, `otaSetup()`) unchanged; keep its comment above it.
- espnow_rx: rename `configSender` → `espnowConfigTask`, drop `static`, declare in header. Remove `static TaskHandle_t configTask;`. `queueConfigSender()` becomes just `xQueueSend(configQueue, mac, 0);`. Task loop: `for (;;) { if (xQueueReceive(configQueue, mac, portMAX_DELAY) != pdTRUE) continue; do { <existing locked body> } while (xQueueReceive(configQueue, mac, 0) == pdTRUE); }`. Delete the `xTaskCreate` line in `espnowBegin()`.

- [ ] **Step 3: Move loop() into controlTask and create tasks in setup()**

- `static void controlTask(void *)`: `for (;;)` containing the current `loop()` body verbatim (static locals stay as function statics, final `vTaskDelay(1)` kept).
- `setup()`: keep current body, then
  `xTaskCreatePinnedToCore(controlTask, "control", 8192, nullptr, 1, nullptr, 1);`
  `xTaskCreatePinnedToCore(gatewayTask, "gateway", 8192, nullptr, 1, nullptr, 0);`
  `xTaskCreatePinnedToCore(webTask, "web", 12288, nullptr, 1, nullptr, 0);`
  `xTaskCreate(espnowConfigTask, "espnowConfig", 4096, nullptr, 3, nullptr);`
  `vTaskDelete(NULL); // loop() is unused; free loopTask`
- `void loop() {}`

- [ ] **Step 4: Verify**

Run: `pio run -e dev` and `pio run -e ota` → both `SUCCESS`.
Run: `grep -n "xTaskCreate\|TaskNotify\|configTask" src/*.cpp` → matches only in `main.cpp` (4 creates), none of `TaskNotify`/`configTask`.
Run: `grep -n "controlCommand" src/*.cpp` → callers only in `main.cpp` and `web_ui.cpp:webProcessCommands` (called from `controlTask`), as before.
Run from repo root: `python -m pytest tests -q` → same result as before the change.

- [ ] **Step 5: Commit**

```bash
git add firmware/uno-control/src firmware/uno-control/include
git commit -m "refactor(uno-control): create all FreeRTOS tasks in main.cpp"
```

---

### After merge (user, on hardware)

Spec "Testing → On hardware" checks 1–5, with a temporary, uncommitted stack/heap log.
