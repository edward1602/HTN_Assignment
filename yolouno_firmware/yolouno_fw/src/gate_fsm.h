#pragma once
#include "types.h"

enum GateState : uint8_t {
  GATE_CLOSED = 0, GATE_OPEN_WAIT, GATE_PASSING, GATE_CLEARING, GATE_EXIT_OPEN, GATE_CLOSING
};

struct GateInfo {
  GateState state;
  int  freeNow;        // so o FREE con han (tu snapshot)
  int  pending;        // xe da qua F_OUT nhung snapshot chua phan anh
  int  available;      // max(0, free - pending)
  bool denied;         // co xe cho o F_IN nhung bi tu choi (het cho)
  bool autoMode;
  bool inBlocked, outBlocked, inFault, outFault;
  uint32_t entries, exits;
};

void        gate_init();
void        gate_tick();                       // ~10 ms, task gate
void        gate_onSnapshot(uint32_t tCapMs);  // goi khi nhan snapshot MOI hop le
int         gate_available();
void        gate_getInfo(GateInfo* out);
const char* gate_stateName();
bool        gate_autoMode();
void        gate_setAutoMode(bool a);

// Lenh: OPEN = cap 1 luot cho 1 xe (tu dong dong sau T_WAIT); CLOSE = dong ngay neu an toan.
// force=true chi danh cho nguoi van hanh tai web local (ghi de interlock het cho).
CmdResult   gate_requestOpen(bool force);
CmdResult   gate_requestClose();
