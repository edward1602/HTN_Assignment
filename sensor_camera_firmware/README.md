# ESP32-S3 OV2640 sensor camera

Firmware chụp JPEG mỗi 5 giây và POST trực tiếp đến PC gateway qua Wi-Fi 2.4 GHz + HTTPS. PC có thể yêu cầu chụp thêm qua lệnh được ESP hỏi mỗi 2 giây. ESP không phát Wi-Fi AP và không tạo web server.

## Cấu hình

- Nếu vừa clone dự án, copy `main/app_config.example.h` thành `main/app_config.h`. Sửa `CAMERA_WIFI_SSID`, `CAMERA_WIFI_PASSWORD`, `GATEWAY_BASE_URL`, `GATEWAY_DEVICE_TOKEN` trong file local này (đã được Git bỏ qua).
- `GATEWAY_BASE_URL` phải là `https://<IPv4_LAN_PC>:8443`. IPv4 phải trùng với `pc_sample_collector/settings.py` và chứng chỉ tạo bởi `generate_cert.py`.
- File `main/gateway_cert.pem` là chứng chỉ public của gateway. Sau mỗi lần đổi IPv4/tạo lại chứng chỉ, build và flash lại firmware.
- Pin map camera nằm trong `components/ov2640_camera/camera_pins.h`: RESET GPIO12. Camera UXGA 1600x1200, JPEG quality 4.
- Nếu UXGA quality 4 hay timeout/NO-EOI, tăng `jpeg_quality` (ví dụ 8 hoặc 10) trong `components/ov2640_camera/camera.c` để giảm kích thước JPEG, rồi build lại.

Từ ESP-IDF terminal: `idf.py build flash monitor`. Khởi động gateway PC trước khi ESP gửi ảnh. Endpoint cần LAN nội bộ và token giống nhau ở hai phía.

Công cụ thu mẫu trên PC và hướng dẫn chạy: [pc_sample_collector](../pc_sample_collector/README.md).
