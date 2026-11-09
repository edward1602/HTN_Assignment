"""Dịch vụ giả có cùng API /api/plates với scripts/parking_services.py.

Màu ROI do fake_hardware vẽ quyết định kết quả: tối là không có biển, xám là
không đọc được, đỏ/xanh lá/xanh dương là biển số của P1/P2/P3. Nhờ vậy cắt sai
ROI sẽ lộ ra ngay trong kết quả.
"""

import argparse
import io

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from PIL import Image, ImageStat

PLATES = {"P1": "51F-111.11", "P2": "51F-222.22", "P3": "51F-333.33"}
DARK_LIMIT = 60
GRAY_SPREAD = 40


def classify_image(image):
    means = ImageStat.Stat(image.convert("RGB")).mean
    if max(means) < DARK_LIMIT:
        return {"plate_count": 0, "plates": []}
    if max(means) - min(means) < GRAY_SPREAD:
        plate = {"detection_confidence": 0.7, "ocr_text": "", "ocr_confidence": 0.0, "is_legit": False}
        return {"plate_count": 1, "plates": [plate]}
    slot = ("P1", "P2", "P3")[means.index(max(means))]
    noise = {"detection_confidence": 0.55, "ocr_text": "??", "ocr_confidence": 0.2, "is_legit": False}
    plate = {"detection_confidence": 0.93, "ocr_text": PLATES[slot], "ocr_confidence": 0.88, "is_legit": True}
    return {"plate_count": 2, "plates": [noise, plate]}


def create_app(fail=False):
    app = FastAPI(title="Fake plate service")

    @app.post("/api/plates")
    async def plates(image_file: UploadFile = File(...)):
        if fail:
            raise HTTPException(503, "dịch vụ giả đang lỗi")
        return classify_image(Image.open(io.BytesIO(await image_file.read())))

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--fail", action="store_true", help="luôn trả 503 để thử OCR_UNAVAILABLE")
    args = parser.parse_args()
    uvicorn.run(create_app(args.fail), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
