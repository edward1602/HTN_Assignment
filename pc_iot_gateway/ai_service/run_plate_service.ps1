# Chạy dịch vụ đọc biển số thật tại 127.0.0.1:8080 (chỉ nghe trên máy này, theo §6.2).
# PLATE_DEVICE mặc định cpu; GPU cần cài torch bản CUDA (xem README).
if (-not $env:PLATE_DEVICE) { $env:PLATE_DEVICE = "cpu" }
# Paddle 3.3.1 lỗi khi chạy PP-OCRv6 bằng oneDNN trên CPU (ConvertPirAttribute2RuntimeAttribute), nên tắt oneDNN.
$env:PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT = "False"
# Bản small đọc đúng demo.jpg và nhanh hơn medium khoảng 5 lần trên CPU (số đo trong README).
if (-not $env:PADDLEOCR_DET_MODEL) { $env:PADDLEOCR_DET_MODEL = "PP-OCRv6_small_det" }
if (-not $env:PADDLEOCR_REC_MODEL) { $env:PADDLEOCR_REC_MODEL = "PP-OCRv6_small_rec" }
Set-Location (Join-Path $PSScriptRoot "AI-Traffic-Analysis")
& (Join-Path $PSScriptRoot ".venv\Scripts\python.exe") -m uvicorn scripts.parking_services:app --host 127.0.0.1 --port 8080
