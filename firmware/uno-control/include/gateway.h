#pragma once
#include <Arduino.h>

void gatewayBegin();
void gatewayState(const String &json);
void gatewayTelemetry(const String &json);
void gatewayAck(const String &json);
bool gatewayCommand(String &json);
bool gatewayOnline();
