#include "sensors.h"
#include "pins.h"
#include <Arduino.h>
#include <Wire.h>
#include <DHT20.h>
static DHT20 dht;
void sensors_begin() { Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL); dht.begin(); analogReadResolution(12); pinMode(PIN_PIR, INPUT); }
void sensors_read(TelemetryPacket &p) {
  if (millis() < 1000) delay(1000 - millis());
  if (dht.read() == DHT20_OK) {
    p.temperature=dht.getTemperature(); p.humidity=dht.getHumidity();
    if (isfinite(p.temperature) && isfinite(p.humidity) && p.temperature>=-40 && p.temperature<=85 && p.humidity>=0 && p.humidity<=100) p.flags|=TF_TEMP_VALID;
  }
  uint32_t sum=0; for (int i=0;i<8;++i) sum+=analogRead(PIN_LIGHT_SENSOR);
  p.light_raw=sum/8; p.flags|=TF_LIGHT_VALID; p.pir=digitalRead(PIN_PIR)==HIGH;
#ifdef BATTERY_ADC_PIN
  uint32_t mv=0; for (int i=0;i<8;++i) mv+=analogReadMilliVolts(BATTERY_ADC_PIN); p.battery_mv=(mv/8)*2;
#endif
}
