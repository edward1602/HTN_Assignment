# PC IoT Gateway – Bãi đỗ xe thông minh

Gateway trên PC của đồ án (phần Thành viên 3). Nhận JPEG từ Sensor Node qua HTTP, nhận trạng thái ô từ YoloUNO qua UART, ghép hai luồng theo `frame_id`, gọi dịch vụ đọc biển số, lưu SQLite, cảnh báo bãi đầy, phục vụ Web UI và kết nối CoreIOT.

## Cài đặt

Cần Python 3.13. Dịch vụ AI thật (`scripts/parking_services.py` của AI-Traffic-Analysis) yêu cầu Python 3.9–3.12 nên sẽ chạy trong môi trường riêng, không cài vào `.venv` này.

```powershell
cd gateway
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

## Chạy với bộ giả lập

Mở ba terminal trong thư mục `gateway`:

```powershell
.\.venv\Scripts\python.exe -m simulators.fake_plate_service
```

```powershell
.\.venv\Scripts\python.exe -m simulators.fake_hardware --period 1 --pattern FOF,OOO,OOO,OOF
```

```powershell
.\.venv\Scripts\python.exe -m parking_gateway
```

Mở `http://127.0.0.1:8000`. Tham số của `fake_hardware`: `--period`, `--pattern` (F/O/U cho từng ô), `--drop-image 8,12`, `--drop-status 9`, `--cycles`. `fake_plate_service --fail` luôn trả 503 để thử `OCR_UNAVAILABLE`.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Kiểm chứng đầu cuối, tự chạy cả ba tiến trình với chu kỳ 1 giây, in bằng chứng từ `/api/status` và SQLite (mất khoảng 30 giây):

```powershell
.\.venv\Scripts\python.exe -m simulators.e2e_demo
```

## Nối phần cứng thật

- YoloUNO: `UART_PORT=COM5`.
- Sensor: `GATEWAY_HOST` là IP LAN của PC, firewall mở `GATEWAY_PORT`.
- Dịch vụ AI: chạy riêng tại `127.0.0.1:8080`, API trùng `fake_plate_service`.
- ROI: chép `rois.example.json` thành file riêng, sửa tỷ lệ 0–1 cho khớp Sensor, trỏ `ROI_CONFIG` tới đó.
- CoreIOT: điền `COREIOT_TOKEN` trong `.env`.

## Cấu trúc

| Module | Nhiệm vụ |
| --- | --- |
| `protocol` | `FrameId`, trạng thái ô, UART JSON giới hạn 512 byte, `LineBuffer` |
| `matcher` | Ghép ảnh–trạng thái theo `frame_id`, hết hạn 15 giây, phân biệt trùng và muộn |
| `alarm` | Cảnh báo theo §7.2, chỉ xét trong Gateway |
| `commands` | Vòng đời lệnh `OPEN`/`CLOSE`, TTL tương đối |
| `plates` | Cắt ROI, gọi `/api/plates`, ánh xạ §6.2, hàng đợi bỏ ảnh cũ nhất |
| `storage` | SQLite và `data/frames` có giới hạn số file |
| `uart` | `serial_for_url`, tự nối lại, heartbeat, `hello` |
| `coreiot` | MQTT paho 2.x, telemetry, RPC `setGate` |
| `core`, `web` | Điều phối, HTTP API, trang giám sát |

## Giao diện dự thảo

**Chờ TV1 và TV2 xác nhận.** Các định dạng sau do Gateway tự đề xuất để phát triển độc lập, chưa được firmware nào kiểm chứng.

### `POST /api/frames` (Sensor → PC, chờ TV1)

Thân là JPEG nhị phân, `Content-Type: image/jpeg`. Header: `X-Node-Id`, `X-Boot-Id`, `X-Frame-Seq`, `X-Image-Age-Ms`, `X-Period-S`. Trả 202 với `{"result":"accepted"}`, `duplicate` hoặc `late`; lỗi trả 400, 413, 415.

`frame_seq` tăng theo mốc lịch 10 giây, không theo số ảnh chụp, để phát hiện được chu kỳ bị bỏ.

### UART JSON (YoloUNO ↔ PC, chờ TV2)

Một dòng JSON UTF-8, kết thúc `\n`, tối đa 512 byte kể cả `\n`, 115200 8N1.

```json
{"type":"slots","frame_id":{"node_id":1,"boot_id":7,"frame_seq":42},"age_ms":350,"slots":{"P1":{"state":"FREE","conf":0.97},"P2":{"state":"OCCUPIED","conf":0.9},"P3":{"state":"UNKNOWN","conf":0.4}}}
{"type":"command","command_id":"a1b2c3","action":"OPEN","ttl_ms":3000}
{"type":"command_result","command_id":"a1b2c3","result":"APPLIED","gate":"OPEN"}
{"type":"plate_result","frame_id":{"node_id":1,"boot_id":7,"frame_seq":42},"slot":"P2","plate":"51F-123.45","conf":0.88}
{"type":"hello","role":"gateway","session":1}
{"type":"heartbeat"}
{"type":"io_state","gate":"CLOSED"}
```

`ttl_ms` là thời gian còn lại lúc gửi, YoloUNO tính từ lúc nhận. `result` là `APPLIED` hoặc `REJECTED`. PC gửi `hello` khi mở cổng và khi YoloUNO nói lại sau lúc im lặng; YoloUNO nên đáp `hello` rồi `io_state`. PC coi UART là còn nối khi nhận được bản tin hợp lệ trong 6 giây gần nhất và gửi `heartbeat` mỗi 2 giây, nên YoloUNO cần gửi `heartbeat` tối thiểu mỗi 2 giây. `pyserial` xóa bộ đệm nhận lúc mở cổng nên bản tin gửi đúng lúc đó có thể mất.

### HTTP nội bộ

`GET /api/status`, `POST /api/gate` (`{"action":"OPEN"}`, trả 202 hoặc 503 khi UART mất), `GET /api/commands/{id}`, `GET /api/history?limit=50`, `GET /api/frames/latest`.

### CoreIOT

Dùng `app.coreiot.io:1883`, access token làm username. Telemetry gồm `P1`–`P3`, `free`, `occupied`, `unknown`, `occupancy_pct`, `data_quality`, `data_age_s`, `last_plate`, `last_plate_slot`, `gate`, `uart_connected`, `plate_service_ok`, `parking_full`.

RPC `setGate` nhận `params` là `"OPEN"`, `"CLOSE"` hoặc `{"action":"OPEN"}`. Phản hồi gửi sau khi có kết quả thật: `{"command_id","status","gate"}`.

Logic cảnh báo nằm trong Gateway. `parking_full` có mặt trong mọi telemetry, nên alarm trên CoreIOT chỉ cần tạo khi `true`, xóa khi `false`, và notification gắn với sự kiện tạo alarm để không gửi lặp.

## Hành vi cần biết

- Phần đến muộn sau khi khung đã đóng trả về `late`, không mở lại khung; ảnh muộn không được lưu.
- Cảnh báo được xét ngay khi `slots` đến, không chờ ảnh, vì §7.2 không yêu cầu ảnh.
- Ảnh được OCR ngay khi nhận, cả ba ROI, không phụ thuộc trạng thái ô.
- Mỗi ROI được phóng 2 lần (`ROI_SCALE` trong `plates.py`) và gửi dạng PNG tới dịch vụ. Cách này giúp đọc đúng cả hai biển của `demo.jpg`, trước đó đều `UNREADABLE`; số đo trong `../ai_service/README.md`.
- `READ` cần thêm định dạng biển Việt Nam (`is_vietnamese_plate`, §6.2), vì `is_legit` của dịch vụ chấp nhận chuỗi như `g15A626.07`; chuỗi sai định dạng ghi `UNREADABLE`.
- §5.4 và §6.3 của tài liệu thiết kế chưa có trường ô cho biển số; code theo §6.2 nên `plate_result` và bảng `plates` có `slot`.

## Giới hạn

- `/api/gate` không có xác thực. Khi đặt `GATEWAY_HOST` là IP LAN, mọi máy trong mạng đều mở được cổng; chỉ dùng trong mạng thí nghiệm.
- Trạng thái cảnh báo chỉ nằm trong RAM. Khởi động lại Gateway khi bãi đầy sẽ gửi `parking_full=false` rồi kích hoạt lại sau hai quan sát, tạo thêm một notification.
- Khi CoreIOT mất kết nối, telemetry không được đệm; dữ liệu vẫn nằm trong SQLite và bản tin kế tiếp mang trạng thái hiện tại.
- `requirements.txt` có thêm `python-multipart` cho `fake_plate_service`.
