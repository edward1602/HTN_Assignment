#pragma once

#include <stdint.h>

// Shared wire format for the ESP32-S3 Sensor and YoloUNO (both little-endian).
// Copy this header into the YoloUNO firmware when implementing its receiver.
#define PARKING_NOW_MAGIC 0x504Bu
#define PARKING_NOW_VERSION 1u
#define PARKING_NOW_SNAPSHOT 1u
#define PARKING_NOW_ACK 2u

typedef struct __attribute__((packed)) {
    uint16_t magic;
    uint8_t version;
    uint8_t type;
    uint32_t boot_id;
    uint32_t frame_id;
    uint32_t captured_ms;
    uint16_t period_ms;
    char state[3];            // P1, P2, P3: 'E' or 'F'.
    int16_t logit_milli[3];  // Dequantized TFLite logits * 1000, not probabilities.
} parking_snapshot_t;

typedef struct __attribute__((packed)) {
    uint16_t magic;
    uint8_t version;
    uint8_t type;
    uint32_t boot_id;
    uint32_t frame_id;
} parking_ack_t;

_Static_assert(sizeof(parking_snapshot_t) == 27, "Unexpected ESP-NOW snapshot size");
_Static_assert(sizeof(parking_ack_t) == 12, "Unexpected ESP-NOW ACK size");
