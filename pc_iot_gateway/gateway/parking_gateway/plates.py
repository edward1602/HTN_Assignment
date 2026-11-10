"""Cắt ROI, gọi dịch vụ đọc biển số và ánh xạ phản hồi theo bảng §6.2."""

import io
import json
import re
import threading
from collections import deque
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import httpx
from PIL import Image

from .protocol import SLOT_NAMES

MAX_PIXELS = 16_000_000
VN_PLATE = re.compile(r"\d{2}(?:[A-Z]{1,2}|[A-Z]\d)\d{4,5}")


class PlateStatus(str, Enum):
    NO_PLATE = "NO_PLATE"
    UNREADABLE = "UNREADABLE"
    READ = "READ"
    OCR_UNAVAILABLE = "OCR_UNAVAILABLE"


@dataclass(frozen=True)
class PlateReading:
    status: PlateStatus
    plate: str | None = None
    det_conf: float | None = None
    ocr_conf: float | None = None


UNAVAILABLE = PlateReading(PlateStatus.OCR_UNAVAILABLE)


def load_rois(path):
    """Đọc ROI dạng tỷ lệ 0–1: {"P1": {"x0":..,"y0":..,"x1":..,"y1":..}, ...}."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if set(data) != set(SLOT_NAMES):
        raise ValueError("ROI phải có đủ P1, P2, P3")
    rois = {}
    for slot in SLOT_NAMES:
        x0, y0, x1, y1 = (float(data[slot][key]) for key in ("x0", "y0", "x1", "y1"))
        if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            raise ValueError(f"ROI {slot} không hợp lệ")
        rois[slot] = (x0, y0, x1, y1)
    return rois


def crop_rois(jpeg, rois, scale=1):
    """Cắt từng ROI, phóng scale lần, trả PNG để không nén JPEG lần hai; ảnh hỏng báo ValueError.

    Camera thật cho biển cao khoảng 110 px nên scale 1 đọc đúng như scale 2 mà nhanh hơn 2,4 lần. Scale 2 chỉ
    cần cho biển nhỏ như demo.jpg: PaddleX coi hai hộp chữ lệch nhau dưới 10 px là cùng dòng nên biển hai dòng
    nhỏ bị đảo dòng. Số đo trong ai_service/README.md.
    """
    crops = {}
    try:
        with Image.open(io.BytesIO(jpeg)) as image:
            width, height = image.size
            if width * height > MAX_PIXELS:
                raise ValueError("ảnh quá lớn")
            image.load()
            for slot, (x0, y0, x1, y1) in rois.items():
                box = (round(x0 * width), round(y0 * height), round(x1 * width), round(y1 * height))
                roi = image.crop(box).convert("RGB")
                if scale != 1:
                    roi = roi.resize((roi.width * scale, roi.height * scale), Image.LANCZOS)
                out = io.BytesIO()
                roi.save(out, "PNG")
                crops[slot] = out.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError(f"không đọc được ảnh: {exc}") from exc
    return crops


def is_vietnamese_plate(text):
    """Biển Việt Nam sau khi bỏ '-', '.', khoảng trắng: 2 số tỉnh, sê-ri 1–2 chữ hoặc chữ+số, 4–5 số."""
    return VN_PLATE.fullmatch(re.sub(r"[-.\s]", "", text)) is not None


def interpret_response(payload):
    try:
        count = payload["plate_count"]
        plates = payload["plates"]
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            return UNAVAILABLE
        if count == 0:
            return PlateReading(PlateStatus.NO_PLATE)
        best = max(plates, key=lambda plate: plate["detection_confidence"])
        text = (best.get("ocr_text") or "").strip()
    except (KeyError, TypeError, ValueError, AttributeError):
        return UNAVAILABLE
    det_conf = best["detection_confidence"]
    ocr_conf = best.get("ocr_confidence")
    if not isinstance(ocr_conf, (int, float)):
        ocr_conf = None
    if not text or best.get("is_legit") is not True or not is_vietnamese_plate(text):
        return PlateReading(PlateStatus.UNREADABLE, None, det_conf, ocr_conf)
    return PlateReading(PlateStatus.READ, text, det_conf, ocr_conf)


class PlateClient:
    def __init__(self, base_url, timeout_s=10.0, transport=None):
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout_s,
            transport=transport,
            trust_env=False,
        )

    def recognize(self, png):
        try:
            response = self._client.post(
                "/api/plates",
                files={"image_file": ("roi.png", png, "image/png")},
            )
            response.raise_for_status()
            return interpret_response(response.json())
        except (httpx.HTTPError, ValueError):
            return UNAVAILABLE


class PlateTracker:
    """Giữ biển số READ mới nhất từng ô; order lớn hơn nghĩa là khung nhận sau."""

    def __init__(self):
        self.latest = {}
        self.status = {}
        self._newest = {}

    def update(self, slot, order, reading):
        """Trả về True khi reading trở thành biển số mới nhất của ô."""
        if reading.status is PlateStatus.OCR_UNAVAILABLE:
            return False
        if order < self._newest.get(slot, -1):
            return False
        self._newest[slot] = order
        self.status[slot] = reading.status
        if reading.status is not PlateStatus.READ:
            return False
        self.latest[slot] = reading
        return True


class OcrQueue:
    """Hàng đợi có giới hạn; đầy thì bỏ phần tử cũ nhất."""

    def __init__(self, maxsize):
        self._maxsize = maxsize
        self._items = deque()
        self._ready = threading.Condition()
        self.dropped = 0

    def put(self, item):
        with self._ready:
            old = None
            if len(self._items) >= self._maxsize:
                old = self._items.popleft()
                self.dropped += 1
            self._items.append(item)
            self._ready.notify()
            return old

    def get(self, timeout):
        with self._ready:
            if not self._items and timeout:
                self._ready.wait(timeout)
            return self._items.popleft() if self._items else None
