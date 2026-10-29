#pragma once
#include <stdint.h>
// 1: always on; 2: light sleep with PIR wake; 3: deep sleep with RTC state.
#ifndef LP_STRATEGY
#define LP_STRATEGY 3
#endif
void power_begin(); void power_wait(uint32_t interval); uint32_t power_uptime(); uint32_t power_wake_count(); uint32_t power_previous_awake();
