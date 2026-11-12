import io
from types import SimpleNamespace

import pytest
from PIL import Image

from parking_gateway.commands import CommandStatus
from parking_gateway.config import Config
from parking_gateway.core import GatewayCore
from parking_gateway.plates import PlateReading, PlateStatus
from parking_gateway.protocol import FrameId, SlotReading, SlotState
from parking_gateway.storage import Storage

ROIS = {"P1": (0, 0, 0.3, 1), "P2": (0.3, 0, 0.6, 1), "P3": (0.6, 0, 1, 1)}
MAP = {"F": SlotState.FREE, "O": SlotState.OCCUPIED, "U": SlotState.UNKNOWN}


def jpeg():
    out = io.BytesIO()
    Image.new("RGB", (64, 48)).save(out, "JPEG")
    return out.getvalue()


class FakeUart:
    def __init__(self):
        self.connected = True
        self.sent = []
        self.on_message = None
        self.on_state = None

    def send(self, msg):
        self.sent.append(msg)
        return self.connected

    def start(self):
        pass

    def stop(self):
        pass

    def of_type(self, kind):
        return [m for m in self.sent if m["type"] == kind]


class FakeCoreIot:
    enabled = True
    connected = True

    def __init__(self):
        self.telemetry = []
        self.responses = []
        self.on_rpc = None

    def publish_telemetry(self, values):
        self.telemetry.append(values)
        return True

    def respond(self, request_id, payload):
        self.responses.append((request_id, payload))
        return True

    def start(self):
        pass

    def stop(self):
        pass


class FakePlates:
    def __init__(self, reading):
        self.reading = reading

        self.calls = 0

    def recognize(self, data):
        self.calls += 1
        return self.reading


def slots_msg(seq, pattern="OOO", boot=7, age_ms=0):
    names = ("P1", "P2", "P3")
    return {
        "type": "slots",
        "frame_id": FrameId(1, boot, seq),
        "age_ms": age_ms,
        "slots": {n: SlotReading(MAP[c], 0.9) for n, c in zip(names, pattern)},
    }


@pytest.fixture
def rig(tmp_path, clock):
    storage = Storage(tmp_path, max_files=50)
    uart = FakeUart()
    coreiot = FakeCoreIot()
    plates = FakePlates(PlateReading(PlateStatus.READ, "51F-123.45", 0.9, 0.8))
    config = Config(data_dir=tmp_path, ocr_queue_size=2, period_s=10.0)  # feed_status cách nhau 10 s
    core = GatewayCore(config, storage, uart, coreiot, plates, ROIS, clock=clock, wall=clock)
    yield SimpleNamespace(core=core, storage=storage, uart=uart, coreiot=coreiot, plates=plates, clock=clock)
    storage.close()


def feed_status(rig, seq, pattern="OOO", dt=10.0, **kw):
    rig.clock.advance(dt)
    rig.core.on_uart_message(slots_msg(seq, pattern, **kw))


def test_image_and_status_are_matched_and_stored(rig):
    fid = FrameId(1, 7, 1)
    assert rig.core.ingest_frame(fid, jpeg(), age_ms=100, period_s=10.0) == "accepted"
    rig.core.on_uart_message(slots_msg(1))
    row = rig.storage.get_frame(fid)
    assert row["quality"] == "COMPLETE"
    assert row["slots"]["P1"]["state"] == "OCCUPIED"
    assert row["image_path"].endswith("1_7_1.jpg")


def test_duplicate_and_late_image_are_reported(rig):
    fid = FrameId(1, 7, 1)
    rig.core.ingest_frame(fid, jpeg(), 0, 10.0)
    assert rig.core.ingest_frame(fid, jpeg(), 0, 10.0) == "duplicate"
    other = FrameId(1, 7, 2)
    rig.core.on_uart_message(slots_msg(2))
    rig.clock.advance(16)
    rig.core.tick()
    assert rig.core.ingest_frame(other, jpeg(), 0, 10.0) == "late"
    assert rig.storage.get_frame(other)["quality"] == "MISSING_IMAGE"


def test_missing_status_stored_after_ttl(rig):
    fid = FrameId(1, 7, 1)
    rig.core.ingest_frame(fid, jpeg(), 0, 10.0)
    rig.clock.advance(15.1)
    rig.core.tick()
    assert rig.storage.get_frame(fid)["quality"] == "MISSING_STATUS"


def test_alarm_activates_once_and_duplicate_does_not_count(rig):
    feed_status(rig, 1)
    rig.core.on_uart_message(slots_msg(1))
    assert rig.core.status()["alarm"]["active"] is False
    feed_status(rig, 2)
    feed_status(rig, 3)
    alarm = rig.core.status()["alarm"]
    assert (alarm["active"], alarm["activations"]) == (True, 1)
    assert alarm["events"][0]["event"] == "ACTIVATED"
    assert alarm["events"][0]["frame_id"]["frame_seq"] == 2
    assert rig.coreiot.telemetry[-1]["parking_full"] is True


def test_alarm_clears_after_two_low(rig):
    feed_status(rig, 1)
    feed_status(rig, 2)
    feed_status(rig, 3, "OOF")
    feed_status(rig, 4, "FFF")
    alarm = rig.core.status()["alarm"]
    assert (alarm["active"], alarm["clears"]) == (False, 1)
    assert rig.coreiot.telemetry[-1]["parking_full"] is False


def test_header_period_feeds_alarm_gap_limit(rig):
    rig.core.ingest_frame(FrameId(1, 7, 1), jpeg(), 0, 1.0)
    feed_status(rig, 1, dt=0)
    feed_status(rig, 2, dt=1.6)
    assert rig.core.status()["alarm"]["active"] is False


def test_old_slots_do_not_overwrite_current(rig):
    feed_status(rig, 5, "OOO")
    feed_status(rig, 4, "FFF", dt=1)
    status = rig.core.status()
    assert status["slots"]["P1"]["state"] == "OCCUPIED"
    assert status["frame_id"]["frame_seq"] == 5


def test_status_summary_and_staleness(rig):
    feed_status(rig, 1, "OFU")
    status = rig.core.status()
    assert status["summary"] == {"free": 1, "occupied": 1, "unknown": 1, "occupancy_pct": pytest.approx(33.3, abs=0.1)}
    assert status["data_quality"] == "UNKNOWN"
    feed_status(rig, 2, "OFF")
    assert rig.core.status()["data_quality"] == "OK"
    rig.clock.advance(30.1)
    rig.core.tick()
    status = rig.core.status()
    assert status["data_quality"] == "STALE"
    assert status["slots"]["P1"]["state"] == "OCCUPIED"


def test_status_before_any_data(rig):
    status = rig.core.status()
    assert status["data_quality"] == "NO_DATA"
    assert status["slots"]["P1"]["state"] == "UNKNOWN"


def test_ocr_read_is_saved_sent_and_published(rig):
    fid = FrameId(1, 7, 1)
    rig.core.ingest_frame(fid, jpeg(), 0, 10.0)
    assert rig.core.ocr_step() is True
    rows = rig.storage.history(10)["plates"]
    assert {r["slot"] for r in rows} == {"P1", "P2", "P3"}
    assert all(r["status"] == "READ" for r in rows)
    sent = rig.uart.of_type("plate_result")
    assert len(sent) == 3
    assert sent[0]["frame_id"] == fid
    assert sent[0]["plate"] == "51F-123.45"
    assert rig.coreiot.telemetry[-1]["last_plate"] == "51F-123.45"
    assert rig.core.status()["plates"]["P1"]["plate"] == "51F-123.45"
    assert rig.core.status()["plates"]["P1"]["frame_id"] == fid.to_dict()


def test_no_plate_is_saved_but_not_sent(rig):
    rig.plates.reading = PlateReading(PlateStatus.NO_PLATE)
    rig.core.ingest_frame(FrameId(1, 7, 1), jpeg(), 0, 10.0)
    rig.core.ocr_step()
    assert {r["status"] for r in rig.storage.history(10)["plates"]} == {"NO_PLATE"}
    assert rig.uart.of_type("plate_result") == []
    assert rig.core.status()["plates"]["P1"]["plate"] is None


def test_service_failure_marks_unavailable_and_status_still_works(rig):
    rig.plates.reading = PlateReading(PlateStatus.OCR_UNAVAILABLE)
    rig.core.ingest_frame(FrameId(1, 7, 1), jpeg(), 0, 10.0)
    rig.core.ocr_step()
    rig.core.on_uart_message(slots_msg(1))
    assert {r["status"] for r in rig.storage.history(10)["plates"]} == {"OCR_UNAVAILABLE"}
    assert rig.core.status()["connections"]["plate_service"] is False
    assert rig.core.status()["slots"]["P1"]["state"] == "OCCUPIED"


def test_corrupt_jpeg_marks_unavailable(rig):
    rig.core.ingest_frame(FrameId(1, 7, 1), b"\xff\xd8\xff bad \xff\xd9", 0, 10.0)
    assert rig.core.ocr_step() is True
    assert {r["status"] for r in rig.storage.history(10)["plates"]} == {"OCR_UNAVAILABLE"}


def test_ocr_queue_drops_oldest_frame(rig):
    for seq in (1, 2, 3):
        rig.core.ingest_frame(FrameId(1, 7, seq), jpeg(), 0, 10.0)
    rig.core.ocr_step()
    rig.core.ocr_step()
    assert rig.core.ocr_step() is False
    assert {r["frame_id"]["frame_seq"] for r in rig.storage.history(10)["plates"]} == {2, 3}
    assert rig.core.status()["stats"]["ocr_dropped"] == 1


def test_gate_command_round_trip(rig):
    cmd = rig.core.request_gate("OPEN", source="web")
    assert rig.uart.of_type("command")[0]["command_id"] == cmd.command_id
    assert rig.storage.get_command(cmd.command_id)["status"] == "PENDING"
    rig.core.on_uart_message(
        {"type": "command_result", "command_id": cmd.command_id, "result": "APPLIED", "gate": "OPEN"}
    )
    assert cmd.status is CommandStatus.APPLIED
    assert rig.storage.get_command(cmd.command_id)["status"] == "APPLIED"
    assert rig.core.status()["gate"] == "OPEN"


def test_rpc_response_waits_for_real_result(rig):
    rig.core.on_rpc("5", "OPEN")
    assert rig.coreiot.responses == []
    cmd_id = rig.uart.of_type("command")[0]["command_id"]
    rig.core.on_uart_message({"type": "command_result", "command_id": cmd_id, "result": "APPLIED", "gate": "OPEN"})
    assert rig.coreiot.responses == [("5", {"command_id": cmd_id, "status": "APPLIED", "gate": "OPEN", "code": None})]


def test_rpc_timeout_is_answered(rig):
    rig.core.on_rpc("5", "OPEN")
    rig.clock.advance(4)
    rig.core.tick()
    assert rig.coreiot.responses[0][1]["status"] == "TIMEOUT"


def test_rpc_offline_answers_immediately_and_sends_nothing(rig):
    rig.uart.connected = False
    rig.core.on_rpc("5", "CLOSE")
    assert rig.coreiot.responses[0][1]["status"] == "UART_OFFLINE"
    assert rig.uart.of_type("command") == []


def test_uart_loss_finishes_pending_command(rig):
    cmd = rig.core.request_gate("OPEN", source="web")
    rig.uart.connected = False
    rig.core.on_uart_state(False)
    assert rig.storage.get_command(cmd.command_id)["status"] == "UART_OFFLINE"
    assert rig.core.status()["connections"]["uart"] is False


def test_io_state_updates_gate(rig):
    rig.core.on_uart_message({"type": "io_state", "gate": "OPEN"})
    assert rig.core.status()["gate"] == "OPEN"
    assert rig.coreiot.telemetry[-1]["gate"] == "OPEN"


# io_state đúng như YoloUNO (TV2, status.cpp) gửi
TV2_IO_STATE = {
    "type": "io_state",
    "gate": "OPEN_WAIT",
    "servo": "MOVING",
    "mode": "AUTO",
    "free": 2,
    "pending": 1,
    "available": 1,
    "denied": False,
    "f_in": True,
    "f_out": False,
    "f_in_fault": False,
    "f_out_fault": True,
    "entries": 4,
    "exits": 3,
    "sensor_online": True,
    "pc_online": True,
    "uptime_s": 60,
    "mock": False,
    "leds": ["ON", "OFF", "BLINK"],
}


def test_io_state_keeps_yolouno_fields(rig):
    rig.core.on_uart_message(dict(TV2_IO_STATE, available="1", entries=True))
    io = rig.core.status()["yolouno"]
    assert io["mode"] == "AUTO" and io["pending"] == 1 and io["f_out_fault"] is True
    assert "available" not in io and "entries" not in io  # sai kiểu thì bỏ
    assert "leds" not in io and "pc_online" not in io
    rig.core.on_uart_message(TV2_IO_STATE)
    tele = rig.coreiot.telemetry[-1]
    assert (tele["available"], tele["pending"], tele["gate_mode"], tele["gate"]) == (1, 1, "AUTO", "OPEN_WAIT")
    assert (tele["gate_denied"], tele["gate_sensor_fault"], tele["espnow_sensor_online"]) == (False, True, True)


def test_io_state_cleared_when_uart_lost(rig):
    rig.core.on_uart_message(TV2_IO_STATE)
    rig.uart.connected = False
    rig.core.on_uart_state(False)
    assert rig.core.status()["yolouno"] is None
    assert rig.coreiot.telemetry[-1]["available"] is None


def test_command_result_code_is_kept(rig):
    rig.core.on_rpc("7", "OPEN")
    cmd_id = rig.uart.of_type("command")[0]["command_id"]
    rig.core.on_uart_message(
        {
            "type": "command_result",
            "command_id": cmd_id,
            "result": "REJECTED",
            "code": "REJECTED_FULL",
            "duplicate": False,
            "gate": "CLOSED",
        }
    )
    assert rig.storage.get_command(cmd_id)["code"] == "REJECTED_FULL"
    assert rig.coreiot.responses[-1][1]["code"] == "REJECTED_FULL"


def test_telemetry_has_design_keys(rig):
    feed_status(rig, 1, "OFU")
    keys = set(rig.coreiot.telemetry[-1])
    assert {"P1", "P2", "P3", "free", "occupied", "unknown", "occupancy_pct", "data_quality", "data_age_s"} <= keys
    assert {"last_plate", "gate", "uart_connected", "parking_full"} <= keys


def test_config_reads_env_and_hides_token(monkeypatch):
    monkeypatch.setenv("COREIOT_TOKEN", "tok-secret")
    monkeypatch.setenv("UART_PORT", "COM5")
    monkeypatch.setenv("PERIOD_S", "2.5")
    config = Config.from_env(env_file=None)
    assert (config.coreiot_token, config.uart_port, config.period_s) == ("tok-secret", "COM5", 2.5)
    assert "tok-secret" not in repr(config)


def test_config_roi_scale_defaults_to_one_and_is_bounded(monkeypatch):
    monkeypatch.delenv("ROI_SCALE", raising=False)
    assert Config.from_env(env_file=None).roi_scale == 1
    monkeypatch.setenv("ROI_SCALE", "2")
    assert Config.from_env(env_file=None).roi_scale == 2
    for bad in ("0", "5"):
        monkeypatch.setenv("ROI_SCALE", bad)
        with pytest.raises(ValueError):
            Config.from_env(env_file=None)


def test_free_slots_skip_ocr_when_state_of_same_frame_is_known(rig):
    rig.core.on_uart_message(slots_msg(1, "FOF"))
    rig.core.ingest_frame(FrameId(1, 7, 1), jpeg(), 0, 10.0)
    rig.core.ocr_step()
    assert rig.plates.calls == 1
    rows = {r["slot"]: r["status"] for r in rig.storage.history(10)["plates"]}
    assert rows == {"P1": "NO_PLATE", "P2": "READ", "P3": "NO_PLATE"}
    assert rig.core.status()["connections"]["plate_service"] is True


def test_all_slots_read_when_state_is_from_another_frame(rig):
    rig.core.on_uart_message(slots_msg(1, "FFF"))
    rig.core.ingest_frame(FrameId(1, 7, 2), jpeg(), 0, 10.0)
    rig.core.ocr_step()
    assert rig.plates.calls == 3


def test_all_free_frame_does_not_touch_plate_service_health(rig):
    rig.core.on_uart_message(slots_msg(1, "FFF"))
    rig.core.ingest_frame(FrameId(1, 7, 1), jpeg(), 0, 10.0)
    rig.core.ocr_step()
    assert rig.plates.calls == 0
    assert rig.core.status()["connections"]["plate_service"] is None


def test_plate_color_reaches_status_and_telemetry(rig):
    from parking_gateway.plates import PlateColor

    rig.plates.reading = PlateReading(PlateStatus.READ, "27A-73905", 0.9, 0.95, PlateColor.BLUE)
    rig.core.ingest_frame(FrameId(1, 7, 1), jpeg(), 0, 10.0)
    rig.core.ocr_step()
    assert rig.core.status()["plates"]["P1"]["color"] == "BLUE"
    assert rig.coreiot.telemetry[-1]["last_plate_color"] == "BLUE"
    assert {r["color"] for r in rig.storage.history(10)["plates"]} == {"BLUE"}


def test_status_reports_last_ocr_frame(rig):
    assert rig.core.status()["ocr_frame_id"] is None
    rig.core.ingest_frame(FrameId(1, 7, 5), jpeg(), 0, 10.0)
    rig.core.ocr_step()
    assert rig.core.status()["ocr_frame_id"] == FrameId(1, 7, 5).to_dict()
