#pragma once
#include <Arduino.h>
#include <WebServer.h>

void otaSetup();
void otaRegisterHttp(WebServer &server);
void otaConnectionChanged(bool connected);
void otaHandle();
void otaLoopBegin();
void otaWifiChanged(bool connected);
void otaCheckHealth(bool connected);
bool otaIsActive();
bool otaIsPercent();
uint32_t otaGetProgress();
