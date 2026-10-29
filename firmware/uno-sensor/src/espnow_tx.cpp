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
RTC_DATA_ATTR static uint32_t lastConfigSeq = 0;
RTC_DATA_ATTR static bool hasConfigSeq = false;
RTC_DATA_ATTR static uint8_t deliveryFailures = 0;
static volatile bool sendSuccess = false;
static volatile bool sent = false;
static bool ready = false;
static bool initialized = false;
static volatile bool persistInterval = false;
static const uint8_t control[6] = CONTROL_MAC;
static uint8_t peer[6];
static uint32_t lastAttempt = 0;
static uint32_t retryDelay = 10000;
static bool attempted = false;

static bool unicast() {
  for (int i = 0; i < 6; ++i) {
    if (control[i]) {
      return true;
    }
  }
  return false;
}

static void onSent(const uint8_t *, esp_now_send_status_t status) {
  Serial.printf("[espnow] send=%s\n", status == ESP_NOW_SEND_SUCCESS ? "ok" : "failed");
  sendSuccess = status == ESP_NOW_SEND_SUCCESS;
  sent = true;
}

static void onReceive(const uint8_t *sender, const uint8_t *data, int len) {
  if (len != sizeof(ConfigPacket)) {
    return;
  }
  if (unicast() && memcmp(sender, control, sizeof(control)) != 0) {
    return;
  }
  ConfigPacket config;
  memcpy(&config, data, sizeof(config));
  if (config.msg_type != MSG_CONFIG || config.proto_version != PROTO_VERSION ||
      config.sampling_interval_ms < SAMPLING_INTERVAL_MIN_MS ||
      config.sampling_interval_ms > SAMPLING_INTERVAL_MAX_MS) {
    return;
  }
  if (!unicast() && hasConfigSeq && (int32_t)(config.config_seq - lastConfigSeq) <= 0) {
    return;
  }
  lastConfigSeq = config.config_seq;
  hasConfigSeq = true;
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
  if (initialized) {
    radioEnd();
  }
  attempted = true;
  lastAttempt = millis();
  WiFi.mode(WIFI_STA);
  esp_err_t startResult = esp_wifi_start();
  if (startResult != ESP_OK) {
    Serial.printf("[espnow] wifi start error=%d\n", startResult);
    return;
  }
  WiFi.disconnect();
  uint8_t channel = findChannel();
  if (!channel || channel > 13) {
    Serial.println("[espnow] channel unavailable");
    return;
  }
  cachedChannel = channel;
  esp_err_t result = esp_wifi_set_channel(channel, WIFI_SECOND_CHAN_NONE);
  if (result != ESP_OK) {
    Serial.printf("[espnow] channel error=%d\n", result);
    return;
  }
#ifdef LOW_POWER
  WiFi.setSleep(true);
#endif
  if (esp_now_init() != ESP_OK) {
    Serial.println("[espnow] init failed");
    return;
  }
  initialized = true;
  result = esp_now_register_send_cb(onSent);
  if (result == ESP_OK) {
    result = esp_now_register_recv_cb(onReceive);
  }
  if (result != ESP_OK) {
    Serial.printf("[espnow] callback error=%d\n", result);
    radioEnd();
    return;
  }
  if (unicast()) {
    memcpy(peer, control, sizeof(peer));
  } else {
    memset(peer, 0xff, sizeof(peer));
  }
  esp_now_peer_info_t info = {};
  memcpy(info.peer_addr, peer, 6);
  info.channel = channel;
  info.encrypt = false;
  result = esp_now_add_peer(&info);
  ready = result == ESP_OK;
  if (!ready) {
    Serial.printf("[espnow] peer error=%d\n", result);
    radioEnd();
  } else {
    retryDelay = 10000;
  }
  Serial.printf("[espnow] channel=%u ready=%d\n", channel, ready);
}

void radioSend(const TelemetryPacket &packet) {
  if (!ready && (!attempted || millis() - lastAttempt >= retryDelay)) {
    radioBegin();
    if (!ready) {
      retryDelay = 30000;
    }
  }
  sent = false;
  sendSuccess = false;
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
  if (ready && unicast() && ESPNOW_CHANNEL == 0) {
    if (sent && sendSuccess) {
      deliveryFailures = 0;
    } else if (++deliveryFailures >= 5) {
      deliveryFailures = 0;
      cachedChannel = 0;
      radioEnd();
#ifndef LOW_POWER
      radioBegin();
#endif
    }
  }
}

void radioEnd() {
  if (initialized) {
    esp_err_t result = esp_now_deinit();
    if (result != ESP_OK) {
      Serial.printf("[espnow] deinit error=%d\n", result);
    }
  }
  initialized = false;
  ready = false;
  esp_err_t result = esp_wifi_stop();
  if (result != ESP_OK && result != ESP_ERR_WIFI_NOT_STARTED) {
    Serial.printf("[espnow] wifi stop error=%d\n", result);
  }
}
