#pragma once
#include <Arduino.h>
#include <ArduinoJson.h>

inline String jsonString(JsonDocument &document) {
  String result;
  serializeJson(document, result);
  return result;
}
