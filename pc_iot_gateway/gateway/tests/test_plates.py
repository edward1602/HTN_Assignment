import io
import json

import httpx
import pytest
from PIL import Image

from parking_gateway.plates import (
    OcrQueue,
    PlateClient,
    PlateColor,
    PlateReading,
    PlateStatus,
    PlateTracker,
    classify_plate_color,
    crop_rois,
    interpret_response,
    load_rois,
)

ROIS = {"P1": (0.0, 0.0, 0.25, 1.0), "P2": (0.25, 0.0, 0.5, 0.5), "P3": (0.5, 0.5, 1.0, 1.0)}


def jpeg(size=(400, 200)):
    out = io.BytesIO()
    Image.new("RGB", size, (10, 20, 30)).save(out, "JPEG")
    return out.getvalue()


def plate(text="51F-123.45", det=0.9, ocr=0.8, legit=True):
    return {"detection_confidence": det, "ocr_text": text, "ocr_confidence": ocr, "is_legit": legit}


def test_load_rois_from_example_file():
    rois = load_rois("rois.example.json")
    assert set(rois) == {"P1", "P2", "P3"}
    assert all(0 <= v <= 1 for roi in rois.values() for v in roi)


@pytest.mark.parametrize(
    "bad",
    [
        {"P1": {"x0": 0, "y0": 0, "x1": 1, "y1": 1}},
        {slot: {"x0": 0.5, "y0": 0, "x1": 0.5, "y1": 1} for slot in ("P1", "P2", "P3")},
        {slot: {"x0": 0, "y0": 0, "x1": 1.2, "y1": 1} for slot in ("P1", "P2", "P3")},
    ],
)
def test_load_rois_rejects_invalid(tmp_path, bad):
    path = tmp_path / "rois.json"
    path.write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        load_rois(path)


@pytest.mark.parametrize("scale", [1, 2])
def test_crop_rois_uses_ratios_and_scale(scale):
    crops = crop_rois(jpeg(), ROIS, scale)
    sizes = {slot: Image.open(io.BytesIO(data)).size for slot, data in crops.items()}
    base = {"P1": (100, 200), "P2": (100, 100), "P3": (200, 100)}
    assert sizes == {slot: (w * scale, h * scale) for slot, (w, h) in base.items()}


def test_crop_rois_does_not_scale_by_default():
    sizes = {slot: Image.open(io.BytesIO(data)).size for slot, data in crop_rois(jpeg(), ROIS).items()}
    assert sizes["P1"] == (100, 200)


def test_crop_rois_returns_png_to_avoid_second_jpeg_compression():
    crops = crop_rois(jpeg(), ROIS)
    assert {Image.open(io.BytesIO(data)).format for data in crops.values()} == {"PNG"}


def test_crop_rois_rejects_corrupt_image():
    with pytest.raises(ValueError):
        crop_rois(b"\xff\xd8\xff garbage \xff\xd9", ROIS)


def test_no_plate():
    assert interpret_response({"plate_count": 0, "plates": []}).status is PlateStatus.NO_PLATE


def test_empty_text_is_unreadable():
    reading = interpret_response({"plate_count": 1, "plates": [plate(text="")]})
    assert (reading.status, reading.plate, reading.det_conf) == (PlateStatus.UNREADABLE, None, 0.9)


def test_not_legit_is_unreadable():
    reading = interpret_response({"plate_count": 1, "plates": [plate(legit=False)]})
    assert reading.status is PlateStatus.UNREADABLE


def test_read():
    reading = interpret_response({"plate_count": 1, "plates": [plate()]})
    assert reading == PlateReading(PlateStatus.READ, "51F-123.45", 0.9, 0.8)


@pytest.mark.parametrize("text", ["15A626.07", "51F-123.45", "51F-1234", "29-B1 123.45", "51LD-123.45"])
def test_vietnamese_plate_formats_are_read(text):
    reading = interpret_response({"plate_count": 1, "plates": [plate(text=text)]})
    assert (reading.status, reading.plate) == (PlateStatus.READ, text)


@pytest.mark.parametrize("text", ["g15A626.07", "250.6215K", "51F-123", "51F-1234567", "ABC-123.45", "5F-123.45"])
def test_legit_text_outside_vietnamese_format_is_unreadable(text):
    reading = interpret_response({"plate_count": 1, "plates": [plate(text=text)]})
    assert (reading.status, reading.plate, reading.ocr_conf) == (PlateStatus.UNREADABLE, None, 0.8)


def test_multiple_plates_pick_highest_detection():
    payload = {
        "plate_count": 2,
        "plates": [plate("51F-111.11", det=0.5), plate("51F-222.22", det=0.95), plate("51F-333.33", det=0.7)],
    }
    assert interpret_response(payload).plate == "51F-222.22"


def test_highest_detection_decides_even_if_unreadable():
    payload = {"plate_count": 2, "plates": [plate("AAA", det=0.5), plate("", det=0.95)]}
    assert interpret_response(payload).status is PlateStatus.UNREADABLE


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        {"plates": []},
        {"plate_count": 2, "plates": []},
        {"plate_count": 1, "plates": [{"ocr_text": "x"}]},
        {"plate_count": "1", "plates": [plate()]},
    ],
)
def test_malformed_payload_is_unavailable(payload):
    assert interpret_response(payload).status is PlateStatus.OCR_UNAVAILABLE


def test_client_posts_multipart_image_file():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["type"] = request.headers["content-type"]
        seen["body"] = request.content
        return httpx.Response(200, json={"plate_count": 1, "plates": [plate()]})

    client = PlateClient("http://127.0.0.1:8080/", transport=httpx.MockTransport(handler))
    assert client.recognize(b"PNGDATA").status is PlateStatus.READ
    assert seen["path"] == "/api/plates"
    assert seen["type"].startswith("multipart/form-data")
    assert b'name="image_file"' in seen["body"] and b"PNGDATA" in seen["body"]
    assert b'filename="roi.png"' in seen["body"] and b"Content-Type: image/png" in seen["body"]


@pytest.mark.parametrize(
    "handler",
    [
        lambda request: httpx.Response(500, json={}),
        lambda request: httpx.Response(200, content=b"not json"),
    ],
)
def test_client_error_responses_are_unavailable(handler):
    client = PlateClient("http://x", transport=httpx.MockTransport(handler))
    assert client.recognize(b"j").status is PlateStatus.OCR_UNAVAILABLE


def test_client_timeout_is_unavailable():
    def handler(request):
        raise httpx.ReadTimeout("slow")

    client = PlateClient("http://x", transport=httpx.MockTransport(handler))
    assert client.recognize(b"j").status is PlateStatus.OCR_UNAVAILABLE


def read(text):
    return PlateReading(PlateStatus.READ, text, 0.9, 0.8)


def test_tracker_older_result_does_not_overwrite_newer():
    tracker = PlateTracker()
    assert tracker.update("P1", 5, read("NEW")) is True
    assert tracker.update("P1", 4, read("OLD")) is False
    assert tracker.latest["P1"].plate == "NEW"


def test_tracker_slots_are_independent():
    tracker = PlateTracker()
    tracker.update("P1", 5, read("A"))
    assert tracker.update("P2", 4, read("B")) is True


def test_tracker_no_plate_keeps_last_read_but_blocks_older():
    tracker = PlateTracker()
    tracker.update("P1", 5, read("A"))
    assert tracker.update("P1", 6, PlateReading(PlateStatus.NO_PLATE)) is False
    assert tracker.latest["P1"].plate == "A"
    assert tracker.update("P1", 4, read("OLD")) is False


def test_tracker_unavailable_does_not_block_older_read():
    tracker = PlateTracker()
    assert tracker.update("P1", 6, PlateReading(PlateStatus.OCR_UNAVAILABLE)) is False
    assert tracker.update("P1", 5, read("A")) is True


def test_queue_drops_oldest_when_full():
    queue = OcrQueue(maxsize=2)
    assert queue.put("a") is None
    assert queue.put("b") is None
    assert queue.put("c") == "a"
    assert queue.dropped == 1
    assert [queue.get(0), queue.get(0), queue.get(0)] == ["b", "c", None]


def plate_png(background, text=(20, 20, 20), size=(200, 120), box=(40, 30, 160, 90)):
    """Ảnh ROI có biển màu `background` trong `box`, giữa biển có vạch ký tự."""
    image = Image.new("RGB", size, (150, 150, 155))
    plate_img = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), background)
    for x in range(10, plate_img.width - 10, 12):
        plate_img.paste(text, (x, 20, x + 4, plate_img.height - 20))
    image.paste(plate_img, box[:2])
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


BBOX = {"x1": 40, "y1": 30, "x2": 160, "y2": 90}


@pytest.mark.parametrize(
    ("background", "text", "expected"),
    [
        ((235, 235, 240), (20, 20, 20), PlateColor.WHITE),
        ((185, 190, 215), (40, 40, 50), PlateColor.WHITE),  # biển trắng bị camera ám xanh nhẹ
        ((40, 80, 170), (240, 240, 240), PlateColor.BLUE),
        ((95, 120, 165), (225, 225, 230), PlateColor.BLUE),  # xanh nhạt như ảnh OV2640 thật
        ((235, 190, 20), (20, 20, 20), PlateColor.YELLOW),
        ((200, 30, 35), (240, 240, 240), PlateColor.RED),
    ],
)
def test_classify_plate_color(background, text, expected):
    assert classify_plate_color(plate_png(background, text), BBOX) is expected


@pytest.mark.parametrize(
    ("data", "bbox"),
    [
        (b"not an image", BBOX),
        (None, BBOX),
        (b"", {"x1": 0}),
        (b"", None),
    ],
)
def test_classify_plate_color_bad_input_is_none(data, bbox):
    data = plate_png((40, 80, 170)) if data == b"" else data
    assert classify_plate_color(data, bbox) is None


def test_classify_plate_color_tiny_box_is_none():
    assert classify_plate_color(plate_png((40, 80, 170)), {"x1": 40, "y1": 30, "x2": 43, "y2": 32}) is None


def test_client_attaches_color_from_best_bbox():
    png = plate_png((40, 80, 170), (240, 240, 240))
    weak = {**plate(), "detection_confidence": 0.1, "bbox": {"x1": 0, "y1": 0, "x2": 30, "y2": 20}}
    best = {**plate(), "detection_confidence": 0.9, "bbox": BBOX}

    def handler(request):
        return httpx.Response(200, json={"plate_count": 2, "plates": [weak, best]})

    reading = PlateClient("http://x", transport=httpx.MockTransport(handler)).recognize(png)
    assert reading.status is PlateStatus.READ
    assert reading.color is PlateColor.BLUE


def test_client_no_plate_has_no_color():
    def handler(request):
        return httpx.Response(200, json={"plate_count": 0, "plates": []})

    reading = PlateClient("http://x", transport=httpx.MockTransport(handler)).recognize(plate_png((40, 80, 170)))
    assert reading.status is PlateStatus.NO_PLATE
    assert reading.color is None
