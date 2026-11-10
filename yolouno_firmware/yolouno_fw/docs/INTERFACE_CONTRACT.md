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

### B.1. Quy ước chung
- UART1 của YoloUNO, **115200, 8N1, mức 3,3 V**, TX nối RX chéo, GND chung.
- Mỗi bản tin là **một dòng JSON UTF-8 kết thúc bằng `\n`**, tối đa 511 byte. Dòng dài hơn bị bỏ.
- Không truyền JPEG qua UART. Log chẩn đoán của YoloUNO ra kênh USB riêng, không lẫn vào đây.
- Trường `type` xác định loại bản tin. Trường không biết thì bỏ qua.

### B.2. Kết nối và heartbeat
| Hướng | Bản tin | Khi nào |
|---|---|---|
| TV2 → PC | `{"type":"hello","uptime_ms":N}` | Lúc khởi động và khi trả lời `hello` của PC |
| TV2 → PC | `{"type":"heartbeat","uptime_ms":N}` | Mỗi 2 giây |
| PC → TV2 | `{"type":"hello"}` | Khi PC (kết nối lại) |
| PC → TV2 | `{"type":"heartbeat"}` | Khuyến nghị mỗi 2 giây |

- YoloUNO coi PC online nếu nhận **bất kỳ** bản tin hợp lệ nào trong 6 giây gần nhất. Quá 6 giây thì OLED và web hiện "PC offline".
- Khi nhận `hello`, YoloUNO trả `hello` rồi gửi ngay `slots` và `io_state` hiện tại. **Không phát lại lệnh cũ.**

### B.3. `slots` (TV2 → PC)
Gửi mỗi khi nhận snapshot mới hợp lệ, và khi PC gửi `hello`.
```json
{"type":"slots","frame_id":{"node":1,"boot":123,"seq":45},"age_ms":820,
 "slots":["FREE","OCCUPIED","UNKNOWN"],"conf":[93,88,0],"free":1}
```
- `frame_id` dùng để ghép với JPEG mà Sensor gửi thẳng cho PC qua HTTP (`POST /api/frames`).
- `age_ms` là tuổi dữ liệu **tại lúc YoloUNO gửi bản tin**. PC tính thời điểm chụp bằng `now − age_ms`.
- Ô đã quá hạn 30 giây hiện `UNKNOWN`, `conf` = 0. Chưa nhận snapshot nào thì không có `frame_id` và `age_ms`.

### B.4. `io_state` (TV2 → PC)
Gửi khi có thay đổi, và tối thiểu 2 giây một lần. Nội dung nằm trong khóa `io`.
```json
{"type":"io_state","io":{"gate":"CLOSED","servo":"CLOSED","mode":"AUTO",
 "free":1,"pending":1,"available":0,"denied":true,
 "f_in":true,"f_out":false,"f_in_fault":false,"f_out_fault":false,
 "entries":12,"exits":10,"sensor_online":true,"pc_online":true,
 "uptime_s":3600,"leds":["ON","OFF","BLINK"]}}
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
| `entries`, `exits` | Bộ đếm từ lúc khởi động (cổng ra tính khi xe đi qua F_IN) |

`available` là con số nên dùng cho dashboard và cảnh báo "đầy bãi". `free` thô từ snapshot có thể cũ.

### B.5. `plate_result` (PC → TV2)
```json
{"type":"plate_result","plate":"51A-12345","conf":0.93,"readable":true,
 "frame_id":{"node":1,"boot":123,"seq":45}}
```
- `plate` tối đa 15 ký tự. Không đọc được thì `"plate":""`, `"readable":false`.
- YoloUNO hiển thị biển số trên web local và OLED trong 5 phút. **Biển số không tự mở cổng.**

### B.6. `command` (PC → TV2) và `command_result` (TV2 → PC)
```json
{"type":"command","command_id":"a1b2c3","action":"OPEN","ttl_ms":5000}
{"type":"command_result","command_id":"a1b2c3","result":"OK","duplicate":false,"gate":"OPEN_WAIT"}
```
Quy tắc:
- `command_id` **bắt buộc**, duy nhất, tối đa 31 ký tự. Thiếu thì trả `BAD_COMMAND`.
- `action` là `OPEN` hoặc `CLOSE`. `ttl_ms` mặc định 5000.
- **`OPEN` = cấp một lượt cho một xe**, cổng tự đóng sau khi xe qua hoặc sau 10 giây không có xe. Nó **không** có nghĩa là giữ cổng mở.
- Gửi lại cùng `command_id` thì **không thực thi lại**, YoloUNO trả kết quả đã lưu với `"duplicate":true` (nhớ 16 lệnh gần nhất).
- YoloUNO không nhận ghi đè (`force`) từ UART hay CoreIOT. Ghi đè chỉ có ở web local.
- Sau mỗi `command_result` YoloUNO gửi thêm một `io_state`.

| `result` | Ý nghĩa |
|---|---|
| `OK` | Đã thực hiện |
| `ALREADY` | Cổng đã ở trạng thái đó |
| `REJECTED_FULL` | `OPEN` bị từ chối vì `available = 0` |
| `REJECTED_NO_DATA` | `OPEN` bị từ chối vì chưa nhận snapshot nào từ lúc khởi động |
| `REJECTED_BLOCKED` | `CLOSE` bị từ chối vì có xe đang qua cổng |
| `EXPIRED` | Lệnh quá `ttl_ms` |
| `BAD_COMMAND` | Thiếu `command_id` hoặc `action` không hợp lệ |

### B.7. Gợi ý ánh xạ CoreIOT (TV3 quyết định)
- Telemetry: `free`, `pending`, `available`, `gate`, `sensor_online`, trạng thái từng ô, tỷ lệ lấp đầy tính từ `available`.
- RPC mở/đóng: tạo `command_id` từ ID của RPC để lệnh gửi lại không chạy hai lần. Trả kết quả RPC theo `command_result`.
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
- [ ] TV3: đồng ý schema JSON mục B, định dạng `frame_id` dạng object.
- [ ] TV3: ánh xạ RPC CoreIOT sang `command_id`.
- [ ] Cả nhóm: chế độ cổng mặc định (`AUTO` hay `MANUAL`) và sửa tài liệu thiết kế mục 1, 4.3 nếu chọn `AUTO`.
- [ ] Cả nhóm: có thêm `available`, `pending` vào dashboard CoreIOT không.
