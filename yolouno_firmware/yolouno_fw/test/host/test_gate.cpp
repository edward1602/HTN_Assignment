// Kiem thu logic gate_fsm tren may tinh (khong can phan cung).
#include <Arduino.h>
#include "gate_fsm.h"
#include "slot_manager.h"
#include "gate_sensors.h"
#include "servo.h"
#include "cmd_handler.h"
#include "config.h"

uint32_t g_now = 0; MockSerial Serial;
// ---- stub phan cung/slot ----
static int  g_free = 0; static bool g_valid = true;
static bool g_in = false, g_out = false;
static bool g_srvOpen = false;
int  slots_countFree() { return g_free; }
bool slots_everValid() { return g_valid; }
bool gs_inBlocked() { return g_in; }   bool gs_outBlocked() { return g_out; }
bool gs_inFault() { return false; }    bool gs_outFault() { return false; }
void servo_open() { g_srvOpen = true; } void servo_close() { g_srvOpen = false; }
bool servo_atTarget() { return true; }

static int fails = 0;
#define CHECK(c) do { if(!(c)) { printf("  FAIL line %d: %s\n", __LINE__, #c); fails++; } } while(0)
static void run(uint32_t ms) { for (uint32_t t = 0; t < ms; t += 10) { g_now += 10; gate_tick(); } }
static void reset() { gate_init(); g_now = 100000; g_free = 0; g_in = g_out = false; g_srvOpen = false; run(100); }
static bool is(const char* s) { return strcmp(gate_stateName(), s) == 0; }

int main() {
  printf("== T1: kich ban 2 xe sat nhau, chi con 1 cho (auto) ==\n");
  reset(); g_free = 1;
  uint32_t t0 = g_now;
  g_in = true; run(100);                 CHECK(is("OPEN_WAIT")); CHECK(g_srvOpen);
  g_out = true; run(100);                CHECK(is("PASSING"));
  g_in = false; g_out = false; run(100); CHECK(is("CLEARING")); CHECK(gate_available() == 0);
  run(1000);                             CHECK(is("CLOSED")); CHECK(!g_srvOpen);
  g_in = true; run(500);                 // xe 2 den
  CHECK(is("CLOSED")); CHECK(!g_srvOpen);
  GateInfo gi; gate_getInfo(&gi);        CHECK(gi.denied); CHECK(gi.pending == 1); CHECK(gi.available == 0);
  gate_onSnapshot(g_now - 2000);         // snapshot chup truoc khi xe 1 do xong
  CHECK(gate_available() == 0); CHECK(is("CLOSED"));
  g_free = 0; gate_onSnapshot(t0 + 100 + T_PARK_MS + 1000);   // snapshot SAU T_PARK: da thay xe 1, het cho
  gate_getInfo(&gi);                     CHECK(gi.pending == 0); CHECK(gi.available == 0); CHECK(is("CLOSED"));
  g_free = 1; run(50);                   // co xe ra, snapshot bao trong
  CHECK(is("OPEN_WAIT"));                // xe 2 duoc vao

  printf("== T2: xe ra khong cong pending ==\n");
  reset(); g_free = 0;
  g_out = true; run(100);                CHECK(is("EXIT_OPEN")); CHECK(g_srvOpen);
  g_out = false; g_in = true; run(100);  g_in = false; run(100);
  CHECK(is("CLOSING") || is("CLOSED")); run(100); CHECK(is("CLOSED"));
  gate_getInfo(&gi);                     CHECK(gi.pending == 0); CHECK(gi.exits == 1);

  printf("== T3: mo cong ma khong co xe -> dong, khong doi counter ==\n");
  reset(); g_free = 2; CHECK(gate_requestOpen(false) == CMD_OK);   // mo bang lenh, chua co xe o F_IN
  run(11000);                            CHECK(is("CLOSED")); gate_getInfo(&gi); CHECK(gi.pending == 0);
  reset(); g_free = 2; g_in = true; run(100); g_in = false;        // xe toi F_IN roi lui ra: cho T_UNDER
  run(11000);                            CHECK(is("OPEN_WAIT"));
  run(5000);                             CHECK(is("CLOSED")); gate_getInfo(&gi); CHECK(gi.pending == 0);

  printf("== T4: xe chay giua F_IN va F_OUT (F_IN troi) van duoc dem ==\n");
  reset(); g_free = 1; g_in = true; run(100); g_in = false; run(1500);   // khoang troi giua 2 cam bien
  CHECK(is("OPEN_WAIT"));
  g_out = true; run(200); g_out = false; run(100); gate_getInfo(&gi); CHECK(gi.pending == 1);

  printf("== T5: che do thu cong + interlock ==\n");
  reset(); gate_setAutoMode(false); g_free = 0;
  g_in = true; run(200);                 CHECK(is("CLOSED"));            // khong tu mo
  CHECK(gate_requestOpen(false) == CMD_REJECTED_FULL);
  CHECK(gate_requestOpen(true) == CMD_OK); CHECK(is("OPEN_WAIT"));        // ghi de tai local
  reset(); gate_setAutoMode(false); g_free = 1;
  CHECK(gate_requestOpen(false) == CMD_OK);
  reset(); gate_setAutoMode(false); g_valid = false; g_free = 1;
  CHECK(gate_requestOpen(false) == CMD_REJECTED_NO_DATA); g_valid = true;

  printf("== T6: dong bi chan, lenh trung id ==\n");
  reset(); g_free = 1; g_in = true; run(100); g_out = true; run(100);
  CHECK(gate_requestClose() == CMD_REJECTED_BLOCKED);
  reset(); cmd_init(); gate_setAutoMode(false); g_free = 1;
  Command c{}; strcpy(c.id, "x1"); c.action = ACT_OPEN; c.ttl_ms = 5000; c.rx_ms = g_now; c.src = SRC_UART;
  bool dup = false;
  CHECK(cmd_execute(c, &dup) == CMD_OK && !dup);
  CHECK(cmd_execute(c, &dup) == CMD_OK && dup);                           // khong thuc thi lai
  strcpy(c.id, "x2"); c.rx_ms = g_now - 6000;
  CHECK(cmd_execute(c, &dup) == CMD_EXPIRED);

  printf("== T7: xe dung giua F_IN va F_OUT lau hon T_WAIT -> KHONG dong xuong xe ==\n");
  reset(); g_free = 1; g_in = true; run(2000); g_in = false;      // xe dung o F_IN 2 s roi vao duoi barrier
  run(T_WAIT_MS + 2000);                 CHECK(is("OPEN_WAIT")); CHECK(g_srvOpen);
  CHECK(gate_requestClose() == CMD_REJECTED_BLOCKED);             // lenh dong tay cung bi chan
  g_out = true; run(100); g_out = false; run(100);                 CHECK(is("CLEARING"));
  gate_getInfo(&gi);                     CHECK(gi.pending == 1);

  printf("== T8: xe ra dung o F_OUT qua T_EXIT -> khong dong, khong dem nham thanh xe vao ==\n");
  reset(); g_free = 0;
  g_out = true; run(T_EXIT_MS + 2000);   CHECK(is("EXIT_OPEN")); CHECK(g_srvOpen);
  g_out = false; g_in = true; run(200);  CHECK(gate_requestClose() == CMD_REJECTED_BLOCKED);
  g_in = false; run(200);                CHECK(is("CLOSED"));
  gate_getInfo(&gi);                     CHECK(gi.pending == 0); CHECK(gi.exits == 1);

  printf("== T9: dang dong ma xe trong bai chan F_OUT -> mo lai la xe RA ==\n");
  reset(); g_free = 1; CHECK(gate_requestOpen(false) == CMD_OK); CHECK(gate_requestClose() == CMD_OK);
  CHECK(is("CLOSING"));
  g_out = true; gate_tick();             CHECK(is("EXIT_OPEN")); CHECK(g_srvOpen);
  g_out = false; run(T_EXIT_MS + 200);   CHECK(is("CLOSED")); gate_getInfo(&gi); CHECK(gi.pending == 0);
  //   ...con neu da thay F_IN trong luc dong -> xe VAO (dem pending)
  reset(); g_free = 1; CHECK(gate_requestOpen(false) == CMD_OK); CHECK(gate_requestClose() == CMD_OK);
  g_in = true; g_out = true; gate_tick(); CHECK(is("PASSING"));   // xe bam duoi: F_IN va F_OUT cung chan
  g_in = g_out = false; run(100);        gate_getInfo(&gi); CHECK(gi.pending == 1);

  printf("== T10: lenh mo khi CLEARING = luot moi cho xe sau (van qua interlock) ==\n");
  reset(); g_free = 2; g_in = true; run(100); g_out = true; run(100); g_in = g_out = false; run(50);
  CHECK(is("CLEARING"));
  CHECK(gate_requestOpen(false) == CMD_OK); CHECK(is("OPEN_WAIT"));  // available = 2 - 1 = 1
  reset(); g_free = 1; g_in = true; run(100); g_out = true; run(100); g_in = g_out = false; run(50);
  CHECK(gate_requestOpen(false) == CMD_REJECTED_FULL);               // available = 1 - 1 = 0

  printf(fails ? "\n%d LOI\n" : "\nTAT CA DAT\n", fails);
  return fails ? 1 : 0;
}
