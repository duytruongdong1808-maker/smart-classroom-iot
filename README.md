# Smart Classroom IoT

HCMUT HK261 Internet of Things project. Two OhStem Yolo UNO (ESP32-S3) boards monitor a classroom and control a fan and light. UNO #1 sends sensor readings to UNO #2 over ESP-NOW. UNO #2 sends telemetry to a PC gateway, which exchanges data and commands with CoreIoT. A local SQLite database also supports the Event Log dashboard.

The report documents observations from the physical boards and the deployed CoreIoT system, including the OTA demonstration. Local simulator results are separate from hardware observations. The submitted notification demo uses **CoreIoT Web notifications**, not Gmail. The repository JSON files are setup examples; verify entity aliases, widgets and rule nodes against the deployed tenant after import.

```mermaid
flowchart LR
    U1["UNO #1: sensors"] -->|ESP-NOW| U2["UNO #2: control"]
    U2 <-->|HTTP JSON| GW["PC gateway :8000"]
    GW <-->|MQTT| CI["CoreIoT"]
    GW --> DB[(SQLite)]
    DB --> ST["Streamlit Event Log :8501"]
```

## Submitted scope and assignment

| Member | Assigned task IDs | Share |
|---|---|---:|
| Trương Đông Duy | T11, T12, T13, T14, N06 | 50% |
| Trần Chí Ân | T04, T06, T07, T08, T10 | 50% |

**Not claimed:** T05, T09 and T15. T05 and T09 code remains in the repository as development tooling; the included TinyML training workflow uses synthetic data.

## Requirements and configuration

- Python 3.12, PlatformIO (`pio`), and two Yolo UNO boards for the hardware workflow. The simulator runs without boards.
- Run the following from the repository root. See [wiring and pin assignments](docs/hardware.md).
- Keep `.env`, Wi-Fi credentials, device tokens and firmware secrets local. Leave the optional SMTP variables unset for the submitted demo.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r gateway/requirements.txt -r dashboard/requirements.txt -r ai/requirements.txt pytest pytest-asyncio
Copy-Item .env.example .env
```

In `.env`, set `COREIOT_HOST`, `COREIOT_MQTT_PORT`, `COREIOT_DEVICE_TOKEN`, and `UNO_CONTROL_URL` for your setup. Configure UNO #2's local Wi-Fi settings and gateway URL using the [control firmware guide](firmware/uno-control/README.md). The gateway URL on the board must use the PC's reachable LAN address, not `localhost`. Set UNO #1's `CONTROL_MAC` to the MAC reported by UNO #2 and follow the [sensor firmware guide](firmware/uno-sensor/README.md).

## Build, flash and run

1. **Flash UNO #2 first.** Run `pio run -d firmware/uno-control -e dev -t upload`. Read its MAC address in the Serial Monitor at 115200 baud.
2. **Set `CONTROL_MAC`, then flash UNO #1.** Run `pio run -d firmware/uno-sensor -e dev -t upload`. Start the gateway, then power UNO #2 before UNO #1 so the receiver is ready.
3. **Start the gateway.** Run `.venv\Scripts\python -m gateway.app` and open [http://localhost:8000](http://localhost:8000). Check [the health endpoint](http://localhost:8000/api/health), confirm new readings arrive, then check that a manual command receives an acknowledgement and that the reported state agrees with the physical output.
4. **Configure CoreIoT (T11–T13).** Follow the [CoreIoT setup notes](coreiot/README.md) to import or recreate the dashboard and rule chain. Bind the dashboard alias to the correct gateway device and preserve the telemetry-saving path. For the submitted T13 workflow, enable the tenant's Web notification rule and verify that the `High Temperature` alarm is raised at 32 °C or above and cleared at 30 °C or below.
5. **Start the Event Log (N06).** Leave the gateway running. In separate terminals, run the detector and Streamlit:

```powershell
.venv\Scripts\python dashboard/event-detector/detector.py
.venv\Scripts\python -m streamlit run dashboard/streamlit/app.py --server.port 8501
```

Open [http://localhost:8501](http://localhost:8501) to inspect recorded events.

## CoreIoT firmware update (T14)

The submitted demo uses the CoreIoT OTA workflow. The `-e ota` target in the control firmware guide uses `espota` on the local network; it is a separate update path.

1. Confirm the installed version on the OTA-enabled UNO #2 and record its baseline. Build the matching versioned `firmware.bin` on the PC. Use the profile for the CoreIoT-enabled firmware installed on that device; do not substitute the LAN `espota` upload target for this workflow.
2. Upload the binary as a firmware package in CoreIoT, then assign the package to the intended UNO #2 OTA device only.
3. Confirm that the device downloads the package, reboots and reports the target version. Use both the CoreIoT update state and Serial Monitor at 115200 baud. The report shows the transition from 1.0.0 to 1.0.1; its independent serial run is documented separately.

## Local simulation and tests

Start the gateway, then run the simulator in a separate terminal. Use its output for local software checks only; it does not establish physical ESP-NOW, CoreIoT latency or hardware OTA performance.

```powershell
.venv\Scripts\python tools/uno_simulator.py
.venv\Scripts\python -m pytest tests -q
```

## Repository guide

| Path | Contents |
|---|---|
| `firmware/` | UNO sensor and control firmware |
| `gateway/` | PC gateway, local web UI and CoreIoT bridge |
| `coreiot/` | Dashboard and rule-chain configuration examples |
| `dashboard/` | Event detector and Streamlit views |
| `ai/` | TinyML and anomaly-detection tooling |
| `tests/`, `docs/`, `evidence/` | Automated checks, project documentation and supporting material |

[Architecture](docs/architecture.md) · [API contract](docs/api-contract.md) · [Verification plan](docs/verification-plan.md) · [Contributing](docs/contributing.md) · [AI tool use](docs/ai-usage.md)
