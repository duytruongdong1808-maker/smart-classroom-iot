// Gateway UI (T10): polls the gateway API (docs/api-contract.md section 6) and sends commands.
// A command is only shown as done after an `applied` ACK whose actual_state matches the request.
"use strict";

const POLL_LATEST_MS = 1000;
const POLL_HISTORY_MS = 2000;
const POLL_SLOW_MS = 5000;
const COMMAND_POLL_MS = 300;
const TERMINAL = new Set(["applied", "rejected", "timeout"]);

const $ = (id) => document.getElementById(id);
const state = { latest: null, history: [], pending: new Map(), range: 5 };

// ---------- helpers ----------
async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const err = new Error(describeHttpError(res.status, body));
    err.status = res.status;
    throw err;
  }
  return body;
}

function describeHttpError(status, body) {
  const detail = body && body.detail;
  if (Array.isArray(detail) && detail.length) return detail.map((d) => d.msg).join("; ");
  if (typeof detail === "string") return detail;
  return `Gateway answered HTTP ${status}`;
}

function fmt(n, digits = 1) {
  return n === null || n === undefined || Number.isNaN(n) ? "—" : Number(n).toFixed(digits);
}

function fmtDuration(ms) {
  if (ms === null || ms === undefined) return "—";
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min ${s % 60} s`;
  const h = Math.floor(m / 60);
  return h < 48 ? `${h} h ${m % 60} min` : `${Math.floor(h / 24)} d ${h % 24} h`;
}

function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleTimeString([], { hour12: false });
}

function secondsSince(iso) {
  if (!iso) return null;
  const t = new Date(iso).getTime();
  return Number.isNaN(t) ? null : Math.max(0, (Date.now() - t) / 1000);
}

function setChip(id, tone, text) {
  const chip = $(id);
  chip.dataset.tone = tone;
  chip.querySelector("span").textContent = text;
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "dataset") Object.assign(node.dataset, v);
    else node.setAttribute(k, v);
  }
  for (const c of children) if (c !== null && c !== undefined) node.append(c);
  return node;
}

// ---------- sparkline ----------
function drawSpark(svgId, values, { ref = null, min = null, max = null } = {}) {
  const svg = $(svgId);
  const pts = values.filter((v) => v !== null && v !== undefined);
  if (pts.length < 2) {
    svg.innerHTML = "";
    return;
  }
  let lo = min ?? Math.min(...pts, ref ?? Infinity);
  let hi = max ?? Math.max(...pts, ref ?? -Infinity);
  if (hi - lo < 1e-6) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.12;
  lo -= pad; hi += pad;
  const W = 200, H = 48;
  const x = (i) => (i / (values.length - 1)) * W;
  const y = (v) => H - ((v - lo) / (hi - lo)) * H;
  const coords = [];
  values.forEach((v, i) => { if (v !== null && v !== undefined) coords.push([x(i), y(v)]); });
  const line = coords.map(([a, b], i) => `${i ? "L" : "M"}${a.toFixed(1)},${b.toFixed(1)}`).join("");
  const area = `${line}L${coords[coords.length - 1][0].toFixed(1)},${H}L${coords[0][0].toFixed(1)},${H}Z`;
  const [lx, ly] = coords[coords.length - 1];
  const refLine = ref !== null && ref > lo && ref < hi
    ? `<line class="ref" x1="0" x2="${W}" y1="${y(ref).toFixed(1)}" y2="${y(ref).toFixed(1)}"></line>` : "";
  svg.innerHTML = `${refLine}<path class="area" d="${area}"></path><path class="line" d="${line}"></path>` +
    `<circle class="dot" cx="${lx.toFixed(1)}" cy="${ly.toFixed(1)}" r="2.6"></circle>`;
}

// ---------- rendering ----------
function renderLatest(data) {
  state.latest = data;
  const t = data.telemetry;
  const s = data.state;

  // Connection chips
  if (!s) setChip("chip-node", "idle", "Node: never seen");
  else if (data.online) setChip("chip-node", "good", "Node: online");
  else setChip("chip-node", "bad", `Node: offline ${fmtDuration((secondsSince(data.last_seen_at) ?? 0) * 1000)}`);

  const stale = s ? s.sensor_stale : true;
  if (!t) setChip("chip-sensor", "idle", "Sensor: no data");
  else if (stale) setChip("chip-sensor", "bad", "Sensor: stale");
  else setChip("chip-sensor", "good", "Sensor: fresh");

  $("banner").hidden = !(s && !data.online);
  if (s && !data.online) {
    $("banner").textContent = "The control board has stopped reporting. Commands will wait and time out after 5 s; the board keeps running its own automation.";
  }

  // Readings
  const fanOn = s ? s.fan_on_c : null;
  const fanOff = s ? s.fan_off_c : null;
  $("v-temp").textContent = fmt(t && t.temperature);
  $("v-hum").textContent = fmt(t && t.humidity);
  $("v-light").textContent = t && t.light_raw !== null && t.light_raw !== undefined ? t.light_raw : "—";
  $("f-temp").textContent = s ? `Fan on ≥ ${fmt(fanOn)} · off ≤ ${fmt(fanOff)} °C` : "Fan thresholds unavailable";
  const tempTag = $("temp-tag");
  const temp = t && t.temperature;
  const tone = temp == null || fanOn == null ? "idle" : temp >= fanOn ? "bad" : temp >= fanOn - 1 ? "warn" : "good";
  tempTag.dataset.tone = tone;
  tempTag.textContent = { idle: "Waiting", bad: "Above threshold", warn: "Near threshold", good: "Normal" }[tone];
  $("hum-tag").textContent = t && t.humidity != null ? "Normal" : "Waiting";
  $("hum-tag").dataset.tone = t && t.humidity != null ? "good" : "idle";
  $("live-dot").dataset.tone = !data.online ? "bad" : stale ? "warn" : "good";
  const age = secondsSince(data.last_seen_at);
  $("live-text").textContent = !data.online ? "Node offline" : stale ? "Sensor data stale" : age == null ? "Waiting for data" : `Live · updated ${Math.floor(age)} s ago`;
  $("r-temp").dataset.hot = String(!!(t && t.temperature !== null && t.temperature >= fanOn));
  for (const id of ["r-temp", "r-hum", "r-light", "r-occ"]) $(id).dataset.stale = String(stale);

  if (t && t.light_raw !== null && t.light_raw !== undefined) {
    $("f-light").textContent = `${Math.round((t.light_raw / 4095) * 100)}% of sensor range · A0`;
  }

  if (t) {
    const label = t.tinyml_prediction;
    const occText = label === "ACTIVE" ? "Occupied" : label === "IDLE" ? "Empty" : label === "UNCERTAIN" ? "Unsure" : (t.pir ? "Motion" : "No motion");
    $("v-occ").textContent = occText;
    const conf = t.tinyml_confidence;
    const percent = conf == null ? null : Math.round(conf * 100);
    $("m-conf").style.setProperty("--confidence", `${percent ?? 0}%`);
    $("confidence-value").textContent = percent == null ? "—" : `${percent}%`;
    $("m-conf").setAttribute("aria-label", percent == null ? "Confidence unavailable" : `Confidence ${percent}%`);
    const confText = conf === null || conf === undefined ? "model not running" : `${Math.round(conf * 100)}% confidence`;
    $("f-occ").textContent = `TinyML ${confText} · PIR ${t.pir ? "triggered" : "quiet"}`;
  }

  // Controls
  const mode = s ? s.mode : null;
  for (const btn of document.querySelectorAll(".segmented button")) {
    btn.setAttribute("aria-pressed", String(btn.dataset.mode === mode));
  }
  $("auto-note").hidden = mode !== "AUTO";
  for (const btn of document.querySelectorAll(".switch")) {
    const value = s && (btn.dataset.cmd === "set_light_state" ? s.light : s.fan);
    btn.setAttribute("aria-checked", String(value === "ON"));
    if (!state.pending.has(btn.dataset.cmd)) btn.disabled = mode !== "MANUAL" || !value;
  }
  $("settings-summary").textContent = s && t ? `${s.fan_on_c}/${s.fan_off_c} °C · ${s.light_off_timeout_s} s · ${t.sampling_interval_ms / 1000} s` : "—";
  if (!state.pending.has("set_light_state")) setPill("st-light", s && s.light);
  if (!state.pending.has("set_fan_state")) setPill("st-fan", s && s.fan);
  syncInput("in-fan-on", s && s.fan_on_c);
  syncInput("in-fan-off", s && s.fan_off_c);
  syncInput("in-light-timeout", s && s.light_off_timeout_s);
  syncInput("in-interval", t && t.sampling_interval_ms);

  // Device facts
  $("d-fw").textContent = s ? s.fw_version : "—";
  const ip = $("d-ip");
  ip.textContent = "";
  if (s && s.ip) ip.append(el("a", { href: `http://${s.ip}/`, target: "_blank", rel: "noopener" }, s.ip));
  else ip.textContent = "—";
  $("d-rssi").textContent = s && s.rssi !== undefined ? `${s.rssi} dBm` : "—";
  const bars = s && s.rssi != null ? (s.rssi >= -55 ? 4 : s.rssi >= -65 ? 3 : s.rssi >= -75 ? 2 : 1) : 0;
  [...$("signal-bars").children].forEach((bar, i) => { bar.dataset.active = String(i < bars); });
  $("d-uptime").textContent = s ? fmtDuration(s.uptime_ms) : "—";
  $("d-age").textContent = s ? (s.data_age_ms === null ? "no packet yet" : `${(s.data_age_ms / 1000).toFixed(1)} s${s.sensor_stale ? " (stale)" : ""}`) : "—";
  if (s && (s.espnow_rx + s.espnow_lost) > 0) {
    const pdr = (100 * s.espnow_rx) / (s.espnow_rx + s.espnow_lost);
    $("d-pdr").textContent = `${pdr.toFixed(1)}% (${s.espnow_rx} rx / ${s.espnow_lost} lost)`;
    $("pdr-bar").style.width = `${pdr}%`;
  } else $("d-pdr").textContent = "—";
  $("d-sampling").textContent = t ? `every ${fmtDuration(t.sampling_interval_ms)}` : "—";
  $("node-name").textContent = s ? s.node_id : "—";
}

function setPill(id, value) {
  const pill = $(id);
  pill.textContent = value || "—";
  pill.dataset.on = String(value === "ON");
}

// Fill a settings input from the device unless the user is editing it.
function syncInput(id, value) {
  const input = $(id);
  if (value === null || value === undefined || document.activeElement === input || input.dataset.dirty === "true") return;
  input.value = value;
}

function renderHistory(items) {
  // API returns newest first; charts read oldest -> newest.
  const rows = items.slice().reverse();
  state.history = rows;
  const s = state.latest && state.latest.state;
  drawSpark("s-temp", rows.map((r) => r.temperature), { ref: s ? s.fan_on_c : null });
  drawSpark("s-hum", rows.map((r) => r.humidity));
  drawSpark("s-light", rows.map((r) => r.light_raw), { min: 0 });
  for (const [id, key] of [["temp", "temperature"], ["hum", "humidity"], ["light", "light_raw"]]) {
    const latest = rows[rows.length - 1];
    const target = latest && new Date(latest.gateway_received_at).getTime() - 300000;
    const prior = target && rows.find((r) => new Date(r.gateway_received_at).getTime() >= target);
    const oldest = rows[0];
    const delta = $("delta-" + id);
    const enough = oldest && new Date(oldest.gateway_received_at).getTime() <= target && prior && latest[key] != null && prior[key] != null;
    delta.hidden = !enough;
    if (enough) { const d = latest[key] - prior[key]; delta.textContent = `${d >= 0 ? "▲" : "▼"} ${Math.abs(d).toFixed(1)} / 5 min`; }
  }
  drawTrend();
}

function drawTrend() {
  const svg = $("trend-chart");
  const end = Date.now(), start = end - state.range * 60000;
  const rows = state.history.filter((r) => { const t = new Date(r.gateway_received_at).getTime(); return t >= start && t <= end && (r.temperature != null || r.humidity != null); });
  if (!rows.length) { svg.innerHTML = ""; $("chart-availability").textContent = "No telemetry in this range yet."; svg.setAttribute("aria-label", "No telemetry in this range yet"); return; }
  const earliest = new Date(rows[0].gateway_received_at).getTime();
  const minutes = Math.max(0, Math.floor((end - earliest) / 60000));
  $("chart-availability").textContent = minutes < state.range ? `Showing last ${minutes} min available` : `Last ${state.range} min`;
  const threshold = state.latest && state.latest.state ? state.latest.state.fan_on_c : null;
  const temps = rows.map((r) => r.temperature).filter((v) => v != null);
  const hums = rows.map((r) => r.humidity).filter((v) => v != null);
  const bounds = (vals, ref) => { const all = ref == null ? vals : [...vals, ref]; const lo = Math.min(...all), hi = Math.max(...all); return all.length ? [lo - Math.max(1, (hi-lo)*.1), hi + Math.max(1, (hi-lo)*.1)] : [0, 1]; };
  const [tlo, thi] = bounds(temps, threshold), [hlo, hhi] = bounds(hums, null);
  const x = (r) => 42 + (new Date(r.gateway_received_at).getTime()-start)/(end-start)*510;
  const y = (v, lo, hi) => 135-(v-lo)/(hi-lo)*112;
  const path = (key, lo, hi) => rows.filter((r) => r[key] != null).map((r, i) => `${i ? "L" : "M"}${x(r).toFixed(1)},${y(r[key],lo,hi).toFixed(1)}`).join(" ");
  let marks = [0, 1, 2].map((i) => { const yy=23+i*56; return `<line class="gridline" x1="42" x2="552" y1="${yy}" y2="${yy}"/><text x="2" y="${yy+4}">${(thi-(thi-tlo)*i/2).toFixed(1)}°</text><text x="556" y="${yy+4}">${(hhi-(hhi-hlo)*i/2).toFixed(0)}%</text>`; }).join("");
  for (let i=0; i<rows.length; i++) if (threshold != null && rows[i].temperature != null && rows[i].temperature >= threshold) { const left=x(rows[i]), right=i+1<rows.length ? x(rows[i+1]) : left+1; marks += `<rect class="hot-span" x="${left}" y="23" width="${Math.max(1,right-left)}" height="112"/>`; }
  if (threshold != null) { const yy=y(threshold,tlo,thi); marks += `<line class="threshold" x1="42" x2="552" y1="${yy}" y2="${yy}"/><text class="threshold-label" x="45" y="${yy-4}">Fan on ${fmt(threshold)} °C</text>`; }
  for (const [key,lo,hi,cls] of [["temperature",tlo,thi,"heat"],["humidity",hlo,hhi,"water"]]) { const valid=rows.filter((r)=>r[key]!=null); if (valid.length) { const last=valid[valid.length-1]; marks += `<path class="trend-line ${cls}" d="${path(key,lo,hi)}"/><circle class="trend-dot ${cls}" cx="${x(last)}" cy="${y(last[key],lo,hi)}" r="3"/>`; } }
  marks += `<text x="42" y="160">${fmtTime(new Date(start).toISOString())}</text><text x="500" y="160">${fmtTime(new Date(end).toISOString())}</text>`;
  svg.innerHTML = marks;
  svg.setAttribute("aria-label", `Temperature and humidity over the last ${state.range} minutes. Latest temperature ${temps.length ? fmt(temps[temps.length-1]) + " degrees Celsius" : "unavailable"}, humidity ${hums.length ? fmt(hums[hums.length-1]) + " percent" : "unavailable"}. Shading indicates temperature above fan-on threshold.`);
}

function describeCommand(cmd) {
  const p = cmd.params || {};
  switch (cmd.type) {
    case "set_mode": return `Mode → ${p.mode}`;
    case "set_light_state": return `Light → ${p.state}`;
    case "set_fan_state": return `Fan → ${p.state}`;
    case "set_temperature_threshold": return `Fan thresholds → on ${p.fan_on_c} / off ${p.fan_off_c} °C`;
    case "set_automation_policy": return `Light timeout → ${p.light_off_timeout_s} s`;
    case "set_sampling_interval": return `Sampling → ${p.interval_ms} ms`;
    default: return cmd.type;
  }
}

function ackLatencyMs(cmd) {
  if (!cmd.ack_at || !cmd.issued_at) return null;
  return new Date(cmd.ack_at) - new Date(cmd.issued_at);
}

function renderLog(items) {
  const body = $("log-body");
  body.textContent = "";
  if (!items.length) {
    body.append(el("tr", {}, el("td", { colspan: "6", class: "empty" }, "No commands yet.")));
    return;
  }
  for (const cmd of items) {
    const latency = ackLatencyMs(cmd);
    const verified = cmd.status === "applied" ? matchesRequest(cmd) : null;
    const result = el("td", {},
      el("span", { class: "badge", dataset: { s: cmd.status } }, cmd.status),
      cmd.reason ? el("span", { class: "reason" }, cmd.reason) : null,
      verified === false && cmd.type !== "set_sampling_interval" ? el("span", { class: "reason" }, "state does not match request") : null);
    body.append(el("tr", {},
      el("td", {}, fmtTime(cmd.issued_at)),
      el("td", {}, el("span", { class: "cmd" }, describeCommand(cmd)),
        el("span", { class: "params" }, `${cmd.command_id.slice(0, 8)}…`)),
      el("td", {}, cmd.source),
      result,
      el("td", { class: "num" }, latency === null ? "—" : `${latency} ms`),
      el("td", { class: "num" }, String(cmd.deliveries ?? 0))));
  }
}

function renderAlerts(items) {
  const list = $("alerts");
  list.textContent = "";
  if (!items.length) {
    list.append(el("li", { class: "empty" }, "No alerts yet."));
    return;
  }
  for (const a of items.slice(0, 6)) {
    const meta = `${fmtTime(a.ts)} · ${a.channel}${a.delivered ? "" : " (not delivered)"}${a.latency_ms !== null && a.latency_ms !== undefined ? ` · ${a.latency_ms} ms` : ""}`;
    list.append(el("li", { dataset: { type: a.type } }, a.message, el("span", { class: "meta" }, meta)));
  }
}

function renderHealth(h) {
  $("gw-health").textContent = `Gateway ${h.version || ""} · up ${fmtDuration((h.uptime_s || 0) * 1000)} · database ${h.db_ok ? "ok" : "error"}`;
  setChip("chip-cloud", h.mqtt_connected ? "good" : "warn", h.mqtt_connected ? "CoreIOT: connected" : "CoreIOT: not connected");
}

// ---------- commands ----------
function matchesRequest(cmd) {
  const a = cmd.actual_state;
  const p = cmd.params || {};
  if (!a) return false;
  switch (cmd.type) {
    case "set_mode": return a.mode === p.mode;
    case "set_light_state": return a.light === p.state;
    case "set_fan_state": return a.fan === p.state;
    case "set_temperature_threshold": return Math.abs(a.fan_on_c - p.fan_on_c) < 1e-3 && Math.abs(a.fan_off_c - p.fan_off_c) < 1e-3;
    case "set_automation_policy": return a.light_off_timeout_s === p.light_off_timeout_s;
    case "set_sampling_interval": return false;
    default: return false;
  }
}

function toast(status, title, text) {
  const node = el("div", { class: "toast", dataset: { s: status }, role: "status" }, el("strong", {}, title), text);
  $("toasts").append(node);
  setTimeout(() => node.remove(), status === "pending" ? 1500 : 6000);
  return node;
}

async function watchSampling(cmd, label) {
  toast("pending", "Sent to sensor", label);
  const deadline = Date.now() + Math.max(15000, 2.5 * cmd.params.interval_ms);
  while (Date.now() < deadline) {
    try {
      const latest = await api("/api/devices/latest");
      const t = latest.telemetry;
      if (t && t.sampling_interval_ms === cmd.params.interval_ms &&
          new Date(t.gateway_received_at) >= new Date(cmd.ack_at)) {
        toast("applied", "Done", `sensor now samples every ${cmd.params.interval_ms} ms`);
        return;
      }
    } catch { /* Retry until the confirmation deadline. */ }
    await new Promise((r) => setTimeout(r, POLL_LATEST_MS));
  }
  toast("timeout", "Sensor has not confirmed yet", label);
}

async function sendCommand(type, params, button) {
  if (button) button.disabled = true;
  const label = describeCommand({ type, params });
  let created;
  try {
    created = await api("/api/commands", { method: "POST", body: JSON.stringify({ type, params, source: "gateway_ui" }) });
  } catch (err) {
    toast("error", "Not sent", `${label}: ${err.message}`);
    if (button) button.disabled = false;
    return null;
  }
  const waiting = toast("pending", "Waiting for the board", label);
  const started = Date.now();
  try {
    for (;;) {
      await new Promise((r) => setTimeout(r, COMMAND_POLL_MS));
      const cmd = await api(`/api/commands/${encodeURIComponent(created.command_id)}`);
      if (!TERMINAL.has(cmd.status)) {
        if (Date.now() - started > 15000) throw new Error("no final status after 15 s");
        continue;
      }
      waiting.remove();
      if (cmd.status === "applied" && type === "set_sampling_interval") watchSampling(cmd, label);
      else if (cmd.status === "applied" && matchesRequest(cmd)) toast("applied", "Done", `${label} · confirmed in ${ackLatencyMs(cmd)} ms`);
      else if (cmd.status === "applied") toast("rejected", "Applied, but state differs", `${label}: the board reports a different state.`);
      else if (cmd.status === "rejected") toast("rejected", "Rejected by the board", `${label}: ${reasonText(cmd.reason)}`);
      else toast("timeout", "No answer", `${label}: the board did not confirm within 5 s.`);
      refreshLatest();
      refreshLog();
      return cmd;
    }
  } catch (err) {
    waiting.remove();
    toast("error", "Status unknown", `${label}: ${err.message}`);
    return null;
  } finally {
    if (button) button.disabled = false;
  }
}

function reasonText(reason) {
  switch (reason) {
    case "MODE_AUTO": return "the room is in Auto mode. Switch to Manual first.";
    case "INVALID_PARAM": return "the value is outside the allowed range.";
    case "UNKNOWN_TYPE": return "the firmware does not know this command.";
    default: return reason || "no reason given.";
  }
}

function bindControls() {
  for (const btn of document.querySelectorAll(".segmented button")) {
    btn.addEventListener("click", () => sendCommand("set_mode", { mode: btn.dataset.mode }, btn));
  }
  for (const btn of document.querySelectorAll(".switch")) {
    btn.addEventListener("click", async () => {
      const cmd = btn.dataset.cmd;
      state.pending.set(cmd, true);
      const label = $(cmd === "set_light_state" ? "st-light" : "st-fan");
      label.textContent = "Waiting for ACK…";
      await sendCommand(cmd, { state: btn.getAttribute("aria-checked") === "true" ? "OFF" : "ON" }, btn);
      state.pending.delete(cmd);
      if (state.latest) renderLatest(state.latest);
    });
  }
  for (const btn of document.querySelectorAll("[data-range]")) btn.addEventListener("click", () => {
    state.range = Number(btn.dataset.range);
    for (const item of document.querySelectorAll("[data-range]")) item.setAttribute("aria-pressed", String(item === btn));
    drawTrend();
  });
  for (const input of document.querySelectorAll(".settings input")) {
    input.addEventListener("input", () => { input.dataset.dirty = "true"; });
  }

  $("form-threshold").addEventListener("submit", async (e) => {
    e.preventDefault();
    const on = parseFloat($("in-fan-on").value);
    const off = parseFloat($("in-fan-off").value);
    const err = $("err-threshold");
    if (!(off >= 15 && on <= 45 && off < on)) {
      err.textContent = "Use 15–45 °C, with the off temperature below the on temperature.";
      err.hidden = false;
      return;
    }
    err.hidden = true;
    const result = await sendCommand("set_temperature_threshold", { fan_on_c: on, fan_off_c: off }, e.submitter);
    if (result && result.status === "applied") clearDirty(["in-fan-on", "in-fan-off"]);
  });

  $("form-policy").addEventListener("submit", async (e) => {
    e.preventDefault();
    const timeout = parseInt($("in-light-timeout").value, 10);
    const interval = parseInt($("in-interval").value, 10);
    const err = $("err-policy");
    const s = state.latest && state.latest.state;
    const t = state.latest && state.latest.telemetry;
    const problems = [];
    if (!(timeout >= 10 && timeout <= 3600)) problems.push("Light timeout must be 10–3600 s.");
    if (!(interval >= 1000 && interval <= 600000)) problems.push("Sampling must be 1000–600000 ms.");
    if (problems.length) {
      err.textContent = problems.join(" ");
      err.hidden = false;
      return;
    }
    err.hidden = true;
    if (!s || s.light_off_timeout_s !== timeout) {
      const result = await sendCommand("set_automation_policy", { light_off_timeout_s: timeout }, e.submitter);
      if (result && result.status === "applied") clearDirty(["in-light-timeout"]);
    } else clearDirty(["in-light-timeout"]);
    if (!t || t.sampling_interval_ms !== interval) {
      const result = await sendCommand("set_sampling_interval", { interval_ms: interval }, e.submitter);
      if (result && result.status === "applied") clearDirty(["in-interval"]);
    } else clearDirty(["in-interval"]);
  });
}

function clearDirty(ids) {
  for (const id of ids) delete $(id).dataset.dirty;
}

// ---------- theme ----------
function bindTheme() {
  const root = document.documentElement;
  try {
    const saved = localStorage.getItem("sc-theme");
    if (saved === "light" || saved === "dark") root.dataset.theme = saved;
  } catch { /* storage unavailable */ }
  $("theme-toggle").addEventListener("click", () => {
    const current = root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = current === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    try { localStorage.setItem("sc-theme", next); } catch { /* storage unavailable */ }
  });
}

// ---------- polling ----------
let gatewayDown = false;

async function refreshLatest() {
  try {
    renderLatest(await api("/api/devices/latest"));
    if (gatewayDown) { gatewayDown = false; $("banner").hidden = true; }
  } catch (err) {
    gatewayDown = true;
    $("live-dot").dataset.tone = "bad";
    $("live-text").textContent = "Gateway unreachable";
    setChip("chip-node", "bad", "Gateway unreachable");
    $("banner").hidden = false;
    $("banner").textContent = `Cannot reach the gateway API (${err.message}). Check that the gateway process is running on port 8000.`;
  }
}

async function refreshHistory() {
  try { renderHistory((await api("/api/telemetry?limit=1000")).items || []); } catch { /* shown by refreshLatest */ }
}

async function refreshLog() {
  try { renderLog((await api("/api/commands?limit=20")).items || []); } catch { /* shown by refreshLatest */ }
}

async function refreshSlow() {
  try { renderAlerts((await api("/api/alerts?limit=10")).items || []); } catch { /* optional */ }
  try { renderHealth(await api("/api/health")); } catch { $("gw-health").textContent = "Gateway: unreachable"; }
}

function every(ms, fn) {
  fn();
  setInterval(() => { if (!document.hidden) fn(); }, ms);
}

bindTheme();
bindControls();
every(POLL_LATEST_MS, refreshLatest);
every(POLL_HISTORY_MS, () => { refreshHistory(); refreshLog(); });
every(POLL_SLOW_MS, refreshSlow);
