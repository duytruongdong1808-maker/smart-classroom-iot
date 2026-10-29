#pragma once
#include "packets.h"

void configBegin();
uint32_t samplingInterval();
void radioBegin();
void radioSend(const TelemetryPacket &packet);
void radioWait();
void radioEnd();
