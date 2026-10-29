#include "sensors.h"
#include "pins.h"
#include <Arduino.h>
#include <Wire.h>
#include <DHT20.h>

static DHT20 dht;

void sensorsBegin() {
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  dht.begin();
  analogReadResolution(12);
  pinMode(PIN_PIR, INPUT);
}

void sensorsRead(TelemetryPacket &packet) {
  // DHT20's read guard also applies after each deep-sleep reboot.
  if (millis() < 1000) {
    delay(1000 - millis());
  }
  if (dht.read() == DHT20_OK) {
    packet.temperature = dht.getTemperature();
    packet.humidity = dht.getHumidity();
    if (isfinite(packet.temperature) && isfinite(packet.humidity) &&
        packet.temperature >= -40 && packet.temperature <= 85 &&
        packet.humidity >= 0 && packet.humidity <= 100) {
      packet.flags |= TF_TEMP_VALID;
    }
  }
  uint32_t sum = 0;
  for (int i = 0; i < 8; ++i) {
    sum += analogRead(PIN_LIGHT_SENSOR);
  }
  packet.light_raw = sum / 8;
  packet.flags |= TF_LIGHT_VALID;
  packet.pir = digitalRead(PIN_PIR) == HIGH;
#ifdef BATTERY_ADC_PIN
  uint32_t mv = 0;
  for (int i = 0; i < 8; ++i) {
    mv += analogReadMilliVolts(BATTERY_ADC_PIN);
  }
  packet.battery_mv = (mv / 8) * 2;
#endif
}
