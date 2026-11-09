import io

import pytest
from PIL import Image

from parking_gateway.plates import PlateStatus, crop_rois, interpret_response, load_rois
from parking_gateway.protocol import FrameId, encode_message, parse_message
from simulators.fake_hardware import FakeYolo, build_slots_message, make_jpeg, parse_pattern
from simulators.fake_plate_service import PLATES, classify_image


def test_parse_pattern():
    rows = parse_pattern("FOF,UUO")
    assert rows == [("FREE", "OCCUPIED", "FREE"), ("UNKNOWN", "UNKNOWN", "OCCUPIED")]


@pytest.mark.parametrize("bad", ["", "FO", "FOX", "FOFF"])
def test_parse_pattern_rejects_bad_rows(bad):
    with pytest.raises(ValueError):
        parse_pattern(bad)


def test_slots_message_parses_with_gateway_protocol():
    msg = build_slots_message(FrameId(1, 7, 3), ("FREE", "OCCUPIED", "UNKNOWN"))
    parsed = parse_message(encode_message(msg).rstrip(b"\n"))
    assert parsed["slots"]["P2"].state.value == "OCCUPIED"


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
    assert replies[0] == {"type": "command_result", "command_id": "c1", "result": "APPLIED", "gate": "OPEN"}
    assert replies[1] == {"type": "io_state", "gate": "OPEN"}


def test_yolo_does_not_reapply_duplicate_id():
    yolo = FakeYolo()
    yolo.handle({"type": "command", "command_id": "c1", "action": "OPEN", "ttl_ms": 3000})
    yolo.gate = "CLOSED"
    replies = yolo.handle({"type": "command", "command_id": "c1", "action": "OPEN", "ttl_ms": 3000})
    assert replies == [{"type": "command_result", "command_id": "c1", "result": "REJECTED", "gate": "CLOSED"}]


def test_yolo_answers_hello_with_state():
    replies = FakeYolo().handle({"type": "hello", "role": "gateway", "session": 1})
    assert [m["type"] for m in replies] == ["hello", "io_state"]


def test_yolo_records_plate_result():
    yolo = FakeYolo()
    assert yolo.handle({"type": "plate_result", "slot": "P1", "plate": "X", "conf": 0.5}) == []
    assert yolo.plates["P1"] == "X"
