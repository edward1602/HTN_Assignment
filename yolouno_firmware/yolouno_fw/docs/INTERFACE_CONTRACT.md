# Hợp đồng giao diện YoloUNO (TV2) ↔ Sensor (TV1) ↔ PC Gateway (TV3)

Trạng thái: **ĐỀ XUẤT – cần cả 3 thành viên đồng ý**. Nguồn chuẩn là `src/types.h` (ESP-NOW) và `src/uart_link.cpp`, `src/status.cpp` (UART). Đổi giao diện thì sửa cả hai đầu và tăng `ver`.

---

## A. TV1 ↔ TV2: ESP-NOW

### A.1. Quy ước chung
- ESP32-S3 là little-endian. Gói là struct đóng gói (packed), không đệm.
- Sensor và YoloUNO phải **cùng kênh Wi-Fi với router** (cả hai nối vào cùng router). Sensor dùng `channel = 0` khi thêm peer.
- Sensor gửi snapshot **mỗi 5 giây, kể cả khi trạng thái không đổi**. YoloUNO dựa vào đó để biết Sensor còn sống.
- `node_id` = 1 (đổi trong `SENSOR_NODE_ID` nếu cần).

### A.2. `SnapshotMsg` (Sensor → YoloUNO), 24 byte

| Offset | Kiểu | Trường | Ý nghĩa |
|---|---|---|---|
| 0 | u8 | `ver` | = 1 |
| 1 | u8 | `type` | = 1 (SNAPSHOT) |
| 2 | u8 | `node_id` | = 1 |
| 3 | u32 | `boot_id` | Đổi mỗi lần Sensor khởi động (ví dụ số ngẫu nhiên) |
| 7 | u32 | `frame_seq` | Tăng dần trong một `boot_id`, **bản gửi lại giữ nguyên số này** |
| 11 | u32 | `age_ms` | Từ lúc **chụp ảnh** đến lúc **gửi gói này** (ms) |
| 15 | u8 | `retry` | 0 = gửi lần đầu, 1 = gửi lại |
| 16 | u8[3] | `state[P1..P3]` | 0 = FREE, 1 = OCCUPIED, 2 = UNKNOWN |
| 19 | u8[3] | `conf[P1..P3]` | Độ tin cậy 0–100 |
| 22 | u16 | `period_ms` | Chu kỳ chụp (5000) |

Yêu cầu với TV1:
- `age_ms` phải **tính lại ở mỗi lần gửi** (đo từ thời điểm chụp). YoloUNO dùng nó để tính thời điểm chụp `t_cap = t_nhận − age_ms`, và `t_cap` quyết định khi nào xóa `pending_entries` (xem mục C). Nếu `age_ms` sai thì cổng có thể mở nhầm hoặc từ chối quá lâu.
- Ô TinyML không chắc chắn thì gửi `UNKNOWN`, đừng đoán `FREE`. YoloUNO không tính `UNKNOWN` là chỗ trống.
- `state` ngoài 0–2 thì gói bị coi là lỗi và **không được ACK**.

### A.3. `AckMsg` (YoloUNO → Sensor), 11 byte

| Offset | Kiểu | Trường |
|---|---|---|
| 0 | u8 | `ver` = 1 |
| 1 | u8 | `type` = 2 (ACK) |
| 2 | u8 | `node_id` |
| 3 | u32 | `boot_id` (chép từ gói nhận) |
| 7 | u32 | `frame_seq` (chép từ gói nhận) |

### A.4. Quy tắc ACK và gửi lại
- YoloUNO chỉ ACK khi gói **hợp lệ** (đúng kích thước, `ver`, `type`, `node_id`, `state` hợp lệ).
- **Gói trùng** (cùng `boot_id`, `frame_seq`) và **gói cũ** (`frame_seq` nhỏ hơn) vẫn được ACK, nhưng **không làm mới** tuổi dữ liệu và không đè gói mới.
- `boot_id` khác với lần trước nghĩa là Sensor khởi động lại, YoloUNO nhận bình thường.
- Khuyến nghị cho TV1: chờ ACK khoảng 100–200 ms, gửi lại tối đa 3 lần với **cùng** `frame_seq`, `retry = 1`, `age_ms` cập nhật. Hết số lần thì bỏ qua và gửi khung kế tiếp đúng giờ, không để việc chờ ACK làm trễ chu kỳ 5 giây.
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
