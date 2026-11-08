idf_component_register(
    SRCS
        "main.c"

    INCLUDE_DIRS
        "."

    REQUIRES
        ov2640_camera
        esp_wifi
        esp_event
        esp_netif
        esp_http_client
        nvs_flash
    EMBED_TXTFILES "gateway_cert.pem"
)
