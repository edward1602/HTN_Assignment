# ESP32-S3 OV2640 Sensor Node

Firmware chụp ảnh JPEG UXGA 1600×1200 (quality 4) theo chu kỳ mục tiêu 5 giây, phân loại E/F cho ba ô đỗ bằng **TFLite Micro INT8** ngay trên ESP32-S3 và gửi ảnh qua Wi-Fi STA + HTTPS đến [công cụ thu mẫu PC](../pc_sample_collector/README.md). PC có thể ra lệnh chụp ngay hoặc reset Frame ID. ESP không phát AP và không chạy webserver.

## Cấu trúc

| Nơi | Trách nhiệm |
| --- | --- |
| `main/app_main.c` | Khởi tạo camera, Wi-Fi và các queue/task FreeRTOS |
| `main/tasks/` | Ba task FreeRTOS: chụp/suy luận, HTTPS/lệnh, trạng thái ESP-NOW |
| `main/network/` | Kết nối Wi-Fi STA và giao thức HTTPS với PC collector |
| `components/espnow_link/` | Gửi snapshot E/F, chờ APP_ACK và thử lại tối đa ba lần; có header giao thức dùng chung với YoloUNO |
| `components/ov2640_camera/` | Pin map và driver OV2640 |
| `components/parking_inference/` | Giải mã JPEG 1/8, trích 256 đặc trưng đường viền mỗi ROI, lượng tử hóa input và suy luận bằng TFLite Micro INT8 |

`capture` (priority 6, stack 8192 byte) giữ mốc chụp 5 giây và bỏ qua mốc đã trễ. Sau suy luận, task sao chép JPEG vào PSRAM rồi trả framebuffer camera. `gateway` (priority 5, stack 12288 byte) chỉ giữ tối đa một JPEG chờ gửi; ảnh định kỳ cũ được thay bằng ảnh mới, còn ảnh chụp theo lệnh được ưu tiên để giữ `command_id`. `status` (priority 5, stack 4096 byte) gửi snapshot ESP-NOW độc lập với HTTPS khi đã cấu hình peer. Khi PC mất kết nối, chụp và suy luận trên bo cùng luồng trạng thái đến YoloUNO vẫn hoạt động nếu hai bo còn cùng kênh Wi-Fi. Ảnh gửi thất bại không được lưu lại để gửi dồn.

Snapshot E/F qua ESP-NOW đến YoloUNO và APP_ACK được mô tả trong [thiết kế hệ thống](../docs/system_design/Smart_Parking_ESP32S3_System_Design.md). Source nhận và ACK tương thích nằm trong `yolouno_firmware/yolouno_fw/src/espnow_rx.cpp`; hai phía dùng wire format phiên bản 1 với snapshot 27 byte và ACK 12 byte. Mỗi POST JPEG mang `X-Device-Id`, `X-Boot-Id`, `X-Frame-Id`, `X-Command-Id`, `X-Image-Age-Ms`, `X-Capture-Period-Ms` và, khi suy luận thành công, `X-Occupancy`. PC collector lưu các metadata này cùng ảnh; nhãn thật của bộ train vẫn do người dùng xác nhận.

## Chuẩn bị và cấu hình

1. Cài ESP-IDF và mở **ESP-IDF PowerShell/CMD** (nơi lệnh `idf.py` hoạt động). Component Manager sẽ tải `espressif/esp-tflite-micro` và ESP-NN theo `components/parking_inference/idf_component.yml` khi build. Dùng bo ESP32-S3 có PSRAM và **flash 16 MiB**; `partitions.csv` dành 4 MiB cho app. Camera OV2640 đấu theo `components/ov2640_camera/camera_pins.h`; chân reset camera là GPIO12. Kết nối bo qua USB và xác định cổng COM trong Device Manager.
2. Copy `main/app_config.example.h` thành `main/app_config.h`. Điền `CAMERA_WIFI_SSID`, `CAMERA_WIFI_PASSWORD`, `GATEWAY_BASE_URL` và `GATEWAY_DEVICE_TOKEN` vào file local này (Git bỏ qua). URL có dạng `https://<IPv4_LAN_PC>:8443` và token phải khớp `pc_sample_collector/settings.py`. `GATEWAY_DEVICE_ID` là tên thiết bị hiển thị trong metadata.
3. Theo [hướng dẫn PC collector](../pc_sample_collector/README.md), tạo chứng chỉ HTTPS cho đúng IPv4 của PC. Lệnh `generate_cert.py` sẽ chép chứng chỉ public vào `main/gateway_cert.pem`; private key chỉ nằm trên PC. Khi đổi IP hoặc tạo lại chứng chỉ, sửa URL tương ứng và build/flash lại.
4. Nạp YoloUNO trước và đọc dòng `[espnow] san sang, MAC=... kenh=...` trên Serial. Đặt `YOLO_UNO_MAC` bằng MAC STA vừa in, ví dụ `{0x24, 0x6F, 0x28, 0x12, 0x34, 0x56}`. Giá trị toàn số 0 sẽ không khởi động task gửi ESP-NOW. Hai bo phải kết nối cùng Wi-Fi 2,4 GHz để cùng channel.

## Build, flash và kiểm tra

Từ thư mục gốc dự án, trong ESP-IDF terminal:

```text
cd sensor_camera_firmware
idf.py set-target esp32s3
idf.py build
idf.py -p COM9 flash monitor
```

Chỉ cần `set-target` lần đầu hoặc khi đổi chip. Thay `COM9` bằng cổng thực tế. Chạy `python server.py` trong `pc_sample_collector` trên PC trước khi kiểm tra ảnh. Serial Monitor cho biết camera/Wi-Fi và TFLite đã khởi tạo, kết quả E/F và lỗi HTTPS nếu có; mở `https://localhost:8443/` trên chính PC để xem ảnh. Dùng `Ctrl+]` để thoát monitor. Không có SSID AP từ ESP vì firmware chỉ dùng Wi-Fi STA. Model INT8 đã nhúng trong `components/parking_inference/model_data.h`, không cần tải file `.tflite` vào filesystem của bo.

RESET camera ở GPIO12 trong `components/ov2640_camera/camera_pins.h`. Nếu JPEG quá lớn gây timeout, tăng `jpeg_quality` trong `components/ov2640_camera/camera.c` (ví dụ 8 hoặc 10), sau đó build/flash lại. Thời gian chụp, poll và timeout HTTP nằm trong `main/app_config.h`.

Chu kỳ 5 giây là mốc chụp; nếu camera hoặc mạng xử lý chậm, firmware bỏ qua mốc trễ và không gửi bù ảnh cũ. Nút chụp trên PC có thể yêu cầu thêm một frame giữa hai mốc.

## Giao thức ESP-NOW với YoloUNO

Hai bo phải dùng cùng kênh Wi-Fi 2,4 GHz; Sensor dùng kênh STA hiện tại (`peer.channel = 0`). File [espnow_protocol.h](components/espnow_link/include/espnow_protocol.h) định nghĩa gói little-endian dùng chung. YoloUNO cần đăng ký peer là MAC STA của Sensor và xử lý:

1. Nhận `parking_snapshot_t` đúng `magic`, `version`, `type`, `boot_id`, `frame_id`; kiểm tra ba ký tự `state` là `E`/`F`.
2. Chấp nhận snapshot mới, bỏ qua bản trùng hoặc cũ. Trả `parking_ack_t` với cùng `boot_id`, `frame_id` và `type = PARKING_NOW_ACK`; bản gửi lại vẫn phải được ACK.
3. Nếu quá hạn không có snapshot hợp lệ, hiển thị `UNKNOWN` thay vì giữ trạng thái cũ.

`logit_milli` là logit TFLite sau giải lượng tử nhân 1000, không phải xác suất. Sensor chờ APP_ACK 300 ms/lần và thử tối đa ba lần; queue trạng thái chỉ giữ snapshot mới nhất. Không có MAC YoloUNO thì source ESP-NOW vẫn build nhưng task `status` không khởi động.

## Huấn luyện lại bộ phân loại

Làm theo [README huấn luyện](../tinyml_training/parking_occupancy/README.md) từ thư mục gốc dự án. Script tạo `parking_occupancy.keras`, `parking_occupancy_int8.tflite`, báo cáo `evaluation.json` và mảng model [model_data.h](components/parking_inference/model_data.h). Build và flash lại để dùng model mới. Khi đổi ROI trong `pc_sample_collector/settings.py`, cập nhật tọa độ tương ứng trong `train.py` và `components/parking_inference/edge_features.c` rồi huấn luyện/build lại.
