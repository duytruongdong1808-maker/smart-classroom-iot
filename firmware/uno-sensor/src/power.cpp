#include "power.h"
#include "pins.h"
#include "espnow_tx.h"
#include <Arduino.h>
#include <Wire.h>
#include <esp32-hal-rgb-led.h>
#include <esp_sleep.h>
#include <driver/rtc_io.h>
#include <driver/gpio.h>

extern "C" uint64_t esp_rtc_get_time_us(void);
RTC_DATA_ATTR static uint32_t wakeCount = 0;
RTC_DATA_ATTR static uint32_t previousAwake = 0;
RTC_DATA_ATTR static uint64_t coldUs = 0;
static const char *cause = "cold";
static uint32_t cycleStart = 0;

void powerBegin() {
  auto wake = esp_sleep_get_wakeup_cause();
  if (wake != ESP_SLEEP_WAKEUP_UNDEFINED) {
    if (wake == ESP_SLEEP_WAKEUP_EXT0 || wake == ESP_SLEEP_WAKEUP_GPIO) {
      cause = "pir";
    } else if (wake == ESP_SLEEP_WAKEUP_TIMER) {
      cause = "timer";
    }
#ifdef LOW_POWER
    ++wakeCount;
#endif
  } else {
    coldUs = esp_rtc_get_time_us();
    wakeCount = 0;
    previousAwake = 0;
  }
#ifdef LOW_POWER
  setCpuFrequencyMhz(80);
  rtc_gpio_deinit((gpio_num_t)PIN_PIR);
#endif
}

uint32_t powerUptime() {
  return (esp_rtc_get_time_us() - coldUs) / 1000;
}

uint32_t powerWakeCount() {
#ifdef LOW_POWER
  return wakeCount;
#else
  return 0;
#endif
}

uint32_t powerPreviousAwake() {
#ifdef LOW_POWER
  return previousAwake;
#else
  return 0;
#endif
}

void powerWait(uint32_t interval) {
#ifdef LOW_POWER
#if LP_STRATEGY == 3
  radioEnd();
  Wire.end();
  pinMode(PIN_STATUS_LED, OUTPUT);
  digitalWrite(PIN_STATUS_LED, LOW);
  neopixelWrite(PIN_ONBOARD_RGB, 0, 0, 0);
#endif
  // PIR modules hold their output high for seconds after motion; arming a
  // level wake while it is high would wake the board again immediately.
  bool armPirWake = digitalRead(PIN_PIR) == LOW;
  previousAwake = millis() - cycleStart;
  Serial.printf("[power] strategy=%d wake=%s awake_ms=%lu sleep_ms=%lu wake_count=%lu\n",
                LP_STRATEGY, cause, (unsigned long)previousAwake,
                (unsigned long)interval, (unsigned long)wakeCount);
#if LP_STRATEGY == 3
  if (armPirWake) {
    rtc_gpio_init((gpio_num_t)PIN_PIR);
    rtc_gpio_set_direction((gpio_num_t)PIN_PIR, RTC_GPIO_MODE_INPUT_ONLY);
    rtc_gpio_pulldown_en((gpio_num_t)PIN_PIR);
    rtc_gpio_pullup_dis((gpio_num_t)PIN_PIR);
    esp_sleep_enable_ext0_wakeup((gpio_num_t)PIN_PIR, 1);
  }
  esp_sleep_enable_timer_wakeup((uint64_t)interval * 1000);
  Serial.flush();
  esp_deep_sleep_start();
#elif LP_STRATEGY == 2
  if (armPirWake) {
    gpio_wakeup_enable((gpio_num_t)PIN_PIR, GPIO_INTR_HIGH_LEVEL);
    esp_sleep_enable_gpio_wakeup();
  } else {
    esp_sleep_disable_wakeup_source(ESP_SLEEP_WAKEUP_GPIO);
  }
  esp_sleep_enable_timer_wakeup((uint64_t)interval * 1000);
  Serial.flush();
  esp_light_sleep_start();
  cause = esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_GPIO ? "pir" : "timer";
#else
  delay(interval);
#endif
  cycleStart = millis();
#else
  delay(interval);
#endif
}
