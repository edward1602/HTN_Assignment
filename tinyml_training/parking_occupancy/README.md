# Train mô hình E/F cho bãi đỗ

Thư mục này chỉ chứa pipeline nhận diện ô trống/có xe trên ba ROI của ESP32-S3. Mô hình dùng đường viền ảnh và phân loại tuyến tính; không dùng CNN, TFLite hoặc nhận diện biển số.

## Chạy từ thư mục gốc dự án

```bat
.venv-tinyml\Scripts\activate.bat
python -m pip install -r tinyml_training\parking_occupancy\requirements.txt
python tinyml_training\parking_occupancy\train.py
```

Đầu vào là `parking_dataset/data/samples/labels.jsonl` và ảnh `full/` của 320 mẫu. Script kiểm tra mỗi mẫu có đủ file ROI và nhãn; đặc trưng được trích từ ảnh toàn cảnh theo cùng tọa độ và phép giải mã 1/8 của firmware. Nó dùng 128 ảnh S1 để train, 32 ảnh S1 để validation, và giữ toàn bộ 160 ảnh S2 để test. Ba ROI của một ảnh luôn ở cùng một tập.

Đầu ra:

- `artifacts/evaluation.json`: số liệu tổng thể, theo P1/P2/P3 và những mẫu dự đoán sai.
- `sensor_camera_firmware/components/parking_inference/edge_model_data.h`: trọng số và bias được nhúng vào firmware.

Trên bộ ảnh đã sửa mẫu 227 và 286, lần chạy hiện tại đạt 96/96 ROI validation S1 và 480/480 ROI test S2. Đây là kết quả với ba xe mô hình và góc camera hiện tại; cần kiểm tra lại nếu thay đổi bố trí hoặc ánh sáng.

## Cách xử lý ảnh

Ảnh JPEG 1600×1200 được giải mã ở tỉ lệ 1/8 thành RGB888 200×150. Mỗi ROI được lấy mẫu nearest-neighbor thành ảnh xám 32×32. Đường viền dùng `min(255, 3 × (|pixel−trái| + |pixel−trên|))`, sau đó lấy trung bình từng vùng 2×2 thành 16×16 byte. `StandardScaler` được gộp vào 256 trọng số khi xuất. Điểm tuyến tính từ 0 trở lên là `F`; dưới 0 là `E`.

Firmware dùng cùng công thức trong `sensor_camera_firmware/components/parking_inference/edge_features.c`, giải mã JPEG ở tỉ lệ 1/8 rồi ghi kết quả E/F vào Serial Monitor. Sau mỗi lần train lại, chạy `idf.py build` và flash firmware. Nếu đổi ROI trong `pc_sample_collector/settings.py`, cập nhật tọa độ trong cả `train.py` và `edge_features.c` trước khi train lại.

`artifacts/evaluation.json` được đưa lên Git để lưu số liệu đánh giá cùng phiên bản trọng số firmware. Các artifact khác, cache Python và môi trường ảo không được đưa lên Git.
