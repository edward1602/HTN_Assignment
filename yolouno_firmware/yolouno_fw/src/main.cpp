// Firmware YoloUNO (TV2) - Smart Parking
//   ESP-NOW cb -> queue -> espnow task -> tien xu ly -+
//   UART ISR -> event queue -> uart task -> tien xu ly +--> CONTROL queue -> control task -> thiet bi
//   Web / mock --------------------------------------+
#include <Arduino.h>
#include <WiFi.h>
#include "config.h"
#include "slot_manager.h"
#include "gate_sensors.h"
#include "gate_fsm.h"
#include "servo.h"
#include "cmd_handler.h"
#include "ui.h"
#include "ota.h"
#include "uart_link.h"
#include "espnow_rx.h"
#include "web_server.h"
#include "control.h"
#include "mock_data.h"
 
static void taskUi(void*) {                   // 100 ms: LED + OLED (+ OTA khi an toan)
  for (;;) { ui_tick(); ota_poll(); vTaskDelay(pdMS_TO_TICKS(100)); }
}
 
void setup() {
  // HWCDC mac dinh chi 256 B TX: io_state ~300 B se khong bao gio gui duoc. Phai dat TRUOC begin().
  Serial.setTxBufferSize(1024);
  Serial.setTxTimeoutMs(20);                  // PC khong doc thi write() chi cho toi da ~20 ms
  Serial.begin(115200);                       // log chan doan (USB), khong phai UART toi PC
  delay(300);
  LOG("\n=== YoloUNO Smart Parking (TV2) ===\n");
 
  slots_init(); cmd_init(); gate_init();
  servo_init();                               // giu vi tri DONG, khong tu phat lenh chuyen dong
  gs_init(); ui_init();
 
  net_begin();                                // WiFi len truoc, roi moi ESP-NOW (cung kenh)
  ota_begin();
 
  control_begin();                            // control queue + control task (gate_fsm + servo chay o day)
  uart_begin();
  espnow_begin();
  web_begin();
#if ENABLE_MOCK
  mock_begin();
#endif
 
  xTaskCreatePinnedToCore(taskUi, "ui", 4096, nullptr, 1, nullptr, 1);
}
 
void loop() {                                 
  LOG("[net] Web AP: http://%s", WiFi.softAPIP().toString().c_str());
  if (WiFi.status() == WL_CONNECTED) {
    LOG(" | STA: http://%s | kenh=%d\n", WiFi.localIP().toString().c_str(), WiFi.channel());
  } else {
    LOG(" | STA mat ket noi | kenh=%d\n", WiFi.channel());
  }
  vTaskDelay(pdMS_TO_TICKS(5000));
}
