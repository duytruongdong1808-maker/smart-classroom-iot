#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include "control.h"
#include "espnow_rx.h"
#include "fw_version.h"
#include "gateway.h"
#include "json_utils.h"
#include "ota.h"
#include "outputs.h"
#include "web_ui.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

void setup() {
  Serial.begin(115200);
  Serial.printf("[boot] FW_VERSION=%s\n", FW_VERSION);
  controlBegin();
  outputsBegin();
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false); // modem sleep makes the radio miss ESP-NOW frames from UNO #1
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.printf("[wifi] MAC=%s\n", WiFi.macAddress().c_str());
  espnowBegin();
  gatewayBegin();
  webBegin();
}

void loop() {
  static uint32_t lastState;
  static uint32_t lastWifiAttempt;
  static uint32_t lastSnapshot;
  static bool wifiWasConnected;
  otaLoopBegin();
  bool connected = WiFi.status() == WL_CONNECTED;
  if (connected != wifiWasConnected) {
    wifiWasConnected = connected;
    otaWifiChanged(connected);
    if (connected) {
      Serial.printf("[wifi] connected ip=%s channel=%d\n", WiFi.localIP().toString().c_str(), WiFi.channel());
    } else {
      Serial.println("[wifi] disconnected");
    }
  }
  if (!connected && uint32_t(millis() - lastWifiAttempt) >= 10000) {
    lastWifiAttempt = millis();
    WiFi.reconnect();
  }
  espnowProcess();
  controlUpdate();
  webProcessCommands();
  String incoming;
  while (gatewayCommand(incoming)) {
    JsonDocument document;
    if (!deserializeJson(document, incoming) && document.is<JsonObject>()) {
      gatewayAck(controlCommand(document.as<JsonObject>()));
    }
  }
  if (uint32_t(millis() - lastState) >= 1000) {
    lastState = millis();
    JsonDocument document;
    controlStateJson(document.to<JsonObject>());
    gatewayState(jsonString(document));
  }
  outputsUpdate();
  if (uint32_t(millis() - lastSnapshot) >= 200) {
    lastSnapshot = millis();
    webUpdateSnapshot();
  }
  otaCheckHealth(connected);
  vTaskDelay(1);
}
