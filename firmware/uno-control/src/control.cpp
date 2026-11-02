#include "control.h"
#include <WiFi.h>
#include <Preferences.h>
#include "espnow_rx.h"
#include "fw_version.h"
#include "json_utils.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

static bool occupiedSeen;
static bool manualMode;
static bool lightOn;
static bool fanOn;
static uint32_t occupiedAt;
static float fanOnC = 30;
static float fanOffC = 28;
static uint32_t lightTimeout = 10; // occupancy timeout for both light and fan in AUTO
static String lastCommand;
static Preferences prefs;

struct CacheEntry {
  String id;
  String ack;
};
static CacheEntry cache[16];
static unsigned cacheNext;

void controlBegin() {
  prefs.begin("control", false);
  manualMode = prefs.getBool("manual", false);
  fanOnC = prefs.getFloat("on", 30);
  fanOffC = prefs.getFloat("off", 28);
  lightTimeout = prefs.getUInt("timeout", 10);
}

bool controlManual() {
  return manualMode;
}

bool controlLight() {
  return lightOn;
}

bool controlFan() {
  return fanOn;
}

void controlObserveOccupancy(uint32_t receivedAt) {
  occupiedAt = receivedAt;
  occupiedSeen = true;
}

void controlUpdate() {
  espnowExpire();
  if (occupiedSeen && uint32_t(millis() - occupiedAt) > lightTimeout * 1000UL) {
    occupiedSeen = false;
  }
  if (manualMode) {
    return;
  }
  bool occupied = occupiedSeen && uint32_t(millis() - occupiedAt) <= lightTimeout * 1000UL;
  const TelemetryPacket &latest = espnowLatest();
  if (!occupied || espnowStale() || !(latest.flags & TF_TEMP_VALID)) {
    fanOn = false;
  } else if (latest.temperature >= fanOnC) {
    fanOn = true;
  } else if (latest.temperature <= fanOffC) {
    fanOn = false;
  }
  lightOn = occupied;
}

void controlStateJson(JsonObject object) {
  object["node_id"] = NODE_ID;
  object["fw_version"] = FW_VERSION;
  object["mode"] = manualMode ? "MANUAL" : "AUTO";
  object["light"] = lightOn ? "ON" : "OFF";
  object["fan"] = fanOn ? "ON" : "OFF";
  object["fan_on_c"] = fanOnC;
  object["fan_off_c"] = fanOffC;
  object["light_off_timeout_s"] = lightTimeout;
  if (lastCommand.length()) {
    object["last_command_id"] = lastCommand;
  } else {
    object["last_command_id"] = nullptr;
  }
  if (espnowHasTelemetry()) {
    object["data_age_ms"] = espnowAge();
  } else {
    object["data_age_ms"] = nullptr;
  }
  object["sensor_stale"] = espnowStale();
  object["espnow_rx"] = espnowReceived();
  object["espnow_lost"] = espnowLost();
  object["ip"] = WiFi.localIP().toString();
  object["rssi"] = WiFi.status() == WL_CONNECTED ? WiFi.RSSI() : 0;
  object["uptime_ms"] = millis();
}

String controlUuid() {
  uint8_t bytes[16];
  for (int i = 0; i < 16; i += 4) {
    uint32_t value = esp_random();
    memcpy(bytes + i, &value, 4);
  }
  bytes[6] = (bytes[6] & 15) | 0x40;
  bytes[8] = (bytes[8] & 63) | 0x80;
  char result[37];
  snprintf(result, sizeof(result), "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",
           bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], bytes[5], bytes[6], bytes[7],
           bytes[8], bytes[9], bytes[10], bytes[11], bytes[12], bytes[13], bytes[14], bytes[15]);
  return String(result);
}

static const char *setMode(JsonObject params) {
  String value = params["mode"] | "";
  if (value != "AUTO" && value != "MANUAL") {
    return "INVALID_PARAM";
  }
  manualMode = value == "MANUAL";
  prefs.putBool("manual", manualMode);
  return nullptr;
}

static const char *setOutput(const String &type, JsonObject params) {
  String value = params["state"] | "";
  if (!manualMode) {
    return "MODE_AUTO";
  }
  if (value != "ON" && value != "OFF") {
    return "INVALID_PARAM";
  }
  if (type == "set_light_state") {
    lightOn = value == "ON";
  } else {
    fanOn = value == "ON";
  }
  return nullptr;
}

static const char *setThresholds(JsonObject params) {
  if (!params["fan_on_c"].is<float>() || !params["fan_off_c"].is<float>()) {
    return "INVALID_PARAM";
  }
  float on = params["fan_on_c"];
  float off = params["fan_off_c"];
  if (!(off >= 15 && off < on && on <= 45)) {
    return "INVALID_PARAM";
  }
  fanOnC = on;
  fanOffC = off;
  prefs.putFloat("on", on);
  prefs.putFloat("off", off);
  return nullptr;
}

static const char *setPolicy(JsonObject params) {
  if (!params["light_off_timeout_s"].is<uint32_t>()) {
    return "INVALID_PARAM";
  }
  uint32_t value = params["light_off_timeout_s"];
  if (value < 10 || value > 3600) {
    return "INVALID_PARAM";
  }
  lightTimeout = value;
  prefs.putUInt("timeout", value);
  return nullptr;
}

static const char *setInterval(JsonObject params) {
  if (!params["interval_ms"].is<uint32_t>()) {
    return "INVALID_PARAM";
  }
  uint32_t value = params["interval_ms"];
  if (value < SAMPLING_INTERVAL_MIN_MS || value > SAMPLING_INTERVAL_MAX_MS) {
    return "INVALID_PARAM";
  }
  espnowSetInterval(value);
  return nullptr;
}

static const char *applyCommand(const String &type, JsonObject params) {
  if (type == "set_mode") {
    return setMode(params);
  }
  if (type == "set_light_state" || type == "set_fan_state") {
    return setOutput(type, params);
  }
  if (type == "set_temperature_threshold") {
    return setThresholds(params);
  }
  if (type == "set_automation_policy") {
    return setPolicy(params);
  }
  if (type == "set_sampling_interval") {
    return setInterval(params);
  }
  return "UNKNOWN_TYPE";
}

String controlCommand(JsonObject command) {
  String id = command["command_id"] | "";
  String type = command["type"] | "";
  for (auto &entry : cache) {
    if (id.length() && entry.id == id) {
      return entry.ack;
    }
  }
  JsonObject params = command["params"].as<JsonObject>();
  const char *reason = applyCommand(type, params);
  lastCommand = id;
  controlUpdate();
  JsonDocument document;
  document["command_id"] = id;
  document["status"] = reason ? "rejected" : "applied";
  if (reason) {
    document["reason"] = reason;
  } else {
    document["reason"] = nullptr;
  }
  controlStateJson(document["actual_state"].to<JsonObject>());
  document["ack_at_uptime_ms"] = millis();
  String result = jsonString(document);
  if (id.length()) {
    cache[cacheNext] = {id, result};
    cacheNext = (cacheNext + 1) % 16;
  }
  Serial.printf("[cmd] id=%s type=%s -> %s%s%s\n", id.c_str(), type.c_str(),
                reason ? "rejected " : "applied", reason ? reason : "", "");
  return result;
}
