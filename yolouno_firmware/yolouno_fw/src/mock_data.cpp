#include "mock_data.h"
#if ENABLE_MOCK
#include "types.h"
#include "control.h"
#include "uart_link.h"
#include <string.h>
#include <esp_system.h>

static uint8_t  s_st[SLOT_COUNT] = {SLOT_FREE, SLOT_FREE, SLOT_FREE};
static uint32_t s_boot = 0, s_seq = 0;
static volatile bool s_auto = true;
static SemaphoreHandle_t s_mx = nullptr;

static void sendSnapshot(uint32_t ageMs) {
  SnapshotMsg m{};
  m.ver = MSG_VER; m.type = MSG_SNAPSHOT; m.node_id = SENSOR_NODE_ID;
  xSemaphoreTake(s_mx, portMAX_DELAY);
  m.boot_id = s_boot; m.frame_seq = ++s_seq;
  for (int i = 0; i < SLOT_COUNT; i++) { m.state[i] = s_st[i]; m.conf[i] = (s_st[i] == SLOT_UNKNOWN) ? 0 : 90; }
  xSemaphoreGive(s_mx);
  m.age_ms = ageMs; m.retry = 0; m.period_ms = SNAPSHOT_PERIOD_MS;
  control_postSnapshot(m, millis());                    // cung duong vao voi goi ESP-NOW that (sau tien xu ly)
}

void mock_setSlots(const uint8_t st[3], uint32_t ageMs) {
  xSemaphoreTake(s_mx, portMAX_DELAY);
  for (int i = 0; i < SLOT_COUNT; i++) s_st[i] = st[i] > SLOT_UNKNOWN ? (uint8_t)SLOT_UNKNOWN : st[i];
  xSemaphoreGive(s_mx);
  sendSnapshot(ageMs);
}
void mock_setAuto(bool on) { s_auto = on; }
bool mock_autoOn() { return s_auto; }

void mock_sendPlate(const char* text, float conf, uint8_t slot) {
  PlateInfo p{};
  p.slot = (slot >= 1 && slot <= 3) ? slot : 0;
  strlcpy(p.text, text, sizeof(p.text));
  p.conf = conf < 0 ? 0 : (conf > 1 ? 1 : conf);
  p.readable = p.text[0] != 0; p.rxMs = millis(); p.valid = true;
  control_postPlate(p);
}

static void taskMock(void*) {
  uint32_t t = millis();
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(100));
    if (s_auto && (uint32_t)(millis() - t) >= SNAPSHOT_PERIOD_MS) { t = millis(); sendSnapshot(300); }
  }
}

void mock_begin() {
  s_mx = xSemaphoreCreateMutex();
  s_boot = esp_random();
  xTaskCreatePinnedToCore(taskMock, "mock", 3072, nullptr, 1, nullptr, 0);
  LOG("[mock] BAT: web co bang gia lap Sensor/bien so\n");
}
#endif