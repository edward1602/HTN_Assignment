"""Định danh khung hình và giao thức UART JSON giữa Gateway và YoloUNO."""

import json
from dataclasses import asdict, dataclass, is_dataclass
from enum import Enum

MAX_LINE_BYTES = 512  # tính cả ký tự xuống dòng
MAX_U32 = 0xFFFFFFFF
SLOT_NAMES = ("P1", "P2", "P3")
ACTIONS = ("OPEN", "CLOSE")
RESULTS = ("APPLIED", "REJECTED")


class ProtocolError(ValueError):
    pass


class SlotState(str, Enum):
    FREE = "FREE"
    OCCUPIED = "OCCUPIED"
    UNKNOWN = "UNKNOWN"


def _is_uint(value, maximum=MAX_U32):
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= maximum


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


@dataclass(frozen=True)
class FrameId:
    node_id: int
    boot_id: int
    frame_seq: int

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ProtocolError("frame_id phải là object")
        values = [data.get(key) for key in ("node_id", "boot_id", "frame_seq")]
        if not all(_is_uint(value) for value in values):
            raise ProtocolError(f"frame_id không hợp lệ: {data}")
        return cls(*values)


@dataclass(frozen=True)
class SlotReading:
    state: SlotState
    conf: float


def _require_text(msg, key):
    value = msg.get(key)
    if not isinstance(value, str) or not value:
        raise ProtocolError(f"thiếu trường {key}")
    return value


def _check_conf(value):
    if not _is_number(value) or not 0 <= value <= 1:
        raise ProtocolError(f"conf không hợp lệ: {value}")


def _check_slots(msg):
    msg["frame_id"] = FrameId.from_dict(msg.get("frame_id"))
    if not _is_uint(msg.get("age_ms")):
        raise ProtocolError("age_ms không hợp lệ")
    slots = msg.get("slots")
    if not isinstance(slots, dict) or set(slots) != set(SLOT_NAMES):
        raise ProtocolError("slots phải có đủ P1, P2, P3")
    parsed = {}
    for name in SLOT_NAMES:
        entry = slots[name]
        if not isinstance(entry, dict):
            raise ProtocolError(f"{name} phải là object")
        try:
            state = SlotState(entry.get("state"))
        except ValueError as exc:
            raise ProtocolError(f"state không hợp lệ ở {name}") from exc
        _check_conf(entry.get("conf"))
        parsed[name] = SlotReading(state, entry["conf"])
    msg["slots"] = parsed


def _check_command(msg):
    _require_text(msg, "command_id")
    if msg.get("action") not in ACTIONS:
        raise ProtocolError("action không hợp lệ")
    if not _is_uint(msg.get("ttl_ms")) or msg["ttl_ms"] == 0:
        raise ProtocolError("ttl_ms không hợp lệ")


def _check_command_result(msg):
    _require_text(msg, "command_id")
    _require_text(msg, "gate")
    if msg.get("result") not in RESULTS:
        raise ProtocolError("result không hợp lệ")


def _check_plate_result(msg):
    msg["frame_id"] = FrameId.from_dict(msg.get("frame_id"))
    if msg.get("slot") not in SLOT_NAMES:
        raise ProtocolError("slot không hợp lệ")
    _require_text(msg, "plate")
    _check_conf(msg.get("conf"))


_VALIDATORS = {
    "hello": lambda msg: None,
    "heartbeat": lambda msg: None,
    "io_state": lambda msg: _require_text(msg, "gate"),
    "slots": _check_slots,
    "command": _check_command,
    "command_result": _check_command_result,
    "plate_result": _check_plate_result,
}


def _reject_constant(name):
    raise ProtocolError(f"giá trị JSON không hợp lệ: {name}")


def parse_message(line):
    """Kiểm tra một dòng (không gồm hoặc gồm '\\n') và trả về dict đã chuẩn hóa."""
    line = line.rstrip(b"\r\n")
    if len(line) >= MAX_LINE_BYTES:
        raise ProtocolError("dòng vượt giới hạn")
    try:
        msg = json.loads(line.decode("utf-8"), parse_constant=_reject_constant)
    except ProtocolError:
        raise
    except ValueError as exc:
        raise ProtocolError("không phải JSON UTF-8") from exc
    if not isinstance(msg, dict):
        raise ProtocolError("bản tin phải là object")
    validator = _VALIDATORS.get(msg.get("type"))
    if validator is None:
        raise ProtocolError(f"type không hỗ trợ: {msg.get('type')}")
    validator(msg)
    return msg


def _encode_default(value):
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(f"không mã hóa được {type(value)}")


def encode_message(msg):
    data = json.dumps(msg, ensure_ascii=False, separators=(",", ":"), default=_encode_default)
    line = data.encode("utf-8") + b"\n"
    if len(line) > MAX_LINE_BYTES:
        raise ProtocolError(f"bản tin {len(line)} byte vượt giới hạn")
    return line


class LineBuffer:
    """Ghép dòng từ các đoạn byte; dòng quá dài bị bỏ đến ký tự xuống dòng kế tiếp."""

    def __init__(self, max_bytes=MAX_LINE_BYTES):
        self._max = max_bytes
        self._data = bytearray()
        self._discarding = False
        self.dropped = 0

    def feed(self, chunk):
        lines = []
        *complete, tail = chunk.split(b"\n")
        for part in complete:
            self._data += part
            line = bytes(self._data)
            self._data.clear()
            if self._discarding:
                self._discarding = False
            elif len(line) + 1 > self._max:
                self.dropped += 1
            elif line.rstrip(b"\r"):
                lines.append(line.rstrip(b"\r"))
        if not self._discarding:
            self._data += tail
            if len(self._data) >= self._max:
                self._data.clear()
                self._discarding = True
                self.dropped += 1
        return lines
