import pytest

from parking_gateway.matcher import Arrival, FrameMatcher, Quality
from parking_gateway.protocol import FrameId

F1 = FrameId(1, 7, 1)
F2 = FrameId(1, 7, 2)


@pytest.fixture
def matcher(clock):
    return FrameMatcher(ttl_s=15, max_pending=3, history=4, clock=clock)


def test_image_then_status_completes(matcher):
    assert matcher.add_image(F1, "img").arrival is Arrival.ACCEPTED
    result = matcher.add_status(F1, "st")
    assert result.arrival is Arrival.ACCEPTED
    frame = result.finished[0]
    assert (frame.frame_id, frame.image, frame.status, frame.quality) == (F1, "img", "st", Quality.COMPLETE)


def test_status_then_image_completes(matcher):
    assert matcher.add_status(F1, "st").finished == []
    frame = matcher.add_image(F1, "img").finished[0]
    assert frame.quality is Quality.COMPLETE


def test_different_seq_or_boot_or_node_never_match(matcher):
    matcher.add_image(FrameId(1, 7, 1), "img")
    assert matcher.add_status(FrameId(1, 7, 2), "st").finished == []
    assert matcher.add_status(FrameId(1, 8, 1), "st").finished == []
    assert matcher.pending == 3


def test_image_expires_as_missing_status_after_15s(matcher, clock):
    matcher.add_image(F1, "img")
    clock.advance(14.9)
    assert matcher.expire() == []
    clock.advance(0.2)
    frame = matcher.expire()[0]
    assert (frame.quality, frame.status, frame.image) == (Quality.MISSING_STATUS, None, "img")
    assert matcher.pending == 0


def test_status_expires_as_missing_image(matcher, clock):
    matcher.add_status(F1, "st")
    clock.advance(15.1)
    assert matcher.expire()[0].quality is Quality.MISSING_IMAGE


def test_pending_is_bounded_and_evicts_oldest_as_missing(matcher):
    for seq in (1, 2, 3):
        matcher.add_image(FrameId(1, 7, seq), "img")
    result = matcher.add_image(FrameId(1, 7, 4), "img")
    assert [f.frame_id.frame_seq for f in result.finished] == [1]
    assert result.finished[0].quality is Quality.MISSING_STATUS
    assert matcher.pending == 3


def test_duplicate_while_pending(matcher):
    matcher.add_image(F1, "img")
    assert matcher.add_image(F1, "other").arrival is Arrival.DUPLICATE
    frame = matcher.add_status(F1, "st").finished[0]
    assert frame.image == "img"


def test_duplicate_after_complete(matcher):
    matcher.add_image(F1, "img")
    matcher.add_status(F1, "st")
    assert matcher.add_image(F1, "img").arrival is Arrival.DUPLICATE
    assert matcher.add_status(F1, "st").arrival is Arrival.DUPLICATE


def test_missing_part_after_expiry_is_late_and_same_part_is_duplicate(matcher, clock):
    matcher.add_image(F1, "img")
    clock.advance(16)
    matcher.expire()
    assert matcher.add_status(F1, "st").arrival is Arrival.LATE
    assert matcher.add_image(F1, "img").arrival is Arrival.DUPLICATE
    assert matcher.pending == 0


def test_frame_older_than_history_is_late(matcher, clock):
    for seq in range(1, 8):
        matcher.add_image(FrameId(1, 7, seq), "img")
        matcher.add_status(FrameId(1, 7, seq), "st")
    assert matcher.add_status(FrameId(1, 7, 1), "st").arrival is Arrival.LATE
    assert matcher.pending == 0


def test_history_floor_is_per_boot(matcher):
    for seq in range(100, 110):
        matcher.add_image(FrameId(1, 7, seq), "img")
        matcher.add_status(FrameId(1, 7, seq), "st")
    assert matcher.add_image(FrameId(1, 8, 1), "img").arrival is Arrival.ACCEPTED


def test_flush_returns_all_pending(matcher):
    matcher.add_image(F1, "img")
    matcher.add_status(F2, "st")
    assert {f.quality for f in matcher.flush()} == {Quality.MISSING_STATUS, Quality.MISSING_IMAGE}
    assert matcher.pending == 0
