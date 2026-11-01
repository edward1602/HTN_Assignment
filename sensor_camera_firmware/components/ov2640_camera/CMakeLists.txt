idf_component_register(
    SRCS
        "camera.c"

    INCLUDE_DIRS
        "include"

    PRIV_INCLUDE_DIRS
        "."

    REQUIRES
        espressif__esp32-camera
        log
)
