# Hệ thống giám sát bãi đỗ xe thông minh

Hệ thống giám sát ba ô đỗ P1–P3 bằng một camera cố định, phân loại ô trống/có xe tại thiết bị biên, nhận diện biển số trên PC và điều khiển barrier tại mô hình. Người vận hành có thể theo dõi và điều khiển qua Web AP của YoloUNO, Dashboard trên PC hoặc CoreIOT.

## 1. Thiết kế hệ thống

| Thành phần | Phần cứng / công nghệ | Nhiệm vụ |
| --- | --- | --- |
| Sensor Camera | ESP32-S3 có PSRAM, OV2640, ESP-IDF, TFLite Micro | Chụp JPEG 1600×1200 theo chu kỳ danh định 5 giây; xử lý ba ROI và phân loại FREE/OCCUPIED bằng Logistic Regression INT8 với đặc trưng đường viền |
| YoloUNO | Bo YoloUNO, hai cảm biến Flying Fish, ba LED, OLED và servo | Nhận trạng thái ô, hiển thị, đề xuất vị trí đỗ, điều khiển barrier AUTO/MANUAL và cung cấp Webserver Wi-Fi AP |
| PC Gateway | Python, FastAPI, YOLOv8n, PaddleOCR, SQLite | Nhận ảnh/trạng thái, đọc biển số và màu nền, lưu lịch sử, cung cấp Dashboard, chuyển tiếp lệnh và kết quả |
| CoreIOT | MQTT device API, telemetry, RPC, Dashboard, alarm/notification | Giám sát từ xa, gửi lệnh điều khiển và thông báo bãi đầy |

Các kết nối chính:

- **Sensor → YoloUNO:** ESP-NOW truyền trạng thái E/F và định danh phiên/khung; YoloUNO trả APP_ACK.
- **Sensor → PC:** HTTPS POST truyền JPEG và trạng thái của cùng khung ảnh. Gateway sử dụng định danh phiên khởi động và số khung để liên kết dữ liệu với kết quả OCR.
- **PC ↔ YoloUNO:** JSON qua cáp USB CDC, mang biển số, lệnh điều khiển, trạng thái cổng và phản hồi. UART1 là phương án thay thế khi đổi cấu hình firmware.
- **PC ↔ CoreIOT:** MQTT truyền telemetry, nhận RPC và gửi phản hồi xử lý.

TinyML chỉ xác định ô trống hoặc có xe; YOLOv8n/PaddleOCR trên PC đảm nhiệm biển số. Barrier được điều khiển theo cảm biến, trạng thái ô và các điều kiện liên động; biển số phục vụ giám sát, không trực tiếp xác thực quyền ra vào. Khi PC dừng, điều khiển cục bộ vẫn có thể hoạt động nếu Camera tiếp tục gửi trạng thái ESP-NOW hợp lệ và hai bo còn cùng kênh Wi-Fi.

## 2. Mã nguồn

| Thư mục | Nội dung |
| --- | --- |
| [sensor_camera_firmware](sensor_camera_firmware/README.md) | Firmware Camera, pin map OV2640, TinyML, HTTPS và ESP-NOW |
| [yolouno_firmware/yolouno_fw](yolouno_firmware/yolouno_fw/README.md) | Firmware YoloUNO, ngoại vi, máy trạng thái barrier, Web AP và USB CDC |
| [pc_iot_gateway/gateway](pc_iot_gateway/gateway/README.md) | Dịch vụ Gateway, Dashboard, SQLite và MQTT/RPC |
| [pc_iot_gateway/ai_service](pc_iot_gateway/ai_service/README.md) | Dịch vụ phát hiện và đọc biển số, chạy riêng trên PC |
| [pc_sample_collector](pc_sample_collector/README.md) | Thu mẫu, gán nhãn và công cụ tạo chứng chỉ HTTPS |
| [parking_dataset](parking_dataset/README.md) | Ảnh toàn cảnh, ROI và nhãn để huấn luyện/kiểm thử |
| [tinyml_training/parking_occupancy](tinyml_training/parking_occupancy/README.md) | Huấn luyện, đánh giá và xuất mô hình INT8 để nhúng vào Camera |

## 3. Chuẩn bị

- Windows và PowerShell; Git, OpenSSL (có thể dùng bản đi kèm Git for Windows).
- ESP-IDF 6.0.2 cho Camera; PlatformIO cho YoloUNO.
- Python 3.13 cho Gateway và Python 3.12 cho dịch vụ AI, dùng hai môi trường riêng.
- Wi-Fi 2,4 GHz cho Camera; PC cùng mạng LAN và cho phép Camera truy cập cổng TCP 8443. Lần đầu tải mô hình AI và kết nối CoreIOT cần Internet.
- Cấu hình thử nghiệm dùng **COM9 cho Camera**, **COM5 cho YoloUNO**; kiểm tra lại trong Device Manager nếu cổng trên máy khác thay đổi.

Các lệnh bên dưới bắt đầu từ thư mục gốc repo, trừ khi đã có lệnh `cd` cụ thể.

```powershell
git clone https://github.com/edward1602/HTN_Assignment.git
cd HTN_Assignment
```

## 4. Cài đặt lần đầu

### 4.1. Gateway

```powershell
py -3.13 -m venv pc_iot_gateway/gateway/.venv
.\pc_iot_gateway\gateway\.venv\Scripts\python.exe -m pip install -r .\pc_iot_gateway\gateway\requirements.txt
```

Tạo các file cấu hình local từ bản mẫu nếu chưa có:

| File mẫu | Sao chép thành |
| --- | --- |
| `pc_iot_gateway/gateway/.env.example` | `pc_iot_gateway/gateway/.env` |
| `sensor_camera_firmware/main/app_config.example.h` | `sensor_camera_firmware/main/app_config.h` |
| `pc_sample_collector/settings.example.py` | `pc_sample_collector/settings.py` |

Trong `.env`, cấu hình kết nối phần cứng thật:

```dotenv
GATEWAY_HOST=0.0.0.0
GATEWAY_PORT=8443
TLS_CERT=../../pc_sample_collector/certs/gateway.crt
TLS_KEY=../../pc_sample_collector/certs/gateway.key
DEVICE_TOKEN=CHANGE_THIS_SHARED_TOKEN
UART_PORT=COM5
UART_BAUD=115200
PLATE_SERVICE_URL=http://127.0.0.1:8080
ROI_CONFIG=rois.example.json
ROI_SCALE=1
COREIOT_HOST=app.coreiot.io
COREIOT_PORT=1883
COREIOT_TOKEN=YOUR_DEVICE_ACCESS_TOKEN
```

Thay token mẫu bằng giá trị thực. `DEVICE_TOKEN` phải khớp `GATEWAY_DEVICE_TOKEN` trong firmware Camera. Để trống `COREIOT_TOKEN` nếu chỉ chạy cục bộ. Gateway giữ ảnh, dữ liệu SQLite và log trong `pc_iot_gateway/gateway/data/` theo cấu hình mặc định.

### 4.2. Dịch vụ AI

```powershell
git clone https://github.com/tungedng2710/AI-Traffic-Analysis.git pc_iot_gateway/ai_service/AI-Traffic-Analysis
git -C pc_iot_gateway/ai_service/AI-Traffic-Analysis checkout e4dd4bea4ced4c0f745803f0e0c82608c3efbe37
py -3.12 -m venv pc_iot_gateway/ai_service/.venv
.\pc_iot_gateway\ai_service\.venv\Scripts\python.exe -m pip install -r .\pc_iot_gateway\ai_service\requirements.txt
```

Dịch vụ dùng weights `weights/plate/license_plate_detector.pt` trong repo nguồn và tự tải model OCR ở lần chạy đầu. Script chạy mặc định trên CPU với PaddleOCR bản small. Mã nguồn/weights bên ngoài được tải riêng; hai file requirements của Gateway và AI thuộc hai môi trường khác nhau. File requirements AI phản ánh môi trường đã chạy, chưa được kiểm chứng cài sạch trên mọi máy.

### 4.3. Wi-Fi, chứng chỉ TLS và ESP-NOW

1. Dùng `ipconfig` xác định IPv4 LAN của PC. Trong `main/app_config.h`, điền `CAMERA_WIFI_SSID`, `CAMERA_WIFI_PASSWORD`, `GATEWAY_BASE_URL` bằng chuỗi `"https://<IPv4_PC>:8443"` và token.
2. Tạo chứng chỉ cho đúng địa chỉ PC bằng lệnh dưới đây. Công cụ ghi `gateway.crt`, `gateway.key` vào `pc_sample_collector/certs/` và chép chứng chỉ public vào `sensor_camera_firmware/main/gateway_cert.pem`.

   ```powershell
   $pcIPv4 = "192.168.1.100" # Thay bằng IPv4 LAN thực tế của PC
   .\pc_iot_gateway\gateway\.venv\Scripts\python.exe .\pc_sample_collector\generate_cert.py --ip $pcIPv4
   ```

3. Trong `yolouno_firmware/yolouno_fw/src/config.h`, cấu hình `YOLO_AP_SSID`, `YOLO_AP_PASS`, `YOLO_AP_CHANNEL` và `SENSOR_MAC`. `SENSOR_MAC` là MAC **STA của Camera**; `YOLO_UNO_MAC` trong cấu hình Camera là MAC **AP của YoloUNO**. Đọc MAC từ thông tin khởi động/chẩn đoán của từng bo và điền đúng giao diện.
4. YoloUNO chạy AP-only. Kênh AP của YoloUNO phải trùng kênh Wi-Fi mà Camera đang kết nối. Nếu PC đang nối cùng Wi-Fi, dùng `netsh wlan show interfaces` để xem kênh; nếu PC dùng Ethernet, kiểm tra kênh trong cấu hình router/hotspot hoặc thông tin chẩn đoán của Camera. Khi đổi mạng, kiểm tra lại kênh và IPv4.
5. Giữ `PC_LINK_USB=1` để dùng USB CDC mặc định. Cho phép cổng TCP 8443 qua Windows Firewall. Khi thay IP, URL hoặc chứng chỉ, cần tạo lại chứng chỉ tương ứng và build/flash lại Camera; khi đổi cấu hình kênh/MAC của YoloUNO, build/flash lại YoloUNO.

Đấu dây theo pin map trong firmware và [sơ đồ thiết kế](docs/system_design/Smart_Parking_ESP32S3_System_Design.md). Giữ token, mật khẩu và private key trong các file local được Git bỏ qua.

### 4.4. Build và nạp firmware

Camera: dùng terminal ESP-IDF đã kích hoạt môi trường, từ gốc repo:

```powershell
cd sensor_camera_firmware
idf.py set-target esp32s3
idf.py build
idf.py -p COM9 flash monitor
```

Chỉ cần `set-target` ở lần đầu hoặc khi đổi target. Thoát monitor bằng `Ctrl+]`. Mô hình INT8 đã được nhúng trong `components/parking_inference/model_data.h`; không cần huấn luyện lại để chạy bản hiện tại.

YoloUNO: dùng terminal có lệnh `pio`, từ gốc repo:

```powershell
cd yolouno_firmware/yolouno_fw
pio run -e yolouno
pio run -e yolouno -t upload --upload-port COM5
```

Dừng Gateway và đóng Serial Monitor COM5 trước khi nạp. Bản chạy hệ thống thật dùng môi trường `yolouno`, không dùng `yolouno_mock`.

### 4.5. CoreIOT

Tạo thiết bị trên CoreIOT, chép access token vào `.env`, sau đó cấu hình Dashboard theo các khóa Gateway đang gửi:

- Trạng thái: `P1`, `P2`, `P3`, `free`, `occupied`, `unknown`, `data_quality`.
- Biển số và màu: `P1_plate`, `P1_plate_color` và các khóa tương ứng P2/P3; `last_plate`, `last_plate_slot`, `last_plate_color`.
- Cổng và cảnh báo: `gate`, `gate_open`, `gate_locked`, `parking_full`. Widget điều khiển sử dụng thêm client attributes `gate_state`, `gate_locked`.
- RPC: `getStateGate` đọc trạng thái, `setStateGate` nhận boolean, `setGate` nhận `{"action":"OPEN"}` hoặc `{"action":"CLOSE"}`.

Thiết lập alarm khi `parking_full=true`, xóa khi `false` và gắn notification với sự kiện tạo alarm. Gateway xác nhận bãi đầy sau hai quan sát hợp lệ liên tiếp có cả ba ô có xe; cơ chế cảnh báo được xử lý tại Gateway.

## 5. Chạy toàn bộ hệ thống

Nếu firmware đã nạp và IP/chứng chỉ/kênh vô tuyến không đổi, chỉ cần cấp nguồn hai bo rồi mở **hai terminal PowerShell riêng**, đều bắt đầu từ gốc repo.

**Terminal 1 — dịch vụ AI:**

```powershell
powershell -ExecutionPolicy Bypass -File .\pc_iot_gateway\ai_service\run_plate_service.ps1
```

Đợi dịch vụ sẵn sàng. Mở `http://127.0.0.1:8080/health`, kết quả mong đợi là `{"status":"ok"}`. Lần đầu có thể lâu hơn do tải/khởi tạo mô hình.

**Terminal 2 — Gateway:**

```powershell
cd pc_iot_gateway/gateway
.\.venv\Scripts\python.exe -m parking_gateway
```

Sau khi Gateway mở COM5, không mở Serial Monitor trên cổng này đồng thời.

### Truy cập và kiểm tra

| Giao diện | Cách truy cập |
| --- | --- |
| Dashboard PC | Trên chính PC chạy Gateway: `https://localhost:8443/` |
| Web AP YoloUNO | Kết nối vào Wi-Fi AP đã cấu hình của bo, mở `http://192.168.4.1/` |
| CoreIOT | Mở Dashboard đã cấu hình trên tài khoản/nền tảng |

Dashboard và API quản trị của Gateway chỉ nhận kết nối từ chính PC, dù cổng nhận ảnh lắng nghe trên LAN. Trình duyệt có thể cảnh báo chứng chỉ HTTPS tự ký; xác nhận chứng chỉ của máy local để mở Dashboard.

Kiểm tra theo thứ tự:

1. Ảnh mới xuất hiện khoảng mỗi 5 giây và trạng thái P1–P3 khớp mô hình.
2. Log COM9 có kết quả E/F và `YoloUNO ACK received` khớp phiên/khung.
3. Dashboard PC có kết quả biển số cho các ô có xe; ô FREE được bỏ qua OCR khi trạng thái khớp khung.
4. Liên kết YoloUNO và AI hiển thị online; lệnh cổng có phản hồi từ thiết bị.
5. Telemetry, trạng thái cổng và cảnh báo xuất hiện trên CoreIOT khi đã bật kết nối.

Chỉ chạy `pc_sample_collector/server.py` khi cần thu mẫu, sau khi đã dừng Gateway vì hai chương trình dùng chung cổng 8443.

## 6. Dừng hệ thống và xử lý lỗi

Nhấn `Ctrl+C` ở Terminal 2 để dừng Gateway, giải phóng COM5/8443; sau đó `Ctrl+C` ở Terminal 1 để dừng AI, giải phóng 8080. Các bo vẫn hoạt động cục bộ khi còn nguồn và dữ liệu ESP-NOW hợp lệ.

| Hiện tượng | Kiểm tra |
| --- | --- |
| Không nhận ảnh | IPv4/URL trong Camera, chứng chỉ nhúng, token, firewall và cổng 8443; Collector phải đang dừng |
| Có ảnh nhưng thiếu ACK | MAC AP/STA đúng phía và kênh YoloUNO trùng kênh Wi-Fi Camera |
| Có ảnh nhưng lỗi OCR | Dịch vụ `/health` tại 8080, weights/model OCR, `PLATE_SERVICE_URL`, ROI và chất lượng ảnh |
| COM5 báo Access denied | Dừng Gateway hoặc monitor đang giữ cổng trước khi flash/mở chương trình khác |
| CoreIOT offline | Internet, `COREIOT_HOST`, `COREIOT_PORT`, token và log MQTT; khởi động lại Gateway sau khi sửa `.env` |
| 8080/8443 đã bị chiếm | Xác định tiến trình cũ của Gateway/AI, dừng đúng tiến trình rồi chạy lại hai terminal |

Kiểm tra cổng đang lắng nghe:

```powershell
Get-NetTCPConnection -State Listen |
  Where-Object { $_.LocalPort -in 8080,8443 } |
  Select-Object LocalAddress,LocalPort,OwningProcess
```
