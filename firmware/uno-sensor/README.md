# UNO #1 sensor firmware

Reads DHT20, light and PIR, sends telemetry to UNO #2 over ESP-NOW, accepts sampling interval updates and runs TinyML. `sensors.cpp` reads sensors, `tinyml.cpp` handles the feature window and inference, `espnow_tx.cpp` handles radio/configuration, `collect.cpp` emits collection CSV, and `main.cpp` coordinates sampling.

## Build and run

```powershell
pio run -d firmware/uno-sensor -e dev -t upload
pio device monitor -d firmware/uno-sensor -b 115200
pio run -d firmware/uno-sensor -e collect
```

`dev` samples continuously with a configurable delay (default 2000 ms). `collect` also emits `csv,<uptime_ms>,<temperature>,<humidity>,<light_raw>,<pir>`; invalid readings are empty. Diagnostic logs are interleaved. Configuration is persisted in NVS. The radio stays available between samples.

Copy `include/secrets.example.h` to ignored `include/secrets.h` and configure `WIFI_SSID`, `CONTROL_MAC` and optionally `ESPNOW_CHANNEL`. Channel zero scans for the SSID. An all-zero MAC uses broadcast. Channel recovery after five failed deliveries requires unicast. With a configured MAC, configuration is accepted only from that sender; broadcast mode accepts newer `config_seq` values during the current boot. Do not commit credentials.

Both boards must use protocol v2; upload the matching UNO #2 firmware when updating from v1. See [API contract](../../docs/api-contract.md).

## TinyML and validation

The supplied int8 model was trained on synthetic data and reports IDLE, ACTIVE or UNCERTAIN after a valid-enough window. `scripts/tinyml_lib_guard.py` skips the interpreter only when the model is unavailable. To force a compile check with a placeholder, set `$env:PLATFORMIO_BUILD_FLAGS='-I../common -DTINYML_FORCE_COMPILE=1'`, build dev, then remove that environment variable.

DHT20: Grove A3/A6, SDA GPIO13 / SCL GPIO4. Light: A0 GPIO1. PIR: D3 GPIO6. Status LED: GPIO48. See [wiring](../../docs/hardware.md). Sensor readings, radio delivery, configuration timing and inference must be verified on hardware; measure inference time and arena usage from the `[tinyml]` log.
