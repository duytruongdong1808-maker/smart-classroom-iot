#include <Arduino.h>
#include "packets.h"
#include "pins.h"
#include "sensors.h"
#include "tinyml.h"
#include "espnow_tx.h"
#include "power.h"
#include "collect.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

RTC_DATA_ATTR static uint32_t sequence = 0;

void setup() {
  Serial.begin(115200);
  powerBegin();
  configBegin();
  sensorsBegin();
  radioBegin();
#if !defined(LOW_POWER) && !defined(COLLECT_MODE)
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
  packet.sample_uptime_ms = powerUptime();
  packet.sampling_interval_ms = samplingInterval();
  packet.wake_count = powerWakeCount();
  packet.awake_ms = powerPreviousAwake();
#ifdef LOW_POWER
  packet.flags |= TF_LOW_POWER;
#endif
  sensorsRead(packet);
  tinymlSample(packet);
#ifdef COLLECT_MODE
  collectSample(packet);
#endif
#if !defined(LOW_POWER) && !defined(COLLECT_MODE)
  digitalWrite(PIN_STATUS_LED, HIGH);
#endif
  radioSend(packet);
  radioWait();
#if !defined(LOW_POWER) && !defined(COLLECT_MODE)
  digitalWrite(PIN_STATUS_LED, LOW);
#endif
  powerWait(samplingInterval());
}
