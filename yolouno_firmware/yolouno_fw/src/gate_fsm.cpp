// State machine barrier + chong "2 xe vao sat nhau khi chi con 1 cho".
//   available = max(0, free_snapshot - pending_entries)
//   - Xe di het qua F_OUT        -> pending++ NGAY (khong cho snapshot 10 s)
//   - pending bi xoa khi snapshot co t_cap >= t_entry + T_PARK_MS
//   - Moi lan mo chi cho dung 1 xe (grant); dong sau khi duoi xe qua F_OUT
#include "gate_fsm.h"
#include "config.h"
#include "slot_manager.h"
#include "gate_sensors.h"
#include "servo.h"
#include <string.h>

static SemaphoreHandle_t s_mx = nullptr;
struct Lock { Lock(){ xSemaphoreTake(s_mx, portMAX_DELAY);} ~Lock(){ xSemaphoreGive(s_mx);} };

static GateState s_state = GATE_CLOSED;
static uint32_t  s_tState = 0;
static bool      s_sawIn = false;   // OPEN_WAIT/PASSING: da thay F_IN (xe vao). EXIT_OPEN: da thay F_IN (xe ra khoi vung cong)
static bool      s_denied = false;
static bool      s_auto = GATE_AUTO_DEFAULT;
static uint32_t  s_pend[MAX_PENDING];
static uint8_t   s_nPend = 0;
static uint32_t  s_entries = 0, s_exits = 0;

static const char* kNames[] = {"CLOSED", "OPEN_WAIT", "PASSING", "CLEARING", "EXIT_OPEN", "CLOSING"};

static void setState(GateState n) {
  if (n != s_state) LOG("[gate] %s -> %s\n", kNames[s_state], kNames[n]);
  s_state = n;
  s_tState = millis();
}
static int availableLocked() {
  int a = slots_countFree() - (int)s_nPend;
  return a > 0 ? a : 0;
}
static void addPending(uint32_t now) {
  if (s_nPend == MAX_PENDING) {                 // day: bo cai cu nhat
    memmove(&s_pend[0], &s_pend[1], (MAX_PENDING - 1) * sizeof(uint32_t));
    s_nPend--;
  }
  s_pend[s_nPend++] = now;
  s_entries++;
}
static void startClosing() { servo_close(); setState(GATE_CLOSING); }
static void grant(bool inBlocked) { s_sawIn = inBlocked; servo_open(); setState(GATE_OPEN_WAIT); }

void gate_init() {
  if (!s_mx) s_mx = xSemaphoreCreateMutex();
  s_state = GATE_CLOSED; s_tState = millis();
  s_sawIn = false; s_denied = false; s_auto = GATE_AUTO_DEFAULT;
  s_nPend = 0; s_entries = s_exits = 0;       // khoi dong: cong dong, khong tu phat lenh chuyen dong
}

void gate_onSnapshot(uint32_t tCap) {
  Lock l;
  uint8_t w = 0;
  for (uint8_t i = 0; i < s_nPend; i++) {
    bool seen = (int32_t)(tCap - (s_pend[i] + T_PARK_MS)) >= 0;   // snapshot chup SAU khi xe do xong
    if (!seen) s_pend[w++] = s_pend[i];
  }
  s_nPend = w;
}

void gate_tick() {
  Lock l;
  uint32_t now = millis();

  // chot an toan: pending khong ton tai vo han
  uint8_t w = 0;
  for (uint8_t i = 0; i < s_nPend; i++)
    if ((uint32_t)(now - s_pend[i]) <= PENDING_MAX_AGE_MS) s_pend[w++] = s_pend[i];
  s_nPend = w;

  // cam bien bi ket (fault) bi bo qua khi kich hoat de tranh mo/dong vo han
  bool inB  = gs_inBlocked()  && !gs_inFault();
  bool outB = gs_outBlocked() && !gs_outFault();

  switch (s_state) {
  case GATE_CLOSED:
    s_denied = inB && availableLocked() == 0;
    if (!s_auto) break;                                   // che do thu cong: chi mo bang lenh
    if (inB) {
      if (availableLocked() > 0) { s_denied = false; grant(true); }
    } else if (outB) {                                    // xe tu trong ra
      s_sawIn = false; servo_open(); setState(GATE_EXIT_OPEN);
    }
    break;

  case GATE_OPEN_WAIT:
    s_denied = false;
    if (inB) s_sawIn = true;                              // chot: xe da toi F_IN
    if (outB) {
      if (s_sawIn) setState(GATE_PASSING);                // F_IN roi F_OUT = xe VAO
      else { s_sawIn = false; setState(GATE_EXIT_OPEN); } // F_OUT truoc = xe RA
    } else if ((uint32_t)(now - s_tState) > T_WAIT_MS) {
      startClosing();                                     // khong co xe: khong doi bo dem
    }
    // luu y: KHONG huy khi F_IN trong - xe dang chay giua F_IN va F_OUT
    break;

  case GATE_PASSING:
    if (!outB) {                                          // duoi xe da qua F_OUT
      addPending(now);
      LOG("[gate] xe vao: pending=%u\n", s_nPend);
      setState(GATE_CLEARING);
    }
    break;

  case GATE_CLEARING:
    if (outB) { setState(GATE_PASSING); break; }          // xe thu 2 bam duoi -> van dem
    if ((uint32_t)(now - s_tState) > T_CLEAR_MS) startClosing();
    break;

  case GATE_EXIT_OPEN:
    if (inB) s_sawIn = true;
    if ((s_sawIn && !inB) || (uint32_t)(now - s_tState) > T_EXIT_MS) {
      if (s_sawIn) s_exits++;
      startClosing();
    }
    break;

  case GATE_CLOSING:
    if (outB) {                                           // chong ket xe: mo lai, coi nhu xe vao (dem pending)
      servo_open(); s_sawIn = true; setState(GATE_PASSING);
    } else if (servo_atTarget()) {
      setState(GATE_CLOSED);
    }
    break;
  }
}

int gate_available() { Lock l; return availableLocked(); }

void gate_getInfo(GateInfo* o) {
  Lock l;
  o->state = s_state;
  o->freeNow = slots_countFree();
  o->pending = s_nPend;
  o->available = availableLocked();
  o->denied = s_denied;
  o->autoMode = s_auto;
  o->inBlocked = gs_inBlocked();  o->outBlocked = gs_outBlocked();
  o->inFault = gs_inFault();      o->outFault = gs_outFault();
  o->entries = s_entries;         o->exits = s_exits;
}
const char* gate_stateName() { return kNames[s_state]; }
bool gate_autoMode() { return s_auto; }
void gate_setAutoMode(bool a) { Lock l; s_auto = a; LOG("[gate] che do: %s\n", a ? "AUTO" : "MANUAL"); }

CmdResult gate_requestOpen(bool force) {
  Lock l;
  if (s_state == GATE_CLOSED || s_state == GATE_CLOSING) {
    if (!force) {
      if (!slots_everValid())      return CMD_REJECTED_NO_DATA;  // chua co du lieu tu khi khoi dong
      if (availableLocked() <= 0)  return CMD_REJECTED_FULL;     // interlock het cho
    }
    grant(gs_inBlocked());
    return CMD_OK;
  }
  if (s_state == GATE_OPEN_WAIT) { s_tState = millis(); return CMD_ALREADY; }  // gia han cho
  return CMD_ALREADY;                                            // dang co xe qua / dang ra
}

CmdResult gate_requestClose() {
  Lock l;
  if (s_state == GATE_CLOSED) return CMD_ALREADY;
  if (s_state == GATE_CLOSING) return CMD_ALREADY;
  if (s_state == GATE_PASSING || (gs_outBlocked() && !gs_outFault())) return CMD_REJECTED_BLOCKED;
  startClosing();
  return CMD_OK;
}
