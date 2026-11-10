#include "preprocess.h"
#include "config.h"
#include <string.h>

PreResult pre_snapshot(const uint8_t* mac, const uint8_t* data, int len, SnapshotMsg* out) {
#if ENFORCE_SENSOR_MAC
  static const uint8_t okMac[6] = SENSOR_MAC;
  if (mac == nullptr || memcmp(mac, okMac, 6) != 0) return PRE_BAD_MAC;
#else
  (void)mac;
#endif
  if (len != (int)sizeof(SnapshotMsg)) return PRE_BAD_LEN;
  SnapshotMsg m;
  memcpy(&m, data, sizeof(m));
  if (m.ver != MSG_VER || m.type != MSG_SNAPSHOT || m.node_id != SENSOR_NODE_ID) return PRE_BAD_FIELD;
  for (int i = 0; i < SLOT_COUNT; i++) {
    if (m.state[i] > SLOT_UNKNOWN) return PRE_BAD_FIELD;
    if (m.conf[i] > 100) m.conf[i] = 100;
  }
  *out = m;
  return PRE_OK;
}

bool pre_command(const JsonDocument& d, Command* out) {
  memset(out, 0, sizeof(*out));
  strlcpy(out->id, d["command_id"] | "", sizeof(out->id));
  const char* a = d["action"] | "";
  out->action = !strcmp(a, "OPEN") ? ACT_OPEN : !strcmp(a, "CLOSE") ? ACT_CLOSE : ACT_INVALID;
  uint32_t ttl = d["ttl_ms"] | 5000;
  out->ttl_ms = ttl < 100 ? 100 : (ttl > 60000 ? 60000 : ttl);
  out->rx_ms = millis();
  out->src = SRC_UART;
  out->force = false;                     // PC/CoreIOT khong duoc ghi de interlock
  return out->id[0] != 0 && out->action != ACT_INVALID;
}

static uint8_t slotIndex(const char* s) {                 // "P1".."P3" -> 1..3, con lai 0
  return (s && s[0] == 'P' && s[1] >= '1' && s[1] <= '3' && s[2] == 0) ? (uint8_t)(s[1] - '0') : 0;
}

bool pre_plate(const JsonDocument& d, PlateInfo* out) {
  memset(out, 0, sizeof(*out));
  strlcpy(out->text, d["plate"] | "", sizeof(out->text));
  float c = d["conf"] | 0.0f;
  out->conf = c < 0 ? 0 : (c > 1 ? 1 : c);
  out->readable = d["readable"] | (out->text[0] != 0);
  JsonObjectConst f = d["frame_id"];
  out->fid = {(uint8_t)(f["node_id"] | 0), (uint32_t)(f["boot_id"] | 0), (uint32_t)(f["frame_seq"] | 0)};
  out->slot = slotIndex(d["slot"] | "");
  out->rxMs = millis();
  out->valid = true;
  return true;
}