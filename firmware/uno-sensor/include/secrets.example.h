#pragma once
// Copy to secrets.h (git-ignored) and fill in. Placeholders only.
// UNO #1 does not join Wi-Fi; the SSID is only used to find the AP channel for ESP-NOW.
#define WIFI_SSID "your-wifi-ssid"
#define ESPNOW_CHANNEL 0                 // 0 = scan for WIFI_SSID; 1..13 = fixed channel
#define CONTROL_MAC {0, 0, 0, 0, 0, 0}   // UNO #2 STA MAC; all zero = broadcast
#define NODE_ID "uno_sensor_01"
