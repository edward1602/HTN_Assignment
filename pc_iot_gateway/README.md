# PC IoT Gateway – Thành viên 3

Module PC của hệ thống bãi đỗ xe (T08, T09, T10 trong tài liệu thiết kế §7.3 và §8.4).

| Thư mục | Nội dung |
| --- | --- |
| [`gateway/`](gateway/README.md) | Gateway: nhận ảnh HTTP, UART với YoloUNO, ghép theo `frame_id`, SQLite, Web UI, MQTT tới CoreIOT, cảnh báo bãi đầy |
| [`ai_service/`](ai_service/README.md) | Dịch vụ đọc biển số (YOLOv8n + PaddleOCR từ AI-Traffic-Analysis), chạy riêng tại `127.0.0.1:8080` |

Hai thư mục phải nằm cạnh nhau: `ai_service/bench_plates.py` dùng `..\gateway\.venv`.

Mã nguồn và weights của AI-Traffic-Analysis không được đưa lên repo; cách clone và commit dùng nằm trong `ai_service/README.md`.
