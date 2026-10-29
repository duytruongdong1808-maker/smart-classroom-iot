#include "web_ui.h"
#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <WebServer.h>
#include "control.h"
#include "espnow_rx.h"
#include "json_utils.h"
#include "ota.h"
#include "web_page.h"

struct WebMessage {
  char body[2048];
};

static WebServer server(80);
static QueueHandle_t webCommands;
static QueueHandle_t webReplies;
static SemaphoreHandle_t snapshotLock;
static char statusSnapshot[2048];

static void sendStatus() {
  char snapshot[sizeof(statusSnapshot)];
  xSemaphoreTake(snapshotLock, portMAX_DELAY);
  strlcpy(snapshot, statusSnapshot, sizeof(snapshot));
  xSemaphoreGive(snapshotLock);
  server.send(200, "application/json", snapshot);
}

static void handleCommand() {
  JsonDocument document;
  if (deserializeJson(document, server.arg("plain")) || !document.is<JsonObject>()) {
    server.send(400, "application/json", "{\"error\":\"invalid JSON\"}");
    return;
  }
  String id = controlUuid();
  document["command_id"] = id;
  document["source"] = "local_web";
  WebMessage request = {};
  WebMessage reply;
  String body = jsonString(document);
  if (body.length() >= sizeof(request.body)) {
    server.send(413, "application/json", "{}");
    return;
  }
  strlcpy(request.body, body.c_str(), sizeof(request.body));
  while (xQueueReceive(webReplies, &reply, 0) == pdTRUE) {
  }
  if (xQueueSend(webCommands, &request, 0) == pdTRUE) {
    uint32_t start = millis();
    while (uint32_t(millis() - start) < 5000) {
      if (xQueueReceive(webReplies, &reply, pdMS_TO_TICKS(50)) == pdTRUE) {
        JsonDocument ack;
        if (!deserializeJson(ack, reply.body) && id == (ack["command_id"] | "")) {
          server.send(200, "application/json", reply.body);
          return;
        }
      }
    }
  }
  server.send(503, "application/json", "{}");
}

static void setupWeb() {
  server.on("/", HTTP_GET, [] {
    server.send_P(200, "text/html", WEB_PAGE);
  });
  server.on("/api/status", HTTP_GET, sendStatus);
  server.on("/api/command", HTTP_POST, handleCommand);
  otaRegisterHttp(server);
  server.begin();
}

// WebServer and OTA can block while reading a client; commands run in the control loop.
static void webWorker(void *) {
  setupWeb();
  otaSetup();
  bool connected = false;
  for (;;) {
    bool nowConnected = WiFi.status() == WL_CONNECTED;
    if (nowConnected != connected) {
      connected = nowConnected;
      otaConnectionChanged(connected);
    }
    server.handleClient();
    if (connected) {
      otaHandle();
    }
    vTaskDelay(1);
  }
}

void webUpdateSnapshot() {
  JsonDocument document;
  controlStateJson(document["state"].to<JsonObject>());
  if (espnowHasTelemetry()) {
    espnowTelemetryJson(document["telemetry"].to<JsonObject>(), espnowLatest());
  } else {
    document["telemetry"] = nullptr;
  }
  String body = jsonString(document);
  xSemaphoreTake(snapshotLock, portMAX_DELAY);
  strlcpy(statusSnapshot, body.c_str(), sizeof(statusSnapshot));
  xSemaphoreGive(snapshotLock);
}

void webBegin() {
  webCommands = xQueueCreate(1, sizeof(WebMessage));
  webReplies = xQueueCreate(1, sizeof(WebMessage));
  snapshotLock = xSemaphoreCreateMutex();
  webUpdateSnapshot();
  xTaskCreatePinnedToCore(webWorker, "web", 12288, nullptr, 1, nullptr, 0);
}

void webProcessCommands() {
  WebMessage request;
  if (xQueueReceive(webCommands, &request, 0) == pdTRUE) {
    JsonDocument document;
    if (!deserializeJson(document, request.body)) {
      String ack = controlCommand(document.as<JsonObject>());
      WebMessage reply = {};
      strlcpy(reply.body, ack.c_str(), sizeof(reply.body));
      xQueueOverwrite(webReplies, &reply);
    }
  }
}
