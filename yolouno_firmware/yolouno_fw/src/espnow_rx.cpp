// ESP-NOW: receive callback -> queue -> ESP-NOW task -> tien xu ly -> control queue
// APP_ACK chi gui khi goi hop le VA da vao duoc control queue (queue day -> khong ACK -> Sensor gui lai).
// Goi trung / goi cu van duoc ACK (control task se bo qua, khong lam moi tuoi du lieu).
//Đia chỉ mac: esp32= DC:DA:0C:18:E7:48
#include "espnow_rx.h"
#include "config.h"
#include "types.h"
#include "preprocess.h"
#include "control.h"
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>

struct RxItem { uint8_t mac[6]; uint8_t len; uint8_t data[40]; uint32_t rxMs; };
static QueueHandle_t s_q = nullptr;
static volatile uint32_t s_seen = 0, s_rx = 0, s_bad = 0;
static volatile uint32_t s_ackOk = 0, s_ackError = 0;

// Callback chay trong task WiFi: CHI day vao queue, khong xu ly nang
static void onRecv(const uint8_t* mac, const uint8_t* data, int len) {
  s_seen++;
  if (len <= 0 || len > (int)sizeof(RxItem::data)) { s_bad++; return; }
  RxItem it;
  memcpy(it.mac, mac, 6);
  it.len = (uint8_t)len;
  memcpy(it.data, data, len);
  it.rxMs = millis();
  if (xQueueSend(s_q, &it, 0) != pdTRUE) s_bad++;
}

static void sendAck(const uint8_t* mac, const SnapshotMsg& m) {
  if (!esp_now_is_peer_exist(mac)) {
    esp_now_peer_info_t p{};
    memcpy(p.peer_addr, mac, 6);
    p.channel = 0;            // dung kenh hien tai cua WiFi
    p.ifidx = WIFI_IF_AP;     // YoloUNO chay AP-only
    p.encrypt = false;
    if (esp_now_add_peer(&p) != ESP_OK) {
      s_ackError++;
      LOG("[espnow] add peer loi\n");
      return;
    }
  }
  ParkingNowAck a{PARKING_NOW_MAGIC, PARKING_NOW_VERSION, PARKING_NOW_ACK,
                  m.boot_id, m.frame_seq};
  if (esp_now_send(mac, (uint8_t*)&a, sizeof(a)) == ESP_OK) s_ackOk++;
  else s_ackError++;
}

static void taskEspnow(void*) {
  RxItem it;
  for (;;) {
    if (xQueueReceive(s_q, &it, portMAX_DELAY) != pdTRUE) continue;

    SnapshotMsg m;
    PreResult pr = pre_snapshot(it.mac, it.data, it.len, &m);          // tien xu ly
    if (pr != PRE_OK) { s_bad++; LOG("[espnow] goi khong hop le (%d), khong ACK\n", pr); continue; }

    if (!control_postSnapshot(m, it.rxMs)) continue;                   // control queue day: khong ACK
    s_rx++;
    sendAck(it.mac, m);
  }
}

uint32_t espnow_rxCount() { return s_rx; }
uint32_t espnow_seenCount() { return s_seen; }
uint32_t espnow_badCount() { return s_bad; }
uint32_t espnow_ackOkCount() { return s_ackOk; }
uint32_t espnow_ackErrorCount() { return s_ackError; }

void espnow_begin() {
  s_q = xQueueCreate(8, sizeof(RxItem));
  if (esp_now_init() != ESP_OK) { LOG("[espnow] init loi\n"); return; }
  esp_now_register_recv_cb(onRecv);
  xTaskCreatePinnedToCore(taskEspnow, "espnow", 4096, nullptr, 4, nullptr, 0);
  LOG("[espnow] san sang, MAC=%s kenh=%d\n", WiFi.macAddress().c_str(), WiFi.channel());
}
