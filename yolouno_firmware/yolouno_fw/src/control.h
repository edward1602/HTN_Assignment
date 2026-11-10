#pragma once
// Control task: MOT noi duy nhat cap nhat trang thai + dieu khien thiet bi.
//   ESP-NOW cb -> queue -> espnow task -> tien xu ly -> CONTROL QUEUE -+
//   UART driver (ISR) -> event queue -> uart task -> tien xu ly -------+--> control task -> slots/gate/servo
//   Web / mock -> tien xu ly -------------------------------------------+
#include <stdint.h>
#include "types.h"
#include "cmd_handler.h"
#include "uart_link.h"

void control_begin();     // tao queue + task. Goi TRUOC uart_begin() va espnow_begin()

// Dua su kien vao control queue. Tra false neu day (khong nuot im lang: noi goi quyet dinh co ACK hay khong)
bool control_postSnapshot(const SnapshotMsg& m, uint32_t rxMs);
bool control_postPlate(const PlateInfo& p);
bool control_postPcHello();

// Gui lenh vao control queue va CHO ket qua (toi da timeoutMs). Tra false neu day/timeout.
// Dung cho web (async_tcp task) va UART task.
bool control_submitCommand(const Command& c, CmdResult* res, bool* duplicate, uint32_t timeoutMs);

uint32_t control_droppedCount();
