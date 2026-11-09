#include "pipeline.h"

#include <inttypes.h>

#include "app_config.h"
#include "esp_log.h"
#include "gateway_client.h"
#include "wifi_station.h"

static const char *TAG = "gateway_task";

static bool handle_command(pipeline_t *pipeline, gateway_command_t command)
{
    if (xQueueSend(pipeline->commands, &command, pdMS_TO_TICKS(1000)) != pdTRUE) {
        ESP_LOGW(TAG, "Command queue full; retry on next poll");
        return false;
    }
    if (command.reset) {
        uint32_t completed = 0;
        if (xQueueReceive(pipeline->reset_done, &completed, pdMS_TO_TICKS(3000)) == pdTRUE &&
            completed == command.id) {
            return gateway_acknowledge_reset(command.id);
        } else {
            ESP_LOGW(TAG, "Reset command %" PRIu32 " timed out", command.id);
        }
        return false;
    }

    // A manual capture must be sent with its own command ID. Discard older
    // periodic frames while waiting for the camera task to produce it.
    TickType_t deadline = xTaskGetTickCount() + pdMS_TO_TICKS(CAPTURE_INTERVAL_MS + 3000);
    for (;;) {
        TickType_t now = xTaskGetTickCount();
        if ((int32_t)(deadline - now) <= 0) break;
        frame_packet_t *frame = NULL;
        if (xQueueReceive(pipeline->frames, &frame, deadline - now) != pdTRUE) break;
        if (frame->command_id == command.id) {
            gateway_send_frame(frame);
            frame_packet_free(frame);
            return true;
        }
        frame_packet_free(frame);
    }
    ESP_LOGW(TAG, "Capture command %" PRIu32 " timed out; gateway may retry", command.id);
    return false;
}

void gateway_task(void *arg)
{
    pipeline_t *pipeline = arg;
    TickType_t next_poll = xTaskGetTickCount();
    bool reset_pending = false;
    for (;;) {
        if (!(xEventGroupGetBits(pipeline->wifi) & WIFI_CONNECTED_BIT)) {
            vTaskDelay(pdMS_TO_TICKS(500));
            continue;
        }
        TickType_t now = xTaskGetTickCount();
        if ((int32_t)(now - next_poll) >= 0) {
            gateway_command_t command = gateway_poll_command();
            next_poll = xTaskGetTickCount() + pdMS_TO_TICKS(COMMAND_POLL_MS);
            if (command.id) {
                if (command.reset) {
                    reset_pending = !handle_command(pipeline, command);
                } else {
                    handle_command(pipeline, command);
                }
                continue;
            }
            if (command.received) reset_pending = false;
        }
        if (reset_pending) {
            vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }
        frame_packet_t *frame = NULL;
        if (xQueueReceive(pipeline->frames, &frame, pdMS_TO_TICKS(100)) == pdTRUE) {
            gateway_send_frame(frame);
            frame_packet_free(frame);
        }
    }
}
