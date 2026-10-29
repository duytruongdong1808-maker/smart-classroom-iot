#pragma once
#include <stdint.h>

// 1: always on; 2: light sleep with PIR wake; 3: deep sleep with RTC state.
#ifndef LP_STRATEGY
#define LP_STRATEGY 3
#endif

void powerBegin();
void powerWait(uint32_t interval);
uint32_t powerUptime();
uint32_t powerWakeCount();
uint32_t powerPreviousAwake();
