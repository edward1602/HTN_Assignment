#pragma once
#include <stdint.h>

#define SLOT_COUNT 3
enum SlotState : uint8_t { SLOT_FREE = 0, SLOT_OCCUPIED = 1, SLOT_UNKNOWN = 2 };

// ---------- Payload ESP-NOW (DE XUAT - chot voi TV1 tuan 1) ----------
#define MSG_VER      1
#define MSG_SNAPSHOT 1
#define MSG_ACK      2

struct __attribute__((packed)) SnapshotMsg {   // 24 byte
  uint8_t  ver;                 // = MSG_VER
  uint8_t  type;                // = MSG_SNAPSHOT
  uint8_t  node_id;
  uint32_t boot_id;             // doi moi lan Sensor khoi dong
  uint32_t frame_seq;           // tang dan trong 1 boot
  uint32_t age_ms;              // tu luc chup anh den luc gui (ms)
  uint8_t  retry;               // 0 = gui lan dau
  uint8_t  state[SLOT_COUNT];   // SlotState
  uint8_t  conf[SLOT_COUNT];    // 0..100
  uint16_t period_ms;           // chu ky chup (5000)
};

struct __attribute__((packed)) AckMsg {        // APP_ACK
  uint8_t  ver;
  uint8_t  type;                // = MSG_ACK
  uint8_t  node_id;
  uint32_t boot_id;
  uint32_t frame_seq;
};

struct FrameId { uint8_t node; uint32_t boot; uint32_t seq; };

// ---------- Ket qua lenh ----------
enum CmdResult : uint8_t {
  CMD_OK = 0,
  CMD_ALREADY,
  CMD_REJECTED_FULL,
  CMD_REJECTED_NO_DATA,
  CMD_REJECTED_BLOCKED,
  CMD_EXPIRED,
  CMD_BAD_COMMAND,
  CMD_ERROR
};
