#include "control.h"
#include "config.h"
#include "slot_manager.h"
#include "gate_sensors.h"
#include "gate_fsm.h"
#include "servo.h"
#include "cmd_handler.h"

enum EvType : uint8_t { EV_SNAPSHOT, EV_COMMAND, EV_PLATE, EV_PC_HELLO };
struct SnapEv { SnapshotMsg msg; uint32_t rxMs; };
struct ControlEvent {
  EvType   type;
  uint8_t  replyIdx;    // EV_COMMAND: o tra loi
  uint16_t seq;         // EV_COMMAND: so thu tu cua lan cho
  union { SnapEv snap; Command cmd; PlateInfo plate; };
};

static QueueHandle_t s_q = nullptr;
static volatile uint32_t s_dropped = 0;

// ---- Cac o tra loi lenh (khong cap phat dong; an toan khi ben cho bi timeout) ----
#define NREPLY 4
struct Reply { SemaphoreHandle_t sem; volatile CmdResult res; volatile bool dup; volatile uint16_t seq; bool used; };
static Reply s_reply[NREPLY];
static SemaphoreHandle_t s_poolMx = nullptr;
static uint16_t s_seqCounter = 0;

static bool post(const ControlEvent& ev) {
  if (!s_q) return false;
  if (xQueueSend(s_q, &ev, 0) != pdTRUE) { s_dropped++; LOG("[control] queue day, bo su kien loai %d\n", ev.type); return false; }
  return true;
}

bool control_postSnapshot(const SnapshotMsg& m, uint32_t rxMs) {
  ControlEvent ev{}; ev.type = EV_SNAPSHOT; ev.snap.msg = m; ev.snap.rxMs = rxMs; return post(ev);
}
bool control_postPlate(const PlateInfo& p) {
  ControlEvent ev{}; ev.type = EV_PLATE; ev.plate = p; return post(ev);
}
bool control_postPcHello() {
  ControlEvent ev{}; ev.type = EV_PC_HELLO; return post(ev);
}

bool control_submitCommand(const Command& c, CmdResult* res, bool* dup, uint32_t timeoutMs) {
  int idx = -1; uint16_t seq;
  xSemaphoreTake(s_poolMx, portMAX_DELAY);
  for (int i = 0; i < NREPLY; i++) if (!s_reply[i].used) { idx = i; break; }
  if (idx >= 0) {
    seq = ++s_seqCounter; if (seq == 0) seq = ++s_seqCounter;
    s_reply[idx].used = true; s_reply[idx].seq = seq;
    xSemaphoreTake(s_reply[idx].sem, 0);                  // xoa tin hieu cu
  }
  xSemaphoreGive(s_poolMx);
  if (idx < 0) return false;                              // het o tra loi

  ControlEvent ev{}; ev.type = EV_COMMAND; ev.cmd = c; ev.replyIdx = (uint8_t)idx; ev.seq = seq;
  bool ok = post(ev);
  if (ok) ok = xSemaphoreTake(s_reply[idx].sem, pdMS_TO_TICKS(timeoutMs)) == pdTRUE;

  xSemaphoreTake(s_poolMx, portMAX_DELAY);
  if (!ok && xSemaphoreTake(s_reply[idx].sem, 0) == pdTRUE) ok = true;   // ket qua den sat gio
  if (ok) { *res = s_reply[idx].res; *dup = s_reply[idx].dup; }
  s_reply[idx].seq = 0; s_reply[idx].used = false;        // bo cho: control task se bo qua tra loi muon
  xSemaphoreGive(s_poolMx);
  return ok;
}

uint32_t control_droppedCount() { return s_dropped; }

// ---- Xu ly su kien (chi chay trong control task) ----
static void onSnapshot(const SnapEv& e) {
  SnapResult r = slots_onSnapshot(e.msg, e.rxMs);
  if (r == SNAP_ACCEPTED) {
    gate_onSnapshot(e.rxMs - e.msg.age_ms);               // t_cap: xoa pending da duoc snapshot "nhin thay"
    // Thiet ke 5.4: UART khong chuyen trang thai o len PC (PC lay tu X-Occupancy cua Sensor).
    LOG("[control] snapshot seq=%lu P1=%u P2=%u P3=%u\n", (unsigned long)e.msg.frame_seq,
        e.msg.state[0], e.msg.state[1], e.msg.state[2]);
  } else {
    LOG("[control] snapshot seq=%lu %s (bo qua)\n", (unsigned long)e.msg.frame_seq,
        r == SNAP_DUPLICATE ? "trung" : r == SNAP_OLD ? "cu" : "loi");
  }
}

static void onCommand(const ControlEvent& ev) {
  bool dup = false;
  CmdResult r = cmd_execute(ev.cmd, &dup);
  xSemaphoreTake(s_poolMx, portMAX_DELAY);
  Reply& rp = s_reply[ev.replyIdx];
  if (rp.used && rp.seq == ev.seq) { rp.res = r; rp.dup = dup; xSemaphoreGive(rp.sem); }   // ben cho con doi
  xSemaphoreGive(s_poolMx);
}

static void taskControl(void*) {
  ControlEvent ev;
  uint32_t tTick = 0;
  for (;;) {
    if (xQueueReceive(s_q, &ev, pdMS_TO_TICKS(CONTROL_TICK_MS)) == pdTRUE) {
      switch (ev.type) {
        case EV_SNAPSHOT: onSnapshot(ev.snap); break;
        case EV_COMMAND:  onCommand(ev); break;
        case EV_PLATE:    uart_setPlate(ev.plate); break;
        case EV_PC_HELLO: break;                         // PC noi lai: chi can hello (thiet ke 5.4), khong gui slots/io_state
      }
    }
    uint32_t now = millis();
    if ((uint32_t)(now - tTick) >= CONTROL_TICK_MS) {     // cam bien -> FSM -> servo
      tTick = now;
      gs_update(); gate_tick(); servo_tick();
    }
  }
}

void control_begin() {
  s_q = xQueueCreate(CONTROL_QUEUE_LEN, sizeof(ControlEvent));
  s_poolMx = xSemaphoreCreateMutex();
  for (int i = 0; i < NREPLY; i++) { s_reply[i].sem = xSemaphoreCreateBinary(); s_reply[i].used = false; s_reply[i].seq = 0; }
  xTaskCreatePinnedToCore(taskControl, "control", 6144, nullptr, 3, nullptr, 1);
}
