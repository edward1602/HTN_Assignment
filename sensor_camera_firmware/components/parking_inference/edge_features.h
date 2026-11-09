#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define EDGE_DECODED_WIDTH 200
#define EDGE_DECODED_HEIGHT 150
#define EDGE_FEATURE_COUNT 256
#define EDGE_SCRATCH_BYTES 2048

// RGB888 image from a 1/8 UXGA JPEG decode. Scratch is caller-owned.
bool edge_extract_features(const uint8_t *rgb, uint16_t width, uint16_t height,
                           unsigned slot_index, uint8_t features[EDGE_FEATURE_COUNT],
                           uint8_t scratch[EDGE_SCRATCH_BYTES]);

float edge_predict_logit(const uint8_t features[EDGE_FEATURE_COUNT]);
