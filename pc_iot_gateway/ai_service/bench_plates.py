"""Đo thời gian /api/plates trên CPU với demo.jpg: từng ô P1–P3 theo rois_demo.json và cả ảnh.

Chạy khi dịch vụ đang nghe 127.0.0.1:8080, bằng Python của Gateway (cần httpx, Pillow, parking_gateway):
    ..\\gateway\\.venv\\Scripts\\python.exe bench_plates.py 20
"""

import io
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEMO = ROOT / "AI-Traffic-Analysis" / "data" / "assets" / "demo.jpg"
sys.path.insert(0, str(ROOT.parent / "gateway"))

import httpx
from PIL import Image

from parking_gateway.plates import crop_rois, interpret_response, load_rois


def post(client, data):
    start = time.perf_counter()
    # ROI từ crop_rois là PNG, "FULL" là JPEG; dịch vụ giải mã bằng OpenCV nên nhận cả hai
    response = client.post("/api/plates", files={"image_file": ("image", data, "application/octet-stream")})
    response.raise_for_status()
    return time.perf_counter() - start, response.json()


def summary(seconds):
    ordered = sorted(seconds)
    p95 = ordered[round(0.95 * (len(ordered) - 1))]
    return f"median {statistics.median(ordered) * 1000:5.0f} ms, min {ordered[0] * 1000:5.0f}, p95 {p95 * 1000:5.0f}"


def main(runs):
    sys.stdout.reconfigure(encoding="utf-8")
    # demo.jpg của repo nguồn thực chất là PNG RGBA; đổi sang JPEG như ảnh camera gửi lên
    with Image.open(DEMO) as image:
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, "JPEG", quality=90)
    jpeg = buffer.getvalue()
    # Biển trong demo.jpg nhỏ (biển P2 chỉ cao 18 px) nên phóng 2 lần như số đo trong README; camera thật dùng 1
    inputs = {**crop_rois(jpeg, load_rois(ROOT / "rois_demo.json"), scale=2), "FULL": jpeg}
    print(f"demo.jpg → JPEG {len(jpeg) // 1024} KB; {runs} lần đo mỗi mục sau 1 lần làm nóng")

    client = httpx.Client(base_url="http://127.0.0.1:8080", timeout=120, trust_env=False)
    frame = [0.0] * runs
    for name, data in inputs.items():
        with Image.open(io.BytesIO(data)) as image:
            size = f"{image.width}x{image.height}"
        post(client, data)
        elapsed = []
        for i in range(runs):
            seconds, body = post(client, data)
            elapsed.append(seconds)
            if name != "FULL":
                frame[i] += seconds
        reading = interpret_response(body)
        print(f"{name:4} {size:>9}  {reading.status.value:10} {reading.plate or '':12} {summary(elapsed)}")
        for plate in body["plates"]:
            print(
                f"     ocr_text={plate['ocr_text']!r} det={plate['detection_confidence']:.2f} "
                f"ocr={plate['ocr_confidence']:.3f} is_legit={plate['is_legit']}"
            )
    print(f"Một khung, P1–P3 gọi tuần tự: {summary(frame)}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 20)
