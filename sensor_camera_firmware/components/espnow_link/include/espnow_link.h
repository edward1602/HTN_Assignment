#pragma once

#include <stdbool.h>

#include "esp_err.h"
#include "espnow_protocol.h"

bool espnow_peer_configured(const uint8_t mac[6]);
esp_err_t espnow_link_start(const uint8_t mac[6]);
bool espnow_send_snapshot(const parking_snapshot_t *snapshot);
