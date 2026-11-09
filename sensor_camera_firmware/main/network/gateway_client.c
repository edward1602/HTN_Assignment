#include "gateway_client.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

#include "app_config.h"
#include "esp_http_client.h"
#include "esp_log.h"

static const char *TAG = "gateway_client";
extern const char gateway_cert_pem_start[] asm("_binary_gateway_cert_pem_start");

static esp_http_client_handle_t make_client(const char *path, esp_http_client_method_t method)
{
    char url[160];
    snprintf(url, sizeof(url), "%s%s", GATEWAY_BASE_URL, path);
    esp_http_client_config_t config = {
        .url = url,
        .method = method,
        .cert_pem = gateway_cert_pem_start,
        .timeout_ms = HTTP_TIMEOUT_MS,
        .buffer_size = 1024,
        .buffer_size_tx = 2048,
    };
    esp_http_client_handle_t client = esp_http_client_init(&config);
    if (client) {
        esp_http_client_set_header(client, "X-Device-Token", GATEWAY_DEVICE_TOKEN);
    }
    return client;
}

gateway_command_t gateway_poll_command(void)
{
    gateway_command_t command = {0};
    esp_http_client_handle_t client = make_client("/api/device/command", HTTP_METHOD_GET);
    if (!client) return command;
    if (esp_http_client_open(client, 0) == ESP_OK) {
        esp_http_client_fetch_headers(client);
        if (esp_http_client_get_status_code(client) == 200) {
            char body[96] = {0};
            int n = esp_http_client_read(client, body, sizeof(body) - 1);
            if (n > 0) {
                command.reset = body[0] == 'R';
                const char *digits = body + (command.reset ? 1 : 0);
                char *end = NULL;
                unsigned long value = strtoul(digits, &end, 10);
                if (end != digits && *end == '\0' && value <= UINT32_MAX) {
                    command.id = (uint32_t)value;
                    command.received = true;
                }
            }
        }
    }
    esp_http_client_cleanup(client);
    return command;
}

bool gateway_acknowledge_reset(uint32_t command_id)
{
    esp_http_client_handle_t client = make_client("/api/device/reset_ack", HTTP_METHOD_POST);
    if (!client) return false;
    char command_text[16];
    snprintf(command_text, sizeof(command_text), "%" PRIu32, command_id);
    esp_http_client_set_header(client, "X-Command-Id", command_text);
    esp_err_t err = esp_http_client_open(client, 0);
    int status = -1;
    if (err == ESP_OK) {
        esp_http_client_fetch_headers(client);
        status = esp_http_client_get_status_code(client);
    }
    esp_http_client_cleanup(client);
    ESP_LOGI(TAG, "Reset Frame ID: HTTP %d", status);
    return err == ESP_OK && status == 200;
}

bool gateway_send_frame(const frame_packet_t *frame)
{
    esp_http_client_handle_t client = make_client("/api/frames", HTTP_METHOD_POST);
    if (!client) return false;
    char frame_text[16], command_text[16];
    snprintf(frame_text, sizeof(frame_text), "%" PRIu32, frame->frame_id);
    snprintf(command_text, sizeof(command_text), "%" PRIu32, frame->command_id);
    esp_http_client_set_header(client, "Content-Type", "image/jpeg");
    esp_http_client_set_header(client, "X-Device-Id", GATEWAY_DEVICE_ID);
    esp_http_client_set_header(client, "X-Frame-Id", frame_text);
    esp_http_client_set_header(client, "X-Command-Id", command_text);
    if (frame->occupancy[0]) {
        esp_http_client_set_header(client, "X-Occupancy", frame->occupancy);
    }
    esp_err_t err = esp_http_client_open(client, frame->length);
    size_t sent = 0;
    while (err == ESP_OK && sent < frame->length) {
        size_t chunk = frame->length - sent;
        if (chunk > 2048) chunk = 2048;
        int n = esp_http_client_write(client, (const char *)frame->jpeg + sent, chunk);
        if (n <= 0) {
            err = ESP_FAIL;
            break;
        }
        sent += n;
    }
    int status = -1;
    if (err == ESP_OK) {
        esp_http_client_fetch_headers(client);
        status = esp_http_client_get_status_code(client);
    }
    const bool ok = err == ESP_OK && status == 200;
    ESP_LOGI(TAG, "Frame %" PRIu32 ": %zu bytes, HTTP %d, %s",
             frame->frame_id, frame->length, status, ok ? "sent" : "failed");
    esp_http_client_cleanup(client);
    return ok;
}
