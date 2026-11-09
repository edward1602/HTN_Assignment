#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/queue.h"
#include "espnow_protocol.h"

typedef struct {
    uint8_t *jpeg;
    size_t length;
    uint32_t boot_id;
    uint32_t frame_id;
    uint32_t command_id;
    uint32_t captured_ms;
    uint32_t period_ms;
    char occupancy[4];
} frame_packet_t;

typedef struct {
    uint32_t id;
    bool reset;
    bool received; // True only when the gateway returned a valid command response.
} gateway_command_t;

typedef struct {
    QueueHandle_t frames;       // One pending JPEG; the producer replaces stale frames.
    QueueHandle_t commands;     // Gateway -> camera owner.
    QueueHandle_t reset_done;   // Camera owner -> gateway, before reset ACK.
    QueueHandle_t statuses;     // Latest E/F snapshot for YoloUNO, if configured.
    EventGroupHandle_t wifi;
    uint32_t boot_id;           // Camera owner changes this on Frame ID reset.
    uint8_t yolo_mac[6];
} pipeline_t;

void capture_task(void *arg);
void gateway_task(void *arg);
void status_task(void *arg);
void frame_packet_free(frame_packet_t *frame);
