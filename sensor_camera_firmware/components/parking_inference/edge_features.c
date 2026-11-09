#include "edge_features.h"

#include <stdlib.h>

#include "edge_model_data.h"

bool edge_extract_features(const uint8_t *rgb, uint16_t width, uint16_t height,
                           unsigned slot_index, uint8_t features[EDGE_FEATURE_COUNT],
                           uint8_t scratch[EDGE_SCRATCH_BYTES])
{
    static const uint16_t x_bounds[4] = {0, 66, 134, 200};
    if (!rgb || !features || !scratch || width != EDGE_DECODED_WIDTH ||
        height != EDGE_DECODED_HEIGHT || slot_index > 2) {
        return false;
    }

    uint8_t *gray = scratch;
    uint8_t *edges = scratch + 1024;
    const unsigned x0 = x_bounds[slot_index];
    const unsigned roi_width = x_bounds[slot_index + 1] - x0;
    for (unsigned y = 0; y < 32; ++y) {
        const unsigned source_y = 38 + ((2 * y + 1) * 79) / 64;
        for (unsigned x = 0; x < 32; ++x) {
            const unsigned source_x = x0 + ((2 * x + 1) * roi_width) / 64;
            const uint8_t *pixel = rgb + 3 * (source_y * width + source_x);
            gray[y * 32 + x] = (uint8_t)((77u * pixel[0] + 150u * pixel[1] +
                                          29u * pixel[2] + 128u) >> 8);
        }
    }

    for (unsigned y = 0; y < 32; ++y) {
        for (unsigned x = 0; x < 32; ++x) {
            const unsigned index = y * 32 + x;
            const int left = x ? gray[index - 1] : gray[index];
            const int up = y ? gray[index - 32] : gray[index];
            int edge = 3 * (abs((int)gray[index] - left) + abs((int)gray[index] - up));
            if (edge > 255) edge = 255;
            edges[index] = (uint8_t)edge;
        }
    }

    for (unsigned y = 0; y < 16; ++y) {
        for (unsigned x = 0; x < 16; ++x) {
            const unsigned index = (2 * y) * 32 + 2 * x;
            const unsigned sum = edges[index] + edges[index + 1] +
                                 edges[index + 32] + edges[index + 33];
            features[y * 16 + x] = (uint8_t)((sum + 2) / 4);
        }
    }
    return true;
}

float edge_predict_logit(const uint8_t features[EDGE_FEATURE_COUNT])
{
    float logit = edge_model_bias;
    for (unsigned i = 0; i < EDGE_FEATURE_COUNT; ++i) {
        logit += edge_model_weights[i] * features[i];
    }
    return logit;
}
