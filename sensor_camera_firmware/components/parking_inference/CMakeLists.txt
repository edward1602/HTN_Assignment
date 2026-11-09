idf_component_register(
    SRCS "edge_features.c" "edge_inference.c"
    INCLUDE_DIRS "include"
    PRIV_INCLUDE_DIRS "."
    REQUIRES espressif__esp_jpeg
)
