#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "esp_log.h"

#include "camera.h"
#include "stream_server.h"

static const char *TAG = "main";

void app_main(void)
{
    if (camera_init() != ESP_OK)
    {
        ESP_LOGE(TAG, "Camera initialization failed");
        return;
    }

    if (stream_server_start() != ESP_OK)
    {
        ESP_LOGE(TAG, "Stream server startup failed");
        return;
    }

    while (1)
    {
        vTaskDelay(pdMS_TO_TICKS(10000));
    }
}
