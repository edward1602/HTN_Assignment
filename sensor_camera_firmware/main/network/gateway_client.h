#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "pipeline.h"

gateway_command_t gateway_poll_command(void);
bool gateway_acknowledge_reset(uint32_t command_id);
bool gateway_send_frame(const frame_packet_t *frame);
