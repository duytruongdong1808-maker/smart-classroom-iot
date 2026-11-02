#include <Arduino.h>
#include "packets.h"
#include "pins.h"
#include "sensors.h"
#include "tinyml.h"
#include "espnow_tx.h"
#include "collect.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

static uint32_t sequence = 0;

void setup() {
  Serial.begin(115200);
  // Allow native USB to enumerate before printing boot logs.
  uint32_t start = millis();
  while (!Serial && millis() - start < 2000) {
    delay(10);
  }
  configBegin();
  sensorsBegin();
  radioBegin();
#ifndef COLLECT_MODE
  pinMode(PIN_STATUS_LED, OUTPUT);
  digitalWrite(PIN_STATUS_LED, LOW);
#endif
#ifdef COLLECT_MODE
  collectBegin();
#endif
}

void loop() {
  TelemetryPacket packet = {};
  packet.msg_type = MSG_TELEMETRY;
  packet.proto_version = PROTO_VERSION;
  strlcpy(packet.node_id, NODE_ID, sizeof(packet.node_id));
  packet.sequence = ++sequence;
  packet.sample_uptime_ms = millis();
  packet.sampling_interval_ms = samplingInterval();
  sensorsRead(packet);
  Serial.printf("[sample] seq=%lu temp=%.2f hum=%.2f light=%d pir=%u valid=0x%02x\n",
                (unsigned long)packet.sequence, packet.temperature, packet.humidity,
                packet.light_raw, packet.pir, packet.flags);
  tinymlSample(packet);
#ifdef COLLECT_MODE
  collectSample(packet);
#endif
#ifndef COLLECT_MODE
  digitalWrite(PIN_STATUS_LED, HIGH);
#endif
  radioSend(packet);
  radioWait();
#ifndef COLLECT_MODE
  digitalWrite(PIN_STATUS_LED, LOW);
#endif
  delay(samplingInterval());
}
