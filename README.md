# Hệ thống giám sát bãi đỗ xe thông minh

Bài tập lớn môn **Hệ thống nhúng**, giảng viên hướng dẫn **TS. Nguyễn Hòa Hưng**.

| Thành viên | MSSV | Đóng góp |
| --- | --- | --- |
| Đoàn Duy Khanh | 2311488 | 100% |
| Nguyễn Minh Khôi | 2311684 | 100% |
| Đỗ Minh Sang | 2312930 | 100% |
| Nguyễn Nhật Tiến | 2313437 | 100% |

## Các thành phần

Sensor Camera dùng ESP32-S3 và OV2640 để chụp ảnh theo chu kỳ danh định 5 giây, phân loại trạng thái ba ô P1–P3 bằng TinyML INT8. Trạng thái được gửi trực tiếp đến YoloUNO qua ESP-NOW; ảnh JPEG và trạng thái cùng khung được gửi đến PC Gateway qua HTTPS.

YoloUNO hiển thị trạng thái, quản lý cảm biến và điều khiển barrier AUTO/MANUAL, đồng thời cung cấp Webserver Wi-Fi AP. PC Gateway dùng YOLOv8n và PaddleOCR để nhận diện biển số, lưu lịch sử, cung cấp Dashboard, trao đổi JSON với YoloUNO qua USB CDC và kết nối CoreIOT bằng MQTT/telemetry/RPC.

| Thư mục | Nội dung và hướng dẫn |
| --- | --- |
| [sensor_camera_firmware](sensor_camera_firmware/README.md) | Firmware ESP-IDF cho Sensor Camera; cấu hình, build và flash |
| [yolouno_firmware/yolouno_fw](yolouno_firmware/yolouno_fw/README.md) | Firmware điều khiển YoloUNO; ESP-NOW, ngoại vi, Web AP và liên kết PC |
| [pc_iot_gateway](pc_iot_gateway/README.md) | Gateway và dịch vụ AI trên PC; cài đặt, cấu hình và vận hành |
| [pc_sample_collector](pc_sample_collector/README.md) | Công cụ thu mẫu và gán nhãn |
| [parking_dataset](parking_dataset/README.md) | Bộ dữ liệu ảnh toàn cảnh và ROI |
| [tinyml_training/parking_occupancy](tinyml_training/parking_occupancy/README.md) | Huấn luyện, đánh giá, xuất mô hình INT8 và header nhúng |
| [DAMH-KTMT](DAMH-KTMT/README_LATEX_VI.md) | Báo cáo LaTeX sáu chương và hướng dẫn build |

## Bắt đầu

```powershell
git clone https://github.com/edward1602/HTN_Assignment.git
cd HTN_Assignment
```

Đọc README của từng thành phần trước khi cài đặt. Trong cấu hình thử nghiệm, Sensor Camera dùng **COM9**, YoloUNO dùng **COM5**. Cần cấu hình lại Wi-Fi, địa chỉ PC, chứng chỉ TLS, MAC/kênh ESP-NOW và thông tin CoreIOT cho môi trường thực tế.

## Báo cáo

- [Báo cáo Hệ thống nhúng PDF](docs/BaoCao_BTL_HeThongNhung.pdf)
- [Nguồn LaTeX](<DAMH-KTMT/HCMUT_Report_Template - Reference/report.tex>)
- [Hướng dẫn build báo cáo](DAMH-KTMT/README_LATEX_VI.md)

`docs/BaoCao_BTL_IoT.docx` là bản báo cáo môn IoT được giữ làm tài liệu đối chiếu. Báo cáo Hệ thống nhúng dùng thông tin giảng viên và thành viên nêu trên, trình bày theo sáu chương và bỏ phần chấm điểm theo mã công nghệ.
