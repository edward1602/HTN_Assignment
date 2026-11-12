"""Vòng đời lệnh OPEN/CLOSE: kiểm tra hạn trước khi gửi và chờ kết quả thật."""

import time
import uuid
from collections import OrderedDict, deque
from dataclasses import dataclass
from enum import Enum

from .protocol import ACTIONS


class CommandStatus(str, Enum):
    PENDING = "PENDING"
    APPLIED = "APPLIED"
    REJECTED = "REJECTED"
    TIMEOUT = "TIMEOUT"
    UART_OFFLINE = "UART_OFFLINE"


@dataclass(eq=False)
class Command:
    command_id: str
    action: str
    source: str
    ttl_ms: int
    created_at: float
    wall_time: float = 0.0
    status: CommandStatus = CommandStatus.PENDING
    gate: str | None = None
    code: str | None = None  # mã chi tiết của YoloUNO: OK, ALREADY, REJECTED_FULL, ...
    finished_wall_time: float | None = None
    rpc_id: str | None = None
    sent: bool = False


class CommandManager:
    def __init__(
        self,
        send,
        is_online,
        on_finish=None,
        default_ttl_ms=3000,
        result_grace_ms=500,
        max_items=256,
        clock=time.monotonic,
        wall=time.time,
    ):
        self._send = send
        self._is_online = is_online
        self._on_finish = on_finish
        self._default_ttl_ms = default_ttl_ms
        self._grace_ms = result_grace_ms
        self._max_items = max_items
        self._clock = clock
        self._wall = wall
        self._items = OrderedDict()
        self._queue = deque()

    def get(self, command_id):
        return self._items.get(command_id)

    def submit(self, action, source, ttl_ms=None, rpc_id=None):
        if action not in ACTIONS:
            raise ValueError(f"action không hợp lệ: {action}")
        cmd = Command(
            uuid.uuid4().hex[:12],
            action,
            source,
            ttl_ms or self._default_ttl_ms,
            self._clock(),
            self._wall(),
            rpc_id=rpc_id,
        )
        self._items[cmd.command_id] = cmd
        self._queue.append(cmd)
        self._trim()
        return cmd

    def pump(self):
        """Gửi lệnh đang chờ theo thứ tự tiếp nhận; ttl_ms trên dây là thời gian còn lại."""
        while self._queue:
            cmd = self._queue.popleft()
            if cmd.status is not CommandStatus.PENDING:
                continue
            remaining_ms = cmd.ttl_ms - (self._clock() - cmd.created_at) * 1000
            if remaining_ms <= 0:
                self._finish(cmd, CommandStatus.TIMEOUT)
                continue
            if not self._is_online():
                self._finish(cmd, CommandStatus.UART_OFFLINE)
                continue
            cmd.sent = True
            message = {
                "type": "command",
                "command_id": cmd.command_id,
                "action": cmd.action,
                "ttl_ms": max(1, int(remaining_ms)),
            }
            if not self._send(message):
                self._finish(cmd, CommandStatus.UART_OFFLINE)

    def handle_result(self, msg):
        """Áp dụng command_result; kết quả đến muộn hoặc lạ trả về False và bị bỏ qua."""
        cmd = self._items.get(msg["command_id"])
        if cmd is None or cmd.status is not CommandStatus.PENDING or not cmd.sent:
            return False
        status = CommandStatus.APPLIED if msg["result"] == "APPLIED" else CommandStatus.REJECTED
        code = msg.get("code")
        cmd.code = code if isinstance(code, str) and code else None
        self._finish(cmd, status, msg.get("gate"))
        return True

    def expire(self):
        now = self._clock()
        for cmd in list(self._items.values()):
            deadline = cmd.created_at + (cmd.ttl_ms + self._grace_ms) / 1000
            if cmd.status is CommandStatus.PENDING and now >= deadline:
                self._finish(cmd, CommandStatus.TIMEOUT)

    def on_link_down(self):
        for cmd in list(self._items.values()):
            if cmd.status is CommandStatus.PENDING:
                self._finish(cmd, CommandStatus.UART_OFFLINE)

    def _finish(self, cmd, status, gate=None):
        cmd.status = status
        cmd.gate = gate
        cmd.finished_wall_time = self._wall()
        if self._on_finish:
            self._on_finish(cmd)

    def _trim(self):
        excess = len(self._items) - self._max_items
        if excess <= 0:
            return
        done = [cid for cid, cmd in self._items.items() if cmd.status is not CommandStatus.PENDING]
        for command_id in done[:excess]:
            del self._items[command_id]
