# PC IoT Gateway – Bãi đỗ xe thông minh

Gateway trên PC của đồ án (phần Thành viên 3). Nhận JPEG kèm trạng thái ô (header `X-Occupancy`) từ Sensor Node qua HTTPS, nối YoloUNO qua UART chỉ để gửi lệnh cổng và nhận `command_result`, ghép ảnh với trạng thái ô theo `frame_id`, gọi dịch vụ đọc biển số, lưu SQLite, cảnh báo bãi đầy, phục vụ Web UI và kết nối CoreIOT.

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

Mở dashboard (`parking_gateway/static/dashboard.html`, chỉ mở cho chính máy chạy Gateway) tại `GATEWAY_HOST`:`GATEWAY_PORT`: mặc định `http://127.0.0.1:8000`; khi nối Sensor thật với `GATEWAY_PORT=8443` và `TLS_CERT`/`TLS_KEY` thì là `https://127.0.0.1:8443`. Dashboard gồm: KPI tổng quan (chỗ trống, % lấp đầy với ngưỡng 80/70, cảnh báo `parking_full`, barrier, chất lượng dữ liệu, biển số gần nhất); ảnh Sensor có vẽ ROI và biển số từng ô; biểu đồ lấp đầy theo khung kèm dải chất lượng ghép; điều khiển cổng với vòng đời lệnh; kết nối Sensor/UART/AI/CoreIOT; bộ đếm luồng dữ liệu; danh sách "Cần xử lý" kèm hướng khắc phục; nhật ký khung/biển số/lệnh/cảnh báo có lọc và xem lại ảnh từng khung. Màu nền biển (trắng/xanh/vàng/đỏ) được xác định trong Gateway từ `bbox` của dịch vụ AI (`classify_plate_color` trong `plates.py`, ngưỡng đo trên ảnh OV2640 thật; dải vàng/đỏ chưa có mẫu thật), lưu cột `plates.color`, gửi CoreIOT key `last_plate_color`. Giá trị bị làm mờ khi dữ liệu cũ (`STALE`/`NO_DATA`). API phụ: `GET /api/config` (ROI, ngưỡng, cấu hình không bí mật) và `GET /api/frames/{node}/{boot}/{seq}.jpg`.

Tham số của `fake_hardware`: `--period`, `--pattern` (F/O/U cho từng ô), `--drop-image 8,12` (mất ảnh là mất cả trạng thái ô đi kèm), `--cycles`, `--token` (mặc định lấy `DEVICE_TOKEN`), `--device-id`. `fake_hardware` cư xử như phần cứng thật: mỗi ảnh gửi kèm `X-Occupancy` (bỏ header khi có ô `U`), UART chỉ nói `hello`, `heartbeat`, `command_result`; không bao giờ gửi `slots` hay `io_state`. `fake_plate_service --fail` luôn trả 503 để thử `OCR_UNAVAILABLE`.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Kiểm chứng đầu cuối, tự chạy cả ba tiến trình với chu kỳ 1 giây, in bằng chứng từ `/api/status` và SQLite (mất khoảng 30 giây):

```powershell
.\.venv\Scripts\python.exe -m simulators.e2e_demo
```

## Nối phần cứng thật

- YoloUNO: `UART_PORT=COM13` (cổng USB riêng của board).
- Sensor (firmware `sensor_camera_firmware` của TV1, gọi `https://<IP_PC>:8443`):
  1. Dùng lại chứng chỉ mà `pc_sample_collector/generate_cert.py --ip <IP_PC>` đã tạo. Firmware chỉ tin `main/gateway_cert.pem` đã nạp lúc flash, nên dùng chung `gateway.crt` và `gateway.key` thì không phải flash lại.
  2. Trong `.env`: `GATEWAY_HOST=0.0.0.0`, `GATEWAY_PORT=8443`, `TLS_CERT=../../pc_sample_collector/certs/gateway.crt`, `TLS_KEY=../../pc_sample_collector/certs/gateway.key`, `DEVICE_TOKEN` trùng `GATEWAY_DEVICE_TOKEN` của firmware.
  3. Firewall mở cổng 8443.
  4. Mỗi Sensor chỉ nói chuyện với một máy chủ: tắt `pc_sample_collector/server.py` trước khi chạy Gateway (cả hai cùng nghe 8443).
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
| `coreiot` | MQTT paho 2.x, telemetry, RPC `setGate`, `getStateGate`, `setStateGate` |
| `device` | Phiên đếm `boot_id` nội bộ, `X-Occupancy` thành trạng thái ô, lệnh chờ cho Sensor |
| `core`, `web` | Điều phối, HTTP API, xác thực Sensor, trang giám sát |

## Giao diện

### Sensor → PC qua HTTPS (khớp `gateway_client.c` của TV1)

Khi `DEVICE_TOKEN` khác rỗng, cả ba đường dẫn dưới đây đòi header `X-Device-Token` khớp (so bằng `hmac.compare_digest`), sai hoặc thiếu trả 401.

**`POST /api/frames`.** Thân là JPEG nhị phân, `Content-Type: image/jpeg`, tối đa `MAX_IMAGE_BYTES` (mặc định 4 MB).

| Header | Bắt buộc | Ý nghĩa |
| --- | --- | --- |
| `X-Device-Id` | có | 1–48 ký tự `A-Z a-z 0-9 _ -` |
| `X-Frame-Id` | có | uint32 > 0, Sensor đếm từ 1 sau mỗi lần khởi động hoặc reset |
| `X-Command-Id` | không | mã lệnh chụp ngay mà ảnh này đáp; 0 hoặc thiếu là ảnh định kỳ |
| `X-Occupancy` | không | 3 ký tự `E`/`F` theo P1, P2, P3; firmware bỏ header khi suy luận lỗi |
| `X-Boot-Id` | không | uint32, mã phiên khởi động của Sensor |
| `X-Image-Age-Ms` | không | uint32, từ lúc chụp đến lúc bắt đầu gửi, mặc định 0 |
| `X-Capture-Period-Ms` | không | chu kỳ chụp, 1–3600000 ms, mặc định `PERIOD_S` |

Trả 200 với `{"result":"accepted"}`, `duplicate` hoặc `late` (hai giá trị sau chỉ xảy ra khi có `X-Boot-Id`). Lỗi trả 400, 401, 413, 415. Firmware chỉ coi 200 là thành công và không gửi lại ảnh lỗi.

`frame_id` của Gateway là (`NODE_ID` trong cấu hình, `boot_id`, `X-Frame-Id`). Không có `X-Boot-Id` thì Gateway tự gán `boot_id` theo giây đồng hồ, và mở `boot_id` mới mỗi khi `X-Frame-Id` không lớn hơn số trước đó của cùng `X-Device-Id`: Sensor không bao giờ gửi lại ảnh cũ, nên số khung lùi nghĩa là Sensor vừa khởi động lại hoặc vừa reset.

**`GET /api/device/command`.** Sensor hỏi mỗi 2 giây. Trả `text/plain`: `0` (không có lệnh), `<id>` (chụp ngay, ảnh gửi kèm `X-Command-Id: <id>`) hoặc `R<id>` (reset số khung). Mỗi lần chỉ một lệnh chờ; lệnh chụp xong khi có ảnh mang đúng mã, lệnh nào chờ quá `DEVICE_COMMAND_TTL_S` (30 giây) thì hết hạn.

**`POST /api/device/reset_ack`.** Header `X-Command-Id: <id>` sau khi Sensor đặt lại số khung. Đúng lệnh reset đang chờ thì trả 200, xóa lệnh và mở phiên đếm mới; sai trả 409.

### UART JSON (YoloUNO ↔ PC)

Một dòng JSON UTF-8, kết thúc `\n`, tối đa 512 byte kể cả `\n`, 115200 8N1. UART chỉ mang đúng 5 loại bản tin: `hello`, `heartbeat` (cả hai chiều), `plate_result` và `command` (PC → YoloUNO), `command_result` (YoloUNO → PC). Trạng thái ô P1–P3 không đi qua UART mà chỉ đến từ `X-Occupancy` của Sensor; trạng thái cổng trên PC lấy từ trường `gate` mà YoloUNO gửi kèm `hello`, `heartbeat` (mỗi 2 s và ngay khi cổng đổi trạng thái) và `command_result`, nên PC biết cả lúc cổng tự đóng/mở (hết thời gian chờ xe, xe qua, web local, cảm biến). Loại bản tin khác (kể cả `slots` và `io_state` cũ) bị coi là dòng sai và đếm vào `bad_lines`.

```json
{"type":"hello","role":"gateway","session":1}
{"type":"heartbeat","gate":"OPEN_WAIT"}
{"type":"plate_result","frame_id":{"node_id":1,"boot_id":7,"frame_seq":42},"slot":"P2","plate":"51F-123.45","conf":0.88}
{"type":"command","command_id":"a1b2c3","action":"OPEN","ttl_ms":3000}
{"type":"command_result","command_id":"a1b2c3","result":"APPLIED","gate":"OPEN"}
```

`ttl_ms` là thời gian còn lại lúc gửi, YoloUNO tính từ lúc nhận. `result` là `APPLIED` hoặc `REJECTED`. PC gửi `hello` khi mở cổng và khi YoloUNO nói lại sau lúc im lặng; YoloUNO đáp `hello`. PC coi UART là còn nối khi nhận được bản tin hợp lệ trong 6 giây gần nhất và gửi `heartbeat` mỗi 2 giây, nên YoloUNO cần gửi `heartbeat` tối thiểu mỗi 2 giây. `pyserial` xóa bộ đệm nhận lúc mở cổng nên bản tin gửi đúng lúc đó có thể mất.

### HTTP nội bộ (chỉ từ chính PC)

Mọi đường dẫn trừ `/api/frames` và `/api/device/*` chỉ nhận yêu cầu từ `127.0.0.1` hoặc `::1`, máy khác nhận 403 (giống `local_browser()` của `pc_sample_collector`):

`GET /` (trang giám sát, có nút "Chụp ngay"), `GET /api/status` (có mục `sensor` với ảnh cuối và lệnh đang chờ), `POST /api/gate` (`{"action":"OPEN"}`, trả 202 hoặc 503 khi UART mất), `GET /api/commands/{id}`, `GET /api/history?limit=50`, `GET /api/frames/latest`, `POST /api/sensor/capture` và `POST /api/sensor/reset` (tạo lệnh cho Sensor, trả 202 kèm `command_id` hoặc 409 khi còn lệnh khác chờ).

### CoreIOT

Dùng `app.coreiot.io:1883`, access token làm username. Telemetry gồm `P1`–`P3`, `P1_plate`–`P3_plate` và `P1_plate_color`–`P3_plate_color` (biển số và màu biển `WHITE`/`BLUE`/`YELLOW`/`RED` đang đỗ ở từng ô; `""` khi ô trống hoặc chưa đọc được), `free`, `occupied`, `unknown`, `data_quality`, `last_plate`, `last_plate_slot`, `last_plate_color`, `parking_full`, `gate` (trạng thái cổng của YoloUNO) và `gate_open` (`true` trừ `CLOSED`/`CLOSING`/`UNKNOWN`). Tình trạng kết nối không gửi lên CoreIOT; chỉ có trên dashboard PC.

Cách gửi:
- Chỉ gửi khóa đổi giá trị so với lần trước.
- Gửi đủ mọi khóa khi vừa kết nối hoặc kết nối lại, và mỗi 60 s (`FULL_SYNC_S`).
- Không bao giờ gửi `null`: CoreIOT ngắt kết nối MQTT khi telemetry có null. Khóa chưa có giá trị (ví dụ `last_plate` khi chưa đọc được biển nào) thì bỏ hẳn.

RPC `setGate` nhận `params` là `"OPEN"`, `"CLOSE"` hoặc `{"action":"OPEN"}`. Phản hồi gửi sau khi có kết quả thật: `{"command_id","status","gate","code"}`.

Widget Switch: `getStateGate` trả `true`/`false`; `setStateGate` nhận `true` (mở) hoặc `false` (đóng), đi chung đường với `setGate`. Nên đặt "Initial state" của widget là time-series `gate_open` để Switch tự cập nhật khi cổng tự đổi. Sau mỗi lệnh, Gateway gửi lại `gate`/`gate_open` dù không đổi, để Switch quay về trạng thái thật khi YoloUNO từ chối (ví dụ `REJECTED_BLOCKED`, `REJECTED_FULL`).

Logic cảnh báo nằm trong Gateway. `parking_full` có mặt trong mọi telemetry, nên alarm trên CoreIOT chỉ cần tạo khi `true`, xóa khi `false`, và notification gắn với sự kiện tạo alarm để không gửi lặp.

## Hành vi cần biết

- Trạng thái ô chỉ đến từ `X-Occupancy` (theo §5.3–5.4 của tài liệu thiết kế): `E` → `FREE`, `F` → `OCCUPIED`, `conf` 1.0; thiếu header thì cả ba ô `UNKNOWN` trong khung đó. Trạng thái này mang đúng `frame_id` của ảnh, nên ghép khung, cảnh báo, Web UI và telemetry CoreIOT đều chạy từ một nguồn duy nhất. Không có tùy chọn bật/tắt nguồn này.
- Trạng thái cổng trên PC lấy từ `gate` của `hello`/`heartbeat`/`command_result`; trước khi YoloUNO nói lần đầu là `UNKNOWN`. Mất UART thì giữ trạng thái cuối, `/api/status` có `gate_age_s` cho biết đã cũ bao lâu. YoloUNO không gửi `io_state`, nên dashboard không có thông tin chế độ cổng, cảm biến F_IN/F_OUT hay bộ đếm xe; lệnh đóng bị chặn vì có xe dưới barrier sẽ về `REJECTED`/`REJECTED_BLOCKED`.
- Phần đến muộn sau khi khung đã đóng trả về `late`, không mở lại khung; ảnh muộn không được lưu.
- Cảnh báo được xét ngay khi ảnh kèm `X-Occupancy` được nhận, không chờ OCR.
- Ảnh được OCR ngay khi nhận, cả ba ROI, không phụ thuộc trạng thái ô.
- Mỗi ROI được gửi dạng PNG tới dịch vụ để không nén JPEG lần hai. `ROI_SCALE` (mặc định 1) phóng ROI trước khi gửi. Trên 320 ảnh thật của mô hình, không phóng đọc đúng 479/480 ô có xe (ca còn lại là nhãn sai) và nhanh hơn phóng 2 lần khoảng 2,4 lần. Chỉ đặt `ROI_SCALE=2` cho ảnh có biển nhỏ như `demo.jpg`. Số đo trong `../ai_service/README.md`.
- ROI phải chứa trọn biển kể cả khi xe đỗ sát mép ảnh, nên `rois.example.json` cho P1 bắt đầu từ x 0 và P3 kéo đến x 1. Biển mất một chữ số vẫn hợp lệ với định dạng 4 số nên không bị loại.
- `READ` cần thêm định dạng biển Việt Nam (`is_vietnamese_plate`, §6.2), vì `is_legit` của dịch vụ chấp nhận chuỗi như `g15A626.07`; chuỗi sai định dạng ghi `UNREADABLE`.
- §5.4 và §6.3 của tài liệu thiết kế chưa có trường ô cho biển số; code theo §6.2 nên `plate_result` và bảng `plates` có `slot`.

## Giới hạn

- Web UI và `/api/gate` không có đăng nhập; chỉ người ngồi ở chính PC dùng được. Sensor chỉ được xác thực bằng một token dùng chung; `DEVICE_TOKEN` trống thì mọi máy trong mạng gửi được ảnh và đọc được lệnh.
- Chứng chỉ HTTPS là chứng chỉ tự ký của `generate_cert.py`, gắn với một IP; đổi IP PC thì phải tạo lại chứng chỉ và flash lại firmware.
- `X-Occupancy` chỉ có `E`/`F`, không có `UNKNOWN` khi độ tin cậy thấp, nên `conf` luôn là 1.0.
- `NODE_ID` lấy từ cấu hình (mặc định 1); mọi Sensor gửi tới cùng Gateway dùng chung `node_id`, chỉ khác `boot_id`.
- Trạng thái cảnh báo chỉ nằm trong RAM. Khởi động lại Gateway khi bãi đầy sẽ gửi `parking_full=false` rồi kích hoạt lại sau hai quan sát, tạo thêm một notification.
- Khi CoreIOT mất kết nối, telemetry không được đệm; dữ liệu vẫn nằm trong SQLite và bản tin kế tiếp mang trạng thái hiện tại.
- `requirements.txt` có thêm `python-multipart` cho `fake_plate_service`.
