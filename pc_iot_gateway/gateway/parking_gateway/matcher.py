"""Ghép ảnh và trạng thái theo đúng frame_id, ở cả hai thứ tự đến."""

import time
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import Enum

MAX_TRACKED_BOOTS = 64


class Arrival(str, Enum):
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    LATE = "late"


class Quality(str, Enum):
    COMPLETE = "COMPLETE"
    MISSING_IMAGE = "MISSING_IMAGE"
    MISSING_STATUS = "MISSING_STATUS"


@dataclass
class MatchedFrame:
    frame_id: object
    image: object
    status: object
    quality: Quality


@dataclass
class AddResult:
    arrival: Arrival
    finished: list = field(default_factory=list)


@dataclass
class _Pending:
    frame_id: object
    created_at: float
    image: object = None
    status: object = None


class FrameMatcher:
    def __init__(self, ttl_s=15.0, max_pending=32, history=256, clock=time.monotonic):
        self._ttl = ttl_s
        self._max_pending = max_pending
        self._history = history
        self._clock = clock
        self._pending = OrderedDict()
        self._closed = OrderedDict()  # frame_id -> các phần đã có khi đóng khung
        self._floor = OrderedDict()  # (node, boot) -> frame_seq đã rời lịch sử

    @property
    def pending(self):
        return len(self._pending)

    def add_image(self, frame_id, image):
        return self._add(frame_id, "image", image)

    def add_status(self, frame_id, status):
        return self._add(frame_id, "status", status)

    def _add(self, frame_id, part, value):
        entry = self._pending.get(frame_id)
        if entry is not None:
            if getattr(entry, part) is not None:
                return AddResult(Arrival.DUPLICATE)
            setattr(entry, part, value)
            if entry.image is None or entry.status is None:
                return AddResult(Arrival.ACCEPTED)
            del self._pending[frame_id]
            return AddResult(Arrival.ACCEPTED, [self._close(entry)])
        parts = self._closed.get(frame_id)
        if parts is not None:
            return AddResult(Arrival.DUPLICATE if part in parts else Arrival.LATE)
        if frame_id.frame_seq <= self._floor.get((frame_id.node_id, frame_id.boot_id), -1):
            return AddResult(Arrival.LATE)
        finished = []
        if len(self._pending) >= self._max_pending:
            _, oldest = self._pending.popitem(last=False)
            finished.append(self._close(oldest))
        entry = _Pending(frame_id, self._clock())
        setattr(entry, part, value)
        self._pending[frame_id] = entry
        return AddResult(Arrival.ACCEPTED, finished)

    def expire(self):
        deadline = self._clock() - self._ttl
        finished = []
        for frame_id, entry in list(self._pending.items()):
            if entry.created_at > deadline:
                break
            del self._pending[frame_id]
            finished.append(self._close(entry))
        return finished

    def flush(self):
        finished = [self._close(entry) for entry in self._pending.values()]
        self._pending.clear()
        return finished

    def _close(self, entry):
        parts = {name for name in ("image", "status") if getattr(entry, name) is not None}
        self._closed[entry.frame_id] = parts
        while len(self._closed) > self._history:
            old, _ = self._closed.popitem(last=False)
            key = (old.node_id, old.boot_id)
            self._floor[key] = max(self._floor.get(key, -1), old.frame_seq)
            self._floor.move_to_end(key)
            if len(self._floor) > MAX_TRACKED_BOOTS:
                self._floor.popitem(last=False)
        if len(parts) == 2:
            quality = Quality.COMPLETE
        else:
            quality = Quality.MISSING_STATUS if "image" in parts else Quality.MISSING_IMAGE
        return MatchedFrame(entry.frame_id, entry.image, entry.status, quality)
