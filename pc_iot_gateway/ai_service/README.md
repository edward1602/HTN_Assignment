# Dịch vụ đọc biển số – AI-Traffic-Analysis

Dịch vụ AI thật mà Gateway gọi qua `POST /api/plates` (§6.2, phần Thành viên 3). Dùng lại `scripts/parking_services.py` của [AI-Traffic-Analysis](https://github.com/tungedng2710/AI-Traffic-Analysis): YOLOv8n phát hiện biển số, PaddleOCR đọc ký tự. Chạy thành tiến trình riêng, chỉ nghe tại `127.0.0.1:8080`.

## Nguồn

- Repo `tungedng2710/AI-Traffic-Analysis`, commit `e4dd4bea4ced4c0f745803f0e0c82608c3efbe37` (26/07/2026).
- Bộ phát hiện biển số: `weights/plate/license_plate_detector.pt`, có sẵn trong repo.
- Model OCR: `PP-OCRv6_small_det` (9,7 MB) và `PP-OCRv6_small_rec` (21 MB) của PaddleOCR, tự tải lần đầu về `%USERPROFILE%\.paddlex\official_models`.
- Repo gốc không có giấy phép nên mã nguồn và weights không được đăng lại; `.gitignore` loại `AI-Traffic-Analysis/` và `.venv/`. Mã nguồn gốc không bị sửa; mọi cấu hình nằm trong `run_plate_service.ps1`.

## Cài đặt

Cần Git và Python 3.12 (dự án nguồn hỗ trợ 3.9–3.12). Trong thư mục `ai_service`:

```powershell
git clone https://github.com/tungedng2710/AI-Traffic-Analysis
git -C AI-Traffic-Analysis checkout e4dd4bea4ced4c0f745803f0e0c82608c3efbe37
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`requirements.txt` là `pip freeze` của môi trường đã chạy được, gồm torch 2.15.0 (bản CPU), ultralytics 8.4.201, paddlepaddle 3.3.1, paddleocr 3.7.0, paddlex 3.7.2, fastapi 0.162.0, uvicorn 0.54.0. Chưa thử cài lại từ đầu bằng file này. Không dùng `requirements.txt` của repo nguồn vì nó kéo cả tracking, VLM và web app.

## Chạy

```powershell
.\run_plate_service.ps1
```

Script chuyển vào thư mục gốc repo nguồn (dịch vụ import `utils.*`) rồi chạy uvicorn tại `127.0.0.1:8080`. Không chạy `python scripts/parking_services.py` trực tiếp vì `__main__` của nó nghe `0.0.0.0`.

- Lần đầu cần Internet để tải model OCR.
- Khi model đã có sẵn, khởi động mất khoảng 9 giây.
- Kiểm tra: `GET http://127.0.0.1:8080/health` trả `{"status":"ok"}`.

## Biến môi trường

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `PLATE_DEVICE` | `cpu` (script) | `cpu`, `cuda:0` hoặc `auto` |
| `PLATE_MODEL_PATH` | `weights/plate/license_plate_detector.pt` | Weights YOLO |
| `PLATE_CONF_THRESHOLD` | `0.25` | Ngưỡng phát hiện biển số |
| `PLATE_OCR_THRESHOLD` | `0.8` | Dưới ngưỡng, `ocr_text` bị trả rỗng và Gateway ghi `UNREADABLE` |
| `PLATE_IMG_SIZE` | `640` | Kích thước đầu vào YOLO |
| `PLATE_CROP_EXPAND_RATIO` | `0.25` | Nới vùng biển số trước khi OCR |
| `PADDLEOCR_DET_MODEL`, `PADDLEOCR_REC_MODEL` | `PP-OCRv6_small_det`, `PP-OCRv6_small_rec` (script) | Repo nguồn mặc định dùng bản `medium` |
| `PADDLEOCR_DET_MODEL_DIR`, `PADDLEOCR_REC_MODEL_DIR` | không đặt | Thư mục model có sẵn, dùng thay tên model để chạy offline |
| `PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT` | `False` (script, luôn đặt) | Tắt oneDNN, xem mục Sự cố |
| `PADDLE_PDX_CPU_NUM_THREADS` | `10` | Số luồng CPU của Paddle |
| `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK` | `False` | `True` bỏ bước kiểm tra kết nối tới nơi tải model |

Để chạy offline, trỏ hai biến `*_MODEL_DIR` tới thư mục đã tải (chưa thử khi mất mạng thật):

```powershell
$env:PADDLEOCR_DET_MODEL_DIR = "$env:USERPROFILE\.paddlex\official_models\PP-OCRv6_small_det"
$env:PADDLEOCR_REC_MODEL_DIR = "$env:USERPROFILE\.paddlex\official_models\PP-OCRv6_small_rec"
```

## API

`POST /api/plates` nhận multipart `image_file`, có thể kèm `conf_threshold`, `ocr_threshold`. Phản hồi cho ô P2 của `demo.jpg` (số làm tròn):

```json
{"plate_count": 1, "plates": [{"bbox": {"x1": 56, "y1": 41, "x2": 88, "y2": 59}, "detection_confidence": 0.82, "ocr_text": "250.6215K", "ocr_confidence": 0.963, "is_legit": false}], "processing_time": 0.33}
```

Định dạng khớp `gateway/parking_gateway/plates.py`, không phải sửa Gateway. Ảnh được giải mã bằng OpenCV nên nhận cả JPEG và PNG.

## Thử với `demo.jpg`

`AI-Traffic-Analysis/data/assets/demo.jpg` thực chất là PNG RGBA 1639×925, có hai biển thật. Gateway chỉ nhận JPEG nên ảnh được đổi sang JPEG chất lượng 90 trước khi gửi. ROI nằm trong `rois_demo.json`.

| Ô | ROI (x0, y0, x1, y1) | Nội dung | Trước (ROI JPEG q90) | Sau (ROI phóng 2 lần, PNG) |
| --- | --- | --- | --- | --- |
| P1 | 0.024, 0.65, 0.226, 0.908 | Xe bạc, biển `15A 626.07` | `UNREADABLE`: đọc `g15A626.07`, ocr 0,802 | `READ` `15A626.07`, det 0,86, ocr 0,999 |
| P2 | 0.259, 0.287, 0.369, 0.405 | Xe đỏ, biển hai dòng `15K 250.62` | `UNREADABLE`: đảo dòng thành `250.6215K` | `READ` `15K25062`, det 0,82, ocr 0,974 |
| P3 | 0.5, 0.55, 0.7, 0.75 | Mặt đường | `NO_PLATE` | `NO_PLATE` |

- Cột "Trước": qua `POST /api/frames` ngày 04/11/2026. Gateway trả `accepted`, `/api/history` có đủ ba dòng, `/api/status` báo `plate_service` đang nối.
- Cột "Sau": `bench_plates.py` ngày 09/11/2026, đi qua `crop_rois` của Gateway.

## Thời gian xử lý trên CPU

Môi trường đo:

- Intel Core i5-12500H (12 nhân, 16 luồng), RAM 16 GB, Windows 11, Python 3.12.10.
- Paddle chạy chế độ `paddle` (oneDNN tắt), 10 luồng; YOLO chạy torch CPU.
- Lệnh đo, dịch vụ đang chạy:

  ```powershell
  ..\gateway\.venv\Scripts\python.exe bench_plates.py 10
  ```

  Mỗi mục được gọi một lần làm nóng rồi đo nhiều lần. Thời gian tính ở phía client, gồm cả HTTP; `processing_time` của dịch vụ thấp hơn khoảng 3 ms.

| Đầu vào | ROI JPEG q90, kích thước gốc (03/11, 20 lần) | ROI phóng 2 lần, PNG (09/11, 10 lần) |
| --- | --- | --- |
| P1 | 331×239: median 446 ms, p95 514 ms | 662×478: median 487 ms, p95 510 ms |
| P2 | 180×110: median 326 ms, p95 368 ms | 360×220: median 437 ms, p95 527 ms |
| P3 (không có biển) | 327×185: median 106 ms, p95 187 ms | 654×370: median 157 ms, p95 161 ms |
| Cả ảnh 1639×925 | median 545 ms, p95 606 ms | median 693 ms, p95 702 ms |
| **Một khung, P1–P3 tuần tự** | **median 887 ms**, p95 976 ms | **median 1088 ms**, p95 1171 ms |

- Phóng ROI làm một khung chậm thêm khoảng 0,2 giây. Vẫn dư nhiều so với chu kỳ chụp 5 giây và `OCR_TIMEOUT_S` 10 giây của Gateway. Thời gian với ảnh camera thật ở mục "Kiểm tra trên ảnh thật của mô hình".
- Yêu cầu đầu tiên sau khi khởi động chậm hơn, khoảng 4,9 giây.
- Trong một lượt đo 10 lần trước đó có một lần P1 mất 4,2 giây; lượt 20 lần không lặp lại.

So sánh các bản model OCR PP-OCRv6. Số đo chạy trực tiếp `PlatePipeline` trong tiến trình, không qua HTTP, oneDNN tắt, median của 5 lần:

| Model | P1 | P2 | P3 | Một khung | Kết quả đọc |
| --- | --- | --- | --- | --- | --- |
| `medium` (mặc định của repo nguồn) | 3195 ms | 2173 ms | 157 ms | 5,5 s | P1 rỗng (ocr 0,751 < 0,8); P2 `250.6215x` |
| `small` (script dùng) | 708 ms | 312 ms | 80 ms | 1,1 s | P1 `15A626.07` đúng; P2 `250.6215K` |
| `tiny` | 188 ms | 89 ms | 92 ms | 0,4 s | Không đọc được ký tự nào |

Lần đo này P1 đọc đúng `15A626.07` vì ảnh chỉ nén JPEG một lần; qua Gateway, ảnh bị nén hai lần (ảnh gửi lên rồi ảnh cắt ROI) nên sinh thêm `g`.

## Kiểm tra theo cỡ biển và quyết định không train lại

`eval_synthetic_plates.py` (09/11/2026) vẽ biển ô tô Việt Nam theo tỷ lệ thật, thu về chiều cao h px, dán lên nền mặt đường của `demo.jpg`, làm mờ nhẹ và nén JPEG q80 như ảnh camera. Mỗi ô của bảng gồm 6 biển ngẫu nhiên; một mẫu tính là đúng khi Gateway ghi `READ` và chuỗi khớp biển gốc. Cột `jpeg90` là cách gửi cũ, `png_x2` là cách Gateway gửi khi `ROI_SCALE=2`.

```powershell
..\gateway\.venv\Scripts\python.exe eval_synthetic_plates.py 6
```

| Cao (px) | 1 dòng `jpeg90` | 1 dòng `png_x2` | 2 dòng `jpeg90` | 2 dòng `png_x2` |
| ---: | --- | --- | --- | --- |
| 12 | 0/6 | 0/6 | 0/6 | 0/6 |
| 16 | 3/6 | 5/6 | 0/6 | 0/6 |
| 20 | 6/6 | 6/6 | 0/6 | 1/6 |
| 24–40 | 6/6 | 6/6 | 6/6 | 6/6 |
| 48 | 2/6 | 1/6 | 6/6 | 6/6 |
| 64 | 0/6 | 0/6 | 6/6 | 6/6 |

- **Bộ phát hiện tìm thấy biển ở 384/384 mẫu**, cả hai biển thật của `demo.jpg` cũng được phát hiện. Không có lý do huấn luyện lại YOLO.
- **Lỗi đọc nằm ở OCR và cách gửi ảnh.** Phóng ROI 2 lần, gửi PNG làm cả hai biển thật của `demo.jpg` đọc đúng (bảng ở mục trên). Phóng 3 lần thì P1 lại trả `ocr_text` rỗng nên chọn 2 lần cho ảnh này.
- **Biển dài một dòng tổng hợp cao từ 48 px bị tách đôi.** YOLO trả hai hộp đều rộng 150 px trên ROI 400 px, mỗi hộp chỉ đọc được nửa biển, ví dụ `18Y-556` và `-556.42`. Lỗi này không xuất hiện trên ảnh thật của mô hình ở mục sau, nơi biển một dòng cao khoảng 110 px.
- Biển tổng hợp không thay được ảnh thật. Kết quả trên ảnh OV2640 của mô hình ở mục sau là số liệu dùng cho §10.

## Kiểm tra trên ảnh thật của mô hình

`eval_real_dataset.py` (09/11/2026) chạy 320 ảnh toàn cảnh 1600×1200 của `parking_dataset` (8 tổ hợp E/F, mỗi tổ hợp 40 ảnh, 40 biển một dòng dạng `49A-16289`, 20 biển nền trắng và 20 biển nền xanh). Mỗi ảnh được cắt ba ROI bằng `crop_rois` của Gateway và ánh xạ bằng `interpret_response`. Ô `F` đúng khi Gateway ghi `READ` và chuỗi khớp nhãn sau khi bỏ `-`, `.`; ô `E` đúng khi `NO_PLATE`.

```powershell
..\gateway\.venv\Scripts\python.exe eval_real_dataset.py --scales 1 2 --csv ket_qua.csv
```

| Cấu hình | Ô có xe (480) | Ô trống (480) | Một ROI: median, p95 | Một khung P1–P3: median, p95, lớn nhất |
| --- | --- | --- | --- | --- |
| ROI cũ (P1 từ x 0,02, P3 đến x 0,98), phóng 2 lần | 478 (99,6%) | 480 | 504 ms, 1375 ms | 1788 ms, 3610 ms, 4315 ms |
| ROI cũ, không phóng | 478 (99,6%) | 480 | 275 ms, 412 ms | 743 ms, 1131 ms, 1730 ms |
| **ROI tới mép ảnh, không phóng (mặc định hiện tại)** | **479 (99,8%)** | **480** | 340 ms, 540 ms | 1035 ms, 1562 ms, 1802 ms |

- **Ca sai duy nhất còn lại là lỗi nhãn.** Mẫu 127, ô P3 có biển `49A-16289` trong ảnh và OCR đọc đúng như vậy, nhưng `labels.jsonl` và tên file ghi `45A-91863`. Tính theo biển thật, cấu hình mặc định đọc đúng 480/480.
- **ROI phải chạm mép ảnh.** Ở mẫu 125, xe P3 đỗ sát mép phải nên ROI cũ cắt mất chữ số cuối và Gateway ghi `READ` `89A-3740`. Chuỗi 4 số vẫn hợp lệ với định dạng biển Việt Nam nên không bị loại. ROI mới trong `../gateway/rois.example.json` bắt đầu P1 từ x 0 và kéo P3 đến x 1.
- **Không phóng ROI cho camera thật.** Phóng 2 lần không đọc đúng thêm mẫu nào mà làm một khung chậm 2,4 lần; p95 3,6 giây chiếm hơn 70% chu kỳ 5 giây. Gateway mặc định `ROI_SCALE=1`; chỉ đặt 2 khi thử `demo.jpg`.
- **Không có ô trống nào bị báo có biển** và không biển nền xanh nào bị đọc sai sau khi sửa ROI. Không cần huấn luyện lại YOLO hay OCR cho mô hình này.
- Thời gian hai lượt chạy cùng cấu hình chênh nhau khoảng 0,3 giây do tải máy. Lượt đầu sau khi khởi động dịch vụ chậm hơn và không tính.

## Sự cố đã gặp

- **oneDNN.** Với cấu hình mặc định, mọi yêu cầu có biển số trả 500.
  - Lỗi: `NotImplementedError: ConvertPirAttribute2RuntimeAttribute not support [pir::ArrayAttribute<pir::DoubleAttribute>]` (`onednn_instruction.cc`).
  - Nguyên nhân: PaddleOCR 3.7.0 mặc định `enable_mkldnn=True`. Các model PP-OCRv6 (`medium`, `small`, `tiny`) không nằm trong `MKLDNN_BLOCKLIST` của PaddleX 3.7.2, nên chạy bằng oneDNN, và Paddle 3.3.1 không chạy được chúng theo cách này.
  - Cách xử lý: `run_plate_service.ps1` đặt `PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=False` để PaddleX dùng chế độ `paddle`.
- **`dill`.** Lần chạy đầu, Ultralytics tự cài thêm `dill`. Gói này đã có trong `requirements.txt`.
- **`demo.jpg` là PNG.** Gateway từ chối ảnh không phải JPEG (415/400), nên script thử phải đổi định dạng trước khi gửi.

## Giới hạn

- **Ảnh thật chỉ có một cảnh.** 320 ảnh cùng vị trí camera, cùng ánh sáng phòng và 40 biển lặp lại. Đổi vị trí camera, ánh sáng hoặc cỡ biển thì phải chạy lại `eval_real_dataset.py` và chỉnh ROI.
- **Biển bị cắt vẫn có thể được ghi `READ`.** Biển Việt Nam hợp lệ với 4 hoặc 5 chữ số cuối, nên biển 5 số mất một số vẫn qua kiểm tra định dạng. ROI phải chứa trọn biển.
- **Biển hai dòng cỡ nhỏ.** PaddleX sắp hộp chữ theo dòng bằng ngưỡng 10 px (`paddlex/inference/pipelines/components/common/sort_boxes.py`). Biển P2 của `demo.jpg` chỉ 32×18 px, hai dòng cách nhau 7 px, nên với `ROI_SCALE=1` bị xếp thành `250.6215K`. Đặt `ROI_SCALE=2` đưa khoảng cách lên 14 px nên đọc đúng; biển hai dòng thấp hơn 24 px vẫn đọc kém. Mô hình hiện tại dùng biển một dòng cỡ lớn nên không gặp lỗi này.
- **`is_legit` lỏng.** Regex `check_legit_plate` trong `utils/utils.py` chấp nhận `g15A626.07`. Gateway kiểm tra thêm định dạng biển Việt Nam (§6.2) nên ghi `UNREADABLE` thay vì `READ` với chuỗi sai.
- **GPU chưa thử.** Cần cài torch bản CUDA. Code nguồn ép PaddleOCR chạy CPU khi YOLO dùng CUDA.
