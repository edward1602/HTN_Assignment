# Huấn luyện và nhúng mô hình E/F INT8

Pipeline này phân loại **E = FREE** hoặc **F = OCCUPIED** cho ba ô P1/P2/P3. Python tạo 256 đặc trưng đường viền cho mỗi ROI, huấn luyện logistic regression bằng một lớp `Dense(1)` trong Keras, chuyển sang **full INT8 TFLite**, kiểm thử trên PC rồi xuất mảng byte cho TFLite Micro trên ESP32-S3. Biển số chỉ là metadata của bộ ảnh; model không đọc biển số.

## Dữ liệu và cách chia tập

- Đầu vào mặc định: [`parking_dataset/data/samples`](../../parking_dataset/README.md), gồm `labels.jsonl`, 320 ảnh JPEG toàn cảnh UXGA 1600×1200 và ba file ROI cho mỗi mẫu. Script kiểm tra đủ mẫu 001–320, tên file ROI và nhãn.
- Từ ảnh toàn cảnh, giải mã JPEG tỉ lệ 1/8 thành 200×150. Với mỗi ô: lấy ảnh xám 32×32, tính đường viền, gộp thành 16×16 = **256 giá trị byte**. Phép xử lý này khớp `edge_features.c` trong firmware.
- 160 ảnh S1 được chia theo **ảnh toàn cảnh**: 128 train (384 ROI), 32 validation (96 ROI). Toàn bộ 160 ảnh S2 (480 ROI) chỉ dùng làm test. Không tách các ROI của cùng một ảnh sang các tập khác nhau.
- Keras chuẩn hóa đặc trưng bằng thống kê tập train để học; trước khi xuất, phép chuẩn hóa được gộp vào trọng số lớp Dense. Model xuất nhận trực tiếp 256 giá trị đường viền 0–255 như firmware.

## Chạy từ thư mục gốc `IoT_Assignment`

Cần Python và `pip`. Trên Windows CMD hoặc PowerShell, chạy từng dòng (không dùng dấu xuống dòng của shell khác):

```text
python -m venv .venv-tinyml
.\.venv-tinyml\Scripts\python.exe -m pip install -r tinyml_training\parking_occupancy\requirements.txt
.\.venv-tinyml\Scripts\python.exe tinyml_training\parking_occupancy\train.py
```

Nếu môi trường `.venv-tinyml` đã có thì bỏ qua dòng tạo môi trường. Script mặc định train tối đa 120 epoch, dừng sớm theo validation loss; có thể dùng `--epochs 150`. Chạy `train.py --help` để xem `--dataset-root`, `--output-dir`, `--header`.

## Đầu ra và kiểm tra

| File | Nội dung |
| --- | --- |
| `artifacts/parking_occupancy.keras` | Model Keras đã gộp chuẩn hóa vào lớp Dense |
| `artifacts/parking_occupancy_int8.tflite` | Model full INT8; input `[1,256]`, output `[1,1]` là **logit**, ngưỡng 0 |
| `artifacts/evaluation.json` | Accuracy, AUC, confusion matrix, kết quả P1/P2/P3 và các ROI sai của **cả Keras float và TFLite INT8** |
| `../../sensor_camera_firmware/components/parking_inference/model_data.h` | Mảng byte `.tflite` để firmware nhúng |

Script dùng representative dataset từ tập **train S1** để định lượng INT8. Nó chạy `tf.lite.Interpreter` trên toàn bộ ROI để kiểm tra cả ba tập sau chuyển đổi, cùng cách lượng tử hóa input và giải lượng tử output sẽ dùng trên ESP. Kết quả hiện tại: Keras và INT8 đều đúng 96/96 ROI validation S1 và 480/480 ROI test S2; model INT8 1.480 byte. Đây là kết quả với ba xe mô hình, ánh sáng và góc camera của bộ dữ liệu hiện tại, chưa chứng minh khả năng tổng quát khi thay bố trí.

## Triển khai lên ESP32-S3

Làm theo [README firmware](../../sensor_camera_firmware/README.md) để build và flash sau khi train. Firmware giải mã ảnh và trích đường viền, đưa 256 giá trị vào TFLite Micro, suy luận lần lượt P1/P2/P3, ghi E/F ra Serial Monitor và gửi trạng thái qua ESP-NOW khi có peer. File `.tflite` không cần chép riêng lên bo vì đã nằm trong `model_data.h`.

Nếu đổi ROI trong `pc_sample_collector/settings.py` hoặc đổi vị trí camera, cần đồng bộ tọa độ trong `train.py` và `sensor_camera_firmware/components/parking_inference/edge_features.c`, thu dữ liệu phù hợp, train lại và build/flash lại. Luôn đọc `evaluation.json` của model **INT8** trước khi triển khai; kết quả Keras float một mình chưa đủ.
