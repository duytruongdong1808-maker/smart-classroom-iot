#include <Arduino.h>
#include "packets.h"
#include "pins.h"
#include "sensors.h"
#include "tinyml.h"
#include "espnow_tx.h"
#include "power.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif
RTC_DATA_ATTR static uint32_t sequence=0;
void setup() {
  Serial.begin(115200); power_begin(); config_begin(); sensors_begin(); radio_begin();
#if !defined(LOW_POWER) && !defined(COLLECT_MODE)
  pinMode(PIN_STATUS_LED,OUTPUT); digitalWrite(PIN_STATUS_LED,LOW);
#endif
#ifdef COLLECT_MODE
  Serial.println("csv,uptime_ms,temperature,humidity,light_raw,pir");
#endif
}
void loop() {
  TelemetryPacket p={}; p.msg_type=MSG_TELEMETRY; p.proto_version=PROTO_VERSION; strlcpy(p.node_id,NODE_ID,sizeof(p.node_id));
  p.sequence=++sequence; p.sample_uptime_ms=power_uptime(); p.sampling_interval_ms=sampling_interval(); p.wake_count=power_wake_count(); p.awake_ms=power_previous_awake();
#ifdef LOW_POWER
  p.flags|=TF_LOW_POWER;
#endif
  sensors_read(p); tinyml_sample(p);
#ifdef COLLECT_MODE
  Serial.printf("csv,%lu,",(unsigned long)p.sample_uptime_ms); if(p.flags&TF_TEMP_VALID) Serial.printf("%.2f,%.2f",p.temperature,p.humidity); else Serial.print(","); Serial.print(","); if(p.flags&TF_LIGHT_VALID) Serial.print(p.light_raw); Serial.printf(",%u\n",p.pir);
#endif
#if !defined(LOW_POWER) && !defined(COLLECT_MODE)
  digitalWrite(PIN_STATUS_LED,HIGH);
#endif
  radio_send(p); radio_wait();
#if !defined(LOW_POWER) && !defined(COLLECT_MODE)
  digitalWrite(PIN_STATUS_LED,LOW);
#endif
  power_wait(sampling_interval());
}
