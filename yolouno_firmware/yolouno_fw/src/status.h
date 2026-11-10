#pragma once
#include <ArduinoJson.h>
// Dien trang thai dung chung cho web local (/api/status) va ban tin io_state qua UART.
void status_fill(JsonObject o, bool withSlots);
