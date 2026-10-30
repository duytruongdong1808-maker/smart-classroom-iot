# UNO #1 sensor firmware

Reads DHT20, light and PIR, transmits contract telemetry to UNO #2 via ESP-NOW, accepts sampling interval updates, and optionally runs TinyML. The supplied exported model is a full-integer int8 classifier trained on synthetic data; it reports IDLE, ACTIVE, or UNCERTAIN after a full valid-enough window. `src/sensors.cpp` reads sensors; `tinyml.cpp` retains the feature window and runs inference; `espnow_tx.cpp` handles radio and configuration; `power.cpp` implements the sleep strategies; `collect.cpp` prints collection CSV; `main.cpp` coordinates sampling. `scripts/tinyml_lib_guard.py` skips the interpreter library only when the model is unavailable.

## Build and run

Install PlatformIO, then build and upload with `pio run -d firmware/uno-sensor -e dev -t upload` (replace `dev` with `lowpower` or `collect`). Monitor at 115200 baud using `pio device monitor -d firmware/uno-sensor -b 115200`. Run builds with `pio run -d firmware/uno-sensor -e dev`, `-e lowpower`, and `-e collect`. For the interpreter compile/link check in PowerShell, set `$env:PLATFORMIO_BUILD_FLAGS='-I../common -DTINYML_FORCE_COMPILE=1'`, run the dev build, then `Remove-Item Env:PLATFORMIO_BUILD_FLAGS`. The shipped model enables the interpreter without this flag; the flag is useful when compiling against an unavailable-model placeholder. For strategy comparisons, set the variable to `-I../common -DLOW_POWER=1 -DLP_STRATEGY=1` or `=2`, build `-e lowpower`, and remove the variable afterward. The `collect` environment emits a CSV header then `csv,<uptime_ms>,<temperature>,<humidity>,<light_raw>,<pir>`; invalid readings are empty. Other diagnostic lines are interleaved.

Copy `include/secrets.example.h` to the ignored `include/secrets.h` and set `WIFI_SSID`, `CONTROL_MAC` and optionally `ESPNOW_CHANNEL`. The node scans for the SSID when channel is zero; use the AP's configured channel or the control node's Wi-Fi status to find it. Obtain the control node's station MAC from its serial output or a sketch printing `WiFi.macAddress()`. An all-zero MAC sends broadcast. Channel recovery after five failed deliveries requires a unicast `CONTROL_MAC`: broadcast has no delivery acknowledgement. With a configured MAC, configuration is accepted only from that sender; in broadcast mode only newer `config_seq` values are accepted, with the last sequence retained in RTC memory. Do not commit credentials.

## Low power

`lowpower` sets `LOW_POWER=1`; `LP_STRATEGY` defaults to 3 and can be overridden with a build flag. `LP_INTERVAL_MS` defaults to 60000 and must be within 1000Ã¢â‚¬â€œ600000 ms. Received valid configuration overrides the default and survives deep sleep in RTC memory; dev/collect persist it in NVS. The deep-sleep interval is time asleep, so sample-to-sample time includes the awake period.

| LP_STRATEGY | Behavior |
| --- | --- |
| 1 | Always on; delay between samples |
| 2 | Light sleep, timer and PIR GPIO wake, radio stopped and restored after wake |
| 3 | Deep sleep, timer and PIR ext0 wake, radio and I2C shut down |

Logs include `[espnow] channel=... ready=...`, `[espnow] send=ok|failed|error`, `[config] interval_ms=...`, `[tinyml] label=... conf=... t=...us arena=...B`, and `[power] strategy=... wake=timer|pir|cold awake_ms=... sleep_ms=... wake_count=... requested_ms=... idle_ms=...`. Each power line is emitted after wake: awake, actual sleep, requested wait and idle describe the completed previous cycle, while wake describes the current wake and wake_count counts deep-sleep wakes since cold boot. Cold boot reports zero durations. Deep-sleep elapsed time includes boot up to the wake log. Strategy 1 reports its delay as idle, with zero sleep. If PIR is high before sleep, strategies 2 and 3 request at most 5000 ms with timer wake only; `requested_ms` shows this shorter wait and telemetry still reports the configured sampling interval. `BATTERY_ADC_PIN` optionally enables an eight-read millivolt measurement multiplied by two for a 2:1 divider; for example use A1 / GPIO2 with equal resistors, ensuring the divided voltage stays within the ADC input range. Without it battery is unknown.

## Wiring and validation

DHT20: Grove A3/A6 port, SDA A6 GPIO13 / SCL A3 GPIO4; light: A0 GPIO1; PIR: Grove D3/D4 port, D3 GPIO6; status LED: GPIO48. Use common ground and the modules' specified supply voltage. The optional battery divider is separate from the sensor inputs.

The dev, lowpower, and collect builds and low-power strategies 1 and 2 have built with the exported model. The model has been exercised using TensorFlow Lite on the host. Real sensor readings, ESP-NOW delivery and configuration timing, PIR wake behavior, energy consumption, ADC calibration, and on-device inference remain unverified. Measure inference time and arena usage from the `[tinyml]` log on hardware; the 16 KiB arena allocation has not yet been confirmed on the board.
