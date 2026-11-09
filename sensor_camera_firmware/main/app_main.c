#include <string.h>

#include "app_config.h"
#include "camera.h"
#include "esp_log.h"
#include "esp_random.h"
#include "espnow_link.h"
#include "pipeline.h"
#include "parking_tflite.h"
#include "wifi_station.h"

static const char *TAG = "camera_node";
static pipeline_t pipeline;

#ifndef YOLO_UNO_MAC
#define YOLO_UNO_MAC {0, 0, 0, 0, 0, 0}
#endif
static const uint8_t yolo_mac[6] = YOLO_UNO_MAC;

void app_main(void)
{
    if (strcmp(CAMERA_WIFI_SSID, "CHANGE_WIFI_SSID") == 0) {
        ESP_LOGW(TAG, "Wi-Fi/gateway placeholders still need configuration");
    }
    if (camera_init() != ESP_OK) {
        ESP_LOGE(TAG, "Camera initialization failed");
        return;
    }
    if (!parking_tflite_init()) {
        ESP_LOGE(TAG, "INT8 occupancy model initialization failed");
        return;
    }
    pipeline.frames = xQueueCreate(1, sizeof(frame_packet_t *));
    pipeline.commands = xQueueCreate(1, sizeof(gateway_command_t));
    pipeline.reset_done = xQueueCreate(1, sizeof(uint32_t));
    const bool has_yolo_peer = espnow_peer_configured(yolo_mac);
    if (has_yolo_peer) {
        pipeline.statuses = xQueueCreate(1, sizeof(parking_snapshot_t));
        memcpy(pipeline.yolo_mac, yolo_mac, sizeof(yolo_mac));
    }
    pipeline.wifi = xEventGroupCreate();
    if (!pipeline.frames || !pipeline.commands || !pipeline.reset_done || !pipeline.wifi ||
        (has_yolo_peer && !pipeline.statuses)) {
        ESP_LOGE(TAG, "Cannot create FreeRTOS queues/events");
        return;
    }
    ESP_ERROR_CHECK(sensor_wifi_start(pipeline.wifi));
    pipeline.boot_id = esp_random();
    if (pipeline.statuses) {
        if (xTaskCreate(status_task, "status", 4096, &pipeline, 5, NULL) != pdPASS) {
            ESP_LOGE(TAG, "Cannot start ESP-NOW status task");
            return;
        }
    } else {
        ESP_LOGW(TAG, "ESP-NOW disabled: configure YOLO_UNO_MAC in app_config.h");
    }
    if (xTaskCreate(capture_task, "capture", 8192, &pipeline, 6, NULL) != pdPASS ||
        xTaskCreate(gateway_task, "gateway", 12288, &pipeline, 5, NULL) != pdPASS) {
        ESP_LOGE(TAG, "Cannot start capture/gateway tasks");
        return;
    }
}
