# PC gateway

FastAPI gateway for UNO #2 (T08), CoreIOT RPC (T12), notifications (T13), and optional local ThingsBoard forwarding (N07). SQLite is the shared store; UNO #2 remains the authority for device state. The separately owned `gateway/ui/` is mounted at `/` only when it contains `index.html`. API documentation is also available at `/docs`.

## Run

From the repository root, with the shared Python 3.12 environment:

```powershell
D:\HCMUT\HK261\IOT\smart-classroom-iot\.venv\Scripts\python.exe -m pip install -r gateway/requirements.txt
D:\HCMUT\HK261\IOT\smart-classroom-iot\.venv\Scripts\python.exe -m gateway.app
# Alternative (default uvicorn host is 127.0.0.1):
D:\HCMUT\HK261\IOT\smart-classroom-iot\.venv\Scripts\python.exe -m uvicorn gateway.app.main:app --port 8000
```

The module entry point uses `GATEWAY_HOST` (default `0.0.0.0`) and `GATEWAY_PORT` (8000). Copy the root `.env.example` to `.env` and supply real values locally; never commit credentials. Relative `SQLITE_PATH` is resolved against the repository root (default `./data/classroom.db`). The gateway creates its own four tables and indexes, enables WAL and sets a 5-second busy timeout on each connection.

## Simulator

```powershell
D:\HCMUT\HK261\IOT\smart-classroom-iot\.venv\Scripts\python.exe tools/uno_simulator.py --gateway http://127.0.0.1:8000 --speed 1.0 --duration 20 --ack-drop-rate 0.0
```

`--duration 0` runs forever; `--speed` scales simulated time, and `--ack-drop-rate` (0..1) tests redelivery and timeout. The simulator generates sensor samples and control state, applies AUTO/MANUAL rules, and remembers 16 ACKs. Sensor data becomes stale after the larger of 10 seconds and 2.5 times its sampling interval. It is a demo, not firmware or a hardware test.

## API

- `POST /api/telemetry`, `GET /api/telemetry?limit=60`: ingest and retrieve sensor samples; older sequences are dropped unless uptime decreased. `GET /api/health` exposes the process-local `duplicates_dropped` counter.
- `POST /api/state`, `GET /api/devices/latest`: report the control state, poll commands, and retrieve the latest state and online status.
- `POST /api/commands`, `GET /api/commands?limit=50`, `GET /api/commands/{id}`, `POST /api/ack`: queue, inspect, and acknowledge commands. Each state report delivers at most eight eligible commands, oldest first. Delivery is retried after 1.5 seconds, up to three times; timeout is five seconds after issue. A late ACK replaces timeout.
- `GET /api/alerts?limit=20`, `GET /api/health`: inspect notifications and gateway health. Telemetry limits are capped at 1000; command and alert limits are also capped at 1000.

For sampling changes, the UI reports the control ACK as sent and waits for a later sensor telemetry sample to confirm the requested interval.

See `docs/api-contract.md` for exact payloads, accepted commands, and the state machine.

## Configuration

- `COREIOT_HOST`, `COREIOT_MQTT_PORT` (1883), `COREIOT_DEVICE_TOKEN`: CoreIOT MQTT username token. Disabled with missing or placeholder host/token; permitted RPC methods are `set_mode`, `set_temperature_threshold`, and `set_automation_policy`.
- `TB_LOCAL_HOST`, `TB_LOCAL_PORT` (1884), `TB_LOCAL_TOKEN`: optional local ThingsBoard telemetry and attribute forwarding. These names are not yet in the lead-owned `.env.example`.
- `ALERT_TEMP_C` (32): high-temperature trigger. Re-arms at 30 C and has a 10-minute cooldown. An offline alert is generated once after 30 seconds without a state report.
- `ALERT_EMAIL_SMTP_HOST`, `ALERT_EMAIL_SMTP_PORT` (587), `ALERT_EMAIL_USER`, `ALERT_EMAIL_PASSWORD`, `ALERT_EMAIL_TO`: Gmail SMTP with STARTTLS (`smtp.gmail.com:587`). With email unconfigured, alerts are logged. One alert row is recorded per delivery attempt.

For Gmail, enable Google 2-Step Verification and create an App Password at https://myaccount.google.com/apppasswords (if allowed by your account policy). Set `ALERT_EMAIL_USER` to the sender Gmail address, `ALERT_EMAIL_PASSWORD` to that App Password (not your Google sign-in password), and `ALERT_EMAIL_TO` to the recipient address. Keep credentials in the local `.env` and restart the gateway after changes. Gmail delivery requires Internet access; enable Gmail notifications on the receiving phone to see alerts promptly. See [Google's App Password instructions](https://support.google.com/accounts/answer/185833).

Both MQTT host settings accept a bare hostname, `host:port`, or a URL such as `https://app.coreiot.io/`. Schemes and paths are stripped; they do not enable TLS. The explicit port setting wins, including its default above. If it is set to an empty string, an embedded port is used, falling back to 1883.

Telemetry and state reports use ThingsBoard's `{"ts": <epoch milliseconds>, "values": {...}}` payload. Sensor timestamps come from `gateway_received_at`; state reports use the current UTC time. Attributes and RPC responses retain their existing payloads.

MQTT publishing is asynchronous and best effort, with reconnect backoff. Each configured bridge buffers its latest 1000 telemetry messages during an outage, drops the oldest on overflow, and flushes in order on reconnect. Attributes resend their latest value on reconnect; RPC responses are not buffered. Buffers, pending RPC-to-command correlations, alert hysteresis/cooldown and duplicate counts live in memory and reset on gateway restart. Telemetry sequence tracking itself is persisted in SQLite.

## Tests and status

```powershell
D:\HCMUT\HK261\IOT\smart-classroom-iot\.venv\Scripts\python.exe -m pytest tests/gateway -q
```

Tests use temporary databases inside `tests/gateway`, FastAPI TestClient, an in-process amqtt broker and fake MQTT client, and a live uvicorn/simulator smoke test. The gateway and simulator have been exercised locally; real UNO hardware, CoreIOT, ThingsBoard, and Gmail SMTP delivery have not been verified.
