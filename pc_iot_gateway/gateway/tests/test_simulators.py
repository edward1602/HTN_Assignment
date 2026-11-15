import io

import pytest
from PIL import Image

from parking_gateway.plates import PlateStatus, crop_rois, interpret_response, load_rois
from parking_gateway.protocol import FrameId
from simulators.fake_hardware import FakeYolo, image_headers, make_jpeg, parse_pattern
from simulators.fake_plate_service import PLATES, classify_image


def test_parse_pattern():
    rows = parse_pattern("FOF,UUO")
    assert rows == [("FREE", "OCCUPIED", "FREE"), ("UNKNOWN", "UNKNOWN", "OCCUPIED")]


@pytest.mark.parametrize("bad", ["", "FO", "FOX", "FOFF"])
def test_parse_pattern_rejects_bad_rows(bad):
    with pytest.raises(ValueError):
        parse_pattern(bad)


def test_image_headers_always_carry_occupancy():
    headers = image_headers(FrameId(1, 7, 3), ("FREE", "OCCUPIED", "FREE"), 5)
    assert headers["X-Occupancy"] == "EFE"
    assert headers["X-Boot-Id"] == "7" and headers["X-Frame-Id"] == "3"


def test_image_headers_omit_occupancy_when_a_slot_unknown():
    headers = image_headers(FrameId(1, 7, 3), ("FREE", "UNKNOWN", "OCCUPIED"), 5)
    assert "X-Occupancy" not in headers


def test_fake_image_and_service_agree_through_example_rois():
    rois = load_rois("rois.example.json")
    crops = crop_rois(make_jpeg(("OCCUPIED", "FREE", "UNKNOWN")), rois)
    results = {slot: interpret_response(classify_image(Image.open(io.BytesIO(data)))) for slot, data in crops.items()}
    assert (results["P1"].status, results["P1"].plate) == (PlateStatus.READ, PLATES["P1"])
    assert results["P2"].status is PlateStatus.NO_PLATE
    assert results["P3"].status is PlateStatus.UNREADABLE


def test_each_slot_gets_its_own_plate():
    rois = load_rois("rois.example.json")
    crops = crop_rois(make_jpeg(("OCCUPIED", "OCCUPIED", "OCCUPIED")), rois)
    plates = {s: interpret_response(classify_image(Image.open(io.BytesIO(d)))).plate for s, d in crops.items()}
    assert plates == PLATES


def test_yolo_applies_command_and_reports():
    yolo = FakeYolo()
    replies = yolo.handle({"type": "command", "command_id": "c1", "action": "OPEN", "ttl_ms": 3000})
    assert replies == [{"type": "command_result", "command_id": "c1", "result": "APPLIED", "gate": "OPEN"}]


def test_yolo_does_not_reapply_duplicate_id():
    yolo = FakeYolo()
    yolo.handle({"type": "command", "command_id": "c1", "action": "OPEN", "ttl_ms": 3000})
    yolo.gate = "CLOSED"
    replies = yolo.handle({"type": "command", "command_id": "c1", "action": "OPEN", "ttl_ms": 3000})
    assert replies == [{"type": "command_result", "command_id": "c1", "result": "REJECTED", "gate": "CLOSED"}]


def test_yolo_answers_hello_with_hello_only():
    replies = FakeYolo().handle({"type": "hello", "role": "gateway", "session": 1})
    assert [m["type"] for m in replies] == ["hello"]
    assert replies[0]["gate"] == "CLOSED"


def test_yolo_auto_closes_like_t_wait_and_heartbeat_reports_it():
    now = [0.0]
    yolo = FakeYolo(auto_close_s=10, clock=lambda: now[0])
    yolo.handle({"type": "command", "command_id": "c1", "action": "OPEN", "ttl_ms": 3000})
    now[0] = 9.9
    assert yolo.tick() is False and yolo.heartbeat()["gate"] == "OPEN"
    now[0] = 10
    assert yolo.tick() is True
    assert yolo.heartbeat() == {"type": "heartbeat", "gate": "CLOSED"}
    assert yolo.tick() is False


def test_yolo_records_plate_result():
    yolo = FakeYolo()
    assert yolo.handle({"type": "plate_result", "slot": "P1", "plate": "X", "conf": 0.5}) == []
    assert yolo.plates["P1"] == "X"
