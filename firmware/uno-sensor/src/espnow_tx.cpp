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
RTC_DATA_ATTR static uint32_t interval_ms=0;
RTC_DATA_ATTR static uint8_t cached_channel=0;
static volatile bool sent=false;
static bool ready=false, initialized=false;
static volatile bool persist_interval=false;
static uint8_t peer[6]=CONTROL_MAC;
static void on_sent(const uint8_t *,esp_now_send_status_t status) { Serial.printf("[espnow] send=%s\n",status==ESP_NOW_SEND_SUCCESS?"ok":"failed"); sent=true; }
static void on_receive(const uint8_t *,const uint8_t *data,int len) {
  if(len!=sizeof(ConfigPacket)) return;
  ConfigPacket cfg; memcpy(&cfg,data,sizeof(cfg));
  if(cfg.msg_type!=MSG_CONFIG || cfg.proto_version!=PROTO_VERSION || cfg.sampling_interval_ms<SAMPLING_INTERVAL_MIN_MS || cfg.sampling_interval_ms>SAMPLING_INTERVAL_MAX_MS) return;
  interval_ms=cfg.sampling_interval_ms;
#ifndef LOW_POWER
  persist_interval=true;
#endif
  Serial.printf("[config] interval_ms=%lu\n",(unsigned long)interval_ms);
}
void config_begin() {
  if(interval_ms<SAMPLING_INTERVAL_MIN_MS || interval_ms>SAMPLING_INTERVAL_MAX_MS) {
#ifdef LOW_POWER
    interval_ms=LP_INTERVAL_MS;
#else
    Preferences prefs; if(prefs.begin("sensor",true)) { interval_ms=prefs.getUInt("interval",SAMPLING_INTERVAL_DEFAULT_MS); prefs.end(); } else interval_ms=SAMPLING_INTERVAL_DEFAULT_MS;
#endif
    if(interval_ms<SAMPLING_INTERVAL_MIN_MS || interval_ms>SAMPLING_INTERVAL_MAX_MS) interval_ms=SAMPLING_INTERVAL_DEFAULT_MS;
  }
}
uint32_t sampling_interval() {
#ifndef LOW_POWER
  if(persist_interval) { persist_interval=false; Preferences prefs; if(prefs.begin("sensor",false)) { prefs.putUInt("interval",interval_ms); prefs.end(); } }
#endif
  return interval_ms;
}
void radio_begin() {
  WiFi.mode(WIFI_STA); WiFi.disconnect(); uint8_t channel=ESPNOW_CHANNEL;
  if(!channel) channel=cached_channel;
  if(!channel) { int n=WiFi.scanNetworks(); for(int i=0;i<n;++i) if(WiFi.SSID(i)==WIFI_SSID) { channel=WiFi.channel(i); break; } WiFi.scanDelete(); }
  if(!channel || channel>13) { Serial.println("[espnow] channel unavailable"); return; }
  cached_channel=channel; esp_wifi_set_channel(channel,WIFI_SECOND_CHAN_NONE);
#ifdef LOW_POWER
  WiFi.setSleep(true);
#endif
  if(esp_now_init()!=ESP_OK) { Serial.println("[espnow] init failed"); return; }
  initialized=true;
  esp_now_register_send_cb(on_sent); esp_now_register_recv_cb(on_receive);
  bool zero=true; for(int i=0;i<6;++i) if(peer[i]) zero=false; if(zero) memset(peer,0xff,sizeof(peer));
  esp_now_peer_info_t info={}; memcpy(info.peer_addr,peer,6); info.channel=channel; info.encrypt=false;
  ready=esp_now_add_peer(&info)==ESP_OK; Serial.printf("[espnow] channel=%u ready=%d\n",channel,ready);
}
void radio_send(const TelemetryPacket &p) { sent=false; if(!ready || esp_now_send(peer,(const uint8_t *)&p,sizeof(p))!=ESP_OK) { sent=true; Serial.println("[espnow] send=error"); } }
void radio_wait() { uint32_t start=millis(); while(!sent && millis()-start<50) delay(1); delay(30); }
void radio_end() { if(initialized) esp_now_deinit(); initialized=false; ready=false; WiFi.mode(WIFI_OFF); }
