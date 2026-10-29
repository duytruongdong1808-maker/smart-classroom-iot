#include "ota.h"
#include <ArduinoOTA.h>
#include <Update.h>
#include <esp_ota_ops.h>
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

static volatile bool active;
static volatile uint32_t progress;
static volatile bool percent;
static bool uploadOk;
static bool authorized;
static volatile bool restartPending;
static volatile uint32_t restartAt;
static uint32_t healthySince;
static uint32_t lastLoop;
static bool marked;

bool otaIsActive() {
  return active;
}

bool otaIsPercent() {
  return percent;
}

uint32_t otaGetProgress() {
  return progress;
}

void otaRegisterHttp(WebServer &server) {
  const char *headers[] = {"X-OTA-Token"};
  server.collectHeaders(headers, 1);
  server.on("/update", HTTP_POST, [&server] {
    if (server.header("X-OTA-Token") != OTA_AUTH_TOKEN || !authorized) {
      authorized = false;
      server.send(403, "text/plain", "Forbidden");
      return;
    }
    authorized = false;
    server.send(uploadOk ? 200 : 500, "text/plain",
                uploadOk ? "Update successful; rebooting" : "Update failed");
    if (uploadOk) {
      restartPending = true;
      restartAt = millis();
    }
    active = false;
  }, [&server] {
    HTTPUpload &upload = server.upload();
    if (upload.status == UPLOAD_FILE_START) {
      authorized = server.header("X-OTA-Token") == OTA_AUTH_TOKEN;
      uploadOk = false;
      if (!authorized) {
        return;
      }
      progress = 0;
      percent = false;
      active = true;
      Serial.println("[ota] HTTP start");
      if (!Update.begin(UPDATE_SIZE_UNKNOWN)) {
        Update.printError(Serial);
      }
    } else if (authorized && upload.status == UPLOAD_FILE_WRITE) {
      if (Update.write(upload.buf, upload.currentSize) != upload.currentSize) {
        Update.printError(Serial);
      }
      Serial.printf("[ota] HTTP bytes=%u\n", upload.totalSize + upload.currentSize);
      progress = upload.totalSize + upload.currentSize;
    } else if (authorized && upload.status == UPLOAD_FILE_END) {
      uploadOk = Update.end(true);
      Serial.printf("[ota] HTTP %s\n", uploadOk ? "complete" : "failed");
    } else if (upload.status == UPLOAD_FILE_ABORTED) {
      Update.abort();
      active = false;
      authorized = false;
      Serial.println("[ota] HTTP aborted");
    }
  });
}

void otaSetup() {
  ArduinoOTA.setHostname("uno-control");
  ArduinoOTA.setPassword(OTA_AUTH_TOKEN);
  ArduinoOTA.onStart([] {
    progress = 0;
    percent = true;
    active = true;
    Serial.println("[ota] start");
  });
  ArduinoOTA.onProgress([](unsigned int current, unsigned int total) {
    unsigned value = total ? (uint64_t(current) * 100 / total) : 0;
    Serial.printf("[ota] progress=%u%%\n", value);
    progress = value;
  });
  ArduinoOTA.onEnd([] {
    Serial.println("[ota] complete");
  });
  ArduinoOTA.onError([](ota_error_t error) {
    active = false;
    Serial.printf("[ota] error=%u\n", error);
  });
}

void otaConnectionChanged(bool connected) {
  if (connected) {
    ArduinoOTA.begin();
  } else {
    ArduinoOTA.end();
  }
}

void otaHandle() {
  ArduinoOTA.handle();
}

void otaLoopBegin() {
  if (lastLoop && uint32_t(millis() - lastLoop) > 2000) {
    healthySince = millis();
  }
  lastLoop = millis();
}

void otaWifiChanged(bool connected) {
  healthySince = connected ? millis() : 0;
}

void otaCheckHealth(bool connected) {
  if (!marked && connected && uint32_t(millis() - healthySince) >= 30000) {
    esp_err_t result = esp_ota_mark_app_valid_cancel_rollback();
    Serial.printf("[ota] mark valid result=%d\n", result);
    marked = true;
  }
  if (restartPending && uint32_t(millis() - restartAt) >= 100) {
    ESP.restart();
  }
}
