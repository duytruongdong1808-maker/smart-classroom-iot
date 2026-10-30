# Topic 10 — Low-power design (Thiết kế tiêu thụ năng lượng thấp)

Status: research and calculation tools complete; the three firmware strategies and all electrical results remain **to be verified** on hardware. The current sensor firmware in this worktree is under development, so the build instructions below describe the intended interface, not a verified implementation. No measured values are claimed here.

## Background (Bối cảnh)

A node spends energy in CPU computation and sensor conversion, radio transmission and reception (large short peaks), and continuously in sensor standby, regulator quiescent current, LEDs, pull resistors and any USB-to-UART bridge. The Yolo UNO documentation identifies native USB; do not assume it has a separate bridge without inspecting the board. Current through debug or measurement connections can also bypass the intended battery path. Energy is `E = integral P(t) dt`, with `P = V I`. At a constant measurement voltage, two-state average current is `I_avg = (I_active t_active + I_sleep t_sleep) / (t_active + t_sleep)`. With a changing battery voltage or converter efficiency, integrate battery-side power/current instead of directly mixing currents from different rails.

## Q1 — Modes (Các chế độ)

Names differ across vendors: “idle” generally stops the CPU clock while keeping much of the system running; “sleep” retains more state than “deep sleep”; “hibernate” usually keeps only a small retention/wakeup domain. ESP32-S3 officially names **Active, Modem-sleep, Light-sleep and Deep-sleep**; hibernation below is a configuration analogy, not an additional named ESP32-S3 mode. Current values are chip-level typical figures at the datasheet conditions, not board measurements [1, 2]. Wake timings are rough design-order estimates, not guaranteed specifications; measure time to usable application and radio separately.

| General category / ESP32-S3 mapping | Powered and retained; wake | Typical chip current; indicative wake latency |
|---|---|---|
| Active with radio | CPU, normal RAM and enabled peripherals operate; RTC/ULP configurable. Interrupts do not require sleep exit. | Wi-Fi TX peak 283–340 mA for listed conditions, RX 88–91 mA; essentially immediate interrupt response. |
| Idle / Modem-sleep | Wi-Fi clock-gated between radio activity; CPU can run or idle, RAM and peripheral state retained; RTC/ULP configurable. Interrupts or scheduled radio work resume activity. | At 80 MHz dual-core WAITI, 22.0–36.1 mA depending on peripheral clocks; CPU interrupt response typically µs scale, radio availability varies. |
| Sleep / Light-sleep | CPU clock-gated, normal RAM and digital peripheral state retained; RTC/ULP available depending on configuration; radio powered down in explicit sleep. Timer, GPIO and other supported sources resume execution. | 240 µA with VDD_SPI and Wi-Fi off and GPIO high impedance; typically sub-ms to several ms, configuration dependent. |
| Deep sleep / Deep-sleep | CPU, most RAM and APB-clocked digital peripherals off. RTC controller and selected RTC FAST/SLOW memory, RTC peripherals and ULP can remain on; retained RTC data survives wake, ordinary program state does not. Timer, ext0/ext1, ULP and other supported sources depend on configuration. Wake restarts application. | 8 µA with RTC memory and peripherals on; ULP running 170 µA FSM or 190 µA RISC-V; wake to application often tens to hundreds of ms, measure. |
| Hibernate-like / Deep-sleep with RTC peripherals off | CPU, ordinary RAM, digital and RTC peripherals off; retained RTC memory and timer/controller can remain powered; ULP not running in the 7 µA configuration. Restricted wake sources depend on power domains; ext0 requires RTC peripherals, so this configuration cannot be assumed for ext0. Wake is a restart. | 7 µA with RTC memory on and RTC peripherals off; application/radio readiness typically tens to hundreds of ms or longer. |

Values are not additive and vary with flash/PSRAM, enabled wake sources, temperature and board circuitry. The light-sleep 240 µA condition is not necessarily attainable with this board and its configured wake sources. Explicit light/deep sleep powers down the wireless peripherals; maintaining a Wi-Fi connection requires the supported modem-sleep/automatic light-sleep mechanism [2].

For comparison, ARM Cortex-M STM32L4 Sleep stops the core while peripherals can wake it; Stop retains SRAM and peripheral state with high-speed clocks stopped; Standby usually loses SRAM except optional SRAM2 retention; Shutdown turns off more circuitry and restarts on supported wake events. RTC and wake-pin choices differ across variants. ST quotes approximately 1 µs for some Stop configurations and 5–8 µs for Stop 2, not universal application-ready times [4].

## Q2 — Latency and energy (Độ trễ và năng lượng)

Deeper sleep saves more during the idle interval, but powering domains down loses state and waking may require boot, clock and peripheral initialization, radio startup, channel discovery and, for Wi-Fi STA, association and DHCP. Define `E_transition` as the **additional** energy of deep entry and wake compared with the shallow alternative, at the same measurement boundary. Deep sleep wins when idle time exceeds `T_be = E_transition / (P_shallow - P_deep)`; transition durations and energy must be included consistently, and a nonpositive power difference gives no such break-even.

Illustration only: at 3.3 V, compare chip light sleep 240 µA and deep sleep 8 µA, assuming an extra 10 mJ per deep-sleep transition. `P_light - P_deep = 3.3 × (240 − 8) µA = 0.7656 mW`; thus `T_be ≈ 13.1 s`. The 10 mJ is an assumption, not an ESP32-S3 specification. External loads common to both modes cancel only if unchanged; extra boot, sensing and radio energy alter the threshold.

ESP-NOW can send without STA association or DHCP, so a cached correct channel and quick radio initialization can make deep sleep worthwhile sooner than reconnecting to a Wi-Fi AP. Channel scanning, retries, peer setup and the 30 ms configuration receive window still cost energy. Timer wake handles periodic reporting; PIR GPIO wake handles latency-sensitive motion without rapid polling. GPIO6 (D3) is RTC-capable and specified for ext0; ext0 is level-sensitive, so a PIR held active can cause repeated wakeups unless the design handles it. Real sensor warm-up and event duration must be measured.

## Q3 — Duty cycling and lifetime (Chu kỳ hoạt động)

For a fixed start-to-start interval `T`, `t_sleep = T - t_active`; `I_avg = (I_active t_active + I_sleep t_sleep)/T`. Approximate lifetime in hours is `C_eff(mAh)/I_avg(mA)`, where `C_eff = rated capacity × usable fraction`. This ignores non-linear discharge, self-discharge and time-varying current unless incorporated in the derating. Temperature, cell cutoff, regulator efficiency, quiescent current, peak-current voltage sag and aging matter. Compare at the battery input, and account for the converter's losses and quiescent draw there.

Illustrative inputs, **not measurements**: 0.2 s at 80 mA battery-side active average (including radio and sensors), 1.0 mA total battery-side sleep floor (board, regulator and sensors), 80% usable capacity. Two 2500 mAh AA cells in series remain 2500 mAh at pack voltage, not 5000 mAh; one 2600 mAh 18650 is also assumed. These simplified examples assume the same input currents for both packs, which requires separately suitable conversion and is not a physical equivalence of their energy. Check chemistry, voltage range, input limits, peak supply and protection before wiring either pack.

| Start-to-start interval | Average current | 2×AA, 2500 mAh | 18650, 2600 mAh |
|---:|---:|---:|---:|
| 1 s | 16.800 mA | 5.0 days | 5.2 days |
| 10 s | 2.580 mA | 32.3 days | 33.6 days |
| 60 s | 1.263 mA | 66.0 days | 68.6 days |
| 300 s | 1.053 mA | 79.2 days | 82.3 days |

As the interval grows, current approaches the assumed 1 mA floor, limiting even the AA example to about 83 days before other losses. Multi-year products therefore often use bare modules, carefully selected LDOs with about 1 µA quiescent current, load switches for sensors and interrupt-driven wake. This is a design direction, not a guarantee: PIR and regulator loads may dominate. Adaptive intervals can lengthen when the room is stable and shorten on events; batching samples amortizes radio startup but costs RAM, introduces delay, and loses buffered data on power loss unless retained. LoRaWAN sensors commonly send infrequently with regional airtime limits; Zigbee sleepy end devices schedule polling; BLE sensors use infrequent advertising or connection events. Actual policies, network availability and regulatory limits govern each system [5].

## Design techniques (Kỹ thuật thiết kế)

**Hardware:** power-gate non-retained sensors with a load switch, allow startup/settling and avoid parasitic back-power through signal pins; select an LDO for low Iq at light load or a buck for efficiency across the actual input/load range; disable unnecessary indicator LEDs and USB bridge loads where hardware permits; size I²C pull-ups for rise time versus static current, and avoid floating inputs; verify sensor power/control pins and PIR quiescent draw; design brown-out thresholds, supply decoupling and safe reset around RF peaks. Do not remove components without a board schematic and a safe modification plan.

**Software:** select a sleep depth based on break-even and latency, scale CPU frequency or use DFS when it reduces total energy, stop the radio and unused peripherals, retain only needed RTC state, wake on interrupts rather than polling, and batch work/transmissions. Lower frequency can extend awake time; measure integrated energy rather than assuming it always saves power.

## Experiment (Thí nghiệm)

Intended UNO #1 builds: `LP_STRATEGY=1` always-on baseline; `2` light sleep between samples with timer/PIR GPIO wake and the radio stopped during sleep; `3` deep-sleep duty cycling with RTC timer and ext0 PIR on GPIO6 (D3), `RTC_DATA_ATTR` retention, 80 MHz while awake, ESP-NOW transmission then sleep. The intended default `LP_INTERVAL_MS` is 60000. Firmware is being implemented separately; verify its actual flags, timing and wake behavior before measurements. `awake_ms` in telemetry is the **previous** cycle per contract. After each wake the `[power]` line reports the completed previous cycle: `awake_ms` is awake time before sleep, `sleep_ms` is elapsed RTC time across sleep, `requested_ms` is its requested wait, and `idle_ms` is the strategy 1 delay (zero for sleeping strategies). `wake` describes the current wake and `wake_count` counts deep-sleep wakes since cold boot; cold boot has zero durations. Deep-sleep elapsed time includes boot up to the wake log. A high PIR limits the requested timer-only wait to 5000 ms while telemetry retains the configured interval. Configuration reception is limited to 30 ms after send.

From the repository root in PowerShell, assuming the intended firmware has landed (explicit flags preserve the common include and low-power define):

```powershell
$pio = 'C:\Users\NITRO\.platformio\penv\Scripts\pio.exe'
$env:PLATFORMIO_BUILD_FLAGS = '-I../common -DLOW_POWER=1 -DLP_STRATEGY=1'
& $pio run -d firmware/uno-sensor -e lowpower
& $pio run -d firmware/uno-sensor -e lowpower -t upload
$env:PLATFORMIO_BUILD_FLAGS = '-I../common -DLOW_POWER=1 -DLP_STRATEGY=2'
& $pio run -d firmware/uno-sensor -e lowpower
& $pio run -d firmware/uno-sensor -e lowpower -t upload
$env:PLATFORMIO_BUILD_FLAGS = '-I../common -DLOW_POWER=1 -DLP_STRATEGY=3'
& $pio run -d firmware/uno-sensor -e lowpower
& $pio run -d firmware/uno-sensor -e lowpower -t upload
Remove-Item Env:PLATFORMIO_BUILD_FLAGS
```

Add `-DLP_INTERVAL_MS=60000` to the chosen flags to override explicitly; select the correct upload port if needed. Capture serial at 115200 baud. UNO #2 treats sensor data as stale only after max(10 s, 2.5 x the reported sampling interval) (contract section 0), so a 60 s low-power sensor keeps AUTO control working between reports.

Measure at the battery input using a suitable high-side INA219/INA226 setup or a wide-dynamic-range instrument such as a uCurrent or Nordic Power Profiler Kit. Ordinary USB meters are too coarse for µA sleep and short RF peaks. Choose shunt and sampling bandwidth to resolve both µA and hundreds-of-mA peaks without excessive burden voltage; integrate the waveform over multiple full cycles, account for calibration, and avoid parallel USB power paths. INA219/INA226 resolution depends on shunt and configuration and may be insufficient for µA and peaks simultaneously. Measure active and sleep durations, wake causes and battery voltage. The Yolo UNO board's regulator, LEDs and attached sensors may impose a floor far above the chip datasheet; characterize the actual board, including whether any USB bridge exists. Report battery-line **board** current and the conditional **chip datasheet** figures separately. Repeat across cycles and include PIR-triggered events and actual interval distributions.

**Results to be measured; no values entered.**

| Strategy | Interval | Mean awake_ms | I_active | I_sleep | I_avg | Estimated life |
|---|---|---|---|---|---|---|
| 1 | — | — | — | — | — | — |
| 2 | — | — | — | — | — | — |
| 3 | — | — | — | — | — | — |

## Tools and verification (Công cụ và kiểm thử)

Python 3, standard library only for calculations; `--plot` requires optional matplotlib. From the repository root:

```powershell
$python = 'D:\HCMUT\HK261\IOT\smart-classroom-iot\.venv\Scripts\python.exe'
& $python research/topic10-low-power/scripts/battery_life.py
& $python research/topic10-low-power/scripts/battery_life.py --capacity-mah 2600 --plot "$env:TEMP\life.png"
& $python research/topic10-low-power/scripts/parse_power_log.py "$env:TEMP\power.log" --i-active-ma 80 --i-sleep-ua 1000
& $python -m pytest research/topic10-low-power/scripts -q --basetemp "$env:TEMP\pt-t10"
```

Use `--help` for units and options. The parser ignores nonmatching lines, uses nearest-rank p95, and computes duty using awake plus idle time as active and actual sleep as sleep. Legacy records without the new fields remain supported; for strategy 1 their logged sleep is treated as idle. It estimates life only when both currents are supplied. Older logs for sleeping strategies record requested rather than actual sleep, including after early PIR wake. Serial output overhead, missing records, reset/wake effects and omitted transitions can bias the estimate: validate against a measured waveform. No board, battery, sleep current, wake timing or end-to-end firmware behavior has been verified here.

## References (Tài liệu tham khảo)

1. Espressif, [ESP32-S3 Series Datasheet](https://documentation.espressif.com/esp32_s3_datasheet_en.pdf), v2.2, §5.6, Tables 5-7, 5-9, 5-10.
2. Espressif, [ESP-IDF Programming Guide: Sleep Modes, ESP32-S3](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/api-reference/system/sleep_modes.html).
3. Espressif, [ESP32-S3 Technical Reference Manual](https://documentation.espressif.com/esp32-s3_technical_reference_manual_en.pdf), system and low-power/RTC chapters.
4. STMicroelectronics, [AN4621: STM32L4 and STM32L4+ ultra-low-power features overview](https://www.st.com/resource/en/application_note/an4621-stm32l4-and-stm32l4-ultralowpower-features-overview-stmicroelectronics.pdf), §2.1.
5. Texas Instruments, [AN092: Measuring Bluetooth Low Energy Power Consumption](https://www.ti.com/lit/pdf/swra347a), current measurement and battery-life calculation. Protocol duty-cycle choices are examples, not fixed guarantees.
