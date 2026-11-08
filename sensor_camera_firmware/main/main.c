#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/event_groups.h"
#include "esp_event.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "nvs_flash.h"

#include "app_config.h"
#include "camera.h"

static const char *TAG = "camera_node";
static EventGroupHandle_t wifi_events;
#define WIFI_CONNECTED BIT0

extern const char gateway_cert_pem_start[] asm("_binary_gateway_cert_pem_start");

static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    (void)data;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(wifi_events, WIFI_CONNECTED);
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        xEventGroupSetBits(wifi_events, WIFI_CONNECTED);
        ESP_LOGI(TAG, "Wi-Fi connected; gateway %s", GATEWAY_BASE_URL);
    }
}

static esp_err_t wifi_start(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    if (err != ESP_OK) return err;
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_events = xEventGroupCreate();
    if (!wifi_events) return ESP_ERR_NO_MEM;
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event_handler, NULL));
    wifi_config_t config = { 0 };
    snprintf((char *)config.sta.ssid, sizeof(config.sta.ssid), "%s", CAMERA_WIFI_SSID);
    snprintf((char *)config.sta.password, sizeof(config.sta.password), "%s", CAMERA_WIFI_PASSWORD);
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &config));
    return esp_wifi_start();
}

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
        esp_http_client_set_method(client, method);
        esp_http_client_set_header(client, "X-Device-Token", GATEWAY_DEVICE_TOKEN);
    }
    return client;
}

typedef struct {
    uint32_t id;
    bool reset;
} gateway_command_t;

// Gateway tra so thap phan cho chup anh, "R<id>" cho reset Frame ID.
static gateway_command_t poll_command(void)
{
    esp_http_client_handle_t client = make_client("/api/device/command", HTTP_METHOD_GET);
    gateway_command_t command = { 0 };
    if (!client) return command;
    esp_err_t err = esp_http_client_open(client, 0);
    if (err == ESP_OK) {
        esp_http_client_fetch_headers(client);
        if (esp_http_client_get_status_code(client) == 200) {
            char body[96] = { 0 };
            int n = esp_http_client_read(client, body, sizeof(body) - 1);
            if (n > 0) {
                command.reset = body[0] == 'R';
                const char *digits = body + (command.reset ? 1 : 0);
                char *end = NULL;
                unsigned long value = strtoul(digits, &end, 10);
                if (end != digits && *end == '\0' && value <= UINT32_MAX) {
                    command.id = (uint32_t)value;
                }
            }
        }
    }
    esp_http_client_cleanup(client);
    return command;
}

static bool acknowledge_reset(uint32_t command_id)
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

static bool send_frame(uint32_t frame_id, uint32_t command_id)
{
    camera_fb_t *fb = camera_capture();
    if (!fb) return false;
    if (fb->format != PIXFORMAT_JPEG) {
        ESP_LOGE(TAG, "Camera returned a non-JPEG frame");
        camera_release(fb);
        return false;
    }
    esp_http_client_handle_t client = make_client("/api/frames", HTTP_METHOD_POST);
    if (!client) {
        camera_release(fb);
        return false;
    }
    char frame_text[16], command_text[16];
    snprintf(frame_text, sizeof(frame_text), "%" PRIu32, frame_id);
    snprintf(command_text, sizeof(command_text), "%" PRIu32, command_id);
    esp_http_client_set_header(client, "Content-Type", "image/jpeg");
    esp_http_client_set_header(client, "X-Device-Id", GATEWAY_DEVICE_ID);
    esp_http_client_set_header(client, "X-Frame-Id", frame_text);
    esp_http_client_set_header(client, "X-Command-Id", command_text);
    esp_err_t err = esp_http_client_open(client, fb->len);
    size_t sent = 0;
    while (err == ESP_OK && sent < fb->len) {
        size_t chunk = fb->len - sent;
        if (chunk > 2048) chunk = 2048;
        int n = esp_http_client_write(client, (const char *)fb->buf + sent, chunk);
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
    bool ok = err == ESP_OK && status == 200;
    ESP_LOGI(TAG, "Frame %" PRIu32 ": %zu bytes, HTTP %d, %s",
             frame_id, fb->len, status, ok ? "sent" : "failed");
    esp_http_client_cleanup(client);
    camera_release(fb);
    return ok;
}

void app_main(void)
{
    if (strcmp(CAMERA_WIFI_SSID, "CHANGE_WIFI_SSID") == 0) {
        ESP_LOGW(TAG, "Wi-Fi/gateway placeholders still need configuration");
    }
    ESP_ERROR_CHECK(wifi_start());
    if (camera_init() != ESP_OK) {
        ESP_LOGE(TAG, "Camera initialization failed");
        return;
    }
    uint32_t frame_id = 0;
    TickType_t next_capture = xTaskGetTickCount();
    TickType_t next_poll = xTaskGetTickCount();
    for (;;) {
        if (!(xEventGroupGetBits(wifi_events) & WIFI_CONNECTED)) {
            vTaskDelay(pdMS_TO_TICKS(500));
            continue;
        }
        TickType_t now = xTaskGetTickCount();
        if ((int32_t)(now - next_poll) >= 0) {
            gateway_command_t pending = poll_command();
            next_poll = xTaskGetTickCount() + pdMS_TO_TICKS(COMMAND_POLL_MS);
            if (pending.id && pending.reset) {
                frame_id = 0;
                if (acknowledge_reset(pending.id)) {
                    next_capture = xTaskGetTickCount();
                }
                continue;
            }
            if (pending.id) {
                send_frame(++frame_id, pending.id);
                continue;
            }
        }
        now = xTaskGetTickCount();
        if ((int32_t)(now - next_capture) >= 0) {
            send_frame(++frame_id, 0);
            // Giu moc 10 s; bo qua moc da tre, khong chup don.
            do {
                next_capture += pdMS_TO_TICKS(CAPTURE_INTERVAL_MS);
            } while ((int32_t)(xTaskGetTickCount() - next_capture) >= 0);
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}
