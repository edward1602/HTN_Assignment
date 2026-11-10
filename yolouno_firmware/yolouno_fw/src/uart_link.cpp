// UART JSON 115200 8N1, moi ban tin 1 dong ket thuc '\n'. KHONG truyen JPEG.
//   Luong nhan: UART ISR (driver ESP-IDF) -> event queue -> uart task -> tien xu ly -> control queue
//   TV2 -> PC: hello, heartbeat, slots, io_state, command_result
//   PC -> TV2: hello, heartbeat, plate_result, command
#include "uart_link.h"
#include "config.h"
#include "slot_manager.h"
#include "gate_fsm.h"
#include "cmd_handler.h"
#include "control.h"
#include "preprocess.h"
#include "status.h"
#include <ArduinoJson.h>
#include <driver/uart.h>

#define UART_PORT UART_NUM_1

static QueueHandle_t s_evq = nullptr;
static SemaphoreHandle_t s_tx = nullptr, s_pl = nullptr;
static volatile uint32_t s_lastPcRx = 0;
static volatile bool s_pcSeen = false;
static PlateInfo s_plate{};

// ---------------- Gui ----------------
static void sendDoc(const JsonDocument& d) {
  char out[UART_LINE_MAX + 2];
  size_t n = serializeJson(d, out, UART_LINE_MAX);
  out[n++] = '\n';
  xSemaphoreTake(s_tx, portMAX_DELAY);                     // moi dong 1 lan, khong xen ke giua cac task
  uart_write_bytes(UART_PORT, out, n);
  xSemaphoreGive(s_tx);
}
static void sendType(const char* t) { StaticJsonDocument<96> d; d["type"] = t; d["uptime_ms"] = millis(); sendDoc(d); }

void uart_sendSlots() {
  StaticJsonDocument<512> d;
  d["type"] = "slots";
  FrameId f; uint32_t age;
  if (slots_lastFrame(&f, &age)) {
    JsonObject o = d.createNestedObject("frame_id");
    o["node"] = f.node; o["boot"] = f.boot; o["seq"] = f.seq;
    d["age_ms"] = age;
  }
  JsonArray s = d.createNestedArray("slots"), c = d.createNestedArray("conf");
  for (int i = 0; i < SLOT_COUNT; i++) { s.add(slots_stateName(slots_state(i))); c.add(slots_conf(i)); }
  d["free"] = slots_countFree();
  sendDoc(d);
}
void uart_sendIoState() {
  StaticJsonDocument<512> d;
  d["type"] = "io_state";
  status_fill(d.to<JsonObject>().createNestedObject("io"), false);
  sendDoc(d);
}

bool uart_pcOnline() { return s_pcSeen && (uint32_t)(millis() - s_lastPcRx) < PC_TIMEOUT_MS; }
bool uart_getPlate(PlateInfo* p) {
  xSemaphoreTake(s_pl, portMAX_DELAY); *p = s_plate; xSemaphoreGive(s_pl); return p->valid;
}
void uart_setPlate(const PlateInfo& p) {
  xSemaphoreTake(s_pl, portMAX_DELAY); s_plate = p; xSemaphoreGive(s_pl);
}

// ---------------- Nhan ----------------
static void replyCommand(const char* id, CmdResult r, bool dup) {
  StaticJsonDocument<256> o;
  o["type"] = "command_result"; o["command_id"] = id; o["result"] = cmd_resultName(r);
  o["duplicate"] = dup; o["gate"] = gate_stateName();
  sendDoc(o);
  uart_sendIoState();
}

static void handleLine(const char* line, size_t n) {
  StaticJsonDocument<512> d;
  if (deserializeJson(d, line, n)) { LOG("[uart] JSON loi\n"); return; }
  const char* type = d["type"] | "";
  s_lastPcRx = millis(); s_pcSeen = true;

  if (!strcmp(type, "hello")) {                 // PC (re)ket noi: gui trang thai HIEN TAI, khong phat lai lenh cu
    sendType("hello");
    control_postPcHello();
  } else if (!strcmp(type, "heartbeat")) {
    // chi can cap nhat s_lastPcRx
  } else if (!strcmp(type, "plate_result")) {
    PlateInfo p;
    if (pre_plate(d, &p)) control_postPlate(p);
  } else if (!strcmp(type, "command")) {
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
  uart_event_t ev;
  uint8_t buf[128];
  uint32_t tHb = 0, tIo = 0, lastSig = ioSig();
  sendType("hello");
  for (;;) {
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
    uint32_t now = millis();
    if (now - tHb >= HEARTBEAT_MS) { tHb = now; sendType("heartbeat"); }
    uint32_t sig = ioSig();
    if (sig != lastSig || now - tIo >= 2000) { lastSig = sig; tIo = now; uart_sendIoState(); }
  }
}

void uart_begin() {
  s_tx = xSemaphoreCreateMutex(); s_pl = xSemaphoreCreateMutex();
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
  xTaskCreatePinnedToCore(taskUart, "uart", 6144, nullptr, 2, nullptr, 1);
}
