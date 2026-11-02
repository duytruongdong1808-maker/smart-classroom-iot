# UNO #2 control node

This Arduino/ESP32-S3 firmware receives UNO #1 ESP-NOW telemetry, owns the classroom fan and light state, exposes a local web UI and OTA, and exchanges JSON with the PC gateway. The locked API contract and shared pin definitions are in `docs/api-contract.md` and `firmware/common/` at the repository root.

## Configuration and flashing

Copy `include/secrets.example.h` to `include/secrets.h` locally and configure `WIFI_SSID`, `WIFI_PASSWORD`, `GATEWAY_URL` (for example `http://192.168.1.10:8000`), `OTA_AUTH_TOKEN`, and `NODE_ID`. Do not commit `secrets.h`. Without it the firmware builds using the example placeholders, but networking and OTA will not be usable until configured. Connect the board by USB, then from the repository root:

```powershell
C:\Users\NITRO\.platformio\penv\Scripts\pio.exe run -d firmware/uno-control -e dev
C:\Users\NITRO\.platformio\penv\Scripts\pio.exe run -d firmware/uno-control -e dev -t upload
C:\Users\NITRO\.platformio\penv\Scripts\pio.exe device monitor -d firmware/uno-control -b 115200
```

At boot the serial log prints `[wifi] MAC=XX:XX:XX:XX:XX:XX`. Enter those six bytes in UNO #1's `CONTROL_MAC`. Both boards must use the same Wi-Fi AP channel. When connected, the log also prints the IP and channel; open `http://<board-ip>/` on the local network. The UI and AUTO control do not require the gateway, but the UI requires the Wi-Fi network.

## OTA

The initial image must be flashed by USB. Build the same configured image and upload using espota (PowerShell; replace the placeholders locally):

```powershell
$env:PLATFORMIO_UPLOAD_FLAGS = '--auth=<OTA_AUTH_TOKEN>'
C:\Users\NITRO\.platformio\penv\Scripts\pio.exe run -d firmware/uno-control -e ota -t upload --upload-port <board-ip>
Remove-Item Env:PLATFORMIO_UPLOAD_FLAGS
```

Or upload the binary built by `pio run -d firmware/uno-control -e dev` over HTTP (use `curl.exe` in PowerShell):

```powershell
curl.exe -H 'X-OTA-Token: <OTA_AUTH_TOKEN>' -F 'firmware=@firmware/uno-control/.pio/build/dev/firmware.bin' http://<board-ip>/update
```

Both OTA paths use the configured token and reboot on success. Do not use the example token on a real network. OTA progress appears on serial and on the LCD when present. The 4 MB partition table has two OTA slots. The bundled ESP32-S3 Arduino core SDK configuration sets `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`; the firmware requests marking the image valid after 30 seconds of connected Wi-Fi and a regularly running loop. Actual rollback depends on the bootloader flashed on the device and has not been tested on hardware.

## Behavior and modules

- `src/main.cpp` wires setup and the main loop together.
- `src/espnow_rx.cpp` owns packet reception, telemetry JSON, loss counts and pending configuration retries. The callback queues packets for the main loop and notifies a priority 3 configuration sender task with the sender MAC. The task retries pending configuration promptly during the sensor receive window; shared pending configuration is protected by a mutex. A decreasing sender uptime resets sequence tracking; duplicate or older packets are counted and ignored for telemetry while still triggering configuration retries.
- `src/control.cpp` owns AUTO/MANUAL logic, NVS settings, command validation and the 16-entry in-memory ACK cache.
- `src/outputs.cpp` drives the fan, classroom light, status LED and LCD.
- `src/web_ui.cpp` serves the local API and `include/web_page.h` contains the embedded page. Local commands are passed to the control loop.
- `src/ota.cpp` handles ArduinoOTA, HTTP updates and rollback confirmation.
- `src/gateway.cpp` runs HTTP on a separate FreeRTOS task with a bounded outgoing queue and 2 s / 2.5 s connect/read timeouts; at most one state report waits in the queue, newer snapshots are skipped until it is taken. It sends telemetry, polls via state reports, and submits ACKs. Queue overflow and failed requests are logged; gateway command redelivery can recover a lost ACK. Telemetry is not stored for replay.
- `include/json_utils.h` provides JSON serialization shared by the modules.
- Module headers live in `include/`, matching `firmware/uno-sensor`.
- AUTO uses 30/28 °C fan hysteresis and an occupancy timeout of 10 seconds by default; when the room is not occupied both light and fan turn off. A stale or invalid temperature forces the fan off in AUTO. MANUAL keeps the requested output states until another command or reboot. Mode, thresholds, and timeout persist in NVS; output states and ACK cache do not persist.
- A valid sampling interval command is acknowledged when accepted for forwarding, not when the sensor confirms it. The latest pending configuration is sent to the last telemetry sender and resent after each packet from that MAC until its telemetry reports the requested interval. If no sender is known, the next telemetry sender becomes the target. Pending configuration and sequence are lost at control-node reboot. The sensor's short receive window requires real-device timing verification.
- The fan driver uses `PIN_FAN` at full PWM duty for ON. The external `CLASS_LIGHT_PIXELS` WS2812 light on `PIN_CLASS_LIGHT` is warm white when ON. The LCD scans the shared candidate I2C addresses and is optional; it alternates state and IP pages. Consult `firmware/common/pins.h` for wiring; a fan driver is required.
- On-board RGB priority is purple during OTA, red for stale sensor, blue when the gateway is unavailable, and green when both sensor and gateway are healthy.

The built-in synchronous `WebServer` and `ArduinoOTA` libraries run in a separate FreeRTOS task; local commands are queued to the control loop and status is copied from a periodic snapshot. Firmware flash operations and contention can still affect timing; test the fail-safe and ESP-NOW receive window under slow clients and OTA before deployment.

## Logs and verification

At 115200 baud, `[boot] FW_VERSION=...`, `[wifi] ...`, `[espnow] rx seq=... lost=...`, `[espnow] dup seq=... count=...`, `[espnow] config ...`, `[cmd] id=... type=... -> ...`, `[gw] /api/state ok ...ms`, and `[ota] ...` provide evidence of startup, packet loss, command results, gateway request time and OTA progress. The duplicate count appears only in serial logs. Gateway command queue overflow logs `[gw] command queue full, dropped id=...` for each dropped command; the ESP-NOW receive queue may drop packets under load.

Build both environments with:

```powershell
C:\Users\NITRO\.platformio\penv\Scripts\pio.exe run -d firmware/uno-control -e dev
C:\Users\NITRO\.platformio\penv\Scripts\pio.exe run -d firmware/uno-control -e ota
```

Status: compilation is verified; no physical board, sensors, LCD, fan, light, gateway exchange, OTA transfer, rollback, packet delivery ratio, or latency has been verified in this session. Verify these on the actual kit, including stale and reconnect behavior, before relying on the system. The vendored variant emits Arduino macro-redefinition warnings during builds.
