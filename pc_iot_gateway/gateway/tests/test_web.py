import io
from contextlib import ExitStack
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from test_core import ROIS, FakeCoreIot, FakePlates, FakeUart

from parking_gateway.config import Config
from parking_gateway.core import GatewayCore
from parking_gateway.plates import PlateReading, PlateStatus
from parking_gateway.protocol import FrameId
from parking_gateway.storage import Storage
from parking_gateway.web import create_app

LOCAL = ("127.0.0.1", 50000)
REMOTE = ("192.168.1.50", 50000)
TOKEN = "s3cret"


def jpeg():
    out = io.BytesIO()
    Image.new("RGB", (64, 48)).save(out, "JPEG")
    return out.getvalue()


# Đúng bộ header firmware Sensor gửi (sensor_camera_firmware/main/network/gateway_client.c)
HEADERS = {
    "Content-Type": "image/jpeg",
    "X-Device-Token": TOKEN,
    "X-Device-Id": "sensor-01",
    "X-Frame-Id": "42",
    "X-Command-Id": "0",
    "X-Occupancy": "EFE",
}


@pytest.fixture
def make_rig(tmp_path):
    with ExitStack() as stack:
        count = 0

        def build(client=LOCAL, **overrides):
            nonlocal count
            count += 1
            data_dir = tmp_path / f"rig{count}"
            storage = Storage(data_dir, max_files=20)
            stack.callback(storage.close)
            uart = FakeUart()
            values = {"data_dir": data_dir, "max_image_bytes": 64 * 1024, "device_token": TOKEN, **overrides}
            config = Config(**values)
            plates = FakePlates(PlateReading(PlateStatus.NO_PLATE))
            coreiot = FakeCoreIot()
            core = GatewayCore(config, storage, uart, coreiot, plates, ROIS)
            http = stack.enter_context(TestClient(create_app(core, config), client=client))
            return SimpleNamespace(client=http, core=core, uart=uart, storage=storage, coreiot=coreiot)

        yield build


@pytest.fixture
def rig(make_rig):
    return make_rig()


def post(rig, data=None, **overrides):
    headers = {k: v for k, v in {**HEADERS, **overrides}.items() if v is not None}
    return rig.client.post("/api/frames", content=jpeg() if data is None else data, headers=headers)


def status(rig):
    return rig.client.get("/api/status").json()


def poll(rig):
    return rig.client.get("/api/device/command", headers={"X-Device-Token": TOKEN})


def ack(rig, command_id):
    return rig.client.post("/api/device/reset_ack", headers={"X-Device-Token": TOKEN, "X-Command-Id": str(command_id)})


def test_sensor_frame_returns_200_and_sets_slots(rig):
    response = post(rig)
    assert (response.status_code, response.json()) == (200, {"result": "accepted"})
    body = status(rig)
    assert {name: slot["state"] for name, slot in body["slots"].items()} == {
        "P1": "FREE",
        "P2": "OCCUPIED",
        "P3": "FREE",
    }
    assert body["slots"]["P2"]["conf"] == 1.0
    assert (body["frame_id"]["node_id"], body["frame_id"]["frame_seq"]) == (1, 42)
    assert body["data_quality"] == "OK"
    assert body["sensor"]["last"]["device_id"] == "sensor-01"
    assert body["sensor"]["last"]["occupancy"] == "EFE"


def test_missing_occupancy_marks_all_slots_unknown(rig):
    assert post(rig, **{"X-Occupancy": None}).status_code == 200
    body = status(rig)
    assert {slot["state"] for slot in body["slots"].values()} == {"UNKNOWN"}
    assert body["data_quality"] == "UNKNOWN"


def test_occupancy_feeds_alarm_and_telemetry(rig):
    for seq in range(1, 4):
        post(rig, **{"X-Frame-Id": str(seq), "X-Occupancy": "FFF"})
    assert status(rig)["alarm"]["active"] is True
    assert rig.coreiot.telemetry[-1]["parking_full"] is True
    assert rig.coreiot.telemetry[-1]["P1"] == "OCCUPIED"


def test_frame_id_not_increasing_opens_new_session(rig):
    post(rig, **{"X-Frame-Id": "5"})
    first = status(rig)["frame_id"]
    post(rig, **{"X-Frame-Id": "6"})
    assert status(rig)["frame_id"]["boot_id"] == first["boot_id"]
    response = post(rig, **{"X-Frame-Id": "1"})  # Sensor khởi động lại, đếm lại từ 1
    assert response.json()["result"] == "accepted"
    restarted = status(rig)["frame_id"]
    assert restarted["boot_id"] != first["boot_id"]
    assert restarted["frame_seq"] == 1


def test_explicit_boot_id_is_used_and_duplicates_detected(rig):
    assert post(rig, **{"X-Boot-Id": "7"}).json()["result"] == "accepted"
    assert status(rig)["frame_id"] == {"node_id": 1, "boot_id": 7, "frame_seq": 42}
    assert post(rig, **{"X-Boot-Id": "7"}).json()["result"] == "duplicate"


def test_node_id_comes_from_config(make_rig):
    rig = make_rig(node_id=3)
    post(rig)
    assert status(rig)["frame_id"]["node_id"] == 3


def test_period_and_age_headers_are_optional(rig):
    calls = []
    original = rig.core.ingest_frame
    rig.core.ingest_frame = lambda *args: calls.append(args[2:]) or original(*args)
    post(rig, **{"X-Frame-Id": "1"})
    post(rig, **{"X-Frame-Id": "2", "X-Capture-Period-Ms": "2500", "X-Image-Age-Ms": "300"})
    assert calls == [(0, 5.0), (300, 2.5)]


def test_frame_rejects_wrong_content_type(rig):
    assert post(rig, **{"Content-Type": "application/octet-stream"}).status_code == 415


@pytest.mark.parametrize("name", ["X-Device-Id", "X-Frame-Id"])
def test_frame_requires_device_and_frame_id(rig, name):
    assert post(rig, **{name: None}).status_code == 400


@pytest.mark.parametrize(
    "override",
    [
        {"X-Frame-Id": "0"},
        {"X-Frame-Id": "abc"},
        {"X-Frame-Id": "-1"},
        {"X-Frame-Id": "4294967296"},
        {"X-Device-Id": "bad id"},
        {"X-Device-Id": "x" * 49},
        {"X-Occupancy": "EFX"},
        {"X-Occupancy": "EEEE"},
        {"X-Occupancy": "efe"},
        {"X-Command-Id": "-1"},
        {"X-Boot-Id": "abc"},
        {"X-Image-Age-Ms": "-5"},
        {"X-Capture-Period-Ms": "0"},
        {"X-Capture-Period-Ms": "2.5"},
        {"X-Capture-Period-Ms": "3600001"},
    ],
)
def test_frame_rejects_bad_header_values(rig, override):
    assert post(rig, **override).status_code == 400


def test_frame_rejects_bad_markers_and_empty(rig):
    assert post(rig, data=b"not a jpeg").status_code == 400
    assert post(rig, data=jpeg()[:-2]).status_code == 400
    assert post(rig, data=b"").status_code == 400


def test_frame_accepts_trailing_zero_padding(rig):
    assert post(rig, data=jpeg() + b"\x00\x00").status_code == 200


def test_frame_rejects_oversize(rig):
    assert post(rig, data=b"\xff\xd8\xff" + b"0" * (64 * 1024) + b"\xff\xd9").status_code == 413


@pytest.mark.parametrize("token", [None, "", "wrong"])
def test_device_paths_need_token(rig, token):
    headers = {} if token is None else {"X-Device-Token": token}
    assert post(rig, **{"X-Device-Token": token}).status_code == 401
    assert rig.client.get("/api/device/command", headers=headers).status_code == 401
    assert rig.client.post("/api/device/reset_ack", headers={**headers, "X-Command-Id": "1"}).status_code == 401
    assert status(rig)["sensor"]["last"] is None


def test_empty_device_token_disables_check(make_rig):
    rig = make_rig(device_token="")
    assert post(rig, **{"X-Device-Token": None}).status_code == 200


def test_web_ui_is_local_only_but_device_api_is_open(make_rig):
    rig = make_rig(client=REMOTE)
    for method, path in [
        ("GET", "/"),
        ("GET", "/api/status"),
        ("GET", "/api/frames/latest"),
        ("GET", "/api/history"),
        ("GET", "/api/commands/x"),
        ("POST", "/api/gate"),
        ("POST", "/api/sensor/capture"),
        ("GET", "/docs"),
    ]:
        assert rig.client.request(method, path).status_code == 403, path
    assert rig.uart.of_type("command") == []
    assert post(rig).status_code == 200
    assert poll(rig).text == "0"


def test_capture_command_round_trip(rig):
    assert poll(rig).text == "0"
    created = rig.client.post("/api/sensor/capture")
    assert created.status_code == 202
    command_id = created.json()["command_id"]
    response = poll(rig)
    assert response.text == str(command_id)
    assert response.headers["content-type"].startswith("text/plain")
    assert rig.client.post("/api/sensor/reset").status_code == 409  # mỗi lần chỉ một lệnh chờ
    assert status(rig)["sensor"]["command"]["kind"] == "capture"
    post(rig, **{"X-Command-Id": str(command_id + 1)})  # mã khác không xóa lệnh
    assert poll(rig).text == str(command_id)
    assert post(rig, **{"X-Frame-Id": "43", "X-Command-Id": str(command_id)}).status_code == 200
    assert poll(rig).text == "0"
    assert status(rig)["sensor"]["command"] is None


def test_reset_command_and_ack_open_new_session(rig):
    post(rig, **{"X-Frame-Id": "10"})
    boot = status(rig)["frame_id"]["boot_id"]
    command_id = rig.client.post("/api/sensor/reset").json()["command_id"]
    assert poll(rig).text == f"R{command_id}"
    assert ack(rig, command_id + 1).status_code == 409
    assert rig.client.post("/api/device/reset_ack", headers={"X-Device-Token": TOKEN}).status_code == 400
    assert ack(rig, command_id).status_code == 200
    assert poll(rig).text == "0"
    assert ack(rig, command_id).status_code == 409
    post(rig, **{"X-Frame-Id": "11"})  # số khung vẫn tăng nhưng đã reset nên là phiên mới
    assert status(rig)["frame_id"]["boot_id"] != boot


def test_unknown_sensor_command_is_rejected(rig):
    assert rig.client.post("/api/sensor/reboot").status_code == 422


def test_status_endpoint(rig):
    post(rig, **{"X-Occupancy": "EEE"})  # trạng thái ô chỉ đến từ X-Occupancy
    body = status(rig)
    assert body["slots"]["P2"]["state"] == "FREE"
    assert set(body["connections"]) >= {"uart", "coreiot", "coreiot_enabled", "plate_service"}
    assert body["gate"] == "UNKNOWN"  # chưa có lệnh nào nên chưa có command_result
    assert "yolouno" not in body


def test_gate_in_status_follows_command_result(rig):
    command_id = rig.client.post("/api/gate", json={"action": "OPEN"}).json()["command_id"]
    rig.core.on_uart_message({"type": "command_result", "command_id": command_id, "result": "APPLIED", "gate": "OPEN"})
    assert status(rig)["gate"] == "OPEN"


def test_gate_flow(rig):
    response = rig.client.post("/api/gate", json={"action": "OPEN"})
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "PENDING"
    assert rig.client.get(f"/api/commands/{body['command_id']}").json()["status"] == "PENDING"
    rig.core.on_uart_message(
        {"type": "command_result", "command_id": body["command_id"], "result": "APPLIED", "gate": "OPEN"}
    )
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


def test_html_page_has_slots_and_buttons(rig):
    response = rig.client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    for marker in ("P1", "P2", "P3", "/api/status", "/api/gate", "/api/sensor/capture", "Chụp ngay"):
        assert marker in response.text


def test_config_exposes_rois_and_thresholds_without_secrets(make_rig):
    rig = make_rig(coreiot_token="mqtt-secret")
    response = rig.client.get("/api/config")
    assert response.status_code == 200
    body = response.json()
    assert body["slots"] == ["P1", "P2", "P3"]
    assert set(body["rois"]) == {"P1", "P2", "P3"}
    assert set(body["rois"]["P1"]) == {"x0", "y0", "x1", "y1"}
    assert body["alarm"] == {"high_pct": 80.0, "low_pct": 70.0, "required_observations": 2}
    assert body["device_token_set"] is True
    assert TOKEN not in response.text and "mqtt-secret" not in response.text


def test_config_and_frame_images_are_local_only(make_rig):
    rig = make_rig(client=REMOTE)
    assert rig.client.get("/api/config").status_code == 403
    assert rig.client.get("/api/frames/1/1/1.jpg").status_code == 403


def test_frame_image_by_frame_id(rig):
    assert rig.client.get("/api/frames/1/7/42.jpg").status_code == 404
    data = jpeg()
    assert post(rig, data=data, **{"X-Boot-Id": "7"}).status_code == 200
    response = rig.client.get("/api/frames/1/7/42.jpg")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content == data
    assert rig.client.get("/api/frames/1/7/4294967296.jpg").status_code == 400


def test_status_reports_uptime_and_capture_period(rig):
    post(rig, **{"X-Capture-Period-Ms": "2000"})
    body = status(rig)
    assert body["uptime_s"] >= 0
    assert body["period_s"] == 2.0


def test_dashboard_page_is_not_cached(rig):
    response = rig.client.get("/")
    assert response.headers["cache-control"] == "no-store"
    for marker in ("/api/config", "/api/history", "/api/sensor/reset", "/api/frames/latest", "Mở cổng", "Đóng cổng"):
        assert marker in response.text


def test_evidence_log_covers_t08_t09_t10(rig, caplog):
    import logging

    from parking_gateway import evidence

    caplog.set_level(logging.INFO, logger=evidence.LOGGER_NAME)
    rig.client.get("/")
    assert post(rig).status_code == 200
    rig.core.ocr_step()
    rig.client.post("/api/gate", json={"action": "OPEN"})
    records = [r for r in caplog.records if r.name == evidence.LOGGER_NAME]
    lines = [r.getMessage() for r in records]
    assert not any(line.startswith("[T") for line in lines)
    assert {r.criterion for r in records} == {"T08", "T09", "T10"}
    assert any(line.startswith("Mở giao diện") for line in lines)
    assert any(line.startswith("Nhận ảnh sensor-01") for line in lines)
    assert any(line.startswith("AI trên Gateway phân tích khung") for line in lines)
    assert any(line.startswith("Người vận hành bấm OPEN") for line in lines)
    assert any(line.startswith("Phân phối lệnh OPEN") for line in lines)


def test_evidence_log_file_handler(tmp_path):
    import logging

    from parking_gateway import evidence
    from parking_gateway.__main__ import setup_evidence_log

    path = setup_evidence_log(tmp_path)
    log = logging.getLogger(evidence.LOGGER_NAME)
    old_level = log.level
    log.setLevel(logging.INFO)
    try:
        evidence.log("T08", "thử %s", "ghi file")
    finally:
        handler = log.handlers[-1]
        log.removeHandler(handler)
        handler.close()
        log.setLevel(old_level)
    assert "thử ghi file" in path.read_text(encoding="utf-8")
