// UART JSON 115200 8N1, moi ban tin 1 dong ket thuc '\n' (toi da 511 ky tu + '\n'). KHONG truyen JPEG.
// Schema theo protocol.py cua TV3 (Gateway).
//   Luong nhan: UART ISR (driver ESP-IDF) -> event queue -> uart task -> tien xu ly -> control queue
//   TV2 -> PC: hello, heartbeat, slots, io_state, command_result
//   PC -> TV2: hello, heartbeat, plate_result, command
//
// Hai che do duong truyen toi PC (chon bang PC_LINK_USB trong config.h):
//   PC_LINK_USB = 1 : di qua CAP USB cua board (Serial / USB CDC). Khong can module USB-UART.
//                     LOG (log chan doan) bi TAT de khong lan vao dong JSON.
//   PC_LINK_USB = 0 : UART1 (driver ESP-IDF) qua module USB-UART o GPIO17/18. LOG van ra USB.
#include "uart_link.h"
#include "config.h"
#include "slot_manager.h"
#include "gate_fsm.h"
#include "cmd_handler.h"
#include "control.h"
#include "preprocess.h"
#include "status.h"
#include <ArduinoJson.h>
#if !PC_LINK_USB
#include <driver/uart.h>
#define UART_PORT UART_NUM_1
static QueueHandle_t s_evq = nullptr;
#endif

static SemaphoreHandle_t s_tx = nullptr, s_pl = nullptr;
static volatile uint32_t s_lastPcRx = 0;
static volatile bool s_pcSeen = false;
static PlateInfo s_plate{};                       // bien so gan nhat (ke ca khi PC khong noi o nao)
static PlateInfo s_slotPlate[SLOT_COUNT]{};      // bien so theo tung o (PC gui kem slot P1..P3)

// ---------------- Gui ----------------
static void sendDoc(const JsonDocument& d) {
  if (d.overflowed()) { LOG("[uart] ban tin tran bo nho, bo\n"); return; }
  if (measureJson(d) >= UART_LINE_MAX) { LOG("[uart] ban tin dai >= %d ky tu (TV3 se tu choi), bo\n", UART_LINE_MAX); return; }
  char out[UART_LINE_MAX + 2];
  size_t n = serializeJson(d, out, UART_LINE_MAX);
  out[n++] = '\n';
  xSemaphoreTake(s_tx, portMAX_DELAY);                     // moi dong 1 lan, khong xen ke giua cac task
#if PC_LINK_USB
  // Chua co PC mo cong (DTR chua len) hoac bo dem day -> bo qua, KHONG cho (tranh treo control task).
  if (Serial && Serial.availableForWrite() >= (int)n) Serial.write((const uint8_t*)out, n);
#else
  uart_write_bytes(UART_PORT, out, n);
#endif
  xSemaphoreGive(s_tx);
}
static void sendHello() {
  StaticJsonDocument<128> d;
  d["type"] = "hello"; d["role"] = "yolouno"; d["uptime_ms"] = millis();
  sendDoc(d);
}
static void sendHeartbeat() {
  StaticJsonDocument<96> d;
  d["type"] = "heartbeat"; d["uptime_ms"] = millis();
  sendDoc(d);
}

// slots: {"type","frame_id":{node_id,boot_id,frame_seq},"age_ms","slots":{"P1":{"state","conf"},...}}
// conf theo thang 0..1. Chua co snapshot nao -> KHONG gui (TV3 bat buoc frame_id + age_ms).
void uart_sendSlots() {
  FrameId f; uint32_t age;
  if (!slots_lastFrame(&f, &age)) return;
  StaticJsonDocument<768> d;
  d["type"] = "slots";
  JsonObject fo = d.createNestedObject("frame_id");
  fo["node_id"] = f.node; fo["boot_id"] = f.boot; fo["frame_seq"] = f.seq;
  d["age_ms"] = age;
  JsonObject so = d.createNestedObject("slots");
  static const char* kName[SLOT_COUNT] = {"P1", "P2", "P3"};
  for (int i = 0; i < SLOT_COUNT; i++) {
    JsonObject e = so.createNestedObject(kName[i]);
    e["state"] = slots_stateName(slots_state(i));
    e["conf"] = slots_conf(i) / 100.0;
  }
  d["free"] = slots_countFree();                           // truong them, TV3 bo qua
  sendDoc(d);
}

// io_state: cac truong o CAP TREN CUNG (TV3 bat buoc "gate")
void uart_sendIoState() {
  StaticJsonDocument<1024> d;
  JsonObject root = d.to<JsonObject>();
  root["type"] = "io_state";
  status_fill(root, false);
  sendDoc(d);
}

bool uart_pcOnline() { return s_pcSeen && (uint32_t)(millis() - s_lastPcRx) < PC_TIMEOUT_MS; }
bool uart_getPlate(PlateInfo* p) {
  xSemaphoreTake(s_pl, portMAX_DELAY); *p = s_plate; xSemaphoreGive(s_pl); return p->valid;
}
bool uart_getSlotPlate(int slot, PlateInfo* p) {
  if (slot < 0 || slot >= SLOT_COUNT) return false;
  xSemaphoreTake(s_pl, portMAX_DELAY); *p = s_slotPlate[slot]; xSemaphoreGive(s_pl); return p->valid;
}
void uart_setPlate(const PlateInfo& p) {
  xSemaphoreTake(s_pl, portMAX_DELAY);
  s_plate = p;
  if (p.slot >= 1 && p.slot <= SLOT_COUNT) s_slotPlate[p.slot - 1] = p;   // moi o giu bien so rieng, khong de o khac ghi de
  xSemaphoreGive(s_pl);
}

// Xe roi o (OCCUPIED -> FREE) thi xoa bien so cua o do. Bien so den truoc snapshot (o van FREE) duoc giu lai.
static void clearPlatesOfLeftSlots() {
  static SlotState prev[SLOT_COUNT] = {SLOT_UNKNOWN, SLOT_UNKNOWN, SLOT_UNKNOWN};
  for (int i = 0; i < SLOT_COUNT; i++) {
    SlotState s = slots_state(i);
    if (prev[i] == SLOT_OCCUPIED && s == SLOT_FREE) {
      xSemaphoreTake(s_pl, portMAX_DELAY); s_slotPlate[i] = PlateInfo{}; xSemaphoreGive(s_pl);
    }
    if (s != SLOT_UNKNOWN) prev[i] = s;                    // UNKNOWN khong lam mat thong tin "dang co xe"
  }
}

// ---------------- Nhan ----------------
// command_result: result = APPLIED | REJECTED (TV3); code = ma chi tiet (OK, ALREADY, REJECTED_FULL, ...)
static void replyCommand(const char* id, CmdResult r, bool dup) {
  StaticJsonDocument<384> o;
  o["type"] = "command_result";
  o["command_id"] = id;
  o["result"] = (r == CMD_OK || r == CMD_ALREADY) ? "APPLIED" : "REJECTED";
  o["code"] = cmd_resultName(r);
  o["duplicate"] = dup;
  o["gate"] = gate_stateName();
  sendDoc(o);
  uart_sendIoState();
}

static void handleLine(const char* line, size_t n) {
  StaticJsonDocument<768> d;
  if (deserializeJson(d, line, n)) { LOG("[uart] JSON loi\n"); return; }
  const char* type = d["type"] | "";
  s_lastPcRx = millis(); s_pcSeen = true;

  if (!strcmp(type, "hello")) {                 // PC (re)ket noi: gui trang thai HIEN TAI, khong phat lai lenh cu
    sendHello();
    control_postPcHello();
  } else if (!strcmp(type, "heartbeat")) {
    // chi can cap nhat s_lastPcRx
  } else if (!strcmp(type, "plate_result")) {
    PlateInfo p;
    if (pre_plate(d, &p)) control_postPlate(p);
  } else if (!strcmp(type, "command")) {
    const char* rawId = d["command_id"] | "";
    if (!rawId[0]) { LOG("[uart] lenh thieu command_id, bo qua\n"); return; }          // TV3 cung se bo ban tin khong co ID
    if (strlen(rawId) >= CMD_ID_LEN) { replyCommand(rawId, CMD_BAD_COMMAND, false); return; }   // ID qua dai: khong cat
    Command c;
    if (!pre_command(d, &c)) { replyCommand(c.id, CMD_BAD_COMMAND, false); return; }
    CmdResult r = CMD_ERROR; bool dup = false;
    if (!control_submitCommand(c, &r, &dup, 1000)) r = CMD_ERROR;   // day / timeout
    replyCommand(c.id, r, dup);
  }
}

static char   s_line[UART_LINE_MAX];
static size_t s_len = 0;
static bool   s_over = false;

static void feed(const uint8_t* b, int n) {
  for (int i = 0; i < n; i++) {
    char ch = (char)b[i];
    if (ch == '\n') {
      if (!s_over && s_len > 0) { s_line[s_len] = 0; handleLine(s_line, s_len); }
      s_len = 0; s_over = false;
    } else if (ch != '\r') {
      if (s_len < sizeof(s_line) - 1) s_line[s_len++] = ch; else s_over = true;
    }
  }
}

static uint32_t ioSig() {
  GateInfo g; gate_getInfo(&g);
  return (uint32_t)g.state | (g.pending << 4) | (g.available << 8) | (g.inBlocked << 12) | (g.outBlocked << 13)
       | (g.denied << 14) | (g.autoMode << 15) | (g.inFault << 16) | (g.outFault << 17);
}

static void taskUart(void*) {
  uint8_t buf[128];
  uint32_t tHb = 0, tIo = 0, lastSig = ioSig();
  sendHello();
  for (;;) {
#if PC_LINK_USB
    // USB CDC: khong co event queue, hoi bo dem nhan moi 5 ms
    int avail = Serial.available();
    while (avail > 0) {
      int n = Serial.readBytes(buf, avail < (int)sizeof(buf) ? avail : (int)sizeof(buf));
      if (n <= 0) break;
      feed(buf, n);
      avail -= n;
    }
    vTaskDelay(pdMS_TO_TICKS(5));
#else
    uart_event_t ev;
    if (xQueueReceive(s_evq, &ev, pdMS_TO_TICKS(50)) == pdTRUE) {   // ngat UART -> su kien
      switch (ev.type) {
        case UART_DATA: {
          size_t left = ev.size;
          while (left > 0) {
            int n = uart_read_bytes(UART_PORT, buf, left < sizeof(buf) ? left : sizeof(buf), pdMS_TO_TICKS(20));
            if (n <= 0) break;
            feed(buf, n);
            left -= n;
          }
          break;
        }
        case UART_FIFO_OVF:
        case UART_BUFFER_FULL:
          LOG("[uart] tran bo dem, xoa\n");
          uart_flush_input(UART_PORT); xQueueReset(s_evq); s_len = 0; s_over = false;
          break;
        default: break;
      }
    }
#endif
    clearPlatesOfLeftSlots();
    uint32_t now = millis();
    if (now - tHb >= HEARTBEAT_MS) { tHb = now; sendHeartbeat(); }
    uint32_t sig = ioSig();
    if (sig != lastSig || now - tIo >= 2000) { lastSig = sig; tIo = now; uart_sendIoState(); }
  }
}

void uart_begin() {
  s_tx = xSemaphoreCreateMutex(); s_pl = xSemaphoreCreateMutex();
#if PC_LINK_USB
  // Serial.begin() da duoc goi trong setup() (main.cpp). Dung chung cap USB, khong can driver UART1.
  Serial.setTimeout(5);
#else
  uart_config_t cfg = {};
  cfg.baud_rate = UART_BAUD;
  cfg.data_bits = UART_DATA_8_BITS;
  cfg.parity = UART_PARITY_DISABLE;
  cfg.stop_bits = UART_STOP_BITS_1;
  cfg.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
  cfg.source_clk = UART_SCLK_APB;
  uart_driver_install(UART_PORT, 1024, 1024, 20, &s_evq, 0);       // rx 1024, tx 1024, 20 su kien
  uart_param_config(UART_PORT, &cfg);
  uart_set_pin(UART_PORT, PIN_UART_TX, PIN_UART_RX, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);  // 3,3 V, TX<->RX cheo, GND chung
#endif
  xTaskCreatePinnedToCore(taskUart, "uart", 6144, nullptr, 2, nullptr, 1);
}