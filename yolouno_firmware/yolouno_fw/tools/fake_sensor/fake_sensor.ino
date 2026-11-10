// SENSOR GIA (ESP32 thu hai) de TV2 test ESP-NOW khong can cho TV1.
// Phai noi cung router/kenh voi YoloUNO. Dien MAC cua YoloUNO (in ra Serial luc khoi dong) vao YOLO_MAC.
// Serial Monitor: go 1/2/3 de doi trang thai P1..P3 (FREE->OCC->UNK), 'r' de gui lai goi cu (test trung).
#include <WiFi.h>
#include <esp_now.h>
const char* SSID = "YOUR_WIFI_SSID"; const char* PASS = "YOUR_WIFI_PASSWORD";
uint8_t YOLO_MAC[6] = {0x00,0x00,0x00,0x00,0x00,0x00};
struct __attribute__((packed)) SnapshotMsg { uint8_t ver,type,node_id; uint32_t boot_id,frame_seq,age_ms; uint8_t retry,state[3],conf[3]; uint16_t period_ms; };
struct __attribute__((packed)) AckMsg { uint8_t ver,type,node_id; uint32_t boot_id,frame_seq; };
SnapshotMsg m; uint8_t st[3] = {0,0,0}; uint32_t tCap = 0, tLast = 0;
void onAck(const uint8_t*, const uint8_t* d, int n) { if (n == sizeof(AckMsg)) { AckMsg a; memcpy(&a, d, n); Serial.printf("ACK seq=%lu\n", (unsigned long)a.frame_seq); } }
void sendNow(bool retry) {
  m.age_ms = millis() - tCap; m.retry = retry; memcpy(m.state, st, 3);
  esp_now_send(YOLO_MAC, (uint8_t*)&m, sizeof(m));
}
void setup() {
  Serial.begin(115200); WiFi.mode(WIFI_STA); WiFi.begin(SSID, PASS);
  while (WiFi.status() != WL_CONNECTED) delay(200);
  Serial.printf("kenh=%d\n", WiFi.channel());
  esp_now_init(); esp_now_register_recv_cb(onAck);
  esp_now_peer_info_t p{}; memcpy(p.peer_addr, YOLO_MAC, 6); p.channel = 0; esp_now_add_peer(&p);
  m = {1, 1, 1, (uint32_t)esp_random(), 0, 0, 0, {0,0,0}, {90,90,90}, 5000};
  tCap = millis();
}
void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c >= '1' && c <= '3') { st[c - '1'] = (st[c - '1'] + 1) % 3; Serial.printf("P%c=%u\n", c, st[c - '1']); }
    if (c == 'r') sendNow(true);
  }
  if (millis() - tLast >= 5000) { tLast = millis(); tCap = millis(); m.frame_seq++; sendNow(false); }
}
