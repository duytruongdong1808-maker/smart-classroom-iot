#pragma once
#include <ArduinoJson.h>

void controlBegin();
void controlUpdate();
void controlObserveOccupancy(uint32_t receivedAt);
void controlStateJson(JsonObject object);
String controlCommand(JsonObject command);
String controlUuid();
bool controlManual();
bool controlLight();
bool controlFan();
