# Kiểm thử trực tiếp hệ thống Smart Parking

Ngày 30/11/2026, múi giờ UTC+7. Quan sát trực tiếp từ 22:36:25 đến 22:37:34; các lệnh CLOSE đo sau giai đoạn quan sát, xem timestamp trong commands_close.json. Gateway/AI và hai bo tiếp tục vận hành trong suốt lượt kiểm thử.

- Gateway: 14 khung 1210–1223, node 1, boot 3557317260.
- COM9: 14 capture 1211–1224 và ACK tương ứng; 13 khoảng liên tiếp. Phần log lúc mở cổng có tiền tố cũ bị cắt; chỉ phân tích bản tin đầy đủ đúng cấu trúc.
- Cảnh: 1210–1217 FFF, 1218–1223 FFE. Nhãn thật được đối chiếu thủ công trên 14 JPEG, không lấy dự đoán làm nhãn.
- Biển: P1 28A-25194, P2 74A-10395, P3 22A-19376 khi có xe; cả ba nền xanh.
- Ba lệnh CLOSE được gửi khi gate=CLOSED để kiểm tra phản hồi ALREADY, không đo hành trình servo. Không gửi OPEN khi điều kiện FFF không còn.
- HTTPS kiểm tra chứng chỉ bằng gateway.crt; client đo lệnh dùng HTTPX với kết nối tái sử dụng, trust_env=False.

## Tệp dữ liệu

`serial_COM9.log`, `status_samples.jsonl`, `history.json`, `frames/`: dữ liệu quan sát gốc.

`ground_truth.json`: nhãn đối chiếu thủ công từng khung.

`analysis_results.json`: kết quả chốt sau đối chiếu ảnh và log, dùng trong báo cáo.

`results.json`: tổng hợp đợt thu bằng script; các trường OCR theo snapshot chỉ gồm những khung có metadata OCR đồng thời ở cả ba ô. Phân tích đầy đủ các khung dùng bảng plates trong history.json như analysis_results.json.

`commands_close.json`, `commands.csv`: ba lần gửi CLOSE và kết quả thật từ YoloUNO.

`evidence_excerpt.log`: các dòng AI/lệnh trích từ log Gateway cho đúng khung/mã lệnh.

`observations.csv`: bảng trạng thái và thời gian AI theo từng khung.

## Công cụ thu lại

Từ thư mục gốc, dùng Python của Gateway chạy `tools/check_live_parking.py --seconds 65`. Chỉ thêm `--gate-checks` khi đã bố trí cảnh FFF ổn định và cổng đang CLOSED. Cần đối chiếu lại ảnh thật nếu cảnh thay đổi. Kết quả trên không phải phép thử đủ tám tổ hợp, không đo độ trễ CoreIOT hoặc hành trình servo.
