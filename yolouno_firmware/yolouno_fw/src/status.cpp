#include "status.h"
#include "config.h"
#include "slot_manager.h"
#include "gate_fsm.h"
#include "servo.h"
#include "uart_link.h"
#include "mock_data.h"

void status_fill(JsonObject o, bool withSlots) {
  GateInfo g; gate_getInfo(&g);
  o["gate"] = gate_stateName();
  o["servo"] = servo_stateName();
  o["mode"] = g.autoMode ? "AUTO" : "MANUAL";
  o["free"] = g.freeNow;
  o["pending"] = g.pending;
  o["available"] = g.available;
  o["denied"] = g.denied;
  o["f_in"] = g.inBlocked;   o["f_out"] = g.outBlocked;
  o["f_in_fault"] = g.inFault; o["f_out_fault"] = g.outFault;
  o["entries"] = g.entries;  o["exits"] = g.exits;
  o["sensor_online"] = slots_sensorOnline();
  o["pc_online"] = uart_pcOnline();
  o["uptime_s"] = millis() / 1000;
  o["mock"] = (bool)ENABLE_MOCK;
#if ENABLE_MOCK
  o["mock_auto"] = mock_autoOn();
#endif
  JsonArray leds = o.createNestedArray("leds");
  for (int i = 0; i < SLOT_COUNT; i++) {
    SlotState s = slots_state(i);
    leds.add(s == SLOT_FREE ? "ON" : s == SLOT_OCCUPIED ? "OFF" : "BLINK");
  }
  if (!withSlots) return;
  JsonArray sl = o.createNestedArray("slots"), cf = o.createNestedArray("conf");
  for (int i = 0; i < SLOT_COUNT; i++) { sl.add(slots_stateName(slots_state(i))); cf.add(slots_conf(i)); }
  o["occupied"] = slots_countOccupied();
  o["unknown"] = slots_countUnknown();
  int sg = slots_suggested();                       // khong de xuat neu available = 0 (xe vao truoc chua duoc snapshot ghi nhan)
  if (sg >= 0 && g.available > 0) o["suggested"] = sg + 1; else o["suggested"] = nullptr;
  FrameId f; uint32_t age;
  if (slots_lastFrame(&f, &age)) { o["frame_seq"] = f.seq; o["data_age_s"] = age / 1000; }
  PlateInfo p;
  if (uart_getPlate(&p)) {
    JsonObject pl = o.createNestedObject("plate");
    static const char* kSlot[] = {nullptr, "P1", "P2", "P3"};
    pl["text"] = p.text; pl["conf"] = p.conf; pl["age_s"] = (millis() - p.rxMs) / 1000;
    pl["slot"] = kSlot[p.slot <= 3 ? p.slot : 0];
  }
  // plates[i] = bien so cua o P(i+1): chi co khi o dang OCCUPIED va PC da gui bien so cho dung o do
  JsonArray pls = o.createNestedArray("plates");
  for (int i = 0; i < SLOT_COUNT; i++) {
    PlateInfo sp;
    if (slots_state(i) == SLOT_OCCUPIED && uart_getSlotPlate(i, &sp) && sp.text[0]) {
      JsonObject e = pls.createNestedObject();
      e["text"] = sp.text; e["age_s"] = (millis() - sp.rxMs) / 1000;
    } else pls.add(nullptr);
  }
}