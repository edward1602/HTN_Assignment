"""Đo chiều cao biển số tối thiểu mà dịch vụ đọc đúng, bằng biển Việt Nam tổng hợp và hai biển thật của demo.jpg.

Mỗi mẫu tổng hợp: vẽ biển ô tô theo tỷ lệ thật (biển dài 520×110 mm một dòng, biển ngắn 330×165 mm hai dòng),
thu về chiều cao h px, dán lên nền mặt đường cắt từ demo.jpg, làm mờ nhẹ rồi nén JPEG chất lượng 80 như ảnh
camera. ROI sau đó được gửi tới dịch vụ theo bốn cách:
    jpeg90  như crop_rois hiện tại: nén lại JPEG chất lượng 90
    png     không nén lại
    png_x2  phóng ROI 2 lần (Lanczos) rồi gửi PNG
    png_x3  phóng ROI 3 lần

Một mẫu tính là đúng khi Gateway ghi READ (qua interpret_response) và chuỗi khớp biển gốc.
Chạy khi dịch vụ đang nghe 127.0.0.1:8080, bằng Python của Gateway (cần httpx, Pillow, parking_gateway):
    ..\\gateway\\.venv\\Scripts\\python.exe eval_synthetic_plates.py 6
"""

import io
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEMO = ROOT / "AI-Traffic-Analysis" / "data" / "assets" / "demo.jpg"
FONTS = (Path("C:/Windows/Fonts/bahnschrift.ttf"), Path("C:/Windows/Fonts/arialbd.ttf"))
sys.path.insert(0, str(ROOT.parent / "gateway"))

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from parking_gateway.plates import PlateStatus, interpret_response, load_rois

HEIGHTS = (12, 16, 20, 24, 32, 40, 48, 64)
VARIANTS = ("jpeg90", "png", "png_x2", "png_x3")
SCALE = {"png": 1, "png_x2": 2, "png_x3": 3}
LAYOUTS = {"1 dòng": (520, 110), "2 dòng": (330, 165)}
SERIES = "ABCDEFGHKLMNPSTUVXYZ"
ROI_SIZE = (400, 300)
PX_PER_MM = 3
DEMO_TRUTH = {"P1": "15A62607", "P2": "15K25062"}


def normalize(text):
    return re.sub(r"[-.\s]", "", text or "")


def load_font():
    path = next(path for path in FONTS if path.exists())
    font = ImageFont.truetype(str(path), 200)
    try:
        font.set_variation_by_name("Bold")
    except (OSError, ValueError):
        pass
    return font


def random_plate(rng):
    digits = f"{rng.randrange(100000):05d}"
    return f"{rng.randrange(11, 100)}{rng.choice(SERIES)}", f"{digits[:3]}.{digits[3:]}"


def paste_text(plate, text, box, font):
    """Vẽ chữ vừa khung box (x0, y0, x1, y1), giữ tỷ lệ, căn giữa."""
    left, top, right, bottom = (round(v) for v in font.getbbox(text))
    glyphs = Image.new("L", (right - left, bottom - top), 0)
    ImageDraw.Draw(glyphs).text((-left, -top), text, fill=255, font=font)
    box_w, box_h = box[2] - box[0], box[3] - box[1]
    scale = min(box_w / glyphs.width, box_h / glyphs.height)
    size = (round(glyphs.width * scale), round(glyphs.height * scale))
    corner = (box[0] + (box_w - size[0]) // 2, box[1] + (box_h - size[1]) // 2)
    plate.paste((0, 0, 0), corner, glyphs.resize(size, Image.LANCZOS))


def render_plate(layout, head, tail, font):
    width_mm, height_mm = LAYOUTS[layout]
    w, h = width_mm * PX_PER_MM, height_mm * PX_PER_MM
    plate = Image.new("RGB", (w, h), (245, 245, 245))
    ImageDraw.Draw(plate).rectangle((0, 0, w - 1, h - 1), outline=(0, 0, 0), width=max(3, h // 40))
    if layout == "1 dòng":
        paste_text(plate, f"{head}-{tail}", (int(w * 0.05), int(h * 0.15), int(w * 0.95), int(h * 0.85)), font)
    else:
        paste_text(plate, head, (int(w * 0.15), int(h * 0.08), int(w * 0.85), int(h * 0.46)), font)
        paste_text(plate, tail, (int(w * 0.08), int(h * 0.54), int(w * 0.92), int(h * 0.92)), font)
    return plate


def to_jpeg(image, quality):
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()


def camera_roi(plate, height, background, rng):
    """Biển cao height px trên nền ROI, làm mờ và nén JPEG q80 như ảnh OV2640; trả ảnh đã giải nén."""
    width = round(plate.width * height / plate.height)
    roi = background.copy()
    x = (roi.width - width) // 2 + rng.randint(-20, 20)
    y = int(roi.height * 0.6) - height // 2 + rng.randint(-10, 10)
    roi.paste(plate.resize((width, height), Image.LANCZOS), (x, y))
    roi = roi.filter(ImageFilter.GaussianBlur(0.7))
    return Image.open(io.BytesIO(to_jpeg(roi, 80))).convert("RGB")


def encode(image, variant):
    if variant == "jpeg90":
        return to_jpeg(image, 90)
    factor = SCALE[variant]
    if factor > 1:
        image = image.resize((image.width * factor, image.height * factor), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def crop(image, roi):
    x0, y0, x1, y1 = roi
    return image.crop((round(x0 * image.width), round(y0 * image.height),
                       round(x1 * image.width), round(y1 * image.height)))


def read(client, data, truth):
    response = client.post("/api/plates", files={"image_file": ("roi", data, "application/octet-stream")})
    response.raise_for_status()
    body = response.json()
    reading = interpret_response(body)
    raw = max(body["plates"], key=lambda p: p["detection_confidence"])["ocr_text"] if body["plates"] else None
    correct = reading.status is PlateStatus.READ and normalize(reading.plate) == truth
    return body["plate_count"] > 0, correct, raw


def main(per_cell):
    sys.stdout.reconfigure(encoding="utf-8")
    rng = random.Random(2026)
    font = load_font()
    with Image.open(DEMO) as image:
        camera = Image.open(io.BytesIO(to_jpeg(image.convert("RGB"), 90))).convert("RGB")
    rois = load_rois(ROOT / "rois_demo.json")
    road = crop(camera, rois["P3"]).resize(ROI_SIZE, Image.LANCZOS)
    client = httpx.Client(base_url="http://127.0.0.1:8080", timeout=120, trust_env=False)
    read(client, encode(road, "png"), "")

    print("## Biển thật trong demo.jpg\n")
    print("| Ô | Cách gửi | Kết quả | ocr_text |\n| --- | --- | --- | --- |")
    for slot, truth in DEMO_TRUTH.items():
        for variant in VARIANTS:
            detected, correct, raw = read(client, encode(crop(camera, rois[slot]), variant), truth)
            verdict = "đúng" if correct else ("sai" if detected else "không thấy biển")
            print(f"| {slot} | {variant} | {verdict} | `{raw}` |")

    stats = defaultdict(lambda: [0, 0, 0])
    errors = defaultdict(list)
    for layout in LAYOUTS:
        for height in HEIGHTS:
            for _ in range(per_cell):
                head, tail = random_plate(rng)
                truth = normalize(head + tail)
                roi = camera_roi(render_plate(layout, head, tail, font), height, road, rng)
                for variant in VARIANTS:
                    detected, correct, raw = read(client, encode(roi, variant), truth)
                    cell = stats[layout, height, variant]
                    cell[0] += 1
                    cell[1] += detected
                    cell[2] += correct
                    if detected and not correct and len(errors[layout, variant]) < 4:
                        errors[layout, variant].append(f"h={height}: {truth} → `{raw}`")

    for layout in LAYOUTS:
        print(f"\n## Biển tổng hợp {layout}: đọc đúng/tổng (phát hiện)\n")
        print("| Cao (px) | " + " | ".join(VARIANTS) + " |")
        print("| ---: |" + " --- |" * len(VARIANTS))
        for height in HEIGHTS:
            cells = (stats[layout, height, v] for v in VARIANTS)
            print(f"| {height} | " + " | ".join(f"{c}/{n} ({d})" for n, d, c in cells) + " |")
        for variant in VARIANTS:
            if errors[layout, variant]:
                print(f"- Sai, {variant}: " + "; ".join(errors[layout, variant]))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 6)
