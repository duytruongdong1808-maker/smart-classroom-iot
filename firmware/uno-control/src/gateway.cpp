#include "gateway.h"
#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

// Both queues hold 12 items; each item has a 20-byte path and 2048-byte body.
static constexpr size_t QUEUE_CAPACITY = 12;
static constexpr size_t ITEM_PATH_SIZE = 20;
static constexpr size_t ITEM_BODY_SIZE = 2048;

struct Item {
  char path[ITEM_PATH_SIZE];
  char body[ITEM_BODY_SIZE];
};

static QueueHandle_t outbound;
static QueueHandle_t commands;
static volatile uint32_t lastOk;
static volatile bool everOk;
// At most one state report waits in the queue; a newer snapshot is skipped until the worker takes it.
static volatile bool statePending;

static bool enqueue(const char *path, const String &body, bool priority = false) {
  if (body.length() >= sizeof(Item::body)) {
    return false;
  }
  Item item = {};
  strlcpy(item.path, path, sizeof(item.path));
  strlcpy(item.body, body.c_str(), sizeof(item.body));
  BaseType_t result = priority ? xQueueSendToFront(outbound, &item, 0) : xQueueSend(outbound, &item, 0);
  if (result != pdTRUE) {
    Serial.printf("[gw] queue full path=%s\n", path);
    return false;
  }
  return true;
}

void gatewayState(const String &json) {
  if (statePending) {
    return;
  }
  // Set before enqueue so the worker's clear cannot be overwritten afterwards.
  statePending = true;
  if (!enqueue("/api/state", json)) {
    statePending = false;
  }
}

void gatewayTelemetry(const String &json) {
  enqueue("/api/telemetry", json);
}

void gatewayAck(const String &json) {
  enqueue("/api/ack", json, true);
}

bool gatewayCommand(String &json) {
  Item item;
  if (xQueueReceive(commands, &item, 0) != pdTRUE) {
    return false;
  }
  json = item.body;
  return true;
}

bool gatewayOnline() {
  return WiFi.status() == WL_CONNECTED && everOk && uint32_t(millis() - lastOk) <= 10000;
}

static void queueCommands(const String &response) {
  JsonDocument document;
  if (deserializeJson(document, response)) {
    return;
  }
  bool full = false;
  for (JsonObject command : document["commands"].as<JsonArray>()) {
    if (full) {
      Serial.printf("[gw] command queue full, dropped id=%s\n", command["command_id"] | "");
      continue;
    }
    Item incoming = {};
    String json;
    serializeJson(command, json);
    if (json.length() < sizeof(incoming.body)) {
      strlcpy(incoming.body, json.c_str(), sizeof(incoming.body));
      if (xQueueSend(commands, &incoming, 0) != pdTRUE) {
        full = true;
        Serial.printf("[gw] command queue full, dropped id=%s\n", command["command_id"] | "");
      }
    }
  }
}

static void worker(void *) {
  Item item;
  for (;;) {
    if (xQueueReceive(outbound, &item, portMAX_DELAY) != pdTRUE) {
      continue;
    }
    if (!strcmp(item.path, "/api/state")) {
      statePending = false;
    }
    if (WiFi.status() != WL_CONNECTED) {
      continue;
    }
    HTTPClient http;
    http.setConnectTimeout(2000);
    http.setTimeout(2500);
    uint32_t start = millis();
    if (!http.begin(String(GATEWAY_URL) + item.path)) {
      continue;
    }
    http.addHeader("Content-Type", "application/json");
    int code = http.POST((uint8_t *)item.body, strlen(item.body));
    if (code >= 200 && code < 300) {
      lastOk = millis();
      everOk = true;
      Serial.printf("[gw] %s ok %lums\n", item.path, (unsigned long)(millis() - start));
      if (!strcmp(item.path, "/api/state")) {
        queueCommands(http.getString());
      }
    } else {
      Serial.printf("[gw] %s error=%d %lums\n", item.path, code, (unsigned long)(millis() - start));
    }
    http.end();
  }
}

void gatewayBegin() {
  outbound = xQueueCreate(QUEUE_CAPACITY, sizeof(Item));
  commands = xQueueCreate(QUEUE_CAPACITY, sizeof(Item));
  xTaskCreatePinnedToCore(worker, "gateway", 8192, nullptr, 1, nullptr, 0);
}
