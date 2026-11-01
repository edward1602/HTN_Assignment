idf_component_register(
    SRCS
        "stream_server.c"

    INCLUDE_DIRS
        "include"

    REQUIRES
        ov2640_camera
        esp_wifi
        esp_event
        esp_http_server
        esp_netif
        nvs_flash
)
