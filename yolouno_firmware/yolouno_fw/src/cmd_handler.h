#pragma once
#include "types.h"

enum CmdSource : uint8_t { SRC_WEB_LOCAL, SRC_UART };
enum CmdAction : uint8_t { ACT_INVALID, ACT_OPEN, ACT_CLOSE };

#define CMD_ID_LEN 48   // 47 ky tu + NUL: du cho UUID (36)

struct Command {
  char      id[CMD_ID_LEN];   // command_id (chong thuc thi lap)
  CmdAction action;
  uint32_t  ttl_ms;       // het han sau ttl_ms ke tu rx_ms
  uint32_t  rx_ms;
  CmdSource src;
  bool      force;        // chi duoc chap nhan tu SRC_WEB_LOCAL
};

void        cmd_init();
// Bo xu ly lenh DUNG CHUNG cho web local / UART(Web UI PC, CoreIOT RPC). Dong bo, tuan tu (mutex).
// Lenh trung id -> tra lai ket qua da luu, KHONG thuc thi lai.
CmdResult   cmd_execute(const Command& c, bool* wasDuplicate = nullptr);
const char* cmd_resultName(CmdResult r);