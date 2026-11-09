#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Call once before starting the capture task. The interpreter is used by that task only.
bool parking_tflite_init(void);
bool parking_tflite_predict(const uint8_t features[256], float *logit);

#ifdef __cplusplus
}
#endif
