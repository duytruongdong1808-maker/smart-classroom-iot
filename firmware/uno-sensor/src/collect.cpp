#include "collect.h"
#include <Arduino.h>

void collectBegin() {
  Serial.println("csv,uptime_ms,temperature,humidity,light_raw,pir");
}

void collectSample(const TelemetryPacket &packet) {
  Serial.printf("csv,%lu,", (unsigned long)packet.sample_uptime_ms);
  if (packet.flags & TF_TEMP_VALID) {
    Serial.printf("%.2f,%.2f", packet.temperature, packet.humidity);
  } else {
    Serial.print(",");
  }
  Serial.print(",");
  if (packet.flags & TF_LIGHT_VALID) {
    Serial.print(packet.light_raw);
  }
  Serial.printf(",%u\n", packet.pir);
}
