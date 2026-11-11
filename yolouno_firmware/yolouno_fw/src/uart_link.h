#pragma once
#include <stdint.h>
#include "types.h"

struct PlateInfo { char text[16]; float conf; bool readable; uint8_t slot; /* 0 = khong ro, 1..3 = P1..P3 */ FrameId fid; uint32_t rxMs; bool valid; };

void uart_begin();                      // driver ESP-IDF (ngat UART -> event queue -> uart task)
void uart_sendSlots();                  // goi tu control task khi co snapshot moi / khi PC hello
void uart_sendIoState();
bool uart_pcOnline();
bool uart_getPlate(PlateInfo* p);       // bien so gan nhat tu PC
bool uart_getSlotPlate(int slot, PlateInfo* p);   // bien so cua tung o (slot 0..2 = P1..P3); false neu chua co
void uart_setPlate(const PlateInfo& p); // chi control task goi