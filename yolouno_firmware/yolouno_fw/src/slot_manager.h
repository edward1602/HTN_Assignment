#pragma once
#include "types.h"

enum SnapResult : uint8_t { SNAP_ACCEPTED, SNAP_DUPLICATE, SNAP_OLD, SNAP_BAD };

void        slots_init();
// Goi tu task ESP-NOW. DUPLICATE/OLD van duoc ACK nhung KHONG lam moi tuoi du lieu.
SnapResult  slots_onSnapshot(const SnapshotMsg& m, uint32_t rxMs);

SlotState   slots_state(int i);          // trang thai HIEU LUC (qua han -> UNKNOWN)
uint8_t     slots_conf(int i);
int         slots_countFree();
int         slots_countOccupied();
int         slots_countUnknown();
int         slots_suggested();           // o FREE con han dau tien (P1,P2,P3), -1 neu khong co
bool        slots_everValid();           // da nhan it nhat 1 snapshot hop le
bool        slots_sensorOnline();
bool        slots_lastFrame(FrameId* f, uint32_t* ageNowMs);
const char* slots_stateName(SlotState s);
