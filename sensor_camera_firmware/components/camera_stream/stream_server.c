#include "stream_server.h"

#include <string.h>

#include "camera.h"
#include "esp_camera.h"
#include "esp_err.h"
#include "esp_event.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "nvs_flash.h"

#define WIFI_AP_SSID      "ESP32-CAMERA"
#define WIFI_AP_PASSWORD  "12345678"
#define WIFI_AP_CHANNEL   1
#define WIFI_AP_MAX_CONN  4

static const char *TAG = "stream";

static esp_err_t check_err(esp_err_t err, const char *message)
{
    if (err != ESP_OK)
    {
        ESP_LOGE(TAG, "%s: %s", message, esp_err_to_name(err));
    }

    return err;
}

static esp_err_t root_handler(httpd_req_t *req)
{
    const char *html =
        "<!doctype html>"
        "<html>"
        "<head>"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<title>ESP32 Camera</title>"
        "<style>"
        "body{margin:0;background:#111;color:#eee;font-family:Arial,sans-serif;text-align:center}"
        "h1{font-size:20px;margin:16px}"
        "img{max-width:100vw;width:100%;height:auto;background:#000}"
        "</style>"
        "</head>"
        "<body>"
        "<h1>ESP32 OV2640</h1>"
        "<img id=\"camera\" src=\"/capture\" alt=\"Camera image\">"
        "<script>"
        "const image=document.getElementById('camera');"
        "const refresh=()=>{image.src='/capture?t='+Date.now()};"
        "image.onload=()=>setTimeout(refresh,1500);"
        "image.onerror=()=>setTimeout(refresh,3000);"
        "</script>"
        "</body>"
        "</html>";

    httpd_resp_set_type(req, "text/html");
    return httpd_resp_send(req, html, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t capture_handler(httpd_req_t *req)
{
    camera_fb_t *fb = NULL;
    for (int attempt = 0; attempt < 3; ++attempt)
    {
        fb = camera_capture();
        if (fb != NULL)
        {
            break;
        }

        ESP_LOGW(TAG, "Capture attempt %d failed", attempt + 1);
    }

    if (fb == NULL)
    {
        return httpd_resp_send_err(
            req,
            HTTPD_500_INTERNAL_SERVER_ERROR,
            "Camera capture failed"
        );
    }

    if (fb->format != PIXFORMAT_JPEG)
    {
        camera_release(fb);
        return httpd_resp_send_err(
            req,
            HTTPD_500_INTERNAL_SERVER_ERROR,
            "Camera did not return JPEG"
        );
    }

    httpd_resp_set_type(req, "image/jpeg");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store, no-cache, must-revalidate");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");

    esp_err_t err = httpd_resp_send(req, (const char *)fb->buf, fb->len);
    ESP_LOGI(TAG, "Snapshot sent: %zux%zu, %zu bytes",
             fb->width, fb->height, fb->len);
    camera_release(fb);

    return err;
}

static esp_err_t wifi_ap_start(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND)
    {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    err = check_err(err, "nvs_flash_init failed");
    if (err != ESP_OK)
    {
        return err;
    }

    err = check_err(esp_netif_init(), "esp_netif_init failed");
    if (err != ESP_OK)
    {
        return err;
    }

    err = check_err(esp_event_loop_create_default(), "event loop failed");
    if (err != ESP_OK)
    {
        return err;
    }

    esp_netif_create_default_wifi_ap();

    wifi_init_config_t wifi_init_config = WIFI_INIT_CONFIG_DEFAULT();
    err = check_err(esp_wifi_init(&wifi_init_config), "esp_wifi_init failed");
    if (err != ESP_OK)
    {
        return err;
    }

    wifi_config_t wifi_config = {
        .ap = {
            .ssid = WIFI_AP_SSID,
            .ssid_len = strlen(WIFI_AP_SSID),
            .channel = WIFI_AP_CHANNEL,
            .password = WIFI_AP_PASSWORD,
            .max_connection = WIFI_AP_MAX_CONN,
            .authmode = WIFI_AUTH_WPA_WPA2_PSK,
        },
    };

    if (strlen(WIFI_AP_PASSWORD) == 0)
    {
        wifi_config.ap.authmode = WIFI_AUTH_OPEN;
    }

    err = check_err(esp_wifi_set_mode(WIFI_MODE_AP), "set AP mode failed");
    if (err != ESP_OK)
    {
        return err;
    }

    err = check_err(esp_wifi_set_config(WIFI_IF_AP, &wifi_config), "set AP config failed");
    if (err != ESP_OK)
    {
        return err;
    }

    err = check_err(esp_wifi_start(), "wifi start failed");
    if (err != ESP_OK)
    {
        return err;
    }

    ESP_LOGI(TAG, "Wi-Fi AP started");
    ESP_LOGI(TAG, "SSID: %s", WIFI_AP_SSID);
    ESP_LOGI(TAG, "Password: %s", WIFI_AP_PASSWORD);
    ESP_LOGI(TAG, "Open: http://192.168.4.1/");
    ESP_LOGI(TAG, "Capture: http://192.168.4.1/capture");

    return ESP_OK;
}

esp_err_t stream_server_start(void)
{
    esp_err_t err = check_err(wifi_ap_start(), "wifi AP start failed");
    if (err != ESP_OK)
    {
        return err;
    }

    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    config.server_port = 80;
    config.ctrl_port = 32768;
    config.stack_size = 8192;

    httpd_handle_t server = NULL;
    err = check_err(httpd_start(&server, &config), "http server start failed");
    if (err != ESP_OK)
    {
        return err;
    }

    httpd_uri_t root_uri = {
        .uri = "/",
        .method = HTTP_GET,
        .handler = root_handler,
        .user_ctx = NULL,
    };

    httpd_uri_t capture_uri = {
        .uri = "/capture",
        .method = HTTP_GET,
        .handler = capture_handler,
        .user_ctx = NULL,
    };

    err = check_err(httpd_register_uri_handler(server, &root_uri), "register / failed");
    if (err != ESP_OK)
    {
        return err;
    }

    err = check_err(httpd_register_uri_handler(server, &capture_uri), "register /capture failed");
    if (err != ESP_OK)
    {
        return err;
    }

    ESP_LOGI(TAG, "HTTP snapshot server started");
    return ESP_OK;
}
