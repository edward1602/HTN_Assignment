#include "cmd_handler.h"
#include "gate_fsm.h"
#include "config.h"
#include <string.h>

static SemaphoreHandle_t s_mx = nullptr;
struct Lock { Lock(){ xSemaphoreTake(s_mx, portMAX_DELAY);} ~Lock(){ xSemaphoreGive(s_mx);} };

#define RING 16
static struct { char id[CMD_ID_LEN]; CmdResult r; } s_ring[RING];
static uint8_t s_head = 0, s_count = 0;

void cmd_init() { s_mx = xSemaphoreCreateMutex(); }

CmdResult cmd_execute(const Command& c, bool* dup) {
  if (dup) *dup = false;
  Lock l;
  if (c.id[0]) {
    for (uint8_t i = 0; i < s_count; i++)
      if (strncmp(s_ring[i].id, c.id, sizeof(c.id)) == 0) { if (dup) *dup = true; return s_ring[i].r; }
  }
  CmdResult r;
  if (c.action != ACT_OPEN && c.action != ACT_CLOSE) r = CMD_BAD_COMMAND;
  else if ((uint32_t)(millis() - c.rx_ms) > c.ttl_ms)  r = CMD_EXPIRED;
  else if (c.action == ACT_OPEN) r = gate_requestOpen(c.force && c.src == SRC_WEB_LOCAL);
  else                           r = gate_requestClose();

  if (c.id[0]) {
    strlcpy(s_ring[s_head].id, c.id, sizeof(s_ring[s_head].id));
    s_ring[s_head].r = r;
    s_head = (s_head + 1) % RING;
    if (s_count < RING) s_count++;
  }
  LOG("[cmd] %s %s src=%d -> %s\n", c.id, c.action == ACT_OPEN ? "OPEN" : "CLOSE", c.src, cmd_resultName(r));
  return r;
}

const char* cmd_resultName(CmdResult r) {
  switch (r) {
    case CMD_OK: return "OK";
    case CMD_ALREADY: return "ALREADY";
    case CMD_REJECTED_FULL: return "REJECTED_FULL";
    case CMD_REJECTED_NO_DATA: return "REJECTED_NO_DATA";
    case CMD_REJECTED_BLOCKED: return "REJECTED_BLOCKED";
    case CMD_EXPIRED: return "EXPIRED";
    case CMD_BAD_COMMAND: return "BAD_COMMAND";
    default: return "ERROR";
  }
}