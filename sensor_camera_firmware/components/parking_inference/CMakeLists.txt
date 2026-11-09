idf_component_register(
    SRCS "edge_features.c" "edge_inference.c" "parking_tflite.cc"
    INCLUDE_DIRS "include"
    PRIV_INCLUDE_DIRS "."
    REQUIRES espressif__esp_jpeg espressif__esp-tflite-micro
)
