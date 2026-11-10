#pragma once
#include <stdint.h>

#define SLOT_COUNT 3
enum SlotState : uint8_t { SLOT_FREE = 0, SLOT_OCCUPIED = 1, SLOT_UNKNOWN = 2 };

// ---------- Wire format ESP-NOW dung chung voi sensor_camera_firmware ----------
#define PARKING_NOW_MAGIC    0x504Bu
#define PARKING_NOW_VERSION  1u
#define PARKING_NOW_SNAPSHOT 1u
#define PARKING_NOW_ACK      2u

struct __attribute__((packed)) ParkingNowSnapshot { // 27 byte
  uint16_t magic;
  uint8_t  version;
  uint8_t  type;
  uint32_t boot_id;
  uint32_t frame_id;
  uint32_t captured_ms;
  uint16_t period_ms;
  char     state[SLOT_COUNT];       // 'E' hoac 'F'
  int16_t  logit_milli[SLOT_COUNT]; // logit TFLite * 1000, khong phai xac suat
};

struct __attribute__((packed)) ParkingNowAck { // 12 byte
  uint16_t magic;
  uint8_t  version;
  uint8_t  type;
  uint32_t boot_id;
  uint32_t frame_id;
};

static_assert(sizeof(ParkingNowSnapshot) == 27, "Sai kich thuoc ESP-NOW snapshot");
static_assert(sizeof(ParkingNowAck) == 12, "Sai kich thuoc ESP-NOW ACK");

// ---------- Cau truc noi bo cua YoloUNO sau khi kiem tra/chuan hoa ----------
#define MSG_VER      1
#define MSG_SNAPSHOT 1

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
