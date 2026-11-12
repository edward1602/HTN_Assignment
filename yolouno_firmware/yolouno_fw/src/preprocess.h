#pragma once
// Tien xu ly: kiem tra hop le + chuan hoa du lieu tho -> cau truc sach, TRUOC khi vao control queue.
#include <stdint.h>
#include <ArduinoJson.h>
#include "types.h"
#include "cmd_handler.h"
#include "uart_link.h"

enum PreResult : uint8_t { PRE_OK, PRE_BAD_LEN, PRE_BAD_FIELD, PRE_BAD_MAC };

// Goi wire ParkingNowSnapshot -> SnapshotMsg noi bo sau khi kiem tra magic,
// version, type, E/F va MAC Sensor (neu bat).
PreResult   pre_snapshot(const uint8_t* mac, const uint8_t* data, int len, SnapshotMsg* out);

// JSON tu PC -> Command. Tra false neu thieu command_id hoac action khong hop le
// (khi do *out van duoc dien de uart_link tra BAD_COMMAND).
bool        pre_command(const JsonDocument& d, Command* out);

// JSON plate_result -> PlateInfo (cat do dai, kep conf 0..1)
bool        pre_plate(const JsonDocument& d, PlateInfo* out);
