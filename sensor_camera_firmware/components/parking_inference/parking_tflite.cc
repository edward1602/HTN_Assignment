#include "parking_tflite.h"

#include <cmath>
#include <cstdint>

#include "esp_log.h"
#include "model_data.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/schema/schema_generated.h"

namespace {
constexpr size_t kTensorArenaSize = 16 * 1024;
alignas(16) uint8_t tensor_arena[kTensorArenaSize];
const tflite::Model *model = nullptr;
tflite::MicroInterpreter *interpreter = nullptr;
TfLiteTensor *input = nullptr;
TfLiteTensor *output = nullptr;
const char *TAG = "parking_tflite";
}  // namespace

extern "C" bool parking_tflite_init(void)
{
    model = tflite::GetModel(parking_model_data);
    if (!model || model->version() != TFLITE_SCHEMA_VERSION) {
        ESP_LOGE(TAG, "Unsupported TFLite model schema");
        return false;
    }
    static tflite::MicroMutableOpResolver<1> resolver;
    if (resolver.AddFullyConnected() != kTfLiteOk) {
        ESP_LOGE(TAG, "Cannot register FULLY_CONNECTED");
        return false;
    }
    static tflite::MicroInterpreter instance(model, resolver, tensor_arena, kTensorArenaSize);
    interpreter = &instance;
    if (interpreter->AllocateTensors() != kTfLiteOk) {
        ESP_LOGE(TAG, "TFLite tensor allocation failed");
        return false;
    }
    input = interpreter->input(0);
    output = interpreter->output(0);
    if (!input || !output || input->type != kTfLiteInt8 || output->type != kTfLiteInt8 ||
        input->dims->size != 2 || input->dims->data[0] != 1 || input->dims->data[1] != 256 ||
        output->dims->size != 2 || output->dims->data[0] != 1 || output->dims->data[1] != 1 ||
        input->params.scale <= 0.0f || output->params.scale <= 0.0f) {
        ESP_LOGE(TAG, "Unexpected TFLite tensor type, shape, or quantization");
        return false;
    }
    ESP_LOGI(TAG, "INT8 model ready (%zu bytes), tensor arena %zu/%zu bytes",
             parking_model_size, interpreter->arena_used_bytes(), kTensorArenaSize);
    return true;
}

extern "C" bool parking_tflite_predict(const uint8_t features[256], float *logit)
{
    if (!interpreter || !input || !output || !features || !logit) return false;
    const float scale = input->params.scale;
    const int zero_point = input->params.zero_point;
    for (int i = 0; i < 256; ++i) {
        int quantized = static_cast<int>(std::nearbyint(features[i] / scale + zero_point));
        if (quantized < -128) quantized = -128;
        if (quantized > 127) quantized = 127;
        input->data.int8[i] = static_cast<int8_t>(quantized);
    }
    if (interpreter->Invoke() != kTfLiteOk) {
        ESP_LOGE(TAG, "TFLite Invoke() failed");
        return false;
    }
    *logit = (static_cast<int>(output->data.int8[0]) - output->params.zero_point) *
             output->params.scale;
    return true;
}
