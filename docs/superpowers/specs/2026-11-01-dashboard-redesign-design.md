# Dashboard redesign: Gateway UI and Streamlit events

Date: 2026-11-01 · Status: approved design, awaiting spec review

## Goal

Make the two local dashboards look like one product, read at a glance in a live demo, and work on a phone. Both must support light and dark themes. Keep their purposes separate:

| App | Path | Purpose | Theme switch |
|---|---|---|---|
| Gateway UI (port 8000) | `gateway/ui/` (vanilla HTML/CSS/JS) | Monitor the room live and control the light/fan | In-page toggle button (existing behaviour, `localStorage` key `sc-theme`) |
| Streamlit events (port 8501) | `dashboard/streamlit/app.py` | Read-only analysis of detector events | Streamlit's own menu → Settings → Light/Dark/System |

Usage: desktop is primary (thesis defence on a laptop or projector). The pages must still work on a phone at 375 px width.

Out of scope: the CoreIoT/ThingsBoard dashboard, gateway API or backend changes, detector logic, and UI language. All UI text stays **English**.

Visual references (open in a browser; these are HTML fragments): `docs/superpowers/specs/mockups/2026-11-01-gateway-ui.html` and `.../2026-11-01-streamlit.html`. The mockups contain Vietnamese placeholder text. Implement the English equivalents.

## Shared design tokens

Both apps use the same values. The Gateway UI defines them as CSS custom properties on `:root`, with dark overrides under both `@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) }` and `:root[data-theme="dark"]`, following the existing pattern in `styles.css`. Streamlit copies them into `.streamlit/config.toml` and into a Python palette dict used for Plotly.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#f1f5f4` | `#0c1210` | page background |
| `--surface` | `#ffffff` | `#141c19` | cards |
| `--surface-2` | `#f7faf9` | `#1a2420` | inset areas, segmented tracks |
| `--ink` | `#0f1a16` | `#e6eeea` | primary text |
| `--muted` | `#5b6b64` | `#93a49c` | secondary text |
| `--line` | `#dfe6e3` | `#26332e` | borders, gridlines |
| `--accent` | `#2e6a4f` | `#5fbf8f` | brand, primary buttons, toggles on |
| `--heat` | `#c2410c` | `#fb923c` | temperature, fan threshold |
| `--water` | `#0369a1` | `#38bdf8` | humidity, INFO severity |
| `--sun` | `#a16207` | `#facc15` | light level, light actuator |
| `--good` | `#15803d` | `#4ade80` | healthy, applied |
| `--warn` | `#b45309` | `#fbbf24` | near threshold, WARNING, pending |
| `--bad` | `#b91c1c` | `#f87171` | CRITICAL, rejected, offline |

Soft tints for icon tiles and pills are `color-mix(in srgb, <token> 14%, var(--surface))`. Text on `--accent` uses `--surface`.

All text tokens measure ≥ 4.5:1 against `--surface` and `--surface-2` in both themes. `--sun` and `--good` text measure 4.5–4.6:1 on `--bg` in light mode, so coloured text is placed on card surfaces only. Pill text on a 14 % tint must be re-checked and must stay ≥ 4.5:1.

Typography keeps the current fonts: Barlow Semi Condensed for headings and big numbers, Source Sans 3 for body, JetBrains Mono for times and numeric values (`font-variant-numeric: tabular-nums`). Radius is 12 px for cards and 8–9 px for controls. Spacing follows the dense dashboard scale (8/12/16/24 px).

## Gateway UI

### Layout (desktop ≥ 1000 px, fits a 1366×768 screen without page scroll)

1. **Top bar** (sticky): logo tile and "Smart Classroom". Under it, a Live indicator: a pulsing dot plus "updated N s ago · <node id>". When data is stale or the gateway is unreachable, the dot is `--warn`/`--bad`, it does not pulse, and the text says so. On the right: status chips for Control node, Sensor (ESP-NOW) and CoreIOT. Each chip shows an SVG icon, a colour and a text state such as "reconnecting", never colour alone. Last comes the theme toggle as an SVG icon button (moon in light mode, sun in dark mode) with `aria-label`.
2. **Four KPI tiles** in one row:
   - Each tile has a tinted icon square, an uppercase label, a status tag, a big value with unit, a delta, a sparkline and a footnote.
   - **Temperature** (`--heat`): the sparkline shows a dashed fan-on reference line. The tag reads "Near threshold" (warn) when temp ≥ `fan_on_c` − 1, "Above threshold" (bad) when temp ≥ `fan_on_c`, and "Normal" (good) otherwise. The footnote reads "Fan on ≥ X · off ≤ Y °C".
   - **Humidity** (`--water`): tag "Normal". Footnote: DHT20 · I²C 0x38.
   - **Light level** (`--sun`): **no status tag**, because the system defines no light threshold. Footnote: ADC raw, A0.
   - **Occupancy** (`--accent`): a ring gauge shows TinyML confidence %, next to "Occupied"/"Empty" and the time of the last motion if available.
   - **Delta** = latest value minus the value about 5 minutes earlier in the fetched history, shown as ▲/▼ with one decimal. Hide it when there is not enough history.
3. **Main row** (≈ 1.75 : 1):
   - **Trend chart**: temperature (left axis, °C) and humidity (right axis, %RH) drawn as inline SVG. A dashed fan-on line is drawn with a label. Spans where temperature ≥ `fan_on_c` are shaded with a `--heat` tint, with the legend entry "Above fan-on". The chart **does not** claim "fan running", because telemetry carries no fan history. A range control offers **5 / 15 / 30 min**. The UI fetches `/api/telemetry?limit=1000`, the backend maximum, and filters by `gateway_received_at` on the client. When the data covers less than the chosen range, it shows "showing last N min available". Gridlines and axis labels use `--line`/`--muted`. The latest point gets a dot.
   - **Controls card**:
     - A full-width Auto/Manual segmented control.
     - Two actuator rows, Classroom light (`--sun` tile) and Fan (`--water` tile). Each has an icon, a name, a state line (for example "ON · confirmed 140 ms" or "OFF · waiting for ACK…") and a switch. The switch replaces the two Turn on/Turn off buttons and sends the same `set_light_state` / `set_fan_state` commands.
     - In Auto mode the switches are disabled and a lock note reads "Auto mode: the board decides; switch to Manual to control."
     - Below that, a `<details>` titled "Automation settings" with a summary such as "30/28 °C · 60 s · 2 s". Opening it shows the existing threshold and policy forms unchanged: same inputs, validation, `Apply` buttons and error text.
4. **Bottom row** (≈ 1 : 1.3 : 0.9):
   - **Alerts**: a list with a severity colour bar, a bold title with value, and the time plus open/closed state. The header shows an "N open" pill.
   - **Command log**: columns Issued · Command · Source · Result · ACK. Results are pills: applied (good, ✓), pending/sent (warn), rejected/timeout (bad, with the reason code). Times use the mono font.
   - **Device health**: Wi-Fi shows 4 signal bars from RSSI plus the dBm value. ESP-NOW delivery shows a progress bar plus %. Data age, sampling interval, uptime, firmware and IP follow as rows. There is **no "Sensor power" row**: the low-power mode was removed, and the working tree already deletes `d-power`.
5. The footer keeps the gateway health text.

### Responsive

- Below 1000 px, KPIs go 2×2 and the main and bottom rows stack in one column. Order: KPIs, Controls, Trend, Alerts, Command log, Device health. Controls move above the chart on narrow screens so they can be reached without scrolling past the chart.
- At 375 px: no horizontal page scroll (the command log table scrolls inside its own container), touch targets ≥ 44 px, 16 px side gutter that respects safe-area insets.

### Behaviour constraints

- Keep every existing polling interval, API call, command/ACK flow and the "done only after matching `applied` ACK" rule in `app.js`. Changes are limited to rendering, the new trend chart, and wiring the switches and `<details>` to the existing command functions.
- Use inline SVG icons (Lucide-style strokes, `stroke="currentColor"`). No emoji as icons, no icon font, no new CDN scripts. Decorative icons get `aria-hidden="true"`.
- Under `prefers-reduced-motion: reduce`, turn off the live pulse and transitions.
- Keep the visible focus ring (`:focus-visible` outline in `--accent`). Every interactive element must be reachable by keyboard.

## Streamlit events dashboard

### Configuration

- Add `.streamlit/config.toml` at the repo root, since the app is run from the repo root, with `[theme.light]` and `[theme.dark]` sections. Each section sets `primaryColor`, `backgroundColor`, `secondaryBackgroundColor`, `textColor` and border colour from the token table, plus `font`/`headingFont` if the installed version supports them. Check option names against the installed Streamlit (1.66.1 in `.venv`). Do not set `base`, so the user can switch in the Settings menu.
- Change `dashboard/requirements.txt` from `streamlit~=1.38` to `streamlit>=1.46,<2`.
- `page_icon` becomes a Material icon (for example `:material/event_note:`) instead of `📋`.

### Layout (no sidebar)

1. **Header row**: on the left, the title "Classroom events" with a caption (detector · DB file name · updated HH:MM:SS). On the right, in one row:
   - Time-range `st.segmented_control` with 1 h / 6 h / 24 h / 7 d / All, default 24 h.
   - A `st.popover` "Filters (N)" holding the database path, nodes, event types, severity and status. N counts the active filters.
   - The "Auto-refresh 5 s" toggle.
2. **Four KPIs**: `st.metric(..., border=True)` for Events, Open now, Critical and Mean duration (closed). Each has a short help/caption line, for example which types are open.
3. **Timeline**: full width, the existing lanes-per-type Plotly chart, coloured by severity with tokens (CRITICAL `--bad`, WARNING `--warn`, INFO `--water`), with a "now" marker.
4. **Row (≈ 1.6 : 1)**:
   - **Temperature & humidity** chart: same data as now, recoloured. It shades HIGH_TEMPERATURE spans and draws the dashed fan-on line.
   - **By type**: a horizontal stacked bar per event type, segmented by severity, with the count at the end. A compact table with Open and Mean duration sits under it.
5. **Event log**: `st.dataframe` as now. Severity and status are rendered readably, either with a text label column or with pill-like styling via `column_config`. Open rows must be distinguishable without colour alone.
6. Keep the existing empty-state message and all query logic: `queries.*`, the still-open-before-window merge, and `event_stats`.

### Theme-aware charts

Read `st.context.theme.type` (`"light"`/`"dark"`, defaulting to light when unavailable) and choose a palette dict that mirrors the token table. Every Plotly figure sets a transparent `paper_bgcolor`/`plot_bgcolor`, `font.color` = ink, gridlines = line and axis text = muted, and uses token colours for series. Remove the hard-coded `#c56a1c`/`#3f7f9f`/`#c0392b`/`#d08a2c` values.

## Testing and acceptance

- `pytest tests/` passes with the same results as before the change. Run it with the repo `.venv`, and note any failures that already exist.
- Run the Gateway UI against the gateway simulator, and Streamlit against `data/demo.db` created by `dashboard/event-detector/seed_demo_db.py`. Take screenshots in light and dark at 375, 768 and 1440 px for each app.
- No horizontal page scroll at 375 px. No console errors in the Gateway UI. The theme choice persists across reloads in the Gateway UI.
- Spot-check contrast: body text, muted text, pills and chart labels must be ≥ 4.5:1 in both themes.
- Gateway UI functional check: switching mode, light and fan still produces the same `POST /api/commands` payloads and shows the ACK result. Switches are disabled in Auto. The settings forms still validate and apply.

## Delivery

Two independent work items with disjoint files, each done by a Codex agent in its own git worktree:

- **A — Gateway UI**: `gateway/ui/index.html`, `gateway/ui/styles.css`, `gateway/ui/app.js`.
- **B — Streamlit**: `dashboard/streamlit/app.py`, `.streamlit/config.toml` (new), `dashboard/requirements.txt`, and the Streamlit section of `dashboard/README.md`.

Claude reviews each diff and checks the screenshots before merging.
