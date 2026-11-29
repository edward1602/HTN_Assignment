#include <stdint.h>
#pragma once
void espnow_begin();                 // goi SAU khi WiFi da len (cung kenh voi Sensor)
uint32_t espnow_rxCount();
uint32_t espnow_seenCount();
uint32_t espnow_badCount();
uint32_t espnow_ackOkCount();
uint32_t espnow_ackErrorCount();
