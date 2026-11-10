#include <Arduino.h>
#include "slot_manager.h"
#include "config.h"
uint32_t g_now = 0; MockSerial Serial;
static int fails = 0;
#define CHECK(c) do { if(!(c)) { printf("  FAIL line %d: %s\n", __LINE__, #c); fails++; } } while(0)
static SnapshotMsg mk(uint32_t boot, uint32_t seq, uint32_t age, SlotState a, SlotState b, SlotState c) {
  SnapshotMsg m{}; m.ver = MSG_VER; m.type = MSG_SNAPSHOT; m.node_id = SENSOR_NODE_ID;
  m.boot_id = boot; m.frame_seq = seq; m.age_ms = age; m.state[0]=a; m.state[1]=b; m.state[2]=c; return m;
}
int main() {
  slots_init(); g_now = 100000;
  CHECK(slots_state(0) == SLOT_UNKNOWN && !slots_everValid());                     // luc khoi dong
  CHECK(slots_onSnapshot(mk(7,1,500,SLOT_OCCUPIED,SLOT_FREE,SLOT_FREE), g_now) == SNAP_ACCEPTED);
  CHECK(slots_countFree() == 2 && slots_suggested() == 1);                          // de xuat P2
  g_now += 10000;
  CHECK(slots_onSnapshot(mk(7,1,9000,SLOT_FREE,SLOT_FREE,SLOT_FREE), g_now) == SNAP_DUPLICATE);  // gui lai
  CHECK(slots_countFree() == 2);                                                    // khong bi lam moi
  CHECK(slots_onSnapshot(mk(7,0,100,SLOT_FREE,SLOT_FREE,SLOT_FREE), g_now) == SNAP_OLD);
  g_now += 20000;                                                                   // 30,5 s ke tu tObs
  CHECK(slots_state(1) == SLOT_UNKNOWN && slots_countFree() == 0);                  // qua han -> UNKNOWN
  CHECK(slots_onSnapshot(mk(8,1,100,SLOT_FREE,SLOT_FREE,SLOT_FREE), g_now) == SNAP_ACCEPTED);  // Sensor reboot
  CHECK(slots_countFree() == 3);
  SnapshotMsg bad = mk(8,2,0,SLOT_FREE,SLOT_FREE,SLOT_FREE); bad.state[0] = 9;
  CHECK(slots_onSnapshot(bad, g_now) == SNAP_BAD);
  printf(fails ? "%d LOI\n" : "slot_manager: DAT\n", fails); return fails;
}
