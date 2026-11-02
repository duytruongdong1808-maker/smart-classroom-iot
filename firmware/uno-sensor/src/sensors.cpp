#include "sensors.h"
#include "pins.h"
#include <Arduino.h>
#include <Wire.h>
#include <DHT20.h>

static uint32_t lastMeasurementMs = 0;
static DHT20 dht;

// List I2C devices so a missing or miswired DHT20 (0x38) is obvious in the log.
static void logI2cScan() {
  Serial.print("[i2c] found:");
  for (uint8_t address = 1; address < 127; ++address) {
    Wire.beginTransmission(address);
    if (Wire.endTransmission() == 0) {
      Serial.printf(" 0x%02x", address);
    }
  }
  Serial.println();
}

void sensorsBegin() {
  Wire.begin(PIN_DHT_SDA, PIN_DHT_SCL);
  Wire.beginTransmission(I2C_ADDR_DHT20);
  if (Wire.endTransmission() != 0) {
    // Some Grove cables swap the two signal wires; try the other orientation.
    Wire.end();
    Wire.begin(PIN_DHT_SCL, PIN_DHT_SDA);
    Wire.beginTransmission(I2C_ADDR_DHT20);
    bool swapped = Wire.endTransmission() == 0;
    Serial.printf("[i2c] DHT20 %s\n", swapped ? "found with SDA/SCL swapped" : "not found on A3/A6");
    if (!swapped) {
      Wire.end();
      Wire.begin(PIN_DHT_SDA, PIN_DHT_SCL);
    }
  }
  dht.begin();
  analogReadResolution(12);
  pinMode(PIN_PIR, INPUT);
}

void sensorsRead(TelemetryPacket &packet) {
  uint32_t elapsed = millis() - lastMeasurementMs;
  if (elapsed < 100) {
    delay(100 - elapsed);
  }
  bool measured = dht.requestData() == DHT20_OK;
  if (measured) {
    delay(80);
    uint32_t start = millis();
    while (dht.isMeasuring() && millis() - start < 1000) {
      delay(1);
    }
    measured = millis() - start < 1000 && dht.readData() > 0 && dht.convert() == DHT20_OK;
  }
  if (measured) {
    lastMeasurementMs = millis();
    packet.temperature = dht.getTemperature();
    packet.humidity = dht.getHumidity();
    if (isfinite(packet.temperature) && isfinite(packet.humidity) &&
        packet.temperature >= -40 && packet.temperature <= 85 &&
        packet.humidity >= 0 && packet.humidity <= 100) {
      packet.flags |= TF_TEMP_VALID;
    }
  } else {
    static uint32_t lastScan = 0;
    if (lastScan == 0 || millis() - lastScan > 30000) {
      lastScan = millis() | 1;
      logI2cScan();
    }
  }
  uint32_t sum = 0;
  for (int i = 0; i < 8; ++i) {
    sum += analogRead(PIN_LIGHT_SENSOR);
  }
  packet.light_raw = sum / 8;
  packet.flags |= TF_LIGHT_VALID;
  packet.pir = digitalRead(PIN_PIR) == HIGH;
}
