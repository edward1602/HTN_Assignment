#include "slot_manager.h"
#include "config.h"

static SemaphoreHandle_t s_mx = nullptr;
struct Lock { Lock(){ xSemaphoreTake(s_mx, portMAX_DELAY);} ~Lock(){ xSemaphoreGive(s_mx);} };

static struct {
  bool      valid = false;
  FrameId   fid{};
  uint32_t  tObs = 0;        // thoi diem chup (theo millis cua YoloUNO) = rxMs - age_ms
  uint32_t  rxMs = 0;
  SlotState st[SLOT_COUNT] = {SLOT_UNKNOWN, SLOT_UNKNOWN, SLOT_UNKNOWN};
  uint8_t   conf[SLOT_COUNT] = {0, 0, 0};
} S;
static bool s_everValid = false;

void slots_init() { s_mx = xSemaphoreCreateMutex(); }

static bool expiredLocked(uint32_t now) {
  return !S.valid || (uint32_t)(now - S.tObs) > SLOT_EXPIRE_MS;
}

SnapResult slots_onSnapshot(const SnapshotMsg& m, uint32_t rxMs) {
  if (m.ver != MSG_VER || m.type != MSG_SNAPSHOT || m.node_id != SENSOR_NODE_ID) return SNAP_BAD;
  for (int i = 0; i < SLOT_COUNT; i++) if (m.state[i] > SLOT_UNKNOWN) return SNAP_BAD;

  Lock l;
  if (S.valid && S.fid.node == m.node_id && S.fid.boot == m.boot_id) {
    int32_t d = (int32_t)(m.frame_seq - S.fid.seq);
    if (d == 0) return SNAP_DUPLICATE;   // goi gui lai: ACK nhung khong lam moi tuoi
    if (d < 0)  return SNAP_OLD;         // goi cu khong de goi moi
  }                                      // boot_id khac => Sensor khoi dong lai, chap nhan
  S.valid = true;
  S.fid   = {m.node_id, m.boot_id, m.frame_seq};
  S.rxMs  = rxMs;
  S.tObs  = rxMs - m.age_ms;
  for (int i = 0; i < SLOT_COUNT; i++) { S.st[i] = (SlotState)m.state[i]; S.conf[i] = m.conf[i]; }
  s_everValid = true;
  return SNAP_ACCEPTED;
}

SlotState slots_state(int i) {
  if (i < 0 || i >= SLOT_COUNT) return SLOT_UNKNOWN;
  Lock l;
  return expiredLocked(millis()) ? SLOT_UNKNOWN : S.st[i];
}
uint8_t slots_conf(int i) {
  if (i < 0 || i >= SLOT_COUNT) return 0;
  Lock l;
  return expiredLocked(millis()) ? 0 : S.conf[i];
}
static int countOf(SlotState want) {
  int n = 0; for (int i = 0; i < SLOT_COUNT; i++) if (slots_state(i) == want) n++; return n;
}
int slots_countFree()     { return countOf(SLOT_FREE); }
int slots_countOccupied() { return countOf(SLOT_OCCUPIED); }
int slots_countUnknown()  { return countOf(SLOT_UNKNOWN); }
int slots_suggested() {
  for (int i = 0; i < SLOT_COUNT; i++) if (slots_state(i) == SLOT_FREE) return i;
  return -1;
}
bool slots_everValid() { return s_everValid; }
bool slots_sensorOnline() {
  Lock l;
  return S.valid && (uint32_t)(millis() - S.rxMs) <= SENSOR_OFFLINE_MS;
}
bool slots_lastFrame(FrameId* f, uint32_t* ageNowMs) {
  Lock l;
  if (!S.valid) return false;
  if (f) *f = S.fid;
  if (ageNowMs) *ageNowMs = (uint32_t)(millis() - S.tObs);
  return true;
}
const char* slots_stateName(SlotState s) {
  switch (s) { case SLOT_FREE: return "FREE"; case SLOT_OCCUPIED: return "OCCUPIED"; default: return "UNKNOWN"; }
}
