idf_component_register(
    SRCS
        "app_main.c"
        "tasks/capture_task.c"
        "tasks/gateway_task.c"
        "tasks/status_task.c"
        "network/gateway_client.c"
        "network/wifi_station.c"
    INCLUDE_DIRS "." "tasks" "network"
    REQUIRES
        ov2640_camera
        parking_inference
        espnow_link
        esp_wifi
        esp_event
        esp_netif
        esp_http_client
        nvs_flash
    EMBED_TXTFILES "gateway_cert.pem"
)
