import json

import pytest

from parking_gateway.protocol import (
    MAX_LINE_BYTES,
    FrameId,
    LineBuffer,
    ProtocolError,
    encode_message,
    parse_message,
)

FID = '"frame_id":{"node_id":1,"boot_id":7,"frame_seq":42}'
SLOTS_BODY = (
    '"P1":{"state":"FREE","conf":0.97},"P2":{"state":"OCCUPIED","conf":0.9},"P3":{"state":"UNKNOWN","conf":0.4}'
)
SLOTS_LINE = f'{{"type":"slots",{FID},"age_ms":350,"slots":{{{SLOTS_BODY}}}}}'.encode()
IO_STATE_LINE = b'{"type":"io_state","gate":"CLOSED","mode":"AUTO","uptime_s":60}'
PLATE_LINE = f'{{"type":"plate_result",{FID},"slot":"P2","plate":"51F-123.45","conf":0.8}}'.encode()


@pytest.mark.parametrize("line", [SLOTS_LINE, IO_STATE_LINE])
def test_slots_and_io_state_are_not_uart_messages_anymore(line):
    """Trạng thái ô đi qua X-Occupancy (HTTP), trạng thái cổng đi qua command_result; UART không còn hai loại này."""
    with pytest.raises(ProtocolError, match="type không hỗ trợ"):
        parse_message(line)


def test_encode_then_parse_preserves_plate_result():
    msg = parse_message(PLATE_LINE)
    line = encode_message(msg)
    assert line.endswith(b"\n")
    assert parse_message(line.rstrip(b"\n")) == msg


def test_frame_id_dict_round_trip():
    fid = FrameId(1, 7, 42)
    assert FrameId.from_dict(fid.to_dict()) == fid


def test_parse_command_result_and_plate_result():
    result = parse_message(b'{"type":"command_result","command_id":"c1","result":"APPLIED","gate":"OPEN"}')
    assert (result["command_id"], result["result"], result["gate"]) == ("c1", "APPLIED", "OPEN")
    plate = parse_message(f'{{"type":"plate_result",{FID},"slot":"P2","plate":"51F-123.45","conf":0.8}}'.encode())
    assert plate["frame_id"] == FrameId(1, 7, 42)


def test_parse_command_and_handshake_messages():
    cmd = parse_message(b'{"type":"command","command_id":"c1","action":"OPEN","ttl_ms":3000}')
    assert cmd["ttl_ms"] == 3000
    assert parse_message(b'{"type":"hello"}')["type"] == "hello"
    assert parse_message(b'{"type":"heartbeat"}')["type"] == "heartbeat"


def test_heartbeat_carries_gate_and_bad_gate_is_dropped_not_rejected():
    assert parse_message(b'{"type":"heartbeat","gate":"OPEN_WAIT"}')["gate"] == "OPEN_WAIT"
    msg = parse_message(b'{"type":"heartbeat","gate":5}')
    assert "gate" not in msg


@pytest.mark.parametrize(
    "line",
    [
        b"not json",
        b"[1,2]",
        b"\xff\xfe",
        b'{"type":"nope"}',
        b'{"no_type":1}',
        b'{"type":"command","command_id":"c","action":"TOGGLE","ttl_ms":1}',
        b'{"type":"command","command_id":"c","action":"OPEN","ttl_ms":0}',
        b'{"type":"command","command_id":"","action":"OPEN","ttl_ms":1}',
        b'{"type":"command_result","command_id":"c","result":"MAYBE","gate":"OPEN"}',
        # slots / io_state không còn là loại bản tin hợp lệ
        SLOTS_LINE,
        IO_STATE_LINE,
        # plate_result: conf ngoài 0..1, NaN
        PLATE_LINE.replace(b'"conf":0.8', b'"conf":1.5'),
        PLATE_LINE.replace(b'"conf":0.8', b'"conf":NaN'),
        # plate_result: ô lạ, biển rỗng
        PLATE_LINE.replace(b'"slot":"P2"', b'"slot":"P9"'),
        PLATE_LINE.replace(b'"plate":"51F-123.45"', b'"plate":""'),
        # frame_id là bool / vượt u32
        PLATE_LINE.replace(b'"node_id":1', b'"node_id":true'),
        PLATE_LINE.replace(b'"frame_seq":42', b'"frame_seq":4294967296'),
    ],
)
def test_parse_rejects_malformed(line):
    with pytest.raises(ProtocolError):
        parse_message(line)


def test_parse_rejects_line_over_limit():
    with pytest.raises(ProtocolError):
        parse_message(b'{"type":"heartbeat","pad":"' + b"x" * MAX_LINE_BYTES + b'"}')


def test_encode_limit_is_exactly_512_bytes_with_newline():
    base = len(encode_message({"type": "heartbeat", "pad": ""}))
    pad = "x" * (MAX_LINE_BYTES - base)
    assert len(encode_message({"type": "heartbeat", "pad": pad})) == 512
    with pytest.raises(ProtocolError):
        encode_message({"type": "heartbeat", "pad": pad + "x"})


def test_encode_is_single_line_compact_json():
    line = encode_message({"type": "command", "command_id": "c", "action": "OPEN", "ttl_ms": 5})
    assert line.count(b"\n") == 1
    assert b" " not in line
    assert json.loads(line)["ttl_ms"] == 5


def test_line_buffer_assembles_across_chunks():
    buf = LineBuffer()
    assert buf.feed(b'{"a"') == []
    assert buf.feed(b":1}\n") == [b'{"a":1}']


def test_line_buffer_splits_many_lines_and_strips_crlf():
    assert LineBuffer().feed(b"one\r\ntwo\nthr") == [b"one", b"two"]


def test_line_buffer_ignores_empty_lines():
    assert LineBuffer().feed(b"\n\r\nx\n") == [b"x"]


def test_line_buffer_drops_overlong_line_and_recovers():
    buf = LineBuffer(max_bytes=16)
    assert buf.feed(b"y" * 40) == []
    assert buf.feed(b"z" * 40) == []
    assert buf.feed(b"tail\nok\n") == [b"ok"]
    assert buf.dropped == 1


def test_line_buffer_limit_counts_newline():
    buf = LineBuffer(max_bytes=4)
    assert buf.feed(b"abc\n") == [b"abc"]
    assert buf.feed(b"abcd\n") == []
    assert buf.dropped == 1
