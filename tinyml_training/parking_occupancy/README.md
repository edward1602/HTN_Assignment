# Train mô hình E/F cho bãi đỗ

Thư mục này chứa mã huấn luyện bộ phân loại **E = FREE (trống), F = OCCUPIED (có xe)** cho ba vùng P1/P2/P3. Đây là mô hình đường viền + hồi quy logistic tuyến tính, chạy trực tiếp trong firmware ESP32-S3. Nó không đọc biển số và không tạo file CNN/TFLite.

## Dữ liệu đầu vào

Mặc định script đọc [bộ dữ liệu](../../parking_dataset/README.md) tại `parking_dataset/data/samples/`: `labels.jsonl` và các thư mục `sample_000001` đến `sample_000320`. Mỗi mẫu cần ảnh JPEG toàn cảnh UXGA 1600×1200 trong `full/`, ba file ROI P1/P2/P3 và nhãn E/F nhất quán trong JSONL. Script kiểm tra sự tồn tại và tên các file ROI, nhưng **trích đặc trưng từ ảnh toàn cảnh**, theo cùng phép giải mã 1/8 và tọa độ ROI của firmware. Nếu thiếu mẫu, nhãn hoặc kích thước ảnh sai, script sẽ dừng báo lỗi.

## Chạy trên Windows

Cần Python 3 và `pip`. Mở CMD hoặc PowerShell tại **thư mục gốc `IoT_Assignment`**, rồi chạy từng dòng sau; không cần `cd` vào `tinyml_training` hay kích hoạt môi trường ảo:

```text
python -m venv .venv-tinyml
.\.venv-tinyml\Scripts\python.exe -m pip install -r tinyml_training\parking_occupancy\requirements.txt
.\.venv-tinyml\Scripts\python.exe tinyml_training\parking_occupancy\train.py
```

Chỉ cần tạo môi trường ảo và cài thư viện lần đầu. Những lần train tiếp theo chạy lại dòng cuối. Các thư viện cần thiết được ghi trong `requirements.txt` (NumPy, Pillow, scikit-learn); **không cần TensorFlow**. Lệnh `python ...\train.py --help` cho biết các tùy chọn `--dataset-root`, `--output-dir`, `--header` nếu cần đổi đường dẫn mặc định.

Script dùng 128 ảnh S1 để train (384 ROI), 32 ảnh S1 để validation (96 ROI), và giữ toàn bộ 160 ảnh S2 để test (480 ROI). Ba ROI của một ảnh luôn ở cùng một tập để tránh rò rỉ giữa train và đánh giá. Báo cáo in ra console gồm accuracy, AUC và số ROI sai của từng tập.

Đầu ra:

- `tinyml_training/parking_occupancy/artifacts/evaluation.json`: accuracy, AUC, confusion matrix, kết quả P1/P2/P3 và danh sách ROI dự đoán sai cho từng tập.
- `sensor_camera_firmware/components/parking_inference/edge_model_data.h`: 256 trọng số và bias được nhúng vào firmware.

Trên bộ ảnh đã sửa mẫu 227 và 286, lần chạy hiện tại đạt 96/96 ROI validation S1 và 480/480 ROI test S2. Đây là kết quả với ba xe mô hình và góc camera hiện tại; cần kiểm tra lại nếu thay đổi bố trí hoặc ánh sáng.

## Cách xử lý ảnh

Ảnh JPEG 1600×1200 được giải mã ở tỉ lệ 1/8 thành RGB888 200×150. Mỗi ROI được lấy mẫu nearest-neighbor thành ảnh xám 32×32. Đường viền dùng `min(255, 3 × (|pixel−trái| + |pixel−trên|))`, sau đó lấy trung bình từng vùng 2×2 thành 16×16 byte. `StandardScaler` được gộp vào 256 trọng số khi xuất. Điểm tuyến tính từ 0 trở lên là `F`; dưới 0 là `E`.

`StandardScaler` và hồi quy logistic được huấn luyện bằng scikit-learn; khi xuất, phép chuẩn hóa được gộp vào 256 trọng số và bias. Firmware dùng cùng công thức đặc trưng trong `sensor_camera_firmware/components/parking_inference/edge_features.c`, tính điểm tuyến tính và ghi kết quả E/F vào Serial Monitor. Sau mỗi lần train lại, [build/flash firmware](../../sensor_camera_firmware/README.md) để dùng header mới. Nếu đổi ROI trong `pc_sample_collector/settings.py` hoặc thay vị trí camera, cần kiểm tra và cập nhật tọa độ ở cả `train.py` lẫn `edge_features.c`, thu mẫu phù hợp rồi train lại.

`artifacts/evaluation.json` được đưa lên Git để lưu số liệu đánh giá cùng phiên bản trọng số firmware. Các artifact khác, cache Python và môi trường ảo không được đưa lên Git.
