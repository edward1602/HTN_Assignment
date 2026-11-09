#pragma once

// Copy to app_config.h and fill in the local network configuration.
#define CAMERA_WIFI_SSID       "CHANGE_WIFI_SSID"
#define CAMERA_WIFI_PASSWORD   "CHANGE_WIFI_PASSWORD"
#define GATEWAY_BASE_URL       "https://192.168.1.100:8443"
#define GATEWAY_DEVICE_TOKEN   "CHANGE_THIS_SHARED_TOKEN"
#define GATEWAY_DEVICE_ID      "sensor-camera-01"

// Station MAC of YoloUNO. Leave all zeros to disable ESP-NOW until configured.
#define YOLO_UNO_MAC            {0x00, 0x00, 0x00, 0x00, 0x00, 0x00}

#define CAPTURE_INTERVAL_MS    5000
#define COMMAND_POLL_MS        2000
#define HTTP_TIMEOUT_MS        15000
