#include <Arduino.h>
#include <WiFi.h>
#include <Wire.h>
#include <WebServer.h>
#include <ArduinoOTA.h>
#include <Update.h>
#include <Preferences.h>
#include <Adafruit_NeoPixel.h>
#include <LiquidCrystal_I2C.h>
#include <ArduinoJson.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <esp_ota_ops.h>
#include "pins.h"
#include "packets.h"
#include "fw_version.h"
#include "gateway.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

static constexpr uint32_t STALE_MS = 10000, FAN_PWM_DUTY = 255;
struct Received { TelemetryPacket packet; uint8_t mac[6]; uint32_t at; };
static QueueHandle_t rxQueue;
static TelemetryPacket latest = {}; static uint8_t sensorMac[6], configMac[6];
static bool configHasMac;
static bool haveTelemetry, haveSeq, occupiedSeen, manualMode, lightOn, fanOn, sensorExpired = true;
static volatile bool otaActive;
static volatile uint32_t otaProgress;
static volatile bool otaPercent;
static uint32_t receivedAt, occupiedAt, rxCount, lostCount, lastSeq, lastUptime, configSeq, pendingInterval;
static float fanOnC = 30, fanOffC = 28; static uint32_t lightTimeout = 60;
static String lastCommand;
static Preferences prefs;
static WebServer server(80);
static Adafruit_NeoPixel classLight(CLASS_LIGHT_PIXELS, PIN_CLASS_LIGHT, NEO_GRB + NEO_KHZ800), statusLed(1, PIN_ONBOARD_RGB, NEO_GRB + NEO_KHZ800);
static LiquidCrystal_I2C *lcd;
static bool otaUploadOk, otaAuthorized;
static volatile bool restartPending; static volatile uint32_t restartAt;
struct WebMessage { char body[2048]; };
static QueueHandle_t webCommands, webReplies;
static SemaphoreHandle_t snapshotLock;
static char statusSnapshot[2048];
struct CacheEntry { String id, ack; }; static CacheEntry cache[16]; static unsigned cacheNext;

static bool stale() { return sensorExpired || !haveTelemetry || uint32_t(millis() - receivedAt) > STALE_MS; }
static void state(JsonObject o) {
  o["node_id"] = NODE_ID; o["fw_version"] = FW_VERSION; o["mode"] = manualMode ? "MANUAL" : "AUTO";
  o["light"] = lightOn ? "ON" : "OFF"; o["fan"] = fanOn ? "ON" : "OFF";
  o["fan_on_c"] = fanOnC; o["fan_off_c"] = fanOffC; o["light_off_timeout_s"] = lightTimeout;
  if (lastCommand.length()) o["last_command_id"] = lastCommand; else o["last_command_id"] = nullptr;
  if (haveTelemetry) o["data_age_ms"] = uint32_t(millis() - receivedAt); else o["data_age_ms"] = nullptr;
  o["sensor_stale"] = stale(); o["espnow_rx"] = rxCount; o["espnow_lost"] = lostCount;
  o["ip"] = WiFi.localIP().toString(); o["rssi"] = WiFi.status() == WL_CONNECTED ? WiFi.RSSI() : 0; o["uptime_ms"] = millis();
}
static void telemetry(JsonObject o, const TelemetryPacket &p) {
  o["proto_version"] = p.proto_version; o["node_id"] = p.node_id; o["sequence"] = p.sequence; o["sample_uptime_ms"] = p.sample_uptime_ms;
  if (p.flags & TF_TEMP_VALID) { o["temperature"] = p.temperature; o["humidity"] = p.humidity; } else { o["temperature"] = nullptr; o["humidity"] = nullptr; }
  if (p.flags & TF_LIGHT_VALID) o["light_raw"] = p.light_raw; else o["light_raw"] = nullptr;
  o["pir"] = bool(p.pir);
  if ((p.flags & TF_TINYML_VALID) && p.tinyml_prediction <= TINYML_UNCERTAIN) {
    const char *labels[] = {"IDLE", "ACTIVE", "UNCERTAIN"}; o["tinyml_prediction"] = labels[p.tinyml_prediction]; o["tinyml_confidence"] = p.tinyml_confidence;
  } else { o["tinyml_prediction"] = nullptr; o["tinyml_confidence"] = nullptr; }
  o["sampling_interval_ms"] = p.sampling_interval_ms; o["low_power"] = bool(p.flags & TF_LOW_POWER);
  if (p.battery_mv) o["battery_mv"] = p.battery_mv; else o["battery_mv"] = nullptr;
  o["wake_count"] = p.wake_count; o["awake_ms"] = p.awake_ms;
}
static String jsonString(JsonDocument &d) { String s; serializeJson(d, s); return s; }
static void control() {
  if (stale()) sensorExpired = true;
  if (occupiedSeen && uint32_t(millis() - occupiedAt) > lightTimeout * 1000UL) occupiedSeen = false;
  if (manualMode) return;
  if (stale() || !(latest.flags & TF_TEMP_VALID)) fanOn = false;
  else if (latest.temperature >= fanOnC) fanOn = true; else if (latest.temperature <= fanOffC) fanOn = false;
  lightOn = occupiedSeen && uint32_t(millis() - occupiedAt) <= lightTimeout * 1000UL;
}
static void sendConfig() {
  if (!pendingInterval || !configHasMac) return;
  esp_now_peer_info_t peer = {}; memcpy(peer.peer_addr, configMac, 6); peer.channel = 0; peer.encrypt = false;
  if (!esp_now_is_peer_exist(configMac) && esp_now_add_peer(&peer) != ESP_OK) { Serial.println("[espnow] peer add failed"); return; }
  ConfigPacket p = {MSG_CONFIG, PROTO_VERSION, configSeq, pendingInterval};
  Serial.printf("[espnow] config seq=%lu interval=%lu result=%d\n", (unsigned long)configSeq, (unsigned long)pendingInterval, esp_now_send(configMac, (uint8_t *)&p, sizeof(p)));
}
static void onReceive(const uint8_t *mac, const uint8_t *data, int len) {
  if (len != sizeof(TelemetryPacket)) return;
  Received r; memcpy(&r.packet, data, sizeof(r.packet)); if (r.packet.msg_type != MSG_TELEMETRY || r.packet.proto_version != PROTO_VERSION) return;
  memcpy(r.mac, mac, 6); r.at = millis(); xQueueSend(rxQueue, &r, 0);
}
static void receivePackets() {
  Received r; while (xQueueReceive(rxQueue, &r, 0) == pdTRUE) {
    r.packet.node_id[NODE_ID_LEN - 1] = '\0';
    if (haveSeq && r.packet.sample_uptime_ms < lastUptime) haveSeq = false;
    if (haveSeq && r.packet.sequence > lastSeq && r.packet.sequence - lastSeq > 1) lostCount += r.packet.sequence - lastSeq - 1;
    if (!haveSeq || r.packet.sequence > lastSeq) { lastSeq = r.packet.sequence; lastUptime = r.packet.sample_uptime_ms; haveSeq = true; }
    latest = r.packet; memcpy(sensorMac, r.mac, 6); haveTelemetry = true; receivedAt = r.at; sensorExpired = uint32_t(millis() - r.at) > STALE_MS; ++rxCount;
    if (latest.pir || ((latest.flags & TF_TINYML_VALID) && latest.tinyml_prediction == TINYML_ACTIVE)) { occupiedAt = receivedAt; occupiedSeen = true; }
    if (pendingInterval && !configHasMac) { memcpy(configMac, r.mac, 6); configHasMac = true; }
    if (pendingInterval && memcmp(configMac, r.mac, 6) == 0) {
      if (latest.sampling_interval_ms == pendingInterval) { pendingInterval = 0; Serial.println("[espnow] config confirmed"); }
      else sendConfig();
    }
    JsonDocument d; telemetry(d.to<JsonObject>(), latest); gatewayTelemetry(jsonString(d));
    Serial.printf("[espnow] rx seq=%lu lost=%lu\n", (unsigned long)latest.sequence, (unsigned long)lostCount);
  }
}
static String uuid() {
  uint8_t b[16]; for (int i = 0; i < 16; i += 4) { uint32_t v = esp_random(); memcpy(b + i, &v, 4); }
  b[6] = (b[6] & 15) | 0x40; b[8] = (b[8] & 63) | 0x80;
  char s[37]; snprintf(s, sizeof(s), "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x", b[0],b[1],b[2],b[3],b[4],b[5],b[6],b[7],b[8],b[9],b[10],b[11],b[12],b[13],b[14],b[15]); return String(s);
}
static String command(JsonObject cmd) {
  String id = cmd["command_id"] | "", type = cmd["type"] | "";
  for (auto &entry : cache) if (id.length() && entry.id == id) return entry.ack;
  JsonObject p = cmd["params"].as<JsonObject>(); const char *reason = nullptr;
  if (type == "set_mode") {
    String v = p["mode"] | ""; if (v != "AUTO" && v != "MANUAL") reason = "INVALID_PARAM";
    else { manualMode = v == "MANUAL"; prefs.putBool("manual", manualMode); }
  } else if (type == "set_light_state" || type == "set_fan_state") {
    String v = p["state"] | ""; if (manualMode == false) reason = "MODE_AUTO"; else if (v != "ON" && v != "OFF") reason = "INVALID_PARAM";
    else if (type == "set_light_state") lightOn = v == "ON"; else fanOn = v == "ON";
  } else if (type == "set_temperature_threshold") {
    if (!p["fan_on_c"].is<float>() || !p["fan_off_c"].is<float>()) reason = "INVALID_PARAM";
    else { float on = p["fan_on_c"], off = p["fan_off_c"]; if (!(off >= 15 && off < on && on <= 45)) reason = "INVALID_PARAM"; else { fanOnC = on; fanOffC = off; prefs.putFloat("on", on); prefs.putFloat("off", off); } }
  } else if (type == "set_automation_policy") {
    if (!p["light_off_timeout_s"].is<uint32_t>()) reason = "INVALID_PARAM"; else { uint32_t v = p["light_off_timeout_s"]; if (v < 10 || v > 3600) reason = "INVALID_PARAM"; else { lightTimeout = v; prefs.putUInt("timeout", v); } }
  } else if (type == "set_sampling_interval") {
    if (!p["interval_ms"].is<uint32_t>()) reason = "INVALID_PARAM"; else { uint32_t v = p["interval_ms"]; if (v < SAMPLING_INTERVAL_MIN_MS || v > SAMPLING_INTERVAL_MAX_MS) reason = "INVALID_PARAM"; else { pendingInterval = v; ++configSeq; configHasMac = haveTelemetry; if (configHasMac) memcpy(configMac, sensorMac, 6); sendConfig(); } }
  } else reason = "UNKNOWN_TYPE";
  lastCommand = id; control(); JsonDocument d; d["command_id"] = id; d["status"] = reason ? "rejected" : "applied"; if (reason) d["reason"] = reason; else d["reason"] = nullptr;
  state(d["actual_state"].to<JsonObject>()); d["ack_at_uptime_ms"] = millis(); String result = jsonString(d);
  if (id.length()) { cache[cacheNext] = {id, result}; cacheNext = (cacheNext + 1) % 16; }
  Serial.printf("[cmd] id=%s type=%s -> %s%s%s\n", id.c_str(), type.c_str(), reason ? "rejected " : "applied", reason ? reason : "", ""); return result;
}
static const char PAGE[] PROGMEM = R"HTML(<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Classroom control</title><style>body{font:16px system-ui;max-width:600px;margin:2rem auto;padding:0 1rem;color:#172432}button,input{font:inherit;padding:.55rem;margin:.2rem}section{padding:1rem;background:#f0f5f5;margin:.8rem 0;border-radius:.5rem}pre{white-space:pre-wrap}</style></head><body><h1>Classroom control</h1><section><pre id="status">Connecting...</pre></section><section><button onclick="send('set_mode',{mode:'AUTO'})">AUTO</button><button onclick="send('set_mode',{mode:'MANUAL'})">MANUAL</button><br><button onclick="send('set_light_state',{state:'ON'})">Light on</button><button onclick="send('set_light_state',{state:'OFF'})">Light off</button><br><button onclick="send('set_fan_state',{state:'ON'})">Fan on</button><button onclick="send('set_fan_state',{state:'OFF'})">Fan off</button></section><section><form onsubmit="event.preventDefault();send('set_temperature_threshold',{fan_on_c:Number(document.getElementById('on').value),fan_off_c:Number(document.getElementById('off').value)})"><label>Fan on °C <input id="on" type="number" step="0.1" value="30" required></label><label>Fan off °C <input id="off" type="number" step="0.1" value="28" required></label><button>Set thresholds</button></form></section><p id="result"></p><script>async function refresh(){try{let r=await fetch('/api/status');let d=await r.json();document.getElementById('status').textContent=JSON.stringify(d,null,2)}catch(e){document.getElementById('status').textContent='Connection lost'}}async function send(type,params){try{let r=await fetch('/api/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({type,params})});let a=await r.json();document.getElementById('result').textContent=a.status+(a.reason?' '+a.reason:'');refresh()}catch(e){document.getElementById('result').textContent='Command failed'}}refresh();setInterval(refresh,2000)</script></body></html>)HTML";
static void setupWeb() {
  server.on("/", HTTP_GET, [] { server.send_P(200, "text/html", PAGE); });
  server.on("/api/status", HTTP_GET, [] { char snapshot[sizeof(statusSnapshot)]; xSemaphoreTake(snapshotLock, portMAX_DELAY); strlcpy(snapshot, statusSnapshot, sizeof(snapshot)); xSemaphoreGive(snapshotLock); server.send(200, "application/json", snapshot); });
  server.on("/api/command", HTTP_POST, [] { JsonDocument d; if (deserializeJson(d, server.arg("plain")) || !d.is<JsonObject>()) { server.send(400, "application/json", "{\"error\":\"invalid JSON\"}"); return; } String id = uuid(); d["command_id"] = id; d["source"] = "local_web"; WebMessage request = {}, reply; String body = jsonString(d); if (body.length() >= sizeof(request.body)) { server.send(413, "application/json", "{}"); return; } strlcpy(request.body, body.c_str(), sizeof(request.body)); while (xQueueReceive(webReplies, &reply, 0) == pdTRUE) {} if (xQueueSend(webCommands, &request, 0) == pdTRUE) { uint32_t start = millis(); while (uint32_t(millis() - start) < 5000) { if (xQueueReceive(webReplies, &reply, pdMS_TO_TICKS(50)) == pdTRUE) { JsonDocument ack; if (!deserializeJson(ack, reply.body) && id == (ack["command_id"] | "")) { server.send(200, "application/json", reply.body); return; } } } } server.send(503, "application/json", "{}"); });
  const char *headers[] = {"X-OTA-Token"}; server.collectHeaders(headers, 1);
  server.on("/update", HTTP_POST, [] { if (server.header("X-OTA-Token") != OTA_AUTH_TOKEN || !otaAuthorized) { otaAuthorized = false; server.send(403, "text/plain", "Forbidden"); return; } otaAuthorized = false; server.send(otaUploadOk ? 200 : 500, "text/plain", otaUploadOk ? "Update successful; rebooting" : "Update failed"); if (otaUploadOk) { restartPending = true; restartAt = millis(); } otaActive = false; }, [] {
    HTTPUpload &u = server.upload();
    if (u.status == UPLOAD_FILE_START) { otaAuthorized = server.header("X-OTA-Token") == OTA_AUTH_TOKEN; otaUploadOk = false; if (!otaAuthorized) return; otaProgress = 0; otaPercent = false; otaActive = true; Serial.println("[ota] HTTP start"); if (!Update.begin(UPDATE_SIZE_UNKNOWN)) Update.printError(Serial); }
    else if (otaAuthorized && u.status == UPLOAD_FILE_WRITE) { if (Update.write(u.buf, u.currentSize) != u.currentSize) Update.printError(Serial); Serial.printf("[ota] HTTP bytes=%u\n", u.totalSize + u.currentSize); otaProgress = u.totalSize + u.currentSize; }
    else if (otaAuthorized && u.status == UPLOAD_FILE_END) { otaUploadOk = Update.end(true); Serial.printf("[ota] HTTP %s\n", otaUploadOk ? "complete" : "failed"); }
    else if (u.status == UPLOAD_FILE_ABORTED) { Update.abort(); otaActive = false; otaAuthorized = false; Serial.println("[ota] HTTP aborted"); }
  }); server.begin();
}
static void setupOta() {
  ArduinoOTA.setHostname("uno-control"); ArduinoOTA.setPassword(OTA_AUTH_TOKEN);
  ArduinoOTA.onStart([] { otaProgress = 0; otaPercent = true; otaActive = true; Serial.println("[ota] start"); });
  ArduinoOTA.onProgress([](unsigned int progress, unsigned int total) { unsigned percent = total ? (uint64_t(progress) * 100 / total) : 0; Serial.printf("[ota] progress=%u%%\n", percent); otaProgress = percent; });
  ArduinoOTA.onEnd([] { Serial.println("[ota] complete"); }); ArduinoOTA.onError([](ota_error_t e) { otaActive = false; Serial.printf("[ota] error=%u\n", e); });
}
static void outputs() {
  static uint32_t last; if (uint32_t(millis() - last) < 500) return; last = millis();
  ledcWrite(0, fanOn ? FAN_PWM_DUTY : 0);
  for (unsigned i = 0; i < CLASS_LIGHT_PIXELS; ++i) classLight.setPixelColor(i, lightOn ? classLight.Color(255, 180, 100) : 0); classLight.show();
  uint32_t color = otaActive ? statusLed.Color(128,0,128) : stale() ? statusLed.Color(255,0,0) : !gatewayOnline() ? statusLed.Color(0,0,255) : statusLed.Color(0,255,0); statusLed.setPixelColor(0, color); statusLed.show();
  if (lcd && otaActive) { lcd->setCursor(0, 0); lcd->print("OTA update      "); lcd->setCursor(0, 1); if (otaPercent) lcd->printf("%lu%%            ", (unsigned long)otaProgress); else lcd->printf("%lu bytes       ", (unsigned long)otaProgress); }
  else if (lcd) { char a[17], b[17]; if ((millis() / 5000) % 2) { snprintf(a, sizeof(a), "IP:"); snprintf(b, sizeof(b), "%s", WiFi.localIP().toString().c_str()); } else { if (haveTelemetry && (latest.flags & TF_TEMP_VALID)) snprintf(a, sizeof(a), stale() ? "STALE T%.1f H%.0f" : "T%.1f H%.0f", latest.temperature, latest.humidity); else snprintf(a, sizeof(a), "T-- H-- %s", stale() ? "STALE" : ""); snprintf(b, sizeof(b), "%s L:%s F:%s", manualMode ? "MAN" : "AUTO", lightOn ? "ON" : "OFF", fanOn ? "ON" : "OFF"); } lcd->setCursor(0,0); lcd->printf("%-16s", a); lcd->setCursor(0,1); lcd->printf("%-16s", b); }
}
static void webWorker(void *) {
  setupWeb(); setupOta(); bool connected = false;
  for (;;) {
    bool nowConnected = WiFi.status() == WL_CONNECTED;
    if (nowConnected != connected) { connected = nowConnected; if (connected) ArduinoOTA.begin(); else ArduinoOTA.end(); }
    server.handleClient(); if (connected) ArduinoOTA.handle(); vTaskDelay(1);
  }
}
static void updateSnapshot() {
  JsonDocument d; state(d["state"].to<JsonObject>());
  if (haveTelemetry) telemetry(d["telemetry"].to<JsonObject>(), latest); else d["telemetry"] = nullptr;
  String body = jsonString(d); xSemaphoreTake(snapshotLock, portMAX_DELAY); strlcpy(statusSnapshot, body.c_str(), sizeof(statusSnapshot)); xSemaphoreGive(snapshotLock);
}
void setup() {
  Serial.begin(115200); Serial.printf("[boot] FW_VERSION=%s\n", FW_VERSION);
  prefs.begin("control", false); manualMode = prefs.getBool("manual", false); fanOnC = prefs.getFloat("on", 30); fanOffC = prefs.getFloat("off", 28); lightTimeout = prefs.getUInt("timeout", 60);
  ledcSetup(0, 5000, 8); ledcAttachPin(PIN_FAN, 0); ledcWrite(0, 0); classLight.begin(); classLight.clear(); classLight.show(); statusLed.begin(); statusLed.clear(); statusLed.show();
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL); const uint8_t addresses[] = I2C_ADDR_LCD_CANDIDATES; for (auto addr : addresses) { Wire.beginTransmission(addr); if (Wire.endTransmission() == 0) { lcd = new LiquidCrystal_I2C(addr, 16, 2); lcd->init(); lcd->backlight(); Serial.printf("[lcd] address=0x%02x\n", addr); break; } } if (!lcd) Serial.println("[lcd] unavailable");
  WiFi.mode(WIFI_STA); WiFi.setAutoReconnect(true); WiFi.begin(WIFI_SSID, WIFI_PASSWORD); Serial.printf("[wifi] MAC=%s\n", WiFi.macAddress().c_str());
  rxQueue = xQueueCreate(16, sizeof(Received)); if (esp_now_init() == ESP_OK) { esp_now_register_recv_cb(onReceive); Serial.println("[espnow] ready"); } else Serial.println("[espnow] init failed");
  gatewayBegin(); webCommands = xQueueCreate(1, sizeof(WebMessage)); webReplies = xQueueCreate(1, sizeof(WebMessage)); snapshotLock = xSemaphoreCreateMutex(); updateSnapshot(); xTaskCreatePinnedToCore(webWorker, "web", 12288, nullptr, 1, nullptr, 0);
}
void loop() {
  static uint32_t lastState, lastWifiAttempt, wifiHealthySince, lastLoop; static bool wifiWasConnected, marked;
  if (lastLoop && uint32_t(millis() - lastLoop) > 2000) wifiHealthySince = millis(); lastLoop = millis();
  bool connected = WiFi.status() == WL_CONNECTED;
  if (connected != wifiWasConnected) { wifiWasConnected = connected; if (connected) { wifiHealthySince = millis(); Serial.printf("[wifi] connected ip=%s channel=%d\n", WiFi.localIP().toString().c_str(), WiFi.channel()); } else { wifiHealthySince = 0; Serial.println("[wifi] disconnected"); } }
  if (!connected && uint32_t(millis() - lastWifiAttempt) >= 10000) { lastWifiAttempt = millis(); WiFi.reconnect(); }
  receivePackets(); control();
  WebMessage request; if (xQueueReceive(webCommands, &request, 0) == pdTRUE) { JsonDocument d; if (!deserializeJson(d, request.body)) { String ack = command(d.as<JsonObject>()); WebMessage reply = {}; strlcpy(reply.body, ack.c_str(), sizeof(reply.body)); xQueueOverwrite(webReplies, &reply); } }
  String incoming; while (gatewayCommand(incoming)) { JsonDocument d; if (!deserializeJson(d, incoming) && d.is<JsonObject>()) gatewayAck(command(d.as<JsonObject>())); }
  if (uint32_t(millis() - lastState) >= 1000) { lastState = millis(); JsonDocument d; state(d.to<JsonObject>()); gatewayState(jsonString(d)); }
  outputs();
  static uint32_t lastSnapshot; if (uint32_t(millis() - lastSnapshot) >= 200) { lastSnapshot = millis(); updateSnapshot(); }
  if (!marked && connected && uint32_t(millis() - wifiHealthySince) >= 30000) { esp_err_t result = esp_ota_mark_app_valid_cancel_rollback(); Serial.printf("[ota] mark valid result=%d\n", result); marked = true; }
  if (restartPending && uint32_t(millis() - restartAt) >= 100) ESP.restart();
  vTaskDelay(1);
}
