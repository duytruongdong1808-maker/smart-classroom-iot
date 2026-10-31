# CoreIOT cloud artifacts (T11/T12/T13)

The rule chain raises a `High Temperature` warning on telemetry at or above 32 C and clears it at or below 30 C. The dashboard describes time-series, latest telemetry, state and policy control widgets. The chain issues no RPC. Dashboard controls are restricted to `set_mode`, `set_temperature_threshold`, and `set_automation_policy`; UNO #2 remains the final state authority. These JSON exports are hand-written against the ThingsBoard 3.x export schema. They have **not** been imported into CoreIOT or tested with real hardware. Widget aliases, RPC settings and node configuration may need adjustment to match the deployed CoreIOT version before use.

## Import and connect

1. Sign into the CoreIOT tenant, create a device profile for the classroom, and create one device with that profile. Keep the standard telemetry processing root rule chain; configure this profile's default rule chain or add a rule-chain node from the root's telemetry path to the imported chain. Ensure the normal save-timeseries path stays connected.
2. In Rule chains, use Import rule chain and select `rulechains/smart_classroom_rulechain.json`. Inspect all nodes and True/False links; test temperatures 32, 31, and 30 C and confirm create, retained alarm, and clear respectively. Do not make this chain root unless you also preserve standard telemetry processing. The filters select TBEL and keep equivalent JavaScript, for deployments where JS executors are enabled. Only numeric `temperature` telemetry matches; missing values and strings are ignored. ThingsBoard unwraps the gateway's timestamped `{"ts": ..., "values": {...}}` telemetry before the rule engine, so the filters read `msg.temperature`.
3. In Dashboards, import `dashboards/smart_classroom_dashboard.json`. Edit the `Classroom device` entity alias to select the created device and check the chart, latest values, alarms table, and each RPC widget's method and object parameters (see Dashboard below). If a widget type or RPC setting is unsupported on your version, replace it with the corresponding built-in chart, latest-values, alarms table or RPC widget, retaining only the three permitted methods. Validate the final command result and matching `actual_state` before displaying success; the gateway may return a timeout or rejection.
4. In the device's credentials, copy the access token. Set `COREIOT_HOST`, `COREIOT_MQTT_PORT` and `COREIOT_DEVICE_TOKEN` in the private repo-root `.env` or gateway environment; never commit the token. Start the gateway and check that the device receives flattened telemetry on `v1/devices/me/telemetry` and that allowed RPC commands return final ACK results.
5. For T13, configure an alarm notification rule in CoreIOT's Notifications UI for alarm created/cleared events, select the `High Temperature` alarm and the intended recipient, and configure and test the tenant's email or other supported delivery channel. UI names and notification support vary by CoreIOT version. Send a controlled threshold test and verify delivery and latency in CoreIOT; the local detector does not send notifications. See [ThingsBoard notifications](https://thingsboard.io/docs/user-guide/notifications/).

## Dashboard

The dashboard uses stock ThingsBoard 3.x charts, entities tables, RPC buttons and an alarms table, arranged in separate grid rows. All widgets target the existing `Classroom device` alias; select your device once in that alias after import.

- **Latest measurements:** `temperature`, `humidity`, `light_raw`, `pir`, `tinyml_prediction`.
- **Control state:** `mode`, `fan`, `light`, `sensor_stale`.
- **Applied automation policy:** `fan_on_c`, `fan_off_c`, `light_off_timeout_s`.

These latest-value columns all read flattened **timeseries telemetry** from `v1/devices/me/telemetry`, including the policy keys. The gateway also publishes `fw_version`, `ip`, `fan_on_c`, `fan_off_c` and `light_off_timeout_s` as client attributes; the policy table does not depend on attribute updates.

| Controls | RPC method | Exact object parameters |
| --- | --- | --- |
| Set AUTO / Set MANUAL | `set_mode` | `{"mode":"AUTO"}` / `{"mode":"MANUAL"}` |
| Set fan ON/OFF 28/26, 30/28, or 32/30 C | `set_temperature_threshold` | `{"fan_on_c":28,"fan_off_c":26}`, `{"fan_on_c":30,"fan_off_c":28}`, or `{"fan_on_c":32,"fan_off_c":30}` |
| Set light timeout 30, 60, or 300 s | `set_automation_policy` | `{"light_off_timeout_s":30}`, `{"light_off_timeout_s":60}`, or `{"light_off_timeout_s":300}` |

Each button sends a two-way RPC with a 10,000 ms request timeout and error display enabled. Presets keep every payload within the gateway validator's allowed keys, types and ranges; there is no free-text parameter input or attribute-writing control. Fan values are the ON threshold followed by the OFF threshold. The light timeout is the automation policy's delay before switching off the light. Compare the returned final ACK and `actual_state` with the control-state and applied-policy tables to confirm application. MANUAL changes the operating mode; direct fan/light switching remains on the gateway UI or local device web UI. These fan presets do not change the rule chain's independent 32/30 C alarm thresholds.

The **High Temperature alarms** table uses `Classroom device` as its alarm source and filters the alarm type to `High Temperature`. It requests all alarm statuses and severities, showing created time, alarm type, severity and status, so cleared alarms remain visible within the selected time window. It follows the dashboard time window (one hour by default), polls every five seconds and disables acknowledge/clear controls. Confirm the alarm source, type filter, columns, polling and time-window behavior after import: the hand-written `system.alarm_widgets.alarms_table` configuration and its settings have not been verified against the deployed CoreIOT version.

## Verification

Both exports parse as JSON. A throwaway local dashboard check validated all eight RPC payloads using `gateway.app.commands.Command(type=..., params=..., source='coreiot')`, confirmed all twelve required latest telemetry keys and the alarm filter/columns, and checked all thirteen widgets for grid overlaps in both the widget definitions and dashboard layout. These are static checks, not an import or widget execution test. No CoreIOT access, actual import, notifications, MQTT connection, widget execution, or physical hardware has been verified here. Temperature alarm thresholds are deliberately independent of the local detector thresholds.
