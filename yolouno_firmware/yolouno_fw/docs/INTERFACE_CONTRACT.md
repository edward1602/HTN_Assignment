# Hợp đồng giao diện YoloUNO (TV2) ↔ Sensor (TV1) ↔ PC Gateway (TV3)

Trạng thái: **ĐỀ XUẤT – cần cả 3 thành viên đồng ý**. Nguồn chuẩn là `src/types.h` (ESP-NOW) và `src/uart_link.cpp`, `src/status.cpp` (UART). Đổi giao diện thì sửa cả hai đầu và tăng `ver`.

---

## A. TV1 ↔ TV2: ESP-NOW

### A.1. Quy ước chung
- ESP32-S3 là little-endian. Gói là struct đóng gói (packed), không đệm.
- Camera và STA của YoloUNO kết nối cùng hotspot để dùng chung channel. YoloUNO đồng thời luôn phát AP `YoloUNO-Parking` cho web local; SoftAP bám channel của STA. Sensor dùng `channel = 0` khi thêm peer.
- Sensor gửi snapshot **mỗi 5 giây, kể cả khi trạng thái không đổi**. YoloUNO dựa vào đó để biết Sensor còn sống.
- `node_id` = 1 (đổi trong `SENSOR_NODE_ID` nếu cần).

### A.2. `ParkingNowSnapshot` (Sensor → YoloUNO), 27 byte

| Offset | Kiểu | Trường | Ý nghĩa |
|---|---|---|---|
| 0 | u16 | `magic` | `0x504B` |
| 2 | u8 | `version` | `1` |
| 3 | u8 | `type` | `1` (SNAPSHOT) |
| 4 | u32 | `boot_id` | Đổi mỗi lần Sensor khởi động |
| 8 | u32 | `frame_id` | Tăng dần trong một `boot_id`; bản gửi lại giữ nguyên |
| 12 | u32 | `captured_ms` | Tick của Sensor tại thời điểm chụp |
| 16 | u16 | `period_ms` | Chu kỳ chụp, hiện là 5000 ms |
| 18 | char[3] | `state[P1..P3]` | Ký tự `E` hoặc `F` |
| 21 | i16[3] | `logit_milli[P1..P3]` | Logit TFLite × 1000, không phải xác suất |

YoloUNO kiểm tra magic, version, type, kích thước, MAC nguồn và ba ký tự trạng thái.
Sau đó receiver chuyển gói wire thành `SnapshotMsg` nội bộ: `E → FREE`, `F → OCCUPIED`,
`frame_id → frame_seq`; độ tin cậy hiển thị được tính bằng `sigmoid(abs(logit))`.

### A.3. `ParkingNowAck` (YoloUNO → Sensor), 12 byte

| Offset | Kiểu | Trường |
|---|---|---|
| 0 | u16 | `magic` = `0x504B` |
| 2 | u8 | `version` = 1 |
| 3 | u8 | `type` = 2 (ACK) |
| 4 | u32 | `boot_id` (chép từ snapshot) |
| 8 | u32 | `frame_id` (chép từ snapshot) |

### A.4. Quy tắc ACK và gửi lại
- YoloUNO chỉ ACK khi gói **hợp lệ** và đã đưa được vào control queue.
- **Gói trùng** (cùng `boot_id`, `frame_seq`) và **gói cũ** (`frame_seq` nhỏ hơn) vẫn được ACK, nhưng **không làm mới** tuổi dữ liệu và không đè gói mới.
- `boot_id` khác với lần trước nghĩa là Sensor khởi động lại, YoloUNO nhận bình thường.
- Sensor chờ ACK tối đa 300 ms và gửi lại tối đa 3 lần với cùng `(boot_id, frame_id)`. Hết số lần thì bỏ qua và tiếp tục chu kỳ mới.
- Quá 30 giây YoloUNO không nhận snapshot hợp lệ mới thì cả 3 ô chuyển `UNKNOWN`.

### A.5. Việc TV1 và TV2 cần trao đổi
- MAC của YoloUNO (in ra Serial lúc khởi động) và MAC của Sensor (nếu bật `ENFORCE_SENSOR_MAC`).
- Kênh Wi-Fi thực tế sau khi nối router.

---

## B. TV2 ↔ TV3: UART

Nguồn chuẩn: `src/uart_link.cpp`, `src/status.cpp`, `src/preprocess.cpp` (TV2) và
`pc_iot_gateway/gateway/parking_gateway/protocol.py`, `core.py`, `commands.py` (TV3). Mục này mô tả đúng code hiện tại.

### B.1. Quy ước chung
- 115200, 8N1. Mỗi bản tin là **một dòng JSON UTF-8 kết thúc bằng `
`**, tối đa 511 byte trước `
`. Dòng dài hơn bị bỏ ở cả hai phía.
- Hai cách nối (chọn bằng `PC_LINK_USB` trong `config.h`):
  - `PC_LINK_USB = 1` (mặc định): JSON đi qua **cổng USB của chính YoloUNO** (USB-Serial-JTAG). Log chẩn đoán bị tắt để không lẫn vào JSON. Trên PC, `UART_PORT` là COM của board; đóng Serial Monitor trước khi chạy Gateway. Gateway mở cổng với DTR=1, RTS=0 để không reset board.
  - `PC_LINK_USB = 0`: UART1, GPIO17 (TX) / GPIO18 (RX) qua module USB-UART 3,3 V, TX↔RX chéo, GND chung. Log vẫn ra USB.
- Không truyền JPEG qua UART. Trường `type` xác định loại bản tin; trường lạ bị bỏ qua. Gateway bỏ dòng sai schema và đếm vào `bad_lines`.
- `frame_id` luôn là object `{"node_id","boot_id","frame_seq"}`, giống khóa ghép ảnh HTTP (`X-Boot-Id`, `X-Frame-Id`, `NODE_ID=1`).

### B.2. Kết nối và heartbeat
| Hướng | Bản tin | Khi nào |
|---|---|---|
| TV2 → PC | `{"type":"hello","role":"yolouno","uptime_ms":N}` | Lúc khởi động và khi trả lời `hello` của PC |
| TV2 → PC | `{"type":"heartbeat","uptime_ms":N}` | Mỗi 2 giây |
| PC → TV2 | `{"type":"hello","role":"gateway","session":N}` | Khi mở cổng, và khi có lại bản tin sau 6 giây im lặng |
| PC → TV2 | `{"type":"heartbeat"}` | Mỗi 2 giây |

- Mỗi bên coi bên kia online nếu nhận **bất kỳ** bản tin hợp lệ nào trong 6 giây gần nhất.
- Khi nhận `hello`, YoloUNO trả `hello`, rồi gửi ngay `slots` (nếu đã có snapshot) và `io_state`. **Không phát lại lệnh cũ.**
- Mất liên kết thì mọi lệnh đang chờ trên Gateway kết thúc với `UART_OFFLINE`.

### B.3. `slots` (TV2 → PC)
Gửi mỗi khi nhận snapshot ESP-NOW mới hợp lệ, và khi PC gửi `hello`. **Chưa có snapshot nào thì không gửi.**
```json
{"type":"slots","frame_id":{"node_id":1,"boot_id":3735928559,"frame_seq":45},"age_ms":820,
 "slots":{"P1":{"state":"FREE","conf":0.93},"P2":{"state":"OCCUPIED","conf":1},"P3":{"state":"UNKNOWN","conf":0}},
 "free":1}
```
- `slots` bắt buộc đủ `P1`, `P2`, `P3`; `state` là `FREE`, `OCCUPIED` hoặc `UNKNOWN`; `conf` thuộc [0, 1].
- `age_ms` là tuổi dữ liệu **tại lúc YoloUNO gửi bản tin**. PC tính thời điểm chụp bằng `now − age_ms`.
- Ô quá hạn 30 giây hiện `UNKNOWN`, `conf` = 0. `free` là trường thêm, Gateway không dùng.
- Khi YoloUNO gửi `slots`, đặt `OCCUPANCY_FROM_HTTP=0` trong `.env` của Gateway, nếu không mỗi khung bị đếm hai lần.

### B.4. `io_state` (TV2 → PC)
Gửi khi có thay đổi, sau mỗi `command_result`, và tối thiểu 2 giây một lần. Các trường nằm **ở cấp ngoài cùng**; `gate` bắt buộc.
```json
{"type":"io_state","gate":"CLOSED","servo":"CLOSED","mode":"AUTO",
 "free":1,"pending":1,"available":0,"denied":true,
 "f_in":true,"f_out":false,"f_in_fault":false,"f_out_fault":false,
 "entries":12,"exits":10,"sensor_online":true,"pc_online":true,
 "uptime_s":3600,"mock":false,"leds":["ON","OFF","BLINK"]}
```
| Trường | Ý nghĩa |
|---|---|
| `gate` | `CLOSED`, `OPEN_WAIT`, `PASSING`, `CLEARING`, `EXIT_OPEN`, `CLOSING` |
| `servo` | `CLOSED`, `OPEN`, `MOVING` |
| `mode` | `AUTO` (F_IN thấy xe thì tự mở) hoặc `MANUAL` (chỉ mở khi có lệnh) |
| `free` | Số ô FREE còn hạn theo snapshot |
| `pending` | Xe đã qua cổng nhưng snapshot chưa phản ánh |
| `available` | `max(0, free − pending)`: số xe còn được phép vào |
| `denied` | Có xe chờ ở F_IN nhưng bị từ chối vì hết chỗ |
| `f_in`, `f_out` | Cảm biến đang bị chặn |
| `*_fault` | Cảm biến bị chặn liên tục quá 30 giây |
| `entries`, `exits` | Bộ đếm từ lúc khởi động |
| `sensor_online` | YoloUNO còn nhận snapshot ESP-NOW từ Camera |

Gateway giữ `servo`, `mode`, `free`, `pending`, `available`, `denied`, `f_in`, `f_out`, `f_in_fault`, `f_out_fault`,
`entries`, `exits`, `sensor_online`, `uptime_s` (sai kiểu thì bỏ), hiện trên dashboard (`/api/status` → `yolouno`) và
gửi CoreIOT dưới tên `available`, `pending`, `gate_mode`, `gate_denied`, `gate_sensor_fault`, `espnow_sensor_online`.

### B.5. `plate_result` (PC → TV2)
```json
{"type":"plate_result","frame_id":{"node_id":1,"boot_id":3735928559,"frame_seq":45},
 "slot":"P2","plate":"51A-123.45","conf":0.91}
```
- Gateway chỉ gửi khi đọc được biển ở ô `slot` (`P1`..`P3`) và biển đó khác lần trước. `plate` không rỗng, tối đa 15 ký tự; `conf` thuộc [0, 1].
- YoloUNO lưu biển theo từng ô, hiển thị trên web local và OLED khi ô đó `OCCUPIED`, và xóa khi ô chuyển `OCCUPIED → FREE`. **Biển số không tự mở cổng.**

### B.6. `command` (PC → TV2) và `command_result` (TV2 → PC)
```json
{"type":"command","command_id":"a1b2c3d4e5f6","action":"OPEN","ttl_ms":2950}
{"type":"command_result","command_id":"a1b2c3d4e5f6","result":"APPLIED","code":"OK","duplicate":false,"gate":"OPEN_WAIT"}
```
Quy tắc:
- `command_id` bắt buộc, tối đa 31 ký tự (Gateway dùng 12 ký tự hex). Thiếu ID thì YoloUNO **không trả lời**; ID quá dài thì trả `BAD_COMMAND`.
- `action` là `OPEN` hoặc `CLOSE`. `ttl_ms` là **thời gian còn lại** của lệnh lúc Gateway gửi (mặc định `COMMAND_TTL_MS=3000`); YoloUNO kẹp vào 100–60000.
- **`OPEN` = cấp một lượt cho một xe**, cổng tự đóng sau khi xe qua hoặc sau 10 giây không có xe.
- Gửi lại cùng `command_id` thì **không thực thi lại**; YoloUNO trả kết quả đã lưu với `"duplicate":true` (nhớ 16 lệnh gần nhất).
- YoloUNO không nhận ghi đè (`force`) từ UART hay CoreIOT. Ghi đè chỉ có ở web local.
- `result` là `APPLIED` (khi `code` là `OK` hoặc `ALREADY`) hoặc `REJECTED`. Sau mỗi `command_result`, YoloUNO gửi thêm một `io_state`.
- Gateway chờ `command_result` tới `ttl_ms` + 500 ms, quá thì `TIMEOUT`. Gateway lưu `code`, hiện lý do trên dashboard và trả kèm trong phản hồi RPC CoreIOT.

| `code` | `result` | Ý nghĩa |
|---|---|---|
| `OK` | `APPLIED` | Đã thực hiện |
| `ALREADY` | `APPLIED` | Cổng đã ở trạng thái đó |
| `REJECTED_FULL` | `REJECTED` | `OPEN` bị từ chối vì `available = 0` |
| `REJECTED_NO_DATA` | `REJECTED` | `OPEN` bị từ chối vì chưa nhận snapshot nào từ lúc khởi động |
| `REJECTED_BLOCKED` | `REJECTED` | `CLOSE` bị từ chối vì có xe đang qua cổng |
| `EXPIRED` | `REJECTED` | Lệnh quá `ttl_ms` |
| `BAD_COMMAND` | `REJECTED` | ID quá dài hoặc `action` không hợp lệ |
| `ERROR` | `REJECTED` | Hàng đợi control đầy, không xử lý kịp trong 1 giây |

### B.7. Ánh xạ CoreIOT (TV3)
- Telemetry: trạng thái từng ô, `free`, `occupied`, `unknown`, `occupancy_pct`, `gate`, cùng các trường io_state ở B.4.
- RPC mở/đóng tạo một lệnh mới với `command_id` riêng; phản hồi RPC gồm `command_id`, `status`, `gate`, `code`.
- Cảnh báo T13: tính trên số ô OCCUPIED hợp lệ qua hai chu kỳ liên tiếp (> 80% thì báo, < 70% thì xóa), không tính ô `UNKNOWN`.

---

## C. Quy tắc cổng (để cả nhóm hiểu cùng một hành vi)
```
available = max(0, free_snapshot − pending_entries)
```
- Xe qua F_OUT thì `pending` tăng ngay. Một `pending` bị xóa khi có snapshot với `t_cap ≥ t_entry + 10 s` (`T_PARK_MS`, cần đo lại trên mô hình thật).
- Mỗi lần mở cổng chỉ cho một xe. `available = 0` thì cổng đóng và OLED hiện "DAY - XE DANG CHO".
- Vừa khởi động chưa có snapshot hợp lệ thì cổng không tự mở.

---

## D. Danh sách cần chốt (tick khi xong)
- [ ] TV1: đồng ý cấu trúc `SnapshotMsg`/`AckMsg`, quy tắc `age_ms`, `frame_seq` giữ nguyên khi gửi lại.
- [ ] TV1 + TV2: kênh Wi-Fi, MAC hai bên, số lần gửi lại và thời gian chờ ACK.
- [x] TV3: đồng ý schema JSON mục B, định dạng `frame_id` dạng object (đã chạy được ở cả hai phía).
- [ ] TV3: ánh xạ RPC CoreIOT sang `command_id`.
- [ ] Cả nhóm: chế độ cổng mặc định (`AUTO` hay `MANUAL`) và sửa tài liệu thiết kế mục 1, 4.3 nếu chọn `AUTO`.
- [ ] Cả nhóm: có thêm `available`, `pending` vào dashboard CoreIOT không.
