#include "espnow_rx.h"
#include <Arduino.h>
#include <esp_now.h>
#include "control.h"
#include "gateway.h"
#include "json_utils.h"

static constexpr uint32_t STALE_MIN_MS = 10000;

struct Received {
  TelemetryPacket packet;
  uint8_t mac[6];
  uint32_t at;
};

static QueueHandle_t rxQueue;
static QueueHandle_t configQueue;
static SemaphoreHandle_t configMutex;
static TaskHandle_t configTask;
static TelemetryPacket latest = {};
static uint8_t sensorMac[6];
static uint8_t configMac[6];
static bool haveTelemetry;
static bool haveSeq;
static bool configHasMac;
static bool sensorExpired = true;
static uint32_t receivedAt;
static uint32_t rxCount;
static uint32_t lostCount;
static uint32_t dupCount;
static uint32_t lastSeq;
static uint32_t lastUptime;
static uint32_t configSeq;
static uint32_t pendingInterval;

bool espnowHasTelemetry() {
  return haveTelemetry;
}

// A low-power sensor reports only every sampling interval, so allow 2.5 intervals
// before calling its data stale (contract section 0).
static uint32_t staleAfterMs() {
  uint32_t scaled = latest.sampling_interval_ms / 2 * 5;
  return scaled > STALE_MIN_MS ? scaled : STALE_MIN_MS;
}

bool espnowStale() {
  return sensorExpired || !haveTelemetry || uint32_t(millis() - receivedAt) > staleAfterMs();
}

void espnowExpire() {
  if (espnowStale()) {
    sensorExpired = true;
  }
}

uint32_t espnowAge() {
  return uint32_t(millis() - receivedAt);
}

uint32_t espnowReceived() {
  return rxCount;
}

uint32_t espnowLost() {
  return lostCount;
}

const TelemetryPacket &espnowLatest() {
  return latest;
}

void espnowTelemetryJson(JsonObject object, const TelemetryPacket &packet) {
  object["proto_version"] = packet.proto_version;
  object["node_id"] = packet.node_id;
  object["sequence"] = packet.sequence;
  object["sample_uptime_ms"] = packet.sample_uptime_ms;
  if (packet.flags & TF_TEMP_VALID) {
    object["temperature"] = packet.temperature;
    object["humidity"] = packet.humidity;
  } else {
    object["temperature"] = nullptr;
    object["humidity"] = nullptr;
  }
  if (packet.flags & TF_LIGHT_VALID) {
    object["light_raw"] = packet.light_raw;
  } else {
    object["light_raw"] = nullptr;
  }
  object["pir"] = bool(packet.pir);
  if ((packet.flags & TF_TINYML_VALID) && packet.tinyml_prediction <= TINYML_UNCERTAIN) {
    const char *labels[] = {"IDLE", "ACTIVE", "UNCERTAIN"};
    object["tinyml_prediction"] = labels[packet.tinyml_prediction];
    object["tinyml_confidence"] = packet.tinyml_confidence;
  } else {
    object["tinyml_prediction"] = nullptr;
    object["tinyml_confidence"] = nullptr;
  }
  object["sampling_interval_ms"] = packet.sampling_interval_ms;
  object["low_power"] = bool(packet.flags & TF_LOW_POWER);
  if (packet.battery_mv) {
    object["battery_mv"] = packet.battery_mv;
  } else {
    object["battery_mv"] = nullptr;
  }
  object["wake_count"] = packet.wake_count;
  object["awake_ms"] = packet.awake_ms;
}

static void queueConfigSender(const uint8_t *mac) {
  if (xQueueSend(configQueue, mac, 0) == pdTRUE) {
    xTaskNotifyGive(configTask);
  }
}

static void configSender(void *) {
  uint8_t mac[6];
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    while (xQueueReceive(configQueue, mac, 0) == pdTRUE) {
      xSemaphoreTake(configMutex, portMAX_DELAY);
      if (pendingInterval && !configHasMac) {
        memcpy(configMac, mac, 6);
        configHasMac = true;
      }
      if (pendingInterval && configHasMac && memcmp(configMac, mac, 6) == 0) {
        esp_now_peer_info_t peer = {};
        memcpy(peer.peer_addr, configMac, 6);
        peer.channel = 0;
        peer.encrypt = false;
        if (!esp_now_is_peer_exist(configMac) && esp_now_add_peer(&peer) != ESP_OK) {
          Serial.println("[espnow] peer add failed");
        } else {
          ConfigPacket packet = {MSG_CONFIG, PROTO_VERSION, configSeq, pendingInterval};
          int result = esp_now_send(configMac, (uint8_t *)&packet, sizeof(packet));
          Serial.printf("[espnow] config seq=%lu interval=%lu result=%d\n",
                        (unsigned long)configSeq, (unsigned long)pendingInterval, result);
        }
      }
      xSemaphoreGive(configMutex);
    }
  }
}

void espnowSetInterval(uint32_t interval) {
  xSemaphoreTake(configMutex, portMAX_DELAY);
  pendingInterval = interval;
  ++configSeq;
  configHasMac = haveTelemetry;
  if (configHasMac) {
    memcpy(configMac, sensorMac, 6);
    queueConfigSender(configMac);
  }
  xSemaphoreGive(configMutex);
}

static void onReceive(const uint8_t *mac, const uint8_t *data, int len) {
  if (len != sizeof(TelemetryPacket)) {
    return;
  }
  Received received;
  memcpy(&received.packet, data, sizeof(received.packet));
  if (received.packet.msg_type != MSG_TELEMETRY || received.packet.proto_version != PROTO_VERSION) {
    return;
  }
  memcpy(received.mac, mac, 6);
  received.at = millis();
  queueConfigSender(mac);
  xQueueSend(rxQueue, &received, 0);
}

void espnowBegin() {
  rxQueue = xQueueCreate(16, sizeof(Received));
  configQueue = xQueueCreate(16, 6);
  configMutex = xSemaphoreCreateMutex();
  xTaskCreate(configSender, "configSender", 4096, nullptr, 3, &configTask);
  if (esp_now_init() == ESP_OK) {
    esp_now_register_recv_cb(onReceive);
    Serial.println("[espnow] ready");
  } else {
    Serial.println("[espnow] init failed");
  }
}

void espnowProcess() {
  Received received;
  while (xQueueReceive(rxQueue, &received, 0) == pdTRUE) {
    received.packet.node_id[NODE_ID_LEN - 1] = '\0';
    if (haveSeq && received.packet.sample_uptime_ms < lastUptime) {
      haveSeq = false;
    }
    if (haveSeq && received.packet.sequence <= lastSeq) {
      ++dupCount;
      Serial.printf("[espnow] dup seq=%lu count=%lu\n",
                    (unsigned long)received.packet.sequence, (unsigned long)dupCount);
      continue;
    }
    if (haveSeq && received.packet.sequence - lastSeq > 1) {
      lostCount += received.packet.sequence - lastSeq - 1;
    }
    if (!haveSeq || received.packet.sequence > lastSeq) {
      lastSeq = received.packet.sequence;
      lastUptime = received.packet.sample_uptime_ms;
      haveSeq = true;
    }
    latest = received.packet;
    memcpy(sensorMac, received.mac, 6);
    haveTelemetry = true;
    receivedAt = received.at;
    sensorExpired = uint32_t(millis() - received.at) > staleAfterMs();
    ++rxCount;
    if (latest.pir || ((latest.flags & TF_TINYML_VALID) && latest.tinyml_prediction == TINYML_ACTIVE)) {
      controlObserveOccupancy(receivedAt);
    }
    xSemaphoreTake(configMutex, portMAX_DELAY);
    bool confirmed = pendingInterval && configHasMac &&
                     memcmp(configMac, received.mac, 6) == 0 &&
                     latest.sampling_interval_ms == pendingInterval;
    if (confirmed) {
      pendingInterval = 0;
    }
    xSemaphoreGive(configMutex);
    if (confirmed) {
      Serial.println("[espnow] config confirmed");
    }
    JsonDocument document;
    espnowTelemetryJson(document.to<JsonObject>(), latest);
    gatewayTelemetry(jsonString(document));
    Serial.printf("[espnow] rx seq=%lu lost=%lu\n", (unsigned long)latest.sequence, (unsigned long)lostCount);
  }
}
