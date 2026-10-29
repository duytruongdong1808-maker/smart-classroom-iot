#include "espnow_tx.h"
#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <Preferences.h>
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif
#ifndef LP_INTERVAL_MS
#define LP_INTERVAL_MS 60000
#endif

RTC_DATA_ATTR static uint32_t intervalMs = 0;
RTC_DATA_ATTR static uint8_t cachedChannel = 0;
static volatile bool sent = false;
static bool ready = false;
static bool initialized = false;
static volatile bool persistInterval = false;
static uint8_t peer[6] = CONTROL_MAC;

static void onSent(const uint8_t *, esp_now_send_status_t status) {
  Serial.printf("[espnow] send=%s\n", status == ESP_NOW_SEND_SUCCESS ? "ok" : "failed");
  sent = true;
}

static void onReceive(const uint8_t *, const uint8_t *data, int len) {
  if (len != sizeof(ConfigPacket)) {
    return;
  }
  ConfigPacket config;
  memcpy(&config, data, sizeof(config));
  if (config.msg_type != MSG_CONFIG || config.proto_version != PROTO_VERSION ||
      config.sampling_interval_ms < SAMPLING_INTERVAL_MIN_MS ||
      config.sampling_interval_ms > SAMPLING_INTERVAL_MAX_MS) {
    return;
  }
  intervalMs = config.sampling_interval_ms;
#ifndef LOW_POWER
  persistInterval = true;
#endif
  Serial.printf("[config] interval_ms=%lu\n", (unsigned long)intervalMs);
}

void configBegin() {
  if (intervalMs < SAMPLING_INTERVAL_MIN_MS || intervalMs > SAMPLING_INTERVAL_MAX_MS) {
#ifdef LOW_POWER
    intervalMs = LP_INTERVAL_MS;
#else
    Preferences prefs;
    if (prefs.begin("sensor", true)) {
      intervalMs = prefs.getUInt("interval", SAMPLING_INTERVAL_DEFAULT_MS);
      prefs.end();
    } else {
      intervalMs = SAMPLING_INTERVAL_DEFAULT_MS;
    }
#endif
    if (intervalMs < SAMPLING_INTERVAL_MIN_MS || intervalMs > SAMPLING_INTERVAL_MAX_MS) {
      intervalMs = SAMPLING_INTERVAL_DEFAULT_MS;
    }
  }
}

uint32_t samplingInterval() {
#ifndef LOW_POWER
  if (persistInterval) {
    persistInterval = false;
    Preferences prefs;
    if (prefs.begin("sensor", false)) {
      prefs.putUInt("interval", intervalMs);
      prefs.end();
    }
  }
#endif
  return intervalMs;
}

static uint8_t findChannel() {
  uint8_t channel = ESPNOW_CHANNEL;
  if (!channel) {
    channel = cachedChannel;
  }
  if (!channel) {
    int count = WiFi.scanNetworks();
    for (int i = 0; i < count; ++i) {
      if (WiFi.SSID(i) == WIFI_SSID) {
        channel = WiFi.channel(i);
        break;
      }
    }
    WiFi.scanDelete();
  }
  return channel;
}

void radioBegin() {
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  uint8_t channel = findChannel();
  if (!channel || channel > 13) {
    Serial.println("[espnow] channel unavailable");
    return;
  }
  cachedChannel = channel;
  esp_wifi_set_channel(channel, WIFI_SECOND_CHAN_NONE);
#ifdef LOW_POWER
  WiFi.setSleep(true);
#endif
  if (esp_now_init() != ESP_OK) {
    Serial.println("[espnow] init failed");
    return;
  }
  initialized = true;
  esp_now_register_send_cb(onSent);
  esp_now_register_recv_cb(onReceive);
  bool zero = true;
  for (int i = 0; i < 6; ++i) {
    if (peer[i]) {
      zero = false;
    }
  }
  if (zero) {
    memset(peer, 0xff, sizeof(peer));
  }
  esp_now_peer_info_t info = {};
  memcpy(info.peer_addr, peer, 6);
  info.channel = channel;
  info.encrypt = false;
  ready = esp_now_add_peer(&info) == ESP_OK;
  Serial.printf("[espnow] channel=%u ready=%d\n", channel, ready);
}

void radioSend(const TelemetryPacket &packet) {
  sent = false;
  if (!ready || esp_now_send(peer, (const uint8_t *)&packet, sizeof(packet)) != ESP_OK) {
    sent = true;
    Serial.println("[espnow] send=error");
  }
}

void radioWait() {
  uint32_t start = millis();
  while (!sent && millis() - start < 50) {
    delay(1);
  }
  delay(30);
}

void radioEnd() {
  if (initialized) {
    esp_now_deinit();
  }
  initialized = false;
  ready = false;
  WiFi.mode(WIFI_OFF);
}
