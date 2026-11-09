# Công cụ thu mẫu ảnh trên PC

`pc_sample_collector` là **công cụ thu mẫu trên PC** cho mô hình bãi đỗ xe. Nó nhận JPEG từ ESP32-S3 qua HTTPS mỗi 5 giây, hiển thị ảnh tại localhost, cho phép chụp/lưu mẫu có nhãn, và cắt ba ROI P1/P2/P3. Ảnh và nhãn được lưu trong [parking_dataset](../parking_dataset/README.md), ngang hàng với thư mục này. Công cụ này **chưa chạy TinyML, YOLO hay OCR** và không phải IoT gateway vận hành thực tế.

## Vai trò và đầu ra

- Ảnh định kỳ chỉ cập nhật bản xem trước. Chỉ thao tác **Chụp mới và lưu mẫu** hoặc **Lưu ảnh đang Pause làm mẫu** mới tạo mẫu có nhãn.
- Mỗi mẫu tạo một ảnh toàn cảnh gốc cho PC, ba ảnh ROI cho TinyML và một dòng metadata trong `../parking_dataset/data/samples/labels.jsonl`.
- `sample_plan.json` chứa lịch 320 mẫu để tự điền S1/S2, E/F, xe A/B/C và biển số khi chọn số mẫu. `plates.json` là danh sách biển cho các ô chọn.
- Dashboard hiển thị E/F do ESP32-S3 suy luận từ header `X-Occupancy` của đúng ảnh đang xem. Pause giữ nguyên cả ảnh và kết quả; kết quả này được lưu trong metadata `occupancy` của mẫu mới, còn nhãn `slots` vẫn do người dùng xác nhận trước khi lưu. Collector cũng lưu `boot_id`, tuổi ảnh khi bắt đầu upload và chu kỳ chụp từ các header `X-Boot-Id`, `X-Image-Age-Ms`, `X-Capture-Period-Ms`.

## Điền cấu hình

**Yêu cầu:** Python 3, `pip`, OpenSSL (có thể dùng bản đi kèm Git for Windows), PC và ESP32-S3 kết nối cùng mạng LAN. Các lệnh bên dưới chạy trong PowerShell hoặc CMD, bắt đầu từ thư mục gốc `IoT_Assignment`:

```text
cd pc_sample_collector
python -m pip install -r requirements.txt
```

1. Xem IPv4 của PC trên Wi-Fi bằng `ipconfig`. ESP và PC phải cùng mạng Wi-Fi 2.4 GHz (hoặc router cho phép hai thiết bị nói chuyện với nhau).
2. Nếu vừa clone dự án, copy `settings.example.py` thành `settings.py`. Sửa `PC_LAN_IP` thành IPv4 PC, `PORT` nếu cần, `DEVICE_TOKEN` thành chuỗi bí mật tự chọn. File này được Git bỏ qua. `HOST = "0.0.0.0"` cho phép ESP kết nối vào PC; giao diện chỉ cho phép truy cập từ localhost.
3. Chạy `python generate_cert.py` (lấy IP từ `settings.py`), hoặc `python generate_cert.py --ip <IPv4_PC>` nếu muốn chỉ định IP trực tiếp. Lệnh tạo `certs/gateway.crt`, `certs/gateway.key` và copy cert public sang `../sensor_camera_firmware/main/gateway_cert.pem`. Giữ file key riêng trên PC. Nếu đổi IPv4, sửa cả `PC_LAN_IP`, tạo lại chứng chỉ, sửa URL trong firmware rồi build/flash lại ESP.
4. Sửa `../sensor_camera_firmware/main/app_config.h`: SSID và password Wi-Fi; `GATEWAY_BASE_URL = "https://<IPv4_PC>:8443"`; `GATEWAY_DEVICE_TOKEN` giống bước 2. Build và flash firmware.
5. Chạy `python server.py` trong thư mục `pc_sample_collector` và giữ terminal này mở. Mở `https://localhost:8443/` trên trình duyệt **của PC** (thay cổng nếu đã sửa `PORT`). Chứng chỉ self-signed nên trình duyệt sẽ hiện cảnh báo lần đầu; cho phép truy cập trang local do chính bạn vừa tạo. Cho phép Python nhận kết nối cổng 8443 trong Windows Firewall nếu được hỏi.
6. Kiểm tra đường viền ROI P1/P2/P3 trên ảnh. Nếu camera/mô hình đổi vị trí, sửa `ROI_BY_SLOT` trong `settings.py` và khởi động lại công cụ trước khi lấy mẫu.

Sau khi server chạy và ESP đã kết nối Wi-Fi, ảnh mới sẽ hiện trên dashboard. Nếu trang mở được nhưng không có ảnh, xem Serial Monitor của ESP và kiểm tra `PC_LAN_IP`, URL `https://<IPv4_PC>:<PORT>`, token, chứng chỉ và firewall. ESP không phát Wi-Fi AP; PC truy cập giao diện qua `localhost`, còn ESP gửi ảnh vào địa chỉ LAN của PC.

## Sử dụng

- Dashboard đọc `sample_plan.json` (lịch 320 mẫu được lưu cùng code). Khi nhập số mẫu hoặc sau khi lưu xong và số mẫu tự tăng, web tự chọn buổi S1/S2, trạng thái E/F, biển số và hiển thị xe A/B/C cần đặt ở từng ô. Ví dụ mẫu 021 là `FEE`; mẫu 081 là `FFE`. Có thể điều chỉnh các lựa chọn trước khi chụp nếu cần.
- ESP chủ động POST JPEG đến `/api/frames` mỗi 5 giây. Công cụ chỉ lưu `../parking_dataset/data/latest.jpg` cho ảnh định kỳ, tránh đầy ổ đĩa.
- Nhấn **Chụp ảnh ngay**: ESP poll lệnh khoảng mỗi 2 giây, chụp và gửi ảnh mới. Ảnh hiện trên trang.
- Nhấn **Pause ảnh** để giữ nguyên ảnh và Frame ID đang xem, kể cả khi ESP tiếp tục gửi ảnh định kỳ. Nhấn **Tiếp tục** để hiện ảnh mới nhất. Khi đã Pause, chọn buổi `S1` hoặc `S2`, số thứ tự mẫu, trạng thái và biển P1/P2/P3 rồi nhấn **Lưu ảnh đang Pause làm mẫu**; nhãn gắn với đúng frame đã giữ. Số mẫu tăng sau khi lưu thành công và độc lập với Frame ID.
- Với mỗi ô, chọn `E` = trống hoặc `F` = có xe; chọn biển trong 20 biển trắng/20 biển xanh từ `plates.json`. Ô E tự đặt `NONE`; ô F có thể chọn `NONE` nếu chưa gắn biển. Nhấn **Chụp mới và lưu mẫu** để yêu cầu ESP chụp ảnh mới có nhãn. Hai ô cùng một frame không được dùng chung một biển.
- Một lần lưu tạo thư mục `../parking_dataset/data/samples/sample_000001/` (số mẫu 1): ba file ROI tên `P1-E-NONE.jpg`, `P2-F-49A-16289.jpg`... và ảnh JPEG gốc cho OCR trong `full/` với đủ ba nhãn, ví dụ `P1-E-NONE__P2-F-49A-16289__P3-F-80A-13724.jpg`. Dấu `__` ngăn cách ba ô. `../parking_dataset/data/samples/labels.jsonl` lưu liên kết và metadata. Tên thư mục chỉ phụ thuộc số mẫu; số trùng bị từ chối để không ghi đè.
- Ảnh định kỳ mới nhận nằm ở `../parking_dataset/data/latest.jpg` và chưa có nhãn thật cho đến khi người dùng chọn trạng thái/biển rồi lưu mẫu trên dashboard. Công cụ không tự đoán nhãn từ ảnh.
- Nhấn **Reset** để đưa ảnh mới nhất, ảnh đang Pause và toàn bộ mẫu của phiên hiện tại vào `../parking_dataset/data/archive/reset_*/`, đặt số mẫu về 1 và yêu cầu ESP đặt lại Frame ID. Khi ESP xác nhận, frame kế tiếp bắt đầu từ ID 1. Dữ liệu cũ không bị xóa vĩnh viễn.
- Mỗi dòng JSONL gồm `sample_number`, `session_id`, `slots` (P1/P2/P3: E/F, biển, màu), `full_file`, `roi_files`, `boot_id`, `frame_id`, `device_id`, `image_age_ms`, `capture_period_ms`, kích thước, số byte và thời điểm nhận UTC. Frame ID chỉ là metadata, không dùng đặt tên thư mục.

Lịch xếp xe và biển số mà dashboard sử dụng nằm trong `sample_plan.json`. Cấu trúc bộ ảnh và cách dùng cho TinyML/YOLO/OCR được mô tả trong [README bộ dữ liệu](../parking_dataset/README.md).

Chu kỳ 5 giây là mốc chụp khi mạng và camera đủ nhanh; ảnh thất bại không được gửi dồn để bù. Lệnh chụp thủ công có thể tạo thêm ảnh giữa hai mốc. Mẫu chỉ được lưu khi POST mang đúng command ID và JPEG hợp lệ. Việc huấn luyện và suy luận TinyML/YOLO/OCR thực hiện ở các module riêng.
