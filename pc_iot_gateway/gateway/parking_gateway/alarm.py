"""Cảnh báo bãi đầy theo bảng §7.2; CoreIOT chỉ nhận key parking_full."""

import time
from enum import Enum

from .protocol import SLOT_NAMES, SlotState

HIGH_PCT = 80.0
LOW_PCT = 70.0
REQUIRED_OBSERVATIONS = 2
MAX_GAP_PERIODS = 1.5


class AlarmEvent(str, Enum):
    ACTIVATED = "ACTIVATED"
    CLEARED = "CLEARED"


class Band(str, Enum):
    HIGH = "HIGH"
    MIDDLE = "MIDDLE"
    LOW = "LOW"


def occupancy_percent(states):
    occupied = sum(state is SlotState.OCCUPIED for state in states.values())
    return 100 * occupied / len(SLOT_NAMES)


def classify(percent):
    if percent > HIGH_PCT:
        return Band.HIGH
    if percent < LOW_PCT:
        return Band.LOW
    return Band.MIDDLE


class AlarmEngine:
    def __init__(self, period_s=10.0, stale_s=30.0, clock=time.monotonic):
        self._period = period_s
        self._stale = stale_s
        self._clock = clock
        self.active = False
        self.activations = 0
        self.clears = 0
        self.data_valid = False
        self._band = None
        self._count = 0
        self._last_key = None
        self._last_seq = None
        self._last_sample = None

    @property
    def period_s(self):
        return self._period

    def set_period(self, period_s):
        self._period = period_s

    def observe(self, frame_id, states, age_ms=0):
        """Xét một quan sát mới; trả về sự kiện khi trạng thái cảnh báo đổi."""
        key = (frame_id.node_id, frame_id.boot_id)
        same_boot = key == self._last_key
        if same_boot and frame_id.frame_seq <= self._last_seq:
            return None
        sample = self._clock() - age_ms / 1000
        consecutive = (
            same_boot
            and frame_id.frame_seq == self._last_seq + 1
            and sample - self._last_sample <= MAX_GAP_PERIODS * self._period
        )
        self._last_key, self._last_seq, self._last_sample = key, frame_id.frame_seq, sample

        if SlotState.UNKNOWN in states.values() or age_ms > self._stale * 1000:
            self._invalidate()
            return None
        self.data_valid = True
        band = classify(occupancy_percent(states))
        if not consecutive or band is not self._band:
            self._count = 0
        self._band = band
        self._count += 1
        if self._count < REQUIRED_OBSERVATIONS:
            return None
        if band is Band.HIGH and not self.active:
            self.active = True
            self.activations += 1
            return AlarmEvent.ACTIVATED
        if band is Band.LOW and self.active:
            self.active = False
            self.clears += 1
            return AlarmEvent.CLEARED
        return None

    def tick(self):
        if self._last_sample is not None and self._clock() - self._last_sample > self._stale:
            self._invalidate()

    def _invalidate(self):
        self._band = None
        self._count = 0
        self.data_valid = False

    def snapshot(self):
        return {
            "active": self.active,
            "activations": self.activations,
            "clears": self.clears,
            "data_valid": self.data_valid,
            "streak": self._count,
        }
