#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    char state[4];  // E/F for P1, P2, P3; null terminator.
    float logit[3];
} edge_result_t;

bool edge_classify_jpeg(const uint8_t *jpeg, size_t length,
                        uint16_t width, uint16_t height, edge_result_t *result);
