"""Copy to settings.py and use the same IP/token as firmware/main/app_config.h."""

HOST = "0.0.0.0"
PORT = 8443
PC_LAN_IP = "192.168.1.100"
DEVICE_TOKEN = "CHANGE_THIS_SHARED_TOKEN"
MAX_JPEG_BYTES = 4 * 1024 * 1024

# ROI x1,y1,x2,y2 (0..1), left / center / right, calibrated for the current 1600x1200 scene.
# Recheck against the actual camera image when the camera or parking layout moves.
ROI_BY_SLOT = {
    "P1": (0.00, 0.25, 0.33, 0.78),
    "P2": (0.33, 0.25, 0.67, 0.78),
    "P3": (0.67, 0.25, 1.00, 0.78),
}
