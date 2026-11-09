import pytest

from parking_gateway.alarm import AlarmEngine, AlarmEvent, Band, classify, occupancy_percent
from parking_gateway.protocol import SLOT_NAMES, FrameId, SlotState

MAP = {"F": SlotState.FREE, "O": SlotState.OCCUPIED, "U": SlotState.UNKNOWN}


def states(pattern):
    return {name: MAP[ch] for name, ch in zip(SLOT_NAMES, pattern)}


class Feed:
    def __init__(self, clock, period=10.0):
        self.clock = clock
        self.engine = AlarmEngine(period_s=period, stale_s=30.0, clock=clock)

    def __call__(self, seq, pattern, dt=10.0, boot=7, age_ms=0):
        self.clock.advance(dt)
        return self.engine.observe(FrameId(1, boot, seq), states(pattern), age_ms=age_ms)


@pytest.fixture
def feed(clock):
    return Feed(clock)


def activate(feed):
    feed(1, "OOO")
    assert feed(2, "OOO") is AlarmEvent.ACTIVATED


def test_occupancy_percent():
    assert occupancy_percent(states("OOO")) == 100.0
    assert occupancy_percent(states("OOF")) == pytest.approx(66.67, abs=0.01)
    assert occupancy_percent(states("FFF")) == 0.0


def test_bands_use_strict_thresholds():
    assert classify(80.1) is Band.HIGH
    assert classify(80.0) is Band.MIDDLE
    assert classify(70.0) is Band.MIDDLE
    assert classify(69.9) is Band.LOW


def test_one_high_observation_does_not_activate(feed):
    assert feed(1, "OOO") is None
    assert feed.engine.active is False


def test_two_consecutive_high_activate_exactly_once(feed):
    activate(feed)
    assert feed(3, "OOO") is None
    assert feed(4, "OOO") is None
    assert (feed.engine.active, feed.engine.activations) == (True, 1)


def test_duplicate_is_not_counted(feed):
    feed(1, "OOO")
    assert feed(1, "OOO", dt=1) is None
    assert feed.engine.active is False
    assert feed(2, "OOO", dt=9) is AlarmEvent.ACTIVATED


def test_older_frame_is_ignored_without_breaking_chain(feed):
    feed(5, "OOO")
    assert feed(4, "OOO", dt=1) is None
    assert feed(6, "OOO", dt=9) is AlarmEvent.ACTIVATED


def test_missed_cycle_restarts_chain(feed):
    feed(1, "OOO")
    assert feed(3, "OOO", dt=20) is None
    assert feed(4, "OOO") is AlarmEvent.ACTIVATED


def test_new_boot_restarts_chain(feed):
    feed(1, "OOO")
    assert feed(2, "OOO", boot=8) is None
    assert feed(3, "OOO", boot=8) is AlarmEvent.ACTIVATED


def test_gap_over_1_5_periods_restarts_chain(feed):
    feed(1, "OOO")
    assert feed(2, "OOO", dt=15.1) is None
    assert feed(3, "OOO", dt=15.0) is AlarmEvent.ACTIVATED


def test_gap_uses_sample_time_not_arrival_time(feed):
    feed(1, "OOO", age_ms=0)
    # den tre 18 s nhung mau duoc lay cach mau truoc 10 s
    assert feed(2, "OOO", dt=18, age_ms=8000) is AlarmEvent.ACTIVATED


def test_unknown_cancels_chain_and_flags_quality(feed):
    feed(1, "OOO")
    assert feed(2, "OOU") is None
    assert feed.engine.data_valid is False
    assert feed(3, "OOO") is None
    assert feed.engine.data_valid is True
    assert feed(4, "OOO") is AlarmEvent.ACTIVATED


def test_old_sample_cancels_chain(feed):
    feed(1, "OOO")
    assert feed(2, "OOO", age_ms=30001) is None
    assert feed.engine.data_valid is False
    assert feed(3, "OOO") is None


def test_two_low_clear_and_rearm(feed):
    activate(feed)
    assert feed(3, "OOF") is None
    assert feed(4, "FFF") is AlarmEvent.CLEARED
    assert (feed.engine.active, feed.engine.clears) == (False, 1)
    feed(5, "OOO")
    assert feed(6, "OOO") is AlarmEvent.ACTIVATED
    assert feed.engine.activations == 2


def test_low_then_high_does_not_clear(feed):
    activate(feed)
    feed(3, "FFF")
    feed(4, "OOO")
    assert feed(5, "FFF") is None
    assert feed.engine.active is True


def test_low_observations_without_active_alarm_emit_nothing(feed):
    assert feed(1, "FFF") is None
    assert feed(2, "FFF") is None


def test_unknown_keeps_active_alarm_and_cancels_clear_chain(feed):
    activate(feed)
    feed(3, "FFF")
    assert feed(4, "FFU") is None
    assert feed.engine.active is True
    assert feed(5, "FFF") is None
    assert feed(6, "FFF") is AlarmEvent.CLEARED


def test_tick_after_30s_cancels_chain_and_keeps_alarm(clock):
    feed = Feed(clock, period=30.0)
    feed(1, "OOO")
    clock.advance(30.1)
    feed.engine.tick()
    assert feed.engine.data_valid is False
    assert feed(2, "OOO", dt=1) is None
    assert feed(3, "OOO", dt=8) is AlarmEvent.ACTIVATED
    clock.advance(30.1)
    feed.engine.tick()
    assert feed.engine.active is True


def test_set_period_changes_gap_limit(feed):
    feed.engine.set_period(1.0)
    feed(1, "OOO", dt=1)
    assert feed(2, "OOO", dt=1.6) is None
    assert feed(3, "OOO", dt=1.0) is AlarmEvent.ACTIVATED
