"""Phiên đếm khung, trạng thái ô từ X-Occupancy và lệnh chờ cho Sensor gửi ảnh qua HTTP."""

import re
import threading
import time
from dataclasses import dataclass

from .protocol import MAX_U32, SLOT_NAMES, FrameId, SlotReading, SlotState

DEVICE_ID = re.compile(r"[A-Za-z0-9_-]{1,48}")
OCCUPANCY = re.compile(r"[EF]{3}")
OCCUPANCY_STATES = {"E": SlotState.FREE, "F": SlotState.OCCUPIED}
MAX_DEVICES = 64
CAPTURE, RESET = "capture", "reset"


def occupancy_slots(text):
    """Đổi X-Occupancy (E/F theo thứ tự P1, P2, P3) thành trạng thái ô; thiếu thì cả ba UNKNOWN."""
    if text is None:
        return {name: SlotReading(SlotState.UNKNOWN, 0.0) for name in SLOT_NAMES}
    return {name: SlotReading(OCCUPANCY_STATES[letter], 1.0) for name, letter in zip(SLOT_NAMES, text)}


class BootSessions:
    """Gán boot_id nội bộ cho Sensor không gửi X-Boot-Id.

    Sensor không gửi lại ảnh cũ, nên X-Frame-Id không tăng nghĩa là Sensor vừa khởi động
    lại hoặc vừa reset số khung: mở phiên mới thay vì coi là ảnh trùng hay ảnh muộn.
    boot_id nội bộ lấy theo giây của đồng hồ thật nên không trùng giữa các lần chạy Gateway.
    """

    def __init__(self, node_id, wall=time.time):
        self._node_id = node_id
        self._wall = wall
        self._last_boot = 0
        self._sessions = {}  # device_id -> (boot_id, frame_id cuối)

    def resolve(self, device_id, frame_no, boot_id=None):
        session = self._sessions.pop(device_id, None)
        if boot_id is not None:
            return FrameId(self._node_id, boot_id, frame_no)
        if session is None or frame_no <= session[1]:
            boot = self._new_boot()
        else:
            boot = session[0]
        if len(self._sessions) >= MAX_DEVICES:
            self._sessions.pop(next(iter(self._sessions)))
        self._sessions[device_id] = (boot, frame_no)
        return FrameId(self._node_id, boot, frame_no)

    def restart(self):
        """Ảnh kế tiếp của mọi Sensor mở phiên mới."""
        self._sessions.clear()

    def _new_boot(self):
        self._last_boot = max(int(self._wall()) & MAX_U32, (self._last_boot + 1) & MAX_U32)
        return self._last_boot


@dataclass(frozen=True)
class DeviceCommand:
    command_id: int
    kind: str
    created_at: float


class DeviceCommands:
    """Lệnh chờ cho Sensor, mỗi lần chỉ một lệnh; Sensor hỏi bằng GET /api/device/command."""

    def __init__(self, ttl_s=30.0, clock=time.monotonic, wall=time.time):
        self._ttl = ttl_s
        self._clock = clock
        self._next_id = (int(wall()) & MAX_U32) or 1  # không lặp mã của lần chạy trước
        self._pending = None
        self._lock = threading.Lock()

    def create(self, kind):
        """Tạo lệnh chụp hoặc reset; trả về None khi còn lệnh khác đang chờ."""
        with self._lock:
            if self._active() is not None:
                return None
            self._pending = DeviceCommand(self._next_id, kind, self._clock())
            self._next_id = (self._next_id + 1) & MAX_U32 or 1
            return self._pending

    def poll_text(self):
        """Nội dung trả cho Sensor: 0, <id> (chụp ngay) hoặc R<id> (reset số khung)."""
        with self._lock:
            cmd = self._active()
        if cmd is None:
            return "0"
        return ("R" if cmd.kind == RESET else "") + str(cmd.command_id)

    def frame_received(self, command_id):
        """Ảnh mang đúng mã lệnh chụp đang chờ thì lệnh xong."""
        return self._finish(CAPTURE, command_id)

    def ack_reset(self, command_id):
        return self._finish(RESET, command_id)

    def snapshot(self):
        with self._lock:
            cmd = self._active()
            if cmd is None:
                return None
            return {"command_id": cmd.command_id, "kind": cmd.kind, "age_s": round(self._clock() - cmd.created_at, 1)}

    def _finish(self, kind, command_id):
        with self._lock:
            cmd = self._active()
            if command_id and cmd is not None and cmd.kind == kind and cmd.command_id == command_id:
                self._pending = None
                return True
            return False

    def _active(self):
        if self._pending is not None and self._clock() - self._pending.created_at > self._ttl:
            self._pending = None
        return self._pending
