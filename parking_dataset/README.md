# Bộ dữ liệu bãi đỗ xe

Thư mục này chứa **320 lần chụp có nhãn**, dùng chung cho hai việc: huấn luyện TinyML phân loại ô đỗ **E/F** trên ESP32-S3 và phát triển, kiểm thử nhận diện biển số bằng **YOLO + OCR** trên PC. Gateway lưu thêm ảnh xem trước và các phiên đã Reset trong `data/`. Dữ liệu ảnh được Git bỏ qua; `README.md` này có thể đưa lên Git. Muốn chuyển bộ ảnh sang máy khác, cần sao chép hoặc sao lưu riêng thư mục `data/`.

## Cấu trúc

```text
parking_dataset/
  README.md
  data/
    latest.jpg                  # Ảnh xem trước mới nhất, bị ghi đè
    frozen.jpg                  # Chỉ có khi Pause ảnh
    archive/                    # Dữ liệu các phiên Reset và bản sao nhãn cũ
    samples/
      labels.jsonl              # Một dòng JSON cho mỗi mẫu 001–320
      sample_000001/
        P1-E-NONE.jpg           # ROI cho TinyML
        P2-E-NONE.jpg
        P3-E-NONE.jpg
        full/
          P1-E-NONE__P2-E-NONE__P3-E-NONE.jpg  # Ảnh toàn cảnh gốc cho PC
      ...
      sample_000320/
```

Trong tên ảnh, `P1/P2/P3` là ô trái/giữa/phải; `E` là trống, `F` là có xe; `NONE` nghĩa là không có biển ở ô đó. Ảnh `full/` là JPEG toàn cảnh gốc 1600 × 1200, còn ba ảnh ở thư mục mẫu là các vùng ROI cắt từ ảnh đó. Mỗi lần chụp chỉ tạo **một** ảnh toàn cảnh và **ba** ROI. Ảnh `latest.jpg` không phải mẫu có nhãn.

`labels.jsonl` ghi `sample_number`, `session_id` (`S1` hoặc `S2`), ba mục `slots` gồm ô/trạng thái/biển/màu biển, đường dẫn tương đối `full_file` và `roi_files`, cùng thời điểm, `frame_id`, kích thước và nguồn chụp. Các đường dẫn trong JSONL được tính từ `data/samples/`, không phải từ thư mục dự án. Khi dùng dữ liệu, đọc JSONL theo **từng dòng**; đây không phải một mảng JSON.

Bộ hiện tại gồm 8 tổ hợp `EEE`, `FEE`, `EFE`, `EEF`, `FFE`, `FEF`, `EFF`, `FFF`, mỗi tổ hợp 40 ảnh toàn cảnh. Tổng cộng có **320 ảnh toàn cảnh** và **960 ROI**; trong mỗi ô P1/P2/P3 có 160 ROI E và 160 ROI F. S1 là mẫu 001–160, S2 là mẫu 161–320. Bộ biển gồm 40 biển; một biển có thể xuất hiện lại ở mẫu khác.

## Dùng để huấn luyện TinyML trên ESP32-S3

1. Đọc `labels.jsonl`; với mỗi bản ghi, lấy ba đường dẫn trong `roi_files`. Nhãn của từng ROI là `slots` tương ứng: `E` hoặc `F`. Có thể kiểm tra chéo nhãn với tên file, nhưng nên lấy JSONL làm nguồn chính.
2. Chia dữ liệu theo **mẫu hoặc buổi chụp**, không chia ngẫu nhiên từng ROI. Ba ROI của một ảnh toàn cảnh phải ở cùng một tập. Có thể dùng S1 để huấn luyện và S2 để đánh giá; vì cùng mô hình vật lý và nhiều biển số lặp lại, kết quả chỉ phản ánh điều kiện của mô hình này.
3. Resize ROI về kích thước đầu vào của mô hình, giữ cùng cách xử lý màu/chuẩn hóa khi train và khi chạy trên ESP32-S3. Huấn luyện bộ phân loại nhị phân E/F; sau đó lượng tử hóa và kiểm tra lại trên thiết bị. TinyML **không đọc ký tự biển số**.
4. Khi xuất mô hình, lưu lại kích thước đầu vào, thứ tự lớp (`E`, `F`), ngưỡng phân loại và tọa độ ROI trong `pc_sample_collector/settings.py`. Nếu thay đổi vị trí camera hoặc ROI, cần đánh giá lại và có thể phải thu mẫu bổ sung.

## Dùng cho YOLO và OCR trên PC

1. Lấy **320 ảnh trong `full/`** làm ảnh đầu vào. `slots` và tên ảnh cho biết ô nào có xe và biển thật tương ứng; đây là **nhãn văn bản đối chiếu** cho OCR, không phải kết quả OCR.
2. Để **huấn luyện YOLO phát hiện biển số**, cần gán thêm **bounding box quanh từng biển** trên ảnh toàn cảnh (hoặc vùng ô). Bộ dữ liệu hiện tại **chưa có tọa độ bounding box**; không thể dùng riêng `labels.jsonl` làm nhãn YOLO. Khi tạo nhãn YOLO, giữ mỗi ảnh và file nhãn box cùng tập train/validation/test.
3. Sau khi YOLO tìm và cắt biển, dùng văn bản trong `slots[*].plate` làm đáp án để huấn luyện/đánh giá OCR. Ghép box với đúng P1/P2/P3 trước khi so sánh; bỏ qua ô `E/NONE`. Chuẩn hóa dấu gạch ngang và chữ hoa nhất quán ở cả dữ liệu và kết quả OCR.
4. Nên tách S1/S2 theo buổi để kiểm thử, và báo cáo riêng độ chính xác phát hiện biển, đọc biển, cũng như kết quả trọn pipeline. Bộ ảnh mô hình nhỏ này không tự chứng minh khả năng dùng trên bãi đỗ thật.

Ví dụ đọc đường dẫn ảnh và nhãn từ thư mục gốc của dự án:

```python
import json
from pathlib import Path

samples = Path("parking_dataset/data/samples")
with (samples / "labels.jsonl").open(encoding="utf-8") as file:
    for line in file:
        record = json.loads(line)
        full_image = samples / record["full_file"]
        for slot in record["slots"]:
            roi = samples / record["roi_files"][slot["slot"]]
            occupancy_label = slot["state"]  # E hoặc F cho TinyML
            plate_text = slot["plate"]        # đáp án OCR trên PC
```

Công cụ ở `../pc_sample_collector/` tiếp tục ghi mẫu mới vào `data/samples/` của thư mục này. Trước khi dùng bộ dữ liệu để train, kiểm tra đủ file ảnh và mỗi `sample_number` chỉ xuất hiện một lần trong JSONL. Không dùng ảnh trong `data/archive/` chung với bộ hiện tại nếu chưa chủ động chọn và kiểm tra nhãn.
