from pathlib import Path

import pytest

from parking_gateway.commands import Command, CommandStatus
from parking_gateway.plates import PlateReading, PlateStatus
from parking_gateway.protocol import FrameId, SlotReading, SlotState
from parking_gateway.storage import Storage

FID = FrameId(1, 7, 42)
SLOTS = {
    "P1": SlotReading(SlotState.FREE, 0.97),
    "P2": SlotReading(SlotState.OCCUPIED, 0.9),
    "P3": SlotReading(SlotState.UNKNOWN, 0.4),
}


@pytest.fixture
def storage(tmp_path):
    store = Storage(tmp_path, max_files=2)
    yield store
    store.close()


def test_save_image_writes_under_frames_dir(storage, tmp_path):
    path = storage.save_image(FID, b"jpeg")
    assert Path(path).read_bytes() == b"jpeg"
    assert Path(path).parent == tmp_path / "frames"


def test_frame_and_slots_round_trip(storage):
    path = storage.save_image(FID, b"jpeg")
    storage.save_frame(FID, received_at=100.0, image_age_ms=200, image_path=path, quality="COMPLETE")
    storage.save_slots(FID, SLOTS, quality="COMPLETE", age_ms=350, received_at=100.5)
    frame = storage.get_frame(FID)
    assert frame["quality"] == "COMPLETE"
    assert frame["image_path"] == path
    assert frame["slots"]["P1"] == {"state": "FREE", "conf": 0.97, "quality": "COMPLETE", "age_ms": 350}


def test_missing_image_frame_has_null_path(storage):
    storage.save_frame(FID, received_at=1.0, image_age_ms=None, image_path=None, quality="MISSING_IMAGE")
    assert storage.get_frame(FID)["image_path"] is None


def test_image_files_are_bounded_oldest_first(storage, tmp_path):
    paths = []
    for seq in (1, 2, 3):
        fid = FrameId(1, 7, seq)
        paths.append(storage.save_image(fid, b"x"))
        storage.save_frame(fid, 1.0, 0, paths[-1], "COMPLETE")
    assert len(list((tmp_path / "frames").iterdir())) == 2
    assert not Path(paths[0]).exists()
    assert storage.get_frame(FrameId(1, 7, 1))["image_path"] is None
    assert storage.get_frame(FrameId(1, 7, 3))["image_path"] == paths[2]


def test_existing_files_count_toward_limit_after_restart(tmp_path):
    first = Storage(tmp_path, max_files=2)
    for seq in (1, 2):
        first.save_image(FrameId(1, 7, seq), b"x")
    first.close()
    second = Storage(tmp_path, max_files=2)
    second.save_image(FrameId(1, 7, 3), b"x")
    second.close()
    assert len(list((tmp_path / "frames").iterdir())) == 2


def test_plate_row_keeps_slot_and_status(storage):
    storage.save_plate(FID, "P2", PlateReading(PlateStatus.READ, "51F-123.45", 0.9, 0.8), "a.jpg", created_at=5.0)
    storage.save_plate(FID, "P1", PlateReading(PlateStatus.NO_PLATE), "a.jpg", created_at=5.0)
    rows = storage.history(10)["plates"]
    assert {(r["slot"], r["status"], r["plate"]) for r in rows} == {
        ("P2", "READ", "51F-123.45"),
        ("P1", "NO_PLATE", None),
    }
    assert rows[0]["frame_id"] == FID.to_dict()


def test_command_upsert(storage):
    cmd = Command("c1", "OPEN", "web", 3000, created_at=1.0, wall_time=50.0)
    storage.save_command(cmd)
    assert storage.get_command("c1")["status"] == "PENDING"
    cmd.status = CommandStatus.APPLIED
    cmd.gate = "OPEN"
    cmd.finished_wall_time = 51.0
    storage.save_command(cmd)
    row = storage.get_command("c1")
    assert (row["status"], row["gate"], row["source"]) == ("APPLIED", "OPEN", "web")
    assert storage.get_command("nope") is None


def test_history_is_newest_first_and_limited(storage):
    for seq in range(1, 6):
        storage.save_frame(FrameId(1, 7, seq), float(seq), 0, None, "COMPLETE")
    frames = storage.history(2)["frames"]
    assert [f["frame_id"]["frame_seq"] for f in frames] == [5, 4]


def test_history_includes_slots(storage):
    storage.save_frame(FID, 1.0, 0, None, "COMPLETE")
    storage.save_slots(FID, SLOTS, "COMPLETE", 1, 1.0)
    assert storage.history(1)["frames"][0]["slots"]["P2"]["state"] == "OCCUPIED"
