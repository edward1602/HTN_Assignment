#include "espnow_link.h"

#include <string.h>

#include "esp_log.h"
#include "esp_now.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"

static const char *TAG = "espnow_link";
static uint8_t peer_mac[6];
static QueueHandle_t acknowledgements;

bool espnow_peer_configured(const uint8_t mac[6])
{
    const uint8_t zero[6] = {0};
    return mac && memcmp(mac, zero, sizeof(zero)) != 0 &&
           !(mac[0] & 1u); // A unicast peer is required for APP_ACK.
}

static void on_receive(const esp_now_recv_info_t *info, const uint8_t *data, int length)
{
    if (!info || !info->src_addr || memcmp(info->src_addr, peer_mac, sizeof(peer_mac)) != 0 ||
        length != sizeof(parking_ack_t) || !data) return;
    parking_ack_t ack;
    memcpy(&ack, data, sizeof(ack));
    if (ack.magic != PARKING_NOW_MAGIC || ack.version != PARKING_NOW_VERSION ||
        ack.type != PARKING_NOW_ACK) return;
    xQueueSend(acknowledgements, &ack, 0);
}

esp_err_t espnow_link_start(const uint8_t mac[6])
{
    if (!espnow_peer_configured(mac)) return ESP_ERR_INVALID_ARG;
    memcpy(peer_mac, mac, sizeof(peer_mac));
    acknowledgements = xQueueCreate(4, sizeof(parking_ack_t));
    if (!acknowledgements) return ESP_ERR_NO_MEM;
    esp_err_t err = esp_now_init();
    if (err != ESP_OK) goto fail_queue;
    err = esp_now_register_recv_cb(on_receive);
    if (err != ESP_OK) goto fail_now;
    esp_now_peer_info_t peer = {0};
    memcpy(peer.peer_addr, peer_mac, sizeof(peer_mac));
    peer.channel = 0; // Follow the current Wi-Fi STA channel.
    peer.ifidx = WIFI_IF_STA;
    peer.encrypt = false;
    err = esp_now_add_peer(&peer);
    if (err != ESP_OK) goto fail_now;
    ESP_LOGI(TAG, "YoloUNO peer %02x:%02x:%02x:%02x:%02x:%02x",
             peer_mac[0], peer_mac[1], peer_mac[2],
             peer_mac[3], peer_mac[4], peer_mac[5]);
    return ESP_OK;

fail_now:
    esp_now_deinit();
fail_queue:
    vQueueDelete(acknowledgements);
    acknowledgements = NULL;
    return err;
}

bool espnow_send_snapshot(const parking_snapshot_t *snapshot)
{
    parking_ack_t ack;
    while (xQueueReceive(acknowledgements, &ack, 0) == pdTRUE) { }
    for (unsigned attempt = 1; attempt <= 3; ++attempt) {
        esp_err_t err = esp_now_send(peer_mac, (const uint8_t *)snapshot, sizeof(*snapshot));
        if (err != ESP_OK) {
            ESP_LOGW(TAG, "Frame %lu ESP-NOW send error: %s",
                     (unsigned long)snapshot->frame_id, esp_err_to_name(err));
            continue;
        }
        TickType_t deadline = xTaskGetTickCount() + pdMS_TO_TICKS(300);
        for (;;) {
            TickType_t now = xTaskGetTickCount();
            if ((int32_t)(deadline - now) <= 0) break;
            if (xQueueReceive(acknowledgements, &ack, deadline - now) != pdTRUE) break;
            if (ack.boot_id == snapshot->boot_id && ack.frame_id == snapshot->frame_id) {
                return true;
            }
        }
    }
    return false;
}
