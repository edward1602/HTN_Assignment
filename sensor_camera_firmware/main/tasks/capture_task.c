#include "pipeline.h"

#include <inttypes.h>
#include <stdlib.h>
#include <string.h>

#include "app_config.h"
#include "camera.h"
#include "edge_inference.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_random.h"

static const char *TAG = "capture_task";

static int16_t logit_milli(float value)
{
    if (value >= 32.767f) return INT16_MAX;
    if (value <= -32.768f) return INT16_MIN;
    return (int16_t)(value * 1000.0f);
}

void frame_packet_free(frame_packet_t *frame)
{
    if (!frame) return;
    heap_caps_free(frame->jpeg);
    free(frame);
}

static void queue_latest(pipeline_t *pipeline, frame_packet_t *frame)
{
    if (xQueueSend(pipeline->frames, &frame, 0) == pdTRUE) return;

    frame_packet_t *previous = NULL;
    if (xQueueReceive(pipeline->frames, &previous, 0) == pdTRUE) {
        // Keep a requested capture until the gateway task has sent it.
        if (previous->command_id && !frame->command_id) {
            if (xQueueSend(pipeline->frames, &previous, 0) != pdTRUE) {
                frame_packet_free(previous);
            }
            frame_packet_free(frame);
            return;
        }
        frame_packet_free(previous);
    }
    if (xQueueSend(pipeline->frames, &frame, 0) != pdTRUE) {
        frame_packet_free(frame);
    }
}

static void capture_once(pipeline_t *pipeline, uint32_t frame_id, uint32_t command_id)
{
    camera_fb_t *fb = camera_capture();
    if (!fb) return;
    uint32_t captured_ms = xTaskGetTickCount() * portTICK_PERIOD_MS;
    if (fb->format != PIXFORMAT_JPEG) {
        ESP_LOGE(TAG, "Camera returned a non-JPEG frame");
        camera_release(fb);
        return;
    }

    edge_result_t result;
    bool classified = edge_classify_jpeg(fb->buf, fb->len, fb->width, fb->height, &result);
    if (classified) {
        ESP_LOGI(TAG, "Frame %" PRIu32 " occupancy P1=%c (%.3f) P2=%c (%.3f) P3=%c (%.3f)",
                 frame_id, result.state[0], result.logit[0],
                 result.state[1], result.logit[1], result.state[2], result.logit[2]);
        if (pipeline->statuses) {
            parking_snapshot_t snapshot = {
                .magic = PARKING_NOW_MAGIC,
                .version = PARKING_NOW_VERSION,
                .type = PARKING_NOW_SNAPSHOT,
                .boot_id = pipeline->boot_id,
                .frame_id = frame_id,
                .captured_ms = captured_ms,
                .period_ms = CAPTURE_INTERVAL_MS,
                .state = {result.state[0], result.state[1], result.state[2]},
                .logit_milli = {
                    logit_milli(result.logit[0]),
                    logit_milli(result.logit[1]),
                    logit_milli(result.logit[2]),
                },
            };
            xQueueOverwrite(pipeline->statuses, &snapshot);
        }
    } else {
        ESP_LOGW(TAG, "Frame %" PRIu32 " occupancy inference unavailable", frame_id);
    }

    // The driver has one framebuffer. Copy JPEG before returning it so HTTPS
    // cannot hold the camera while the next 5-second capture is due.
    frame_packet_t *frame = calloc(1, sizeof(*frame));
    if (frame) {
        frame->jpeg = heap_caps_malloc(fb->len, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (frame->jpeg) {
            memcpy(frame->jpeg, fb->buf, fb->len);
            frame->length = fb->len;
            frame->boot_id = pipeline->boot_id;
            frame->frame_id = frame_id;
            frame->command_id = command_id;
            frame->captured_ms = captured_ms;
            frame->period_ms = CAPTURE_INTERVAL_MS;
            if (classified) memcpy(frame->occupancy, result.state, sizeof(frame->occupancy));
        }
    }
    camera_release(fb);
    if (!frame || !frame->jpeg) {
        ESP_LOGW(TAG, "Frame %" PRIu32 " dropped: no memory for upload copy", frame_id);
        frame_packet_free(frame);
        return;
    }
    queue_latest(pipeline, frame);
}

void capture_task(void *arg)
{
    pipeline_t *pipeline = arg;
    uint32_t frame_id = 0;
    TickType_t next_capture = xTaskGetTickCount();
    const TickType_t period = pdMS_TO_TICKS(CAPTURE_INTERVAL_MS);
    for (;;) {
        TickType_t now = xTaskGetTickCount();
        if ((int32_t)(now - next_capture) >= 0) {
            capture_once(pipeline, ++frame_id, 0);
            do {
                next_capture += period;
            } while ((int32_t)(xTaskGetTickCount() - next_capture) >= 0);
            continue;
        }

        gateway_command_t command;
        if (xQueueReceive(pipeline->commands, &command, next_capture - now) != pdTRUE) continue;
        if (command.reset) {
            frame_packet_t *queued;
            while (xQueueReceive(pipeline->frames, &queued, 0) == pdTRUE) {
                frame_packet_free(queued);
            }
            parking_snapshot_t old_status;
            if (pipeline->statuses) xQueueReceive(pipeline->statuses, &old_status, 0);
            frame_id = 0;
            pipeline->boot_id = esp_random();
            next_capture = xTaskGetTickCount();
            xQueueSend(pipeline->reset_done, &command.id, 0);
            ESP_LOGI(TAG, "Frame ID reset by command %" PRIu32, command.id);
        } else {
            capture_once(pipeline, ++frame_id, command.id);
        }
    }
}
