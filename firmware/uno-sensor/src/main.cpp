#include <Arduino.h>
#include <esp_sleep.h>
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
  if (esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_UNDEFINED) {
    // Native USB needs a moment to re-enumerate after a cold boot; without this
    // wait the boot logs are lost. Sleep wakes skip it so measurements are unaffected.
    uint32_t start = millis();
    while (!Serial && millis() - start < 2000) {
      delay(10);
    }
  }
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
  Serial.printf("[sample] seq=%lu temp=%.2f hum=%.2f light=%d pir=%u valid=0x%02x\n",
                (unsigned long)packet.sequence, packet.temperature, packet.humidity,
                packet.light_raw, packet.pir, packet.flags);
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
