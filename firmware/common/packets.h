#pragma once
// ESP-NOW packet definitions shared by UNO #1 and UNO #2.
// Field meanings live in docs/api-contract.md (single source of truth).
#include <stddef.h>
#include <stdint.h>

#define PROTO_VERSION 1
#define NODE_ID_LEN 16

enum MsgType : uint8_t {
  MSG_TELEMETRY = 1, // UNO #1 -> UNO #2
  MSG_CONFIG = 2,    // UNO #2 -> UNO #1 (set_sampling_interval)
};

enum TinyMlLabel : uint8_t {
  TINYML_IDLE = 0,
  TINYML_ACTIVE = 1,
  TINYML_UNCERTAIN = 2,
  TINYML_NONE = 255, // inference unavailable -> null in JSON
};

// TelemetryPacket.flags bits
#define TF_TEMP_VALID (1u << 0)   // temperature + humidity valid (DHT20 read OK)
#define TF_LIGHT_VALID (1u << 1)  // light_raw valid
#define TF_TINYML_VALID (1u << 2) // tinyml_prediction/confidence valid
#define TF_LOW_POWER (1u << 3)    // sender runs the Topic 10 low-power build

#pragma pack(push, 1)
struct TelemetryPacket {
  uint8_t msg_type;      // MSG_TELEMETRY
  uint8_t proto_version; // PROTO_VERSION
  char node_id[NODE_ID_LEN]; // NUL-terminated, e.g. "uno_sensor_01"
  uint32_t sequence;         // monotonic per node, survives deep sleep (RTC memory)
  uint32_t sample_uptime_ms; // ms since cold boot, including deep-sleep time
  float temperature;         // deg C
  float humidity;            // %RH
  int16_t light_raw;         // 12-bit ADC 0..4095
  uint8_t pir;               // 0/1
  uint8_t flags;             // TF_* bits
  uint8_t tinyml_prediction; // TinyMlLabel
  float tinyml_confidence;   // 0..1
  uint32_t sampling_interval_ms; // interval the sender currently uses
  // Topic 10 (low-power) diagnostics; 0 when unknown / not applicable.
  uint16_t battery_mv;
  uint32_t wake_count;       // deep-sleep wake-ups since cold boot
  uint32_t awake_ms;         // awake time of the previous duty cycle
};

struct ConfigPacket {
  uint8_t msg_type;      // MSG_CONFIG
  uint8_t proto_version; // PROTO_VERSION
  uint32_t config_seq;
  uint32_t sampling_interval_ms; // 1000..600000
};
#pragma pack(pop)

static_assert(sizeof(TelemetryPacket) <= 250, "ESP-NOW payload limit");
static_assert(sizeof(ConfigPacket) <= 250, "ESP-NOW payload limit");

#define SAMPLING_INTERVAL_MIN_MS 1000u
#define SAMPLING_INTERVAL_MAX_MS 600000u
#define SAMPLING_INTERVAL_DEFAULT_MS 2000u
