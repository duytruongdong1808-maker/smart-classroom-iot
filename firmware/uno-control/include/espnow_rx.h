#pragma once
#include <ArduinoJson.h>
#include "packets.h"

void espnowBegin();
void espnowConfigTask(void *);
void espnowProcess();
void espnowSetInterval(uint32_t interval);
bool espnowHasTelemetry();
bool espnowStale();
void espnowExpire();
uint32_t espnowAge();
uint32_t espnowReceived();
uint32_t espnowLost();
const TelemetryPacket &espnowLatest();
void espnowTelemetryJson(JsonObject object, const TelemetryPacket &packet);
