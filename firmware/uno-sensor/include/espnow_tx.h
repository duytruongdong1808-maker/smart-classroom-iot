#pragma once
#include "packets.h"
void radio_begin(); void radio_send(const TelemetryPacket &p); void radio_wait(); void radio_end(); uint32_t sampling_interval(); void config_begin();
