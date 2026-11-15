#include "pipeline.h"

#include <inttypes.h>

#include "esp_log.h"
#include "espnow_link.h"
#include "wifi_station.h"

static const char *TAG = "status_task";

void status_task(void *arg)
{
    pipeline_t *pipeline = arg;

    xEventGroupWaitBits(
        pipeline->wifi,
        WIFI_CONNECTED_BIT,
        pdFALSE,
        pdFALSE,
        portMAX_DELAY
    );

    esp_err_t err = espnow_link_start(pipeline->yolo_mac);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "ESP-NOW initialization failed: %s",
                 esp_err_to_name(err));
        vTaskDelete(NULL);
        return;
    }

    for (;;) {
        parking_snapshot_t snapshot;

        if (xQueueReceive(pipeline->statuses, &snapshot, portMAX_DELAY) != pdTRUE) {
            continue;
        }

        if (!(xEventGroupGetBits(pipeline->wifi) & WIFI_CONNECTED_BIT)) {
            ESP_LOGW(TAG,
                     "Wi-Fi disconnected; skip ESP-NOW frame=%" PRIu32,
                     snapshot.frame_id);
            continue;
        }

        if (espnow_send_snapshot(&snapshot)) {
            ESP_LOGI(TAG,
                     "YoloUNO ACK received: boot=%" PRIu32
                     " frame=%" PRIu32,
                     snapshot.boot_id,
                     snapshot.frame_id);
        } else {
            ESP_LOGW(TAG,
                     "No matching YoloUNO ACK: boot=%" PRIu32
                     " frame=%" PRIu32,
                     snapshot.boot_id,
                     snapshot.frame_id);
        }
    }
}