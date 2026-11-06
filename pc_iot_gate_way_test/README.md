# PC IoT Gateway test

Gateway Python thu ảnh JPEG HTTPS từ ESP32-S3 mỗi 10 giây, hiển thị ảnh mới nhất trên localhost và lưu ảnh có nhãn cho TinyML. Không cần cài package Python.

## Điền cấu hình

1. Xem IPv4 của PC trên Wi-Fi bằng `ipconfig`. ESP và PC phải cùng mạng Wi-Fi 2.4 GHz (hoặc router cho phép hai thiết bị nói chuyện với nhau).
2. Nếu vừa clone dự án, copy `settings.example.py` thành `settings.py`. Sửa `PC_LAN_IP` thành IPv4 PC, `PORT` nếu cần, `DEVICE_TOKEN` thành chuỗi bí mật tự chọn. File này được Git bỏ qua. `HOST = "0.0.0.0"` cho phép ESP kết nối vào PC; giao diện chỉ cho phép truy cập từ localhost.
3. Chạy `python generate_cert.py --ip <IPv4_PC>`. Lệnh tạo `certs/gateway.crt`, `certs/gateway.key` và copy cert public sang `../sensor_camera_firmware/main/gateway_cert.pem`. Giữ file key riêng trên PC. Nếu đổi IPv4, chạy lại lệnh và build/flash lại ESP.
4. Sửa `../sensor_camera_firmware/main/app_config.h`: SSID và password Wi-Fi; `GATEWAY_BASE_URL = "https://<IPv4_PC>:8443"`; `GATEWAY_DEVICE_TOKEN` giống bước 2. Build và flash firmware.
5. Chạy `python server.py`. Mở `https://localhost:8443/` trên trình duyệt PC. Chứng chỉ self-signed nên trình duyệt sẽ hiện cảnh báo lần đầu; cho phép truy cập trang local do chính bạn vừa tạo. Cho phép Python nhận kết nối cổng 8443 trong Windows Firewall nếu được hỏi.

## Sử dụng

- ESP chủ động POST JPEG đến `/api/frames` mỗi 10 giây. Gateway chỉ lưu `data/latest.jpg` cho ảnh định kỳ, tránh đầy ổ đĩa.
- Nhấn **Chụp ảnh ngay**: ESP poll lệnh khoảng mỗi 2 giây, chụp và gửi ảnh mới. Ảnh hiện trên trang.
- Điền số thứ tự mẫu và P1/P2/P3: `E` = trống, `F` = có xe. Nhấn **Chụp và lưu mẫu có nhãn**. Lệnh này chụp ảnh mới; gateway lưu ảnh vào `data/samples/`, và metadata vào `data/samples/labels.jsonl`. Không gán nhãn cho ảnh cũ.
- Mỗi dòng JSONL gồm `sample_number`, `slots`, `file`, `frame_id`, `device_id`, kích thước, số byte và thời điểm nhận UTC. Số mẫu trùng bị từ chối. Để train/kiểm thử, nên lấy nhiều ảnh mỗi tổ hợp E/F, thay đổi ánh sáng/vị trí xe và tách tập theo buổi chụp thay vì chia ngẫu nhiên các ảnh gần nhau.

Chu kỳ 10 giây là mốc chụp khi mạng và camera đủ nhanh; ảnh thất bại không được gửi dồn để bù. Lệnh chụp thủ công có thể tạo thêm ảnh giữa hai mốc. Mẫu chỉ được lưu khi POST mang đúng command ID và JPEG hợp lệ. Gateway test chỉ lưu ảnh/nhãn; chưa suy luận TinyML hay OCR.
