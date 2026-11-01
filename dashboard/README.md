# Dashboard and event detector (N06)

The rule worker reads gateway `telemetry` and `device_state` and writes only `events` and `detector_state`. It does not consume or modify anomaly scores. The UNO control node remains the authority for outputs. Status: synthetic replay and query tests pass; no real board or live gateway verification has been performed.

## Run and test

From the repository root, using the shared Python 3.12 environment:

```powershell
$python = 'D:\HCMUT\HK261\IOT\smart-classroom-iot\.venv\Scripts\python.exe'
& $python dashboard/event-detector/detector.py --once --db ./data/classroom.db
& $python dashboard/event-detector/seed_demo_db.py --db ./data/demo.db
& $python -m pytest tests/dashboard -q
```

Run the continuous detector separately; it runs until Ctrl+C:

```powershell
& $python dashboard/event-detector/detector.py
```

Use a new, empty path for the demo: it refuses to seed existing gateway rows. It creates gateway tables and approximately six hours of synthetic data, then prints event counts. `--db` overrides `SQLITE_PATH`, which is read from the process environment, then the repo-root `.env`, then `./data/classroom.db`. Relative paths are relative to the repo root. Worker polling defaults to 5 s; configure `--interval` or `DETECTOR_INTERVAL`. Rules have CLI flags and process environment equivalents: `--high` / `DETECTOR_HIGH` (30 C), `--low` / `DETECTOR_LOW` (28 C), `--critical` / `DETECTOR_CRITICAL` (35 C), `--offline` / `DETECTOR_OFFLINE` (30 s), `--fan` / `DETECTOR_FAN` (1800 s), and `--dark` / `DETECTOR_DARK` (60 s). CLI wins. Durations open after exceeding the threshold, using the start plus threshold as event start; closes use the triggering row time. Temperature `value` is the peak; duration events use the observed triggering duration, offline uses observed silence, and dark occupancy uses 1. Details is JSON text.

The worker saves ID cursors and rule state atomically with event updates and reloads open events. It detects historical offline gaps between consecutive rows and uses wall clock for current silence, only after a node has reported at least once. Other duration rules advance only on incoming rows. Rows are merged by timestamps within each poll; gateway IDs and timestamps should be chronological across polls. Late backfilled rows with earlier timestamps are not reordered against already processed batches. Occupancy uses the latest telemetry across sensors and is paired with each control node; this project defines one sensor and one control node. Occupancy expires after the larger of 10 s and 2.5 times its sampling interval. Sensor offline thresholds also account for 2.5 times the latest interval. Avoid resetting gateway IDs or deleting the bookkeeping table without rebuilding the detector's event history.

## Query API

Add `dashboard/event-detector` to Python's import path, then `import queries`. All helpers return pandas DataFrames and open SQLite with `mode=ro`; missing database or table returns an empty frame with the listed columns. They never create a database. Timestamps are timezone-aware UTC pandas datetimes (including empty frames). Results are newest first except `nodes` and statistics. Filter bounds are inclusive on `start_ts`, `gateway_received_at` or `reported_at` respectively; events are filtered by their start, not by overlap. String filters accept a single value or an iterable; an empty iterable returns no rows.

- `events(db_path=None, start_ts=None, end_ts=None, node_ids=None, types=None, severities=None, statuses=None)` returns `id, type, severity, start_ts, end_ts, value, status, node_id, details`.
- `event_stats(db_path=None, start_ts=None, end_ts=None, node_ids=None, types=None, severities=None, statuses=None)` returns `type, count, mean_duration_seconds, open_count`. Duration is the mean of closed events only; it is NaN when no closed durations exist.
- `telemetry(db_path=None, start_ts=None, end_ts=None, node_id=None, limit=5000)` returns `id, node_id, sequence, sample_uptime_ms, temperature, humidity, light_raw, pir, tinyml_prediction, tinyml_confidence, sampling_interval_ms, low_power, battery_mv, wake_count, awake_ms, gateway_received_at`.
- `device_state(db_path=None, start_ts=None, end_ts=None, limit=5000)` returns `id, node_id, fw_version, mode, light, fan, fan_on_c, fan_off_c, light_off_timeout_s, last_command_id, data_age_ms, sensor_stale, espnow_rx, espnow_lost, ip, rssi, uptime_ms, reported_at`.
- `nodes(db_path=None)` returns `node_id` from the union of the available tables, sorted and deduplicated.

## Streamlit UI

From the repository root, run `streamlit run dashboard/streamlit/app.py --server.port 8501`. Set `SQLITE_PATH` to select a database, or change it in Filters. Use the Streamlit menu → Settings → Light, Dark, or System to switch themes.
