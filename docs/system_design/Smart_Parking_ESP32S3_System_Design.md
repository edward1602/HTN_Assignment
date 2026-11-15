# Thiết kế Hệ thống và Kế hoạch Thực hiện Tổng thể
## Hệ thống bãi đỗ xe thông minh sử dụng ESP32-S3 và IoT Gateway

## 1. Mục tiêu và phạm vi

Hệ thống giám sát mô hình bãi đỗ gồm ba ô P1, P2 và P3; xác định ô trống bằng TinyML trên ESP32-S3, nhận diện biển số bằng AI trên PC và cung cấp giao diện giám sát, điều khiển tại chỗ và từ xa.

Các chức năng chính:

- Thu nhận ảnh từ camera OV2640 theo chu kỳ cố định 5 giây; gửi trạng thái ba ô đến YoloUNO và JPEG đến PC theo cùng chu kỳ.
- Phân loại trạng thái ba ô đỗ tại Sensor Node từ ba vùng quan tâm (ROI).
- Hiển thị chỗ trống bằng ba LED, OLED tại cổng và webserver trên YoloUNO.
- Nhận diện biển số trên PC, lưu dữ liệu và cung cấp giao diện giám sát, điều khiển.
- Điều khiển servo đóng/mở barrier từ web YoloUNO, giao diện PC hoặc CoreIOT.
- Đồng bộ dữ liệu lên CoreIOT, cung cấp dashboard và gửi notification khi tỷ lệ lấp đầy vượt ngưỡng.

Mô hình sử dụng một camera quan sát ba ô đỗ. Nhận diện biển số áp dụng cho biển số nhìn rõ trong ảnh, ưu tiên xe đứng tại ô đỗ. Chu kỳ 5 giây không bảo đảm ghi nhận xe chỉ đi qua vùng quan sát trong thời gian ngắn hơn chu kỳ. Cổng được vận hành bằng lệnh của người sử dụng; kết quả OCR cung cấp thông tin nhận dạng, không tự kích hoạt chuyển động barrier.

## 2. Kiến trúc tổng thể

### 2.1. Sơ đồ kiến trúc

[Sơ đồ kiến trúc tổng thể bằng LaTeX](Smart_Parking_System_Design.tex)

~~~mermaid
flowchart LR
    CAM["Camera OV2640"] -->|"DVP / SCCB"| S["ESP32-S3 Sensor Node<br/>Chụp mỗi 5 giây<br/>3 ROI + TinyML"]
    S -->|"ESP-NOW: P1–P3 + frame_id<br/>mỗi 5 giây"| Y["ESP32-S3 YoloUNO<br/>Webserver local<br/>Quản lý trạng thái và ngoại vi"]
    Y -->|"ESP-NOW: APP_ACK"| S
    S -->|"Wi-Fi / HTTPS POST<br/>JPEG + X-Occupancy (P1–P3) + cùng frame_id<br/>mỗi 5 giây"| P["PC IoT Gateway<br/>AI biển số + OCR<br/>Database + Web UI"]
    Y <-->|"UART qua cổng USB của bo<br/>Lệnh cổng / phản hồi / biển số"| P
    P <-->|"MQTT telemetry / RPC"| C["CoreIOT<br/>Dashboard và điều khiển từ xa"]
    C -->|"Notification vượt ngưỡng"| N["Người vận hành"]
    Y <-->|"Giám sát / điều khiển local"| W["Webserver trên YoloUNO"]
    Y -->|"PWM"| V["Servo cổng"]
    Y -->|"GPIO"| L["3 LED tại P1–P3"]
    Y -->|"I2C"| O["OLED ở cổng"]
~~~

### 2.2. Phân chia chức năng

| Module | Trách nhiệm chính | Đầu ra |
| --- | --- | --- |
| OV2640 + ESP32-S3 Sensor Node | Chụp ảnh, cắt ROI, suy luận TinyML; gửi trạng thái qua ESP-NOW; gửi JPEG kèm trạng thái ô (header `X-Occupancy`) trực tiếp đến PC | Trạng thái P1–P3 và ảnh có chung mã khung hình |
| ESP32-S3 YoloUNO | Nhận trạng thái, trả ACK, phục vụ web local, điều khiển servo/LED/OLED; nhận lệnh cổng và biển số từ PC qua UART, trả kết quả lệnh | Giao diện local, tín hiệu điều khiển ngoại vi, `command_result` gửi PC qua UART |
| PC IoT Gateway | Nhận JPEG kèm trạng thái ô qua HTTP (header `X-Occupancy`), chạy AI biển số, lưu dữ liệu, phục vụ Web UI và kết nối CoreIOT | Kết quả OCR, lịch sử, telemetry, lệnh và phản hồi điều khiển |
| CoreIOT | Hiển thị dashboard, nhận telemetry, gửi RPC và notification | Giám sát từ xa, lệnh điều khiển và cảnh báo |

Trạng thái ô đỗ được suy luận tại Sensor Node và đến nơi theo hai đường: ESP-NOW tới YoloUNO để hiển thị local, và header `X-Occupancy` đi cùng JPEG trong HTTP POST tới PC. YoloUNO không chuyển tiếp trạng thái ô hay ảnh đến PC; liên kết UART giữa YoloUNO và PC chỉ mang lệnh điều khiển cổng, phản hồi lệnh và kết quả biển số, dữ liệu nhỏ. PC nhận ảnh và trạng thái ô trong cùng một request, gắn theo `frame_id`; việc nhận dạng biển số không thay thế kết quả phân loại ô đỗ.

Sensor Node và YoloUNO kết nối cùng mạng Wi-Fi 2,4 GHz, dùng kênh tương thích để Wi-Fi và ESP-NOW cùng hoạt động. PC nằm trong mạng LAN có thể truy cập từ Sensor; kết nối Internet của PC phục vụ CoreIOT. Router/AP cung cấp hạ tầng mạng.

## 3. Thiết kế phần cứng và mô hình

### 3.1. Danh mục thiết bị

| Thiết bị | Số lượng | Chức năng |
| --- | ---: | --- |
| ESP32-S3 có PSRAM | 1 | Thu nhận ảnh và suy luận TinyML tại Sensor Node |
| Camera OV2640 | 1 | Chụp JPEG phục vụ phân loại ô và nhận diện biển số |
| ESP32-S3 YoloUNO | 1 | Webserver local và điều khiển ngoại vi |
| PC | 1 | IoT Gateway, AI, database và Web UI |
| Router/AP Wi-Fi 2,4 GHz | 1 | Mạng LAN cho các thiết bị |
| Servo và cơ cấu barrier | 1 bộ | Đóng/mở cổng |
| LED xanh và điện trở hạn dòng | 3 bộ | Báo trạng thái từng ô P1–P3 |
| Màn hình OLED I2C | 1 | Hiển thị số ô trống, ô đề xuất và trạng thái hệ thống |
| Nguồn, dây nối, đầu nối và vật liệu mô hình | 1 bộ | Cấp nguồn và lắp ráp kết cấu hai lớp |

### 3.2. Bố trí cơ khí

Ba ô P1–P3 nằm cùng một hàng; barrier ở lối vào bên trái, camera ở giữa mép trước hướng về các ô. Mỗi ô có một LED ở vị trí dễ quan sát. OLED đặt cạnh cổng.

Mô hình gồm hai lớp:

- **Lớp trên:** mặt bãi đỗ, vạch phân ô, barrier, camera, LED và OLED.
- **Lớp dưới:** Sensor Node, YoloUNO, nguồn, dây nối và cơ cấu servo. Sensor đặt gần camera để giữ cáp DVP ngắn.

Kích thước mặt bằng dự kiến là 60 × 30 cm. Kích thước ô, chiều cao camera và khoảng cách quan sát được xác định bằng thử nghiệm với xe mô hình trước khi gia công. Ba ROI được hiệu chuẩn trên ảnh camera thực, kiểm tra khả năng quan sát các ô ở rìa ảnh và độ rõ của biển số.

### 3.3. Kết nối phần cứng

| Kết nối | Giao tiếp | Nguyên tắc triển khai |
| --- | --- | --- |
| OV2640 ↔ Sensor Node | DVP / SCCB | DVP truyền ảnh; SCCB cấu hình camera; xác nhận nguồn, clock và chân tín hiệu theo module thực |
| YoloUNO → servo | PWM | Hiệu chuẩn góc mở/đóng theo hành trình cơ khí |
| YoloUNO → LED P1–P3 | GPIO | Mỗi LED có điện trở hạn dòng và chân điều khiển riêng |
| YoloUNO ↔ OLED | I2C | Xác nhận controller, địa chỉ và mức logic của màn hình |
| YoloUNO ↔ PC | UART qua cổng USB của bo | 115200 baud, 8N1, JSON theo dòng; đóng Serial Monitor khi Gateway chạy |

Servo sử dụng đường cấp nguồn phù hợp với dòng tải, có GND chung với mạch điều khiển. Chân GPIO chỉ cung cấp tín hiệu điều khiển. Bảng phân bổ GPIO, sơ đồ nguồn và sơ đồ đấu nối được hoàn thành trong giai đoạn thiết kế phần cứng trước khi lắp ráp; tránh xung đột chân camera, ngoại vi và chân khởi động.

## 4. Nguyên lý hoạt động

### 4.1. Thu nhận ảnh và xác định chỗ trống

1. Sensor Node chụp một ảnh JPEG mỗi 5 giây và gán `frame_id` cho lần chụp.
2. Sensor giải mã ảnh, trích ba ROI tương ứng P1–P3 và đưa vào mô hình TinyML.
3. Kết quả phân loại của từng ô gồm trạng thái và độ tin cậy. Kết quả không đủ tin cậy được biểu diễn là `UNKNOWN`.
4. Mỗi chu kỳ 5 giây, Sensor gửi toàn bộ trạng thái P1–P3 qua ESP-NOW đến YoloUNO và gửi JPEG cùng `frame_id` trực tiếp đến PC bằng HTTP POST; trạng thái P1–P3 đi cùng request này trong header `X-Occupancy` (3 ký tự E/F). Nếu không suy luận chắc chắn, Sensor bỏ header này.
5. YoloUNO kiểm tra gói tin, trả `APP_ACK` và cập nhật LED/OLED/web local; YoloUNO không chuyển trạng thái ô đến PC.
6. PC tiếp nhận ảnh cùng trạng thái ô từ `X-Occupancy`, chạy phát hiện biển số và OCR; ghép dữ liệu cùng `frame_id`, lưu kết quả và cập nhật Web UI/CoreIOT. Khi thiếu `X-Occupancy`, PC đánh dấu cả ba ô `UNKNOWN`.
7. PC gửi kết quả biển số về YoloUNO qua UART để hiển thị thông tin nhận dạng.

Đường ESP-NOW (tới YoloUNO) và đường HTTP (tới PC) hoạt động độc lập. Dữ liệu thiếu một phần được đánh dấu rõ, không ghép với khung hình khác. Lịch chụp giữ mốc 5 giây; khi xử lý trễ, bỏ mốc đã qua thay vì chụp dồn để bù. Chu kỳ 5 giây là mục tiêu phát, không bảo đảm mọi ảnh đều đến PC nếu HTTPS chậm hoặc mất kết nối.

### 4.2. Trạng thái ô và hiển thị

| Trạng thái | Ý nghĩa | LED xanh | Tính vào số ô trống |
| --- | --- | --- | --- |
| `FREE` | Ô trống, kết quả còn hạn | Sáng liên tục | Có |
| `OCCUPIED` | Ô có xe, kết quả còn hạn | Tắt | Không |
| `UNKNOWN` | Chưa có dữ liệu, độ tin cậy thấp hoặc dữ liệu quá hạn | Nhấp nháy chậm | Không |

OLED hiển thị số ô trống trên tổng ba ô, ô đề xuất và trạng thái điều khiển cổng. Ô đề xuất là ô `FREE` còn hạn đầu tiên theo thứ tự P1, P2, P3. Khi không có ô đáp ứng điều kiện, màn hình không đề xuất vị trí. Các thông báo mất kết nối hoặc dữ liệu quá hạn được hiển thị khi cần.

YoloUNO dùng cùng một bộ trạng thái cho LED, OLED và web local. Sau 30 giây tính từ thời điểm quan sát mà không có kết quả mới hợp lệ, trạng thái tương ứng chuyển thành `UNKNOWN`. Gói gửi lại không làm mới tuổi của quan sát.

Phía PC, trạng thái ô lấy từ header `X-Occupancy` chỉ gồm E/F cho từng ô, không có `UNKNOWN` riêng từng ô và không có độ tin cậy (Gateway đặt độ tin cậy bằng 1,0). Nếu Sensor không đủ tin cậy ở bất kỳ ô nào, Sensor bỏ header và PC đánh dấu cả ba ô `UNKNOWN` cho khung hình đó. Đây là hạn chế đã biết; YoloUNO vẫn có trạng thái và độ tin cậy từng ô từ ESP-NOW.

### 4.3. Điều khiển cổng

| Nguồn lệnh | Đường đi |
| --- | --- |
| Web local | Trình duyệt → webserver YoloUNO → servo |
| Web UI Gateway | Trình duyệt → PC → UART → YoloUNO → servo |
| CoreIOT | Dashboard → MQTT RPC → PC → UART → YoloUNO → servo |

YoloUNO tiếp nhận các lệnh `OPEN`/`CLOSE` qua một bộ xử lý thống nhất, kiểm tra tính hợp lệ và điều khiển PWM. Phản hồi gồm mã lệnh, kết quả xử lý và trạng thái điều khiển. Lệnh đặt trạng thái mở/đóng giúp việc gửi lại không đảo trạng thái ngoài ý muốn. Các lệnh được xử lý theo thứ tự tiếp nhận; lệnh hết hạn hoặc trùng mã không được thực thi lại.

Trạng thái phản hồi biểu thị lệnh điều khiển đã áp dụng; vị trí cơ khí được kiểm tra trực tiếp khi vận hành mô hình. Khi khởi động hoặc mất kết nối, hệ thống không tự phát lệnh chuyển động mới.

### 4.4. Vận hành khi mất kết nối

| Tình huống | Hành vi hệ thống |
| --- | --- |
| PC ngừng hoạt động | Sensor và YoloUNO tiếp tục cập nhật trạng thái qua ESP-NOW; LED/OLED/web local và điều khiển local vẫn hoạt động |
| Sensor hoặc ESP-NOW mất kết nối | YoloUNO chuyển ô sang UNKNOWN khi quá hạn; không báo ô đó còn trống |
| HTTP gửi ảnh thất bại | PC mất cả ảnh/OCR lẫn trạng thái ô của khung hình đó (đánh dấu thiếu hoặc cũ); LED/OLED/web local của YoloUNO vẫn cập nhật qua ESP-NOW |
| UART mất kết nối | YoloUNO tiếp tục vận hành local; chỉ điều khiển cổng từ PC/CoreIOT và việc hiển thị biển số trên YoloUNO bị ảnh hưởng (lệnh chưa hoàn tất); trạng thái ô trên PC không bị ảnh hưởng |
| Internet/CoreIOT mất kết nối | PC và hệ thống local tiếp tục hoạt động; dữ liệu lưu tại PC, kết nối cloud được phục hồi khi mạng trở lại |

## 5. Kế hoạch giao thức và dữ liệu

### 5.1. Quy ước chung

`frame_id` gồm mã Sensor, mã phiên khởi động và số thứ tự khung hình: `(node_id, boot_id, frame_seq)`. Mã này được giữ nguyên trên ESP-NOW, HTTP và UART để đối chiếu dữ liệu. Mỗi lệnh điều khiển có `command_id` và thời hạn hiệu lực riêng.

Các module thống nhất định dạng dữ liệu, đơn vị, mã trạng thái và phản hồi trước khi phát triển độc lập. Thời điểm PC nhận dữ liệu được lưu cùng mã khung hình và tuổi mẫu. Đồng hồ chạy từ lúc khởi động của Sensor không được coi là thời gian lịch của PC.

### 5.2. ESP-NOW: Sensor Node ↔ YoloUNO

| Bản tin | Hướng | Nội dung |
| --- | --- | --- |
| `OCCUPANCY_SNAPSHOT` | Sensor → YoloUNO | frame_id, trạng thái và độ tin cậy P1–P3, tuổi mẫu, chu kỳ 5 giây |
| `APP_ACK` | YoloUNO → Sensor | Mã khung hình/gói tin được xác nhận |

Snapshot là bộ trạng thái đầy đủ của ba ô trong cùng một lần quan sát, được gửi mỗi chu kỳ kể cả khi không đổi. Payload được thiết kế gọn và có phiên bản định dạng. Hai bo thống nhất địa chỉ peer và kênh vô tuyến.

YoloUNO trả ACK sau khi chấp nhận snapshot hợp lệ; bản gửi lại được xác nhận nhưng không tạo quan sát mới. Sensor chờ ACK trong thời hạn và gửi lại có giới hạn. `APP_ACK` chỉ xác nhận việc tiếp nhận trạng thái tại YoloUNO, không xác nhận PC đã nhận ảnh hoặc hoàn thành OCR. Gói cũ không được ghi đè kết quả mới.

### 5.3. HTTP: Sensor Node → PC

PC cung cấp endpoint nhận ảnh `POST /api/frames`. Sensor chủ động gửi JPEG dạng nhị phân mỗi chu kỳ 5 giây. Thân request là JPEG; metadata nằm trong các HTTP header: `X-Device-Id`, `X-Boot-Id`, `X-Frame-Id`, `X-Command-Id`, `X-Image-Age-Ms`, `X-Capture-Period-Ms` và `X-Occupancy` (khi suy luận E/F thành công). `X-Occupancy` gồm 3 ký tự E/F cho P1, P2, P3 và là đường duy nhất đưa trạng thái ô đến PC (Gateway đặt `OCCUPANCY_FROM_HTTP=1`); PC không nhận trạng thái ô từ YoloUNO. Khi Sensor không suy luận chắc chắn, header bị bỏ và PC đánh dấu cả ba ô `UNKNOWN`. Endpoint chạy HTTPS cổng 8443, xác thực bằng header `X-Device-Token`. `X-Image-Age-Ms` là khoảng thời gian từ lúc camera lấy frame đến khi Sensor bắt đầu upload, không phải thời gian lịch. PC lưu thời điểm nhận theo đồng hồ của PC.

PC kiểm tra metadata, kích thước và tính đầy đủ của ảnh trước khi tiếp nhận. Phản hồi HTTP thành công xác nhận ảnh đã được nhận để xử lý; kết quả OCR được tạo sau đó. Khung hình trùng mã không tạo bản ghi xử lý trùng.

Tác vụ gửi ảnh có timeout và hàng đợi giới hạn để không chặn TinyML/ESP-NOW. Khi PC không nhận được ảnh, Sensor ưu tiên chu kỳ mới và không tích lũy ảnh không giới hạn. Trạng thái ô và ảnh đến PC trong cùng một request nên được lưu theo cùng `frame_id`; khung hình thiếu `X-Occupancy` được lưu với trạng thái thiếu thông tin (cả ba ô `UNKNOWN`).

### 5.4. UART: YoloUNO ↔ PC

Liên kết sử dụng UART qua cổng USB của bo YoloUNO, cấu hình ban đầu 115200 baud, 8N1. Bản tin được biểu diễn bằng JSON UTF-8, mỗi bản tin kết thúc bằng ký tự xuống dòng. Bộ nhận giới hạn độ dài bản tin và loại bỏ dữ liệu sai định dạng. Thông tin chẩn đoán sử dụng kênh riêng để không làm hỏng luồng giao thức.

| Bản tin | Hướng | Mục đích |
| --- | --- | --- |
| `hello`, `heartbeat` | Hai chiều | Nhận biết phiên hoạt động và tình trạng kết nối |
| `plate_result` | PC → YoloUNO | Chuyển kết quả biển số, độ tin cậy và frame_id |
| `command` | PC → YoloUNO | Yêu cầu mở/đóng cổng, mã lệnh và thời hạn |
| `command_result` | YoloUNO → PC | Phản hồi xử lý lệnh |

UART không truyền JPEG và không truyền trạng thái ô; PC nhận trạng thái ô từ `X-Occupancy` (mục 5.3). Khi kết nối phục hồi, hai bên trao đổi trạng thái hiện tại; lệnh đã hết hạn không được phát lại.

### 5.5. MQTT: PC ↔ CoreIOT

Gateway gửi telemetry lên CoreIOT và nhận RPC điều khiển. Thông số broker, thông tin xác thực, topic và định dạng RPC được cấu hình theo môi trường CoreIOT sử dụng.

Telemetry gồm trạng thái P1–P3, số ô trống/có xe/chưa xác định, tỷ lệ lấp đầy, chất lượng và tuổi dữ liệu, biển số gần nhất, trạng thái điều khiển cổng và tình trạng kết nối. Phản hồi RPC được liên kết với kết quả thực thi từ YoloUNO; lỗi UART hoặc timeout được trả về giao diện điều khiển.

## 6. Xử lý AI và quản lý dữ liệu

### 6.1. TinyML tại Sensor Node

Pipeline gồm thu thập ảnh mô hình thực, gán nhãn ROI trống/có xe, huấn luyện bộ phân loại nhỏ, lượng tử hóa và triển khai suy luận trên ESP32-S3. Tập kiểm thử được tách theo phiên chụp để đánh giá trên dữ liệu khác với tập huấn luyện.

Ba ROI cố định được hiệu chuẩn theo vị trí camera. Quá trình đánh giá bao gồm thay đổi ánh sáng, bóng đổ, vị trí xe và các ô ở rìa ảnh. Cần đo độ chính xác từng ô, tỷ lệ nhận nhầm ô có xe thành ô trống, thời gian suy luận và mức sử dụng bộ nhớ. Ngưỡng độ tin cậy được lựa chọn từ kết quả thử nghiệm.

### 6.2. AI nhận diện biển số trên PC

PC sử dụng lại thành phần đọc biển số của dự án mã nguồn mở [AI-Traffic-Analysis](https://github.com/tungedng2710/AI-Traffic-Analysis): YOLOv8n phát hiện biển số và PaddleOCR nhận dạng ký tự. Dịch vụ `scripts/parking_services.py` chạy thành tiến trình riêng trên PC, chỉ lắng nghe tại `127.0.0.1`; Gateway gọi `POST /api/plates`. Cách tách này giúp lỗi AI không làm dừng Gateway. Bộ phát hiện xe, tracking và web app của dự án nguồn không được sử dụng vì vị trí xe đã được giới hạn bởi ROI.

Chuỗi xử lý mỗi khung hình: nhận JPEG UXGA 1600×1200 → cắt ba ROI, mỗi ROI chứa trọn biển của ô kể cả khi xe đỗ sát mép ảnh; bỏ qua OCR ở ô `FREE` trong khung hình đó → gửi từng ROI còn lại dạng PNG đến dịch vụ → phát hiện và cắt vùng biển số → OCR → đánh giá độ tin cậy. Dịch vụ đưa ảnh về kích thước đầu vào 640 px cho bộ phát hiện nhưng OCR chạy trên vùng biển cắt từ ảnh gửi đến, nên cắt ROI giữ được độ phân giải của biển số; gửi PNG tránh nén JPEG lần hai. Gateway có tùy chọn `ROI_SCALE` phóng ROI trước khi gửi, mặc định 1; chỉ cần đặt 2 cho biển hai dòng nhỏ, vì PaddleOCR coi hai hộp chữ lệch nhau dưới 10 px là cùng dòng. Khi một ROI có nhiều vùng biển số, hệ thống chọn vùng có độ tin cậy phát hiện cao nhất.

| Phản hồi của dịch vụ | Trạng thái | Xử lý |
| --- | --- | --- |
| `plate_count = 0` | `NO_PLATE` | Lưu trạng thái, không cập nhật biển số gần nhất |
| Có vùng biển số, `ocr_text` rỗng, `is_legit = false` hoặc sai định dạng biển Việt Nam | `UNREADABLE` | Lưu ảnh và độ tin cậy để đánh giá |
| Có `ocr_text`, `is_legit = true` và đúng định dạng biển Việt Nam | `READ` | Lưu kết quả, cập nhật Web UI/CoreIOT và gửi `plate_result` kèm ô (P1–P3) đến YoloUNO |

Định dạng biển Việt Nam do Gateway kiểm tra, vì `is_legit` của dự án nguồn chấp nhận cả chuỗi thừa ký tự như `g15A626.07`. Sau khi bỏ `-`, `.` và khoảng trắng, chuỗi phải gồm 2 chữ số mã tỉnh, sê-ri 1–2 chữ cái hoặc một chữ cái kèm một chữ số, rồi 4–5 chữ số. Ví dụ hợp lệ: `51F-123.45`, `51F-1234`, `29-B1 123.45`.

Kết quả gồm chuỗi biển số, độ tin cậy, trạng thái nhận dạng, mã khung hình và ô của ROI tương ứng. Biển số được gắn với ô theo ROI; `frame_id` chỉ đối chiếu ảnh với trạng thái ô của cùng lần chụp. Kết quả biển số không làm thay đổi trạng thái ô, vốn do TinyML xác định. Giao diện hiển thị tuổi kết quả; OCR của ảnh cũ không ghi đè kết quả mới hơn của cùng ô. Gateway còn xác định màu nền biển (trắng, xanh, vàng, đỏ) từ vùng biển số mà dịch vụ trả về, lưu cùng kết quả và gửi lên CoreIOT với khóa `last_plate_color`; dải vàng và đỏ chưa có mẫu ảnh thật để hiệu chỉnh.

Xe mô hình dùng biển một dòng theo định dạng Việt Nam, ví dụ `49A-16289`, gồm 20 biển nền trắng và 20 biển nền xanh; mỗi biển cao khoảng 110 px trong ảnh UXGA. Trên 320 ảnh OV2640 của `parking_dataset` (`pc_iot_gateway/ai_service/README.md`), Gateway đọc đúng 479/480 ô có xe và không báo biển ở ô trống nào trong 480 ô trống; ca sai còn lại là nhãn dữ liệu ghi nhầm, OCR đọc đúng biển trong ảnh. Kết quả đúng như nhau ở P1, P2, P3 và với cả hai màu nền. Một khung ba ROI xử lý trên CPU mất trung vị khoảng 1 giây, p95 1,6 giây, nằm trong chu kỳ 5 giây. Vì vậy không huấn luyện lại bộ phát hiện hay OCR; khi đổi vị trí camera, ánh sáng hoặc biển, đo lại bằng cùng bộ script.

Dịch vụ được cấu hình bằng các biến môi trường `PLATE_DEVICE`, `PLATE_IMG_SIZE`, `PLATE_CONF_THRESHOLD` và `PLATE_OCR_THRESHOLD`; ngưỡng cuối cùng được chọn từ kết quả đo trên tập validation. Model PaddleOCR được tải trước và trỏ bằng `PADDLEOCR_DET_MODEL_DIR`, `PADDLEOCR_REC_MODEL_DIR` để dịch vụ chạy không cần Internet. Khi dịch vụ lỗi hoặc quá thời gian chờ, Gateway đánh dấu khung hình chưa có kết quả OCR; luồng trạng thái và điều khiển không bị ảnh hưởng. Dự án nguồn không có giấy phép công khai nên báo cáo ghi rõ nguồn, commit sử dụng và không đăng lại weights.

### 6.3. Database và giao diện

Database trên PC lưu các nhóm dữ liệu:

- Khung hình: mã, thời điểm nhận, tuổi ảnh và vị trí lưu ảnh.
- Trạng thái ô: P1–P3 (E/F từ `X-Occupancy`, hoặc cả ba `UNKNOWN` khi thiếu header), chất lượng dữ liệu và mã khung hình.
- Nhận diện biển số: kết quả OCR, độ tin cậy và liên kết ảnh.
- Điều khiển: mã lệnh, nguồn lệnh, thời điểm và kết quả xử lý.

Thời hạn lưu ảnh được cấu hình để giới hạn dung lượng. Thông tin xác thực mạng và CoreIOT được quản lý trong cấu hình riêng.

| Giao diện | Nội dung chính |
| --- | --- |
| Webserver YoloUNO | Ba ô đỗ, số ô trống, ô đề xuất, tình trạng kết nối, biển số gần nhất và nút mở/đóng cổng; tài nguyên giao diện phục vụ trực tiếp từ bo |
| Web UI PC | Ảnh gần nhất, trạng thái ô, OCR, lịch sử, tình trạng các kết nối và điều khiển cổng qua UART |
| Dashboard CoreIOT | Telemetry, trạng thái thiết bị, điều khiển qua RPC và cảnh báo vượt ngưỡng |

## 7. CoreIOT và cảnh báo

### 7.1. Dashboard và điều khiển từ xa

CoreIOT sử dụng template dashboard để thể hiện ba ô P1–P3, số chỗ trống, tỷ lệ lấp đầy, biển số gần nhất và trạng thái cổng. Nút mở/đóng gửi RPC đến Gateway. Dashboard thể hiện trạng thái đang chờ, thành công hoặc lỗi dựa trên phản hồi của chuỗi PC–YoloUNO.

### 7.2. Notification vượt ngưỡng

Tỷ lệ lấp đầy được tính bằng `100 × số ô OCCUPIED / 3`. Một quan sát được dùng để xét cảnh báo khi cả ba ô đều có trạng thái xác định và dữ liệu còn hạn. Quan sát mới là khung hình mới có header `X-Occupancy` đến cùng ảnh qua HTTP; khung hình không có header được tính là `UNKNOWN` và đặt lại chuỗi xác nhận.

| Điều kiện | Hành động |
| --- | --- |
| Hai quan sát mới ở hai chu kỳ liên tiếp có tỷ lệ > 80% | Kích hoạt cảnh báo và gửi một notification |
| Cảnh báo đang hoạt động, bãi vẫn đầy | Duy trì cảnh báo, không gửi lặp theo mỗi telemetry |
| Hai quan sát mới ở hai chu kỳ liên tiếp có tỷ lệ < 70% | Xóa trạng thái cảnh báo, sẵn sàng cho lần vượt ngưỡng tiếp theo |
| Dữ liệu thiếu, quá hạn hoặc có ô UNKNOWN | Hủy chuỗi xác nhận đang đếm; giữ trạng thái cảnh báo hiện có và đánh dấu chất lượng dữ liệu không hợp lệ |

Với ba ô, 3/3 ô có xe tương ứng 100%; tối đa 2/3 ô có xe tương ứng không quá 66,7%. Hai quan sát liên tiếp cách nhau khoảng 5 giây. Gói gửi lại, heartbeat và dữ liệu lịch sử không được tính là quan sát mới. Bỏ lỡ một chu kỳ làm khởi động lại chuỗi xác nhận.

CoreIOT cấu hình điều kiện alarm và kênh notification thực đến người nhận thử nghiệm. Nội dung thông báo gồm tên bãi, số ô có xe/trống, tỷ lệ lấp đầy và thời điểm. Kênh gửi được chọn theo tính năng và quyền của môi trường triển khai; nghiệm thu yêu cầu nhận được notification, không chỉ có thay đổi màu trên dashboard.

### 7.3. Đối chiếu yêu cầu công nghệ

| Mã | Chức năng thực hiện | Minh chứng | Điểm |
| --- | --- | --- | ---: |
| T04 | TinyML trên ESP32-S3 Sensor Node | Phân loại ba ROI trực tiếp trên bo | 1,0 |
| T06 | ESP-NOW giữa Sensor và YoloUNO | Snapshot định kỳ và APP_ACK | 1,5 |
| T07 | Webserver trên thiết bị | Giám sát và điều khiển local trên YoloUNO | 1,0 |
| T08 | IoT Gateway trên PC | Tổng hợp dữ liệu, gửi CoreIOT và phân phối lệnh xuống bo | 1,0 |
| T09 | AI trên Gateway | Nhận diện biển số và gửi kết quả lên server | 1,0 |
| T10 | Giao diện Gateway | Web UI giám sát và điều khiển trên PC | 1,0 |
| T11 | Template ứng dụng CoreIOT | Dashboard và điều khiển từ xa | 1,0 |
| T13 | Notification vượt ngưỡng | Thông báo thực đến người nhận khi bãi đầy | 0,5 |
| **Tổng** | | | **8,0** |

## 8. Phân công thực hiện cho nhóm ba thành viên

### 8.1. Phân công tổng thể

| Thành viên | Module phụ trách chính | Phối hợp |
| --- | --- | --- |
| Thành viên 1 | OV2640 + ESP32-S3 Sensor Node, TinyML | Với TV2 kiểm thử ESP-NOW/ACK; với TV3 kiểm thử gửi ảnh và cung cấp tập ảnh OCR |
| Thành viên 2 | ESP32-S3 YoloUNO, ngoại vi và mô hình cơ khí | Với TV1 hiệu chuẩn camera/ô đỗ; với TV3 kiểm thử UART, RPC và dashboard |
| Thành viên 3 | PC IoT Gateway và CoreIOT | Với TV1 tích hợp HTTP/AI; với TV2 tích hợp UART và toàn bộ đường điều khiển |

Mỗi thành viên phát triển mã nguồn, cấu hình và tài liệu chạy cho module phụ trách. Thành viên 3 quản lý hai module phần mềm liên quan trực tiếp; thành viên 1 hỗ trợ dữ liệu/đánh giá OCR, thành viên 2 hỗ trợ bố trí widget và kiểm thử điều khiển trên CoreIOT. Cả nhóm thống nhất giao thức và chịu trách nhiệm kiểm thử liên module.

### 8.2. Module OV2640 + ESP32-S3 Sensor Node — Thành viên 1

**Công việc:**

1. Xác định pinout, nguồn, clock camera và bộ nhớ; xây dựng chức năng chụp JPEG ổn định.
2. Thiết lập lịch chụp cố định 5 giây, cấp frame_id và quản lý bộ đệm ảnh.
3. Hiệu chuẩn ba ROI, thu thập/gán nhãn dữ liệu, huấn luyện và triển khai TinyML.
4. Xây dựng snapshot P1–P3, gửi ESP-NOW, nhận APP_ACK và xử lý timeout/gửi lại.
5. Xây dựng HTTP client POST JPEG trực tiếp đến PC; giới hạn hàng đợi và xử lý PC offline.
6. Đo thời gian xử lý, bộ nhớ và chất lượng phân loại; kiểm tra Wi-Fi/ESP-NOW cùng hoạt động.
7. Cung cấp ảnh thực cho TV3, hỗ trợ đánh giá khả năng đọc biển số ở ba vị trí.

**Sản phẩm bàn giao:** firmware Sensor, cấu hình camera/ROI, dữ liệu và mô hình TinyML, hướng dẫn nạp/chạy, sơ đồ đấu nối camera và kết quả kiểm thử module.

### 8.3. Module YoloUNO và mô hình — Thành viên 2

**Công việc:**

1. Thiết kế mô hình hai lớp, bảng GPIO và hệ thống nguồn; lắp servo, ba LED và OLED.
2. Xây dựng bộ nhận ESP-NOW, kiểm tra snapshot, chống trùng và trả APP_ACK.
3. Quản lý trạng thái P1–P3, tuổi dữ liệu, timeout và lựa chọn ô đề xuất.
4. Lập trình LED, giao diện OLED và điều khiển PWM servo; hiệu chuẩn hành trình barrier.
5. Xây dựng webserver trên bo để giám sát và mở/đóng cổng độc lập với PC.
6. Xây dựng UART hai chiều với PC (JSON theo dòng): nhận biển số/lệnh và trả `command_result`; không chuyển trạng thái ô lên PC.
7. Kiểm tra nguồn khi servo hoạt động, xử lý khởi động và vận hành khi PC/Sensor mất kết nối.
8. Hỗ trợ TV3 kiểm tra widget CoreIOT và đối chiếu thao tác từ xa với hành vi ngoại vi.

**Sản phẩm bàn giao:** mô hình lắp ráp, sơ đồ đấu nối/GPIO/nguồn, firmware YoloUNO, web local, hướng dẫn hiệu chuẩn servo và kết quả kiểm thử ngoại vi/giao tiếp.

### 8.4. Module PC IoT Gateway — Thành viên 3

**Công việc:**

1. Xây dựng HTTP server nhận JPEG, kiểm tra metadata, chống trùng và quản lý lưu ảnh.
2. Xây dựng kết nối UART tới YoloUNO (cổng COM), nhận `command_result`, theo dõi kết nối và gửi lệnh có mã/thời hạn; nhận trạng thái ô từ header `X-Occupancy` của HTTP.
3. Lưu ảnh và trạng thái ô (từ `X-Occupancy`) theo frame_id, xử lý khung hình trùng và dữ liệu thiếu/quá hạn.
4. Triển khai pipeline phát hiện biển số/OCR, trả kết quả về YoloUNO; đánh giá cùng TV1.
5. Thiết kế database và truy vấn lịch sử ảnh, trạng thái, nhận dạng và điều khiển.
6. Xây dựng Web UI giám sát, tra cứu và điều khiển cổng.
7. Xây dựng MQTT connector, chuyển telemetry/RPC và phản hồi kết quả lệnh.
8. Kiểm tra reconnect, giới hạn tài nguyên và khả năng hoạt động khi cloud mất kết nối.

**Sản phẩm bàn giao:** ứng dụng Gateway, cấu hình môi trường chạy, database, Web UI, pipeline OCR, tài liệu API/UART và kết quả kiểm thử.

### 8.5. Module CoreIOT — Thành viên 3, phối hợp Thành viên 2

**Công việc:**

1. Thiết lập thiết bị, thông tin kết nối và bộ khóa telemetry thống nhất với Gateway.
2. Phát triển template dashboard với ba ô, số chỗ trống, biển số, trạng thái cổng và kết nối.
3. Cấu hình RPC mở/đóng và hiển thị phản hồi thực thi từ YoloUNO.
4. Cấu hình điều kiện cảnh báo, xác nhận hai quan sát liên tiếp và cơ chế xóa cảnh báo.
5. Thiết lập kênh notification, người nhận và nội dung thông báo.
6. Kiểm thử vượt ngưỡng, chống gửi lặp, mất dữ liệu và phục hồi cảnh báo cùng TV2.

**Sản phẩm bàn giao:** cấu hình dashboard, telemetry/RPC, alarm/notification, hướng dẫn thiết lập và minh chứng điều khiển/thông báo thực.

## 9. Tiến độ và phối hợp tích hợp

Kế hoạch dự kiến gồm sáu tuần tính từ khi bắt đầu thực hiện. Nhóm bố trí công việc song song sau khi thống nhất giao diện; mỗi mốc phải có sản phẩm chạy được để kiểm tra chéo.

| Giai đoạn | Thành viên 1 | Thành viên 2 | Thành viên 3 | Điều kiện hoàn thành |
| --- | --- | --- | --- | --- |
| Tuần 1: Thiết kế chi tiết | Kiểm tra camera, ảnh thử và vùng ROI | Sơ đồ nguồn/GPIO, thử ngoại vi, thiết kế cơ khí | Khung Gateway, schema dữ liệu, kiểm tra quyền/kênh CoreIOT | Thống nhất frame_id, snapshot/ACK, HTTP, UART và telemetry/RPC; xác nhận camera và nguồn khả dụng |
| Tuần 2: Module cơ bản | Chụp định kỳ, thu thập dữ liệu, gửi ESP-NOW/HTTP | Nhận snapshot, ACK, LED/OLED, servo và khung web | HTTP receiver, UART parser, database; dữ liệu giả lập | JPEG đến PC; snapshot đến YoloUNO; từng ngoại vi hoạt động |
| Tuần 3: Xử lý và giao diện | Huấn luyện, triển khai TinyML, đo RAM/thời gian | Hoàn thiện web local, timeout, lệnh/phản hồi UART; lắp mô hình | OCR, ghép frame_id, Web UI và lịch sử | Từ ảnh thực đến trạng thái, hiển thị và OCR trên PC |
| Tuần 4: Cloud và điều khiển | Tối ưu góc chụp, hỗ trợ bộ ảnh OCR | Tích hợp điều khiển từ PC/cloud, hỗ trợ dashboard | MQTT, template dashboard, RPC, notification | Ba giao diện điều khiển được cổng; nhận notification thực |
| Tuần 5: Kiểm thử hệ thống | Đánh giá TinyML, lỗi camera/HTTP/ACK | Kiểm thử nguồn, ngoại vi, local và mất kết nối | Kiểm thử dữ liệu, OCR, UART/MQTT và cảnh báo | Hoàn thành các kịch bản nghiệm thu; sửa lỗi liên module |
| Tuần 6: Hoàn thiện | Tài liệu Sensor/AI và minh chứng T04/T06 | Tài liệu phần cứng/YoloUNO, minh chứng T07 | Tài liệu Gateway/CoreIOT, minh chứng T08–T11/T13 | Bộ mã nguồn, cấu hình, báo cáo, video và kịch bản demo thống nhất |

Trước mỗi lần tích hợp, người phụ trách module cung cấp cấu hình chạy, mẫu bản tin và cách kiểm tra đầu vào/đầu ra. Khi điều chỉnh giao diện giao tiếp, các thành viên liên quan cập nhật đồng bộ hai đầu và kiểm thử lại luồng bị ảnh hưởng.

Các điểm tích hợp trọng tâm:

- **TV1–TV2:** trạng thái đúng ô, ACK đúng mã, gói trùng và dữ liệu quá hạn.
- **TV1–TV3:** ảnh JPEG đầy đủ, metadata thống nhất, timeout HTTP và chất lượng OCR.
- **TV2–TV3:** UART hai chiều, kết quả lệnh, trạng thái local và remote nhất quán.
- **Cả nhóm:** chuỗi ảnh → TinyML → hiển thị → Gateway → CoreIOT, và chuỗi RPC → servo → phản hồi.

## 10. Kiểm thử và nghiệm thu

| Nhóm kiểm thử | Kịch bản và tiêu chí | Phụ trách |
| --- | --- | --- |
| Camera và chu kỳ | Chụp theo mốc 5 giây, không chụp dồn; lỗi camera không tạo quan sát giả | TV1 |
| TinyML | Thử từng ô và các tổ hợp trống/có xe; báo cáo độ chính xác, nhầm FREE, độ trễ và bộ nhớ trên tập kiểm thử riêng | TV1, TV2 |
| ESP-NOW/ACK | Truyền đủ P1–P3, ACK khớp; mất ACK được xử lý; gói trùng/cũ không đổi kết quả mới | TV1, TV2 |
| HTTP và trạng thái ô | JPEG kèm `X-Occupancy` gửi thẳng PC; trạng thái ô gắn đúng frame_id; thiếu header thì cả ba ô `UNKNOWN`, không ghép nhầm khung hình | TV1, TV3 |
| Ngoại vi và local | LED/OLED/web nhất quán; servo đúng hành trình; web local hoạt động khi PC tắt | TV2 |
| UART và điều khiển | Ba nguồn giao diện mở/đóng được cổng; có phản hồi; lệnh trùng/hết hạn không thực thi lại | TV2, TV3 |
| OCR | Đánh giá biển số nhìn rõ ở P1/P2/P3; báo cáo tỷ lệ đọc đúng và không đọc được; kết quả cũ không ghi đè mới | TV3, TV1 |
| Mất kết nối | Quá hạn 30 giây chuyển UNKNOWN; PC/cloud offline không làm dừng local; phục hồi không phát lệnh cũ | Cả nhóm |
| CoreIOT | Telemetry, dashboard và RPC khớp trạng thái thực; dữ liệu quá hạn được nhận biết | TV3, TV2 |
| Notification | Hai mẫu liên tiếp 3/3 kích hoạt một thông báo; duy trì đầy không spam; hai mẫu ≤ 2/3 xóa cảnh báo; mẫu trùng/UNKNOWN không đếm | TV3, TV2 |
| Nguồn và chạy đồng thời | Servo vận hành cùng Wi-Fi, TinyML, web và OLED không gây reset; hàng đợi và bộ nhớ có giới hạn | Cả nhóm |

Độ trễ cập nhật được đo từ lúc chụp đến từng giao diện; cần phân biệt với thời gian chờ đến lần chụp tiếp theo, tối đa gần 5 giây khi lịch chụp giữ đúng mốc. Chất lượng TinyML và OCR được báo cáo bằng kết quả đo trên mô hình thực.

Bộ sản phẩm nghiệm thu gồm mô hình hoạt động, mã nguồn từng module, mô hình AI và cấu hình, sơ đồ phần cứng, hướng dẫn cài đặt/vận hành, cấu hình CoreIOT, kết quả kiểm thử, báo cáo và minh chứng các chức năng công nghệ.
