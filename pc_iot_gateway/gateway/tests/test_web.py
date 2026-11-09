import io
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from parking_gateway.config import Config
from parking_gateway.core import GatewayCore
from parking_gateway.plates import PlateReading, PlateStatus
from parking_gateway.protocol import FrameId, SlotReading, SlotState
from parking_gateway.storage import Storage
from parking_gateway.web import create_app
from test_core import ROIS, FakeCoreIot, FakePlates, FakeUart


def jpeg():
    out = io.BytesIO()
    Image.new("RGB", (64, 48)).save(out, "JPEG")
    return out.getvalue()


HEADERS = {
    "Content-Type": "image/jpeg",
    "X-Node-Id": "1",
    "X-Boot-Id": "7",
    "X-Frame-Seq": "42",
    "X-Image-Age-Ms": "200",
    "X-Period-S": "10",
}


@pytest.fixture
def rig(tmp_path):
    storage = Storage(tmp_path, max_files=20)
    uart = FakeUart()
    plates = FakePlates(PlateReading(PlateStatus.NO_PLATE))
    config = Config(data_dir=tmp_path, max_image_bytes=64 * 1024)
    core = GatewayCore(config, storage, uart, FakeCoreIot(), plates, ROIS)
    with TestClient(create_app(core, config)) as client:
        yield SimpleNamespace(client=client, core=core, uart=uart, storage=storage)
    storage.close()


def post(rig, data=None, **overrides):
    headers = {**HEADERS, **overrides}
    return rig.client.post("/api/frames", content=jpeg() if data is None else data, headers=headers)


def test_frame_accepted_then_duplicate(rig):
    first = post(rig)
    assert (first.status_code, first.json()["result"]) == (202, "accepted")
    assert post(rig).json()["result"] == "duplicate"


def test_frame_rejects_wrong_content_type(rig):
    assert post(rig, **{"Content-Type": "application/octet-stream"}).status_code == 415


@pytest.mark.parametrize("name", ["X-Node-Id", "X-Boot-Id", "X-Frame-Seq", "X-Image-Age-Ms", "X-Period-S"])
def test_frame_requires_each_header(rig, name):
    headers = {k: v for k, v in HEADERS.items() if k != name}
    response = rig.client.post("/api/frames", content=jpeg(), headers=headers)
    assert response.status_code == 400


@pytest.mark.parametrize(
    "override",
    [
        {"X-Frame-Seq": "abc"},
        {"X-Frame-Seq": "-1"},
        {"X-Node-Id": "4294967296"},
        {"X-Image-Age-Ms": "-5"},
        {"X-Period-S": "0"},
        {"X-Period-S": "nan"},
    ],
)
def test_frame_rejects_bad_header_values(rig, override):
    assert post(rig, **override).status_code == 400


def test_frame_rejects_bad_markers_and_empty(rig):
    assert post(rig, data=b"not a jpeg").status_code == 400
    assert post(rig, data=jpeg()[:-2]).status_code == 400
    assert post(rig, data=b"").status_code == 400


def test_frame_accepts_trailing_zero_padding(rig):
    assert post(rig, data=jpeg() + b"\x00\x00").status_code == 202


def test_frame_rejects_oversize(rig):
    assert post(rig, data=b"\xff\xd8\xff" + b"0" * (64 * 1024) + b"\xff\xd9").status_code == 413


def test_status_endpoint(rig):
    rig.core.on_uart_message(
        {
            "type": "slots",
            "frame_id": FrameId(1, 7, 42),
            "age_ms": 10,
            "slots": {n: SlotReading(SlotState.FREE, 0.9) for n in ("P1", "P2", "P3")},
        }
    )
    body = rig.client.get("/api/status").json()
    assert body["slots"]["P2"]["state"] == "FREE"
    assert set(body["connections"]) >= {"uart", "coreiot", "coreiot_enabled", "plate_service"}


def test_gate_flow(rig):
    response = rig.client.post("/api/gate", json={"action": "OPEN"})
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "PENDING"
    assert rig.client.get(f"/api/commands/{body['command_id']}").json()["status"] == "PENDING"
    rig.core.on_uart_message({"type": "command_result", "command_id": body["command_id"], "result": "APPLIED", "gate": "OPEN"})
    final = rig.client.get(f"/api/commands/{body['command_id']}").json()
    assert (final["status"], final["gate"], final["source"]) == ("APPLIED", "OPEN", "web")


def test_gate_rejects_bad_action(rig):
    assert rig.client.post("/api/gate", json={"action": "TOGGLE"}).status_code == 422


def test_gate_offline_returns_503_with_record(rig):
    rig.uart.connected = False
    response = rig.client.post("/api/gate", json={"action": "OPEN"})
    assert response.status_code == 503
    assert response.json()["status"] == "UART_OFFLINE"
    assert rig.client.get(f"/api/commands/{response.json()['command_id']}").json()["status"] == "UART_OFFLINE"


def test_unknown_command_is_404(rig):
    assert rig.client.get("/api/commands/nope").status_code == 404


def test_history_endpoint(rig):
    rig.storage.save_frame(FrameId(1, 7, 1), 1.0, 0, None, "MISSING_IMAGE")
    body = rig.client.get("/api/history", params={"limit": 5}).json()
    assert body["frames"][0]["quality"] == "MISSING_IMAGE"
    assert rig.client.get("/api/history", params={"limit": 100000}).status_code == 422


def test_latest_image_404_then_jpeg(rig):
    assert rig.client.get("/api/frames/latest").status_code == 404
    data = jpeg()
    post(rig, data=data)
    response = rig.client.get("/api/frames/latest")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content == data


def test_html_page_has_slots_and_gate_buttons(rig):
    response = rig.client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    for marker in ("P1", "P2", "P3", "/api/status", "/api/gate"):
        assert marker in response.text
