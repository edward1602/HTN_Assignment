#include "edge_inference.h"

#include <limits.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "jpeg_decoder.h"

#include "edge_features.h"
#include "parking_tflite.h"

static const char *TAG = "edge_inference";

bool edge_classify_jpeg(const uint8_t *jpeg, size_t length,
                        uint16_t width, uint16_t height, edge_result_t *result)
{
    if (!jpeg || !result || width != 1600 || height != 1200 || length > UINT32_MAX) {
        ESP_LOGW(TAG, "Expected UXGA JPEG frame for occupancy inference");
        return false;
    }

    const size_t rgb_size = EDGE_DECODED_WIDTH * EDGE_DECODED_HEIGHT * 3;
    uint8_t *rgb = heap_caps_malloc(rgb_size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!rgb) {
        ESP_LOGE(TAG, "Cannot allocate %zu bytes in PSRAM", rgb_size);
        return false;
    }
    esp_jpeg_image_cfg_t config = {
        .indata = (uint8_t *)jpeg,
        .indata_size = (uint32_t)length,
        .outbuf = rgb,
        .outbuf_size = (uint32_t)rgb_size,
        .out_format = JPEG_IMAGE_FORMAT_RGB888,
        .out_scale = JPEG_IMAGE_SCALE_1_8,
        .flags.swap_color_bytes = 0,
    };
    esp_jpeg_image_output_t decoded = {0};
    esp_err_t err = esp_jpeg_decode(&config, &decoded);
    if (err != ESP_OK || decoded.width != EDGE_DECODED_WIDTH ||
        decoded.height != EDGE_DECODED_HEIGHT) {
        ESP_LOGE(TAG, "JPEG 1/8 decode failed: %d, output %ux%u", err,
                 decoded.width, decoded.height);
        heap_caps_free(rgb);
        return false;
    }

    uint8_t *scratch = heap_caps_malloc(EDGE_SCRATCH_BYTES, MALLOC_CAP_8BIT);
    if (!scratch) {
        heap_caps_free(rgb);
        ESP_LOGE(TAG, "Cannot allocate edge scratch buffer");
        return false;
    }
    uint8_t features[EDGE_FEATURE_COUNT];
    edge_result_t computed = {0};
    for (unsigned slot = 0; slot < 3; ++slot) {
        if (!edge_extract_features(rgb, decoded.width, decoded.height, slot,
                                   features, scratch)) {
            heap_caps_free(scratch);
            heap_caps_free(rgb);
            return false;
        }
        if (!parking_tflite_predict(features, &computed.logit[slot])) {
            heap_caps_free(scratch);
            heap_caps_free(rgb);
            return false;
        }
        computed.state[slot] = computed.logit[slot] >= 0.0f ? 'F' : 'E';
    }
    computed.state[3] = '\0';
    memcpy(result, &computed, sizeof(computed));
    heap_caps_free(scratch);
    heap_caps_free(rgb);
    return true;
}
