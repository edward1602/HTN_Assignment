#pragma once
// MOCK DATA: bom snapshot/bien so gia vao CUNG control queue nhu du lieu that, de test TV2 khi chua co TV1/TV3.
// Chi bien dich khi ENABLE_MOCK=1 (env yolouno_mock). Ban phat hanh KHONG co phan nay.
#include "config.h"
#if ENABLE_MOCK
#include <stdint.h>
void mock_begin();                                      // task tu gui moi SNAPSHOT_PERIOD_MS neu autoSend bat
void mock_setSlots(const uint8_t st[3], uint32_t ageMs);// dat trang thai P1..P3 va gui NGAY 1 snapshot
void mock_setAuto(bool on);                             // tat de test timeout 30 s -> UNKNOWN
bool mock_autoOn();
void mock_sendPlate(const char* text, float conf, uint8_t slot = 0);   // slot 1..3 = P1..P3, 0 = khong ro
#endif