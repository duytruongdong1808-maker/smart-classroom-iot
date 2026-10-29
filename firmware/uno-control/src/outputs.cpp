#include "outputs.h"
#include <Arduino.h>
#include <WiFi.h>
#include <Wire.h>
#include <Adafruit_NeoPixel.h>
#include <LiquidCrystal_I2C.h>
#include "control.h"
#include "espnow_rx.h"
#include "gateway.h"
#include "ota.h"
#include "pins.h"

static constexpr uint32_t FAN_PWM_DUTY = 255;
static Adafruit_NeoPixel classLight(CLASS_LIGHT_PIXELS, PIN_CLASS_LIGHT, NEO_GRB + NEO_KHZ800);
static Adafruit_NeoPixel statusLed(1, PIN_ONBOARD_RGB, NEO_GRB + NEO_KHZ800);
static LiquidCrystal_I2C *lcd;

void outputsBegin() {
  ledcSetup(0, 5000, 8);
  ledcAttachPin(PIN_FAN, 0);
  ledcWrite(0, 0);
  classLight.begin();
  classLight.clear();
  classLight.show();
  statusLed.begin();
  statusLed.clear();
  statusLed.show();
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  const uint8_t addresses[] = I2C_ADDR_LCD_CANDIDATES;
  for (auto address : addresses) {
    Wire.beginTransmission(address);
    if (Wire.endTransmission() == 0) {
      lcd = new LiquidCrystal_I2C(address, 16, 2);
      lcd->init();
      lcd->backlight();
      Serial.printf("[lcd] address=0x%02x\n", address);
      break;
    }
  }
  if (!lcd) {
    Serial.println("[lcd] unavailable");
  }
}

static void updateStatusLed() {
  uint32_t color;
  if (otaIsActive()) {
    color = statusLed.Color(128, 0, 128);
  } else if (espnowStale()) {
    color = statusLed.Color(255, 0, 0);
  } else if (!gatewayOnline()) {
    color = statusLed.Color(0, 0, 255);
  } else {
    color = statusLed.Color(0, 255, 0);
  }
  statusLed.setPixelColor(0, color);
  statusLed.show();
}

static void updateLcd() {
  if (!lcd) {
    return;
  }
  if (otaIsActive()) {
    lcd->setCursor(0, 0);
    lcd->print("OTA update      ");
    lcd->setCursor(0, 1);
    if (otaIsPercent()) {
      lcd->printf("%lu%%            ", (unsigned long)otaGetProgress());
    } else {
      lcd->printf("%lu bytes       ", (unsigned long)otaGetProgress());
    }
    return;
  }
  char first[17];
  char second[17];
  if ((millis() / 5000) % 2) {
    snprintf(first, sizeof(first), "IP:");
    snprintf(second, sizeof(second), "%s", WiFi.localIP().toString().c_str());
  } else {
    const TelemetryPacket &latest = espnowLatest();
    if (espnowHasTelemetry() && (latest.flags & TF_TEMP_VALID)) {
      snprintf(first, sizeof(first), espnowStale() ? "STALE T%.1f H%.0f" : "T%.1f H%.0f",
               latest.temperature, latest.humidity);
    } else {
      snprintf(first, sizeof(first), "T-- H-- %s", espnowStale() ? "STALE" : "");
    }
    snprintf(second, sizeof(second), "%s L:%s F:%s", controlManual() ? "MAN" : "AUTO",
             controlLight() ? "ON" : "OFF", controlFan() ? "ON" : "OFF");
  }
  lcd->setCursor(0, 0);
  lcd->printf("%-16s", first);
  lcd->setCursor(0, 1);
  lcd->printf("%-16s", second);
}

void outputsUpdate() {
  static uint32_t last;
  if (uint32_t(millis() - last) < 500) {
    return;
  }
  last = millis();
  ledcWrite(0, controlFan() ? FAN_PWM_DUTY : 0);
  for (unsigned i = 0; i < CLASS_LIGHT_PIXELS; ++i) {
    classLight.setPixelColor(i, controlLight() ? classLight.Color(255, 180, 100) : 0);
  }
  classLight.show();
  updateStatusLed();
  updateLcd();
}
