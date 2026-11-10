import pytest

from parking_gateway.__main__ import tls_options
from parking_gateway.config import BASE_DIR, Config
from parking_gateway.device import CAPTURE, RESET, BootSessions, DeviceCommands, occupancy_slots
from parking_gateway.protocol import FrameId, SlotReading, SlotState
from simulators.fake_hardware import image_headers


def test_occupancy_letters_map_to_slots():
    assert occupancy_slots("EFE") == {
        "P1": SlotReading(SlotState.FREE, 1.0),
        "P2": SlotReading(SlotState.OCCUPIED, 1.0),
        "P3": SlotReading(SlotState.FREE, 1.0),
    }
    assert {r.state for r in occupancy_slots(None).values()} == {SlotState.UNKNOWN}


def test_boot_session_kept_while_frame_id_increases(clock):
    sessions = BootSessions(node_id=1, wall=clock)
    first = sessions.resolve("cam", 1)
    assert sessions.resolve("cam", 2) == FrameId(1, first.boot_id, 2)
    assert sessions.resolve("cam", 9).boot_id == first.boot_id  # ảnh mất giữa chừng không mở phiên mới


def test_boot_session_restarts_when_frame_id_does_not_increase(clock):
    sessions = BootSessions(node_id=1, wall=clock)
    first = sessions.resolve("cam", 5).boot_id
    second = sessions.resolve("cam", 5).boot_id  # cùng giây đồng hồ vẫn ra boot_id khác
    third = sessions.resolve("cam", 1).boot_id
    assert first < second < third


def test_boot_sessions_are_per_device_and_explicit_boot_wins(clock):
    sessions = BootSessions(node_id=2, wall=clock)
    a, b = sessions.resolve("a", 3), sessions.resolve("b", 1)
    assert a.boot_id != b.boot_id
    assert sessions.resolve("a", 4).boot_id == a.boot_id
    assert sessions.resolve("a", 1, boot_id=77) == FrameId(2, 77, 1)


def test_boot_session_restart_and_wall_clock_base(clock):
    sessions = BootSessions(node_id=1, wall=clock)
    first = sessions.resolve("cam", 1).boot_id
    assert first == int(clock())  # theo giây đồng hồ thật nên không trùng giữa các lần chạy Gateway
    sessions.restart()
    assert sessions.resolve("cam", 2).boot_id != first


def test_device_command_single_pending_and_poll_text(clock):
    commands = DeviceCommands(ttl_s=30, clock=clock, wall=lambda: 5000)
    assert commands.poll_text() == "0"
    capture = commands.create(CAPTURE)
    assert capture.command_id == 5000
    assert commands.create(RESET) is None
    assert commands.poll_text() == "5000"
    assert not commands.frame_received(0)
    assert not commands.ack_reset(5000)  # sai loại lệnh
    assert commands.frame_received(5000)
    reset = commands.create(RESET)
    assert (reset.command_id, commands.poll_text()) == (5001, "R5001")
    assert commands.snapshot() == {"command_id": 5001, "kind": "reset", "age_s": 0.0}
    assert commands.ack_reset(5001)
    assert commands.poll_text() == "0"


def test_device_command_expires(clock):
    commands = DeviceCommands(ttl_s=30, clock=clock)
    cmd = commands.create(CAPTURE)
    clock.advance(30)
    assert commands.poll_text() == str(cmd.command_id)
    clock.advance(0.1)
    assert commands.poll_text() == "0"
    assert not commands.frame_received(cmd.command_id)
    assert commands.create(RESET) is not None


def test_device_command_id_never_zero(clock):
    commands = DeviceCommands(clock=clock, wall=lambda: 0xFFFFFFFF)
    assert commands.create(CAPTURE).command_id == 0xFFFFFFFF
    assert commands.frame_received(0xFFFFFFFF)
    assert commands.create(CAPTURE).command_id == 1


def test_config_defaults_follow_5s_design():
    config = Config()
    assert (config.period_s, config.max_image_bytes) == (5.0, 4 * 1024 * 1024)
    assert (config.node_id, config.occupancy_from_http, config.device_token) == (1, True, "")
    assert (config.tls_cert, config.tls_key) == (None, None)


def test_config_reads_device_settings(monkeypatch):
    monkeypatch.setenv("DEVICE_TOKEN", "dev-secret")
    monkeypatch.setenv("NODE_ID", "4")
    monkeypatch.setenv("OCCUPANCY_FROM_HTTP", "off")
    monkeypatch.setenv("TLS_CERT", "certs/gateway.crt")
    monkeypatch.setenv("TLS_KEY", "certs/gateway.key")
    config = Config.from_env(env_file=None)
    assert (config.device_token, config.node_id, config.occupancy_from_http) == ("dev-secret", 4, False)
    assert config.tls_cert == BASE_DIR / "certs/gateway.crt"
    assert "dev-secret" not in repr(config)
    monkeypatch.setenv("OCCUPANCY_FROM_HTTP", "maybe")
    with pytest.raises(ValueError):
        Config.from_env(env_file=None)


def test_tls_options(tmp_path):
    cert, key = tmp_path / "gateway.crt", tmp_path / "gateway.key"
    assert tls_options(Config()) == {}
    with pytest.raises(SystemExit):
        tls_options(Config(tls_cert=cert))
    with pytest.raises(SystemExit):
        tls_options(Config(tls_cert=cert, tls_key=key))  # file chưa có
    cert.write_text("c")
    key.write_text("k")
    assert tls_options(Config(tls_cert=cert, tls_key=key)) == {"ssl_certfile": str(cert), "ssl_keyfile": str(key)}


def test_fake_sensor_headers_match_firmware():
    frame_id = FrameId(1, 7, 12)
    real = image_headers(frame_id, ("FREE", "OCCUPIED", "FREE"), 1, token="t", http_occupancy=True)
    assert real == {
        "Content-Type": "image/jpeg",
        "X-Device-Id": "fake-sensor",
        "X-Boot-Id": "7",
        "X-Frame-Id": "12",
        "X-Command-Id": "0",
        "X-Image-Age-Ms": "200",
        "X-Capture-Period-Ms": "1000",
        "X-Device-Token": "t",
        "X-Occupancy": "EFE",
    }
    assert "X-Occupancy" not in image_headers(frame_id, ("FREE", "UNKNOWN", "FREE"), 1, http_occupancy=True)
    uart_mode = image_headers(frame_id, ("FREE",) * 3, 2.5)
    assert uart_mode["X-Capture-Period-Ms"] == "2500"
    assert "X-Occupancy" not in uart_mode and "X-Device-Token" not in uart_mode
