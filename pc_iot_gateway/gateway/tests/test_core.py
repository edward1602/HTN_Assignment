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
    sync_due = False

    def __init__(self):
        self.telemetry = []
        self.forced = []
        self.responses = []
        self.on_rpc = None

    def publish_telemetry(self, values, force=()):
        self.telemetry.append(values)
        self.forced.append(tuple(force))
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


OCCUPANCY = {"F": "E", "O": "F"}  # mẫu F/O (trống/có xe) -> X-Occupancy E/F của Sensor


def occupancy(pattern):
    """Mẫu F/O của test thành header X-Occupancy; None là thiếu header (cả ba ô UNKNOWN)."""
    return None if pattern is None else "".join(OCCUPANCY[c] for c in pattern)


def slots_msg(seq, pattern="OOO", boot=7, age_ms=0, conf=0.9):
    """Trạng thái ô mức thấp, dùng khi cần ô UNKNOWN riêng lẻ hoặc conf mà X-Occupancy không biểu diễn được."""
    names = ("P1", "P2", "P3")
    return {
        "frame_id": FrameId(1, boot, seq),
        "age_ms": age_ms,
        "slots": {n: SlotReading(MAP[c], conf) for n, c in zip(names, pattern)},
    }


@pytest.fixture
def rig(tmp_path, clock):
    storage = Storage(tmp_path, max_files=50)
    uart = FakeUart()
    coreiot = FakeCoreIot()
    plates = FakePlates(PlateReading(PlateStatus.READ, "51F-123.45", 0.9, 0.8))
    # feed_status cách nhau 10 s; trạng thái ô chỉ đến từ X-Occupancy của ảnh
    config = Config(data_dir=tmp_path, ocr_queue_size=2, period_s=10.0)
    core = GatewayCore(config, storage, uart, coreiot, plates, ROIS, clock=clock, wall=clock)
    yield SimpleNamespace(core=core, storage=storage, uart=uart, coreiot=coreiot, plates=plates, clock=clock)
    storage.close()


def feed_status(rig, seq, pattern="OOO", dt=10.0, boot=7, age_ms=0, period_s=None):
    """Sensor gửi ảnh khung seq kèm X-Occupancy (pattern F/O, None = thiếu header); trả về kết quả nhận ảnh."""
    rig.clock.advance(dt)
    return rig.core.ingest_sensor_frame(
        "cam", seq, jpeg(), boot_id=boot, occupancy=occupancy(pattern), age_ms=age_ms, period_s=period_s
    )


def feed_slots(rig, seq, pattern, dt=10.0, **kw):
    """Đưa thẳng trạng thái ô vào luồng ghép khung, không qua HTTP."""
    rig.clock.advance(dt)
    rig.core._on_slots(slots_msg(seq, pattern, **kw))


def test_image_and_occupancy_are_matched_and_stored(rig):
    fid = FrameId(1, 7, 1)
    assert feed_status(rig, 1, "OFO") == "accepted"
    row = rig.storage.get_frame(fid)
    assert row["quality"] == "COMPLETE"  # ảnh và X-Occupancy cùng một khung nên ghép ngay
    assert [row["slots"][n]["state"] for n in ("P1", "P2", "P3")] == ["OCCUPIED", "FREE", "OCCUPIED"]
    assert row["image_path"].endswith("1_7_1.jpg")


def test_duplicate_image_is_reported_and_not_counted_twice(rig):
    assert feed_status(rig, 1) == "accepted"
    assert feed_status(rig, 1, dt=0) == "duplicate"
    stats = rig.core.status()["stats"]
    assert stats["status_accepted"] == 1
    assert stats.get("status_duplicate", 0) == 0  # ảnh trùng không đưa trạng thái vào lần hai


def test_missing_occupancy_header_means_all_slots_unknown(rig):
    assert feed_status(rig, 1, None) == "accepted"
    status = rig.core.status()
    assert [status["slots"][n]["state"] for n in ("P1", "P2", "P3")] == ["UNKNOWN"] * 3
    assert status["data_quality"] == "UNKNOWN"
    assert status["summary"]["unknown"] == 3
    assert rig.storage.get_frame(FrameId(1, 7, 1))["quality"] == "COMPLETE"
    assert rig.coreiot.telemetry[-1]["P1"] == "UNKNOWN"


def test_occupancy_comes_only_from_http_header(rig):
    """Bản tin trạng thái ô kiểu cũ trên UART không còn tác dụng; X-Occupancy là nguồn duy nhất."""
    legacy = {"type": "slots", "frame_id": FrameId(1, 7, 1), "age_ms": 0, "slots": slots_msg(1, "OOO")["slots"]}
    rig.core.on_uart_message(legacy)
    assert rig.core.status()["data_quality"] == "NO_DATA"
    feed_status(rig, 1, "OFO")
    rig.core.on_uart_message(legacy)  # tới sau cùng khung: không ghi đè, không đếm lần hai
    status = rig.core.status()
    assert [status["slots"][n]["state"] for n in ("P1", "P2", "P3")] == ["OCCUPIED", "FREE", "OCCUPIED"]
    assert status["stats"]["status_accepted"] == 1


def test_missing_status_stored_after_ttl(rig):
    fid = FrameId(1, 7, 1)
    rig.core.ingest_frame(fid, jpeg(), 0, 10.0)  # ảnh không kèm trạng thái ô
    rig.clock.advance(15.1)
    rig.core.tick()
    assert rig.storage.get_frame(fid)["quality"] == "MISSING_STATUS"


def test_status_without_image_stored_as_missing_image_and_late_image_reported(rig):
    """Mức thấp: trạng thái ô tới mà ảnh không tới (matcher), ảnh tới muộn sau khi khung đã đóng."""
    other = FrameId(1, 7, 2)
    feed_slots(rig, 2, "OOO", dt=0)
    rig.clock.advance(16)
    rig.core.tick()
    assert rig.core.ingest_frame(other, jpeg(), 0, 10.0) == "late"
    assert rig.storage.get_frame(other)["quality"] == "MISSING_IMAGE"


def test_alarm_activates_once_and_duplicate_does_not_count(rig):
    feed_status(rig, 1)
    feed_status(rig, 1, dt=0)  # ảnh trùng khung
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
    feed_status(rig, 1, dt=0, period_s=1.0)
    feed_status(rig, 2, dt=1.6, period_s=1.0)
    assert rig.core.status()["alarm"]["active"] is False


def test_old_slots_do_not_overwrite_current(rig):
    feed_status(rig, 5, "OOO")
    feed_status(rig, 4, "FFF", dt=1)
    status = rig.core.status()
    assert status["slots"]["P1"]["state"] == "OCCUPIED"
    assert status["frame_id"]["frame_seq"] == 5


def test_status_summary_and_staleness(rig):
    feed_slots(rig, 1, "OFU", conf=0.4)  # ô UNKNOWN riêng lẻ không có trong X-Occupancy nên đưa thẳng vào luồng ghép
    status = rig.core.status()
    assert status["summary"] == {"free": 1, "occupied": 1, "unknown": 1, "occupancy_pct": pytest.approx(33.3, abs=0.1)}
    assert status["data_quality"] == "UNKNOWN"
    feed_status(rig, 2, "OFF")
    assert rig.core.status()["data_quality"] == "OK"
    assert rig.core.status()["slots"]["P1"]["conf"] == 1.0  # X-Occupancy chỉ có E/F nên conf cố định 1.0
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
    feed_status(rig, 1)
    rig.core.ocr_step()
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


def test_gate_open_follows_yolouno_result(rig):
    assert rig.coreiot.get_gate_open() is False  # chưa có lệnh nào: UNKNOWN coi như đóng
    rig.core.on_rpc("6", "OPEN")
    cmd_id = rig.uart.of_type("command")[0]["command_id"]
    rig.core.on_uart_message(
        {"type": "command_result", "command_id": cmd_id, "result": "APPLIED", "gate": "OPEN_WAIT"}
    )
    assert rig.coreiot.get_gate_open() is True


def test_heartbeat_gate_syncs_auto_close_to_coreiot(rig):
    # YoloUNO tự đóng sau T_WAIT_MS khi không có xe: không có command_result nào, chỉ heartbeat
    rig.core.on_uart_message({"type": "heartbeat", "gate": "OPEN_WAIT"})
    assert rig.core.status()["gate"] == "OPEN_WAIT"
    assert rig.coreiot.telemetry[-1]["gate_open"] is True
    sent = len(rig.coreiot.telemetry)
    rig.core.on_uart_message({"type": "heartbeat", "gate": "OPEN_WAIT"})
    assert len(rig.coreiot.telemetry) == sent  # không đổi thì không đẩy lại
    rig.core.on_uart_message({"type": "heartbeat", "gate": "CLOSED"})
    assert rig.coreiot.telemetry[-1]["gate"] == "CLOSED"
    assert rig.coreiot.telemetry[-1]["gate_open"] is False
    assert rig.core.gate_open() is False


def test_heartbeat_without_gate_keeps_state(rig):
    rig.core.on_uart_message({"type": "hello", "role": "yolouno", "gate": "EXIT_OPEN"})
    rig.core.on_uart_message({"type": "heartbeat"})
    assert rig.core.status()["gate"] == "EXIT_OPEN"
    assert rig.core.status()["gate_age_s"] == 0.0


def test_gate_age_grows_while_uart_is_down_and_hello_resyncs(rig):
    rig.core.on_uart_message({"type": "heartbeat", "gate": "OPEN_WAIT"})
    rig.uart.connected = False
    rig.core.on_uart_state(False)
    rig.clock.advance(12)
    assert rig.core.status()["gate_age_s"] == 12.0
    rig.uart.connected = True
    rig.core.on_uart_state(True)
    rig.core.on_uart_message({"type": "hello", "role": "yolouno", "gate": "CLOSED"})
    assert rig.core.status()["gate"] == "CLOSED"
    assert rig.coreiot.telemetry[-1]["gate_open"] is False


def test_rejected_close_resends_gate_so_switch_reverts(rig):
    rig.core.on_uart_message({"type": "heartbeat", "gate": "PASSING"})
    rig.core.on_rpc("9", "CLOSE")
    cmd_id = rig.uart.of_type("command")[0]["command_id"]
    rig.core.on_uart_message(
        {"type": "command_result", "command_id": cmd_id, "result": "REJECTED", "code": "REJECTED_BLOCKED", "gate": "PASSING"}
    )
    assert rig.coreiot.responses[-1][1]["status"] == "REJECTED"
    assert rig.coreiot.forced[-1] == ("gate", "gate_open", "gate_locked")
    assert rig.coreiot.telemetry[-1]["gate_open"] is True


def test_gate_locked_when_closed_and_no_free_slot(rig):
    feed_status(rig, 1, "OOO")
    rig.core.on_uart_message({"type": "heartbeat", "gate": "CLOSED"})
    assert rig.coreiot.telemetry[-1]["gate_locked"] is True
    rig.core.on_uart_message({"type": "heartbeat", "gate": "EXIT_OPEN"})  # đang mở: vẫn phải đóng được
    assert rig.coreiot.telemetry[-1]["gate_locked"] is False
    rig.core.on_uart_message({"type": "heartbeat", "gate": "CLOSED"})
    feed_status(rig, 2, "OFO")
    assert rig.coreiot.telemetry[-1]["gate_locked"] is False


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


def test_gate_is_unknown_before_any_command(rig):
    assert rig.core.status()["gate"] == "UNKNOWN"


def test_gate_updates_from_command_result(rig):
    cmd = rig.core.request_gate("OPEN", source="web")
    assert rig.core.status()["gate"] == "UNKNOWN"  # gửi lệnh chưa đổi trạng thái cổng
    rig.core.on_uart_message(
        {"type": "command_result", "command_id": cmd.command_id, "result": "APPLIED", "gate": "OPEN"}
    )
    assert rig.core.status()["gate"] == "OPEN"
    cmd = rig.core.request_gate("CLOSE", source="web")
    rig.core.on_uart_message(
        {"type": "command_result", "command_id": cmd.command_id, "result": "REJECTED", "gate": "OPEN_WAIT"}
    )
    assert rig.core.status()["gate"] == "OPEN_WAIT"  # kể cả khi lệnh bị từ chối, cổng theo gate YoloUNO báo
    assert rig.coreiot.telemetry[-1]["gate"] == "OPEN_WAIT"  # CoreIOT nhận trạng thái thật cho widget Switch
    assert rig.coreiot.telemetry[-1]["gate_open"] is True


def test_io_state_message_is_ignored_and_status_has_no_yolouno(rig):
    rig.core.on_uart_message({"type": "io_state", "gate": "OPEN", "mode": "AUTO", "uptime_s": 60})
    status = rig.core.status()
    assert status["gate"] == "UNKNOWN"
    assert "yolouno" not in status


def test_gate_survives_uart_loss(rig):
    cmd = rig.core.request_gate("OPEN", source="web")
    rig.core.on_uart_message(
        {"type": "command_result", "command_id": cmd.command_id, "result": "APPLIED", "gate": "OPEN"}
    )
    rig.uart.connected = False
    rig.core.on_uart_state(False)
    status = rig.core.status()
    assert status["gate"] == "OPEN" and status["connections"]["uart"] is False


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
    feed_status(rig, 1, "OFO")
    keys = set(rig.coreiot.telemetry[-1])
    assert {"P1", "P2", "P3", "free", "occupied", "unknown", "data_quality", "parking_full"} <= keys
    assert {"P1_plate", "P2_plate", "P3_plate", "last_plate"} <= keys
    assert {"gate", "gate_open"} <= keys  # widget Switch cổng đọc gate_open
    assert not {"occupancy_pct", "sampled_at", "data_age_s", "uart_connected", "plate_service_ok"} & keys
    assert not {"available", "pending", "gate_mode", "gate_denied", "gate_sensor_fault", "espnow_sensor_online"} & keys


def test_each_slot_plate_is_published(rig):
    feed_status(rig, 1, "OFO")
    tele = rig.coreiot.telemetry[-1]
    assert (tele["P1_plate"], tele["P2_plate"], tele["P3_plate"]) == ("", "", "")  # chưa OCR
    rig.core.ocr_step()
    tele = rig.coreiot.telemetry[-1]
    assert (tele["P1_plate"], tele["P2_plate"], tele["P3_plate"]) == ("51F-123.45", "", "51F-123.45")


def test_slot_plate_cleared_when_slot_becomes_free(rig):
    feed_status(rig, 1, "OOO")
    rig.core.ocr_step()
    assert rig.coreiot.telemetry[-1]["P2_plate"] == "51F-123.45"
    feed_status(rig, 2, "OFO")
    assert rig.coreiot.telemetry[-1]["P2_plate"] == ""


def test_tick_publishes_when_coreiot_wants_full_sync(rig):
    feed_status(rig, 1, "OFO")
    sent = len(rig.coreiot.telemetry)
    rig.core.tick()
    assert len(rig.coreiot.telemetry) == sent
    rig.coreiot.sync_due = True
    rig.core.tick()
    assert len(rig.coreiot.telemetry) == sent + 1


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
    feed_status(rig, 1, "FOF")
    rig.core.ocr_step()
    assert rig.plates.calls == 1
    rows = {r["slot"]: r["status"] for r in rig.storage.history(10)["plates"]}
    assert rows == {"P1": "NO_PLATE", "P2": "READ", "P3": "NO_PLATE"}
    assert rig.core.status()["connections"]["plate_service"] is True


def test_all_slots_read_when_state_is_from_another_frame(rig):
    feed_status(rig, 1, "FFF")
    feed_status(rig, 2, "FFF")  # trạng thái hiện tại đã sang khung 2 khi OCR mới tới khung 1
    rig.core.ocr_step()  # khung 1
    assert rig.plates.calls == 3


def test_all_slots_read_when_occupancy_header_missing(rig):
    feed_status(rig, 1, None)
    rig.core.ocr_step()
    assert rig.plates.calls == 3


def test_all_free_frame_does_not_touch_plate_service_health(rig):
    feed_status(rig, 1, "FFF")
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


def test_each_slot_plate_color_is_published(rig):
    from parking_gateway.plates import PlateColor

    feed_status(rig, 1, "OFO")
    tele = rig.coreiot.telemetry[-1]
    assert (tele["P1_plate_color"], tele["P2_plate_color"], tele["P3_plate_color"]) == ("", "", "")
    rig.plates.reading = PlateReading(PlateStatus.READ, "27A-73905", 0.9, 0.95, PlateColor.BLUE)
    rig.core.ocr_step()
    tele = rig.coreiot.telemetry[-1]
    assert (tele["P1_plate_color"], tele["P2_plate_color"], tele["P3_plate_color"]) == ("BLUE", "", "BLUE")
    feed_status(rig, 2, "FFO")
    assert rig.coreiot.telemetry[-1]["P1_plate_color"] == ""


def test_status_reports_last_ocr_frame(rig):
    assert rig.core.status()["ocr_frame_id"] is None
    rig.core.ingest_frame(FrameId(1, 7, 5), jpeg(), 0, 10.0)
    rig.core.ocr_step()
    assert rig.core.status()["ocr_frame_id"] == FrameId(1, 7, 5).to_dict()


def test_config_has_no_occupancy_source_switch(monkeypatch, tmp_path):
    monkeypatch.setenv("OCCUPANCY_FROM_HTTP", "0")  # biến cũ bị bỏ qua, X-Occupancy luôn là nguồn trạng thái ô
    config = Config.from_env(env_file=None)
    assert not hasattr(config, "occupancy_from_http")
    storage = Storage(tmp_path, max_files=5)
    core = GatewayCore(config, storage, FakeUart(), FakeCoreIot(), None, ROIS)
    assert "occupancy_from_http" not in core.settings()
    storage.close()
