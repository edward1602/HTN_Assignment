// OTA qua mang (ArduinoOTA) de CI/CD tu nap ma khong can cam cap.
// An toan: chi xu ly yeu cau OTA khi cong DONG, khong co xe qua cam bien va pending = 0.
// Neu khong an toan, yeu cau bi bo qua -> cong cu espota bao that bai, thu lai sau.
#include "ota.h"
#include "config.h"
#include "gate_fsm.h"
#include <ArduinoOTA.h>

void ota_begin() {
  ArduinoOTA.setHostname(OTA_HOSTNAME);
  ArduinoOTA.setPassword(OTA_PASSWORD);
  ArduinoOTA.onStart([]() { LOG("[ota] bat dau nap\n"); });
  ArduinoOTA.onEnd([]() { LOG("[ota] xong, khoi dong lai\n"); });
  ArduinoOTA.onError([](ota_error_t e) { LOG("[ota] loi %u\n", (unsigned)e); });
  ArduinoOTA.begin();
}

void ota_poll() {
  GateInfo g; gate_getInfo(&g);
  bool safe = g.state == GATE_CLOSED && g.pending == 0 && !g.inBlocked && !g.outBlocked;
  if (safe) ArduinoOTA.handle();
}
