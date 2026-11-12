"""Lưu khung hình, trạng thái ô, biển số và lệnh vào SQLite; ảnh nằm trong data/frames."""

import sqlite3
import threading
from collections import deque
from pathlib import Path

from .protocol import FrameId

SCHEMA = """
CREATE TABLE IF NOT EXISTS frames (
    node_id INTEGER NOT NULL,
    boot_id INTEGER NOT NULL,
    frame_seq INTEGER NOT NULL,
    received_at REAL NOT NULL,
    image_age_ms INTEGER,
    image_path TEXT,
    quality TEXT NOT NULL,
    PRIMARY KEY (node_id, boot_id, frame_seq)
);
CREATE TABLE IF NOT EXISTS slot_states (
    node_id INTEGER NOT NULL,
    boot_id INTEGER NOT NULL,
    frame_seq INTEGER NOT NULL,
    slot TEXT NOT NULL,
    state TEXT NOT NULL,
    conf REAL NOT NULL,
    quality TEXT NOT NULL,
    age_ms INTEGER NOT NULL,
    received_at REAL NOT NULL,
    PRIMARY KEY (node_id, boot_id, frame_seq, slot)
);
CREATE TABLE IF NOT EXISTS plates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id INTEGER NOT NULL,
    boot_id INTEGER NOT NULL,
    frame_seq INTEGER NOT NULL,
    slot TEXT NOT NULL,
    status TEXT NOT NULL,
    plate TEXT,
    det_conf REAL,
    ocr_conf REAL,
    image_path TEXT,
    created_at REAL NOT NULL,
    color TEXT
);
CREATE TABLE IF NOT EXISTS commands (
    command_id TEXT PRIMARY KEY,
    action TEXT NOT NULL,
    source TEXT NOT NULL,
    ttl_ms INTEGER NOT NULL,
    status TEXT NOT NULL,
    gate TEXT,
    created_at REAL NOT NULL,
    finished_at REAL,
    code TEXT
);
CREATE INDEX IF NOT EXISTS idx_frames_received ON frames (received_at);
"""


def _frame_key(frame_id):
    return frame_id.node_id, frame_id.boot_id, frame_id.frame_seq


def _with_frame_id(row):
    item = dict(row)
    item["frame_id"] = FrameId(item.pop("node_id"), item.pop("boot_id"), item.pop("frame_seq")).to_dict()
    return item


class Storage:
    def __init__(self, data_dir, max_files=2000):
        self._dir = Path(data_dir)
        self._frames_dir = self._dir / "frames"
        self._frames_dir.mkdir(parents=True, exist_ok=True)
        self._max_files = max_files
        self._files = deque(sorted(self._frames_dir.glob("*.jpg"), key=lambda p: p.stat().st_mtime))
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self._dir / "gateway.db", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)
        columns = {row["name"] for row in self._db.execute("PRAGMA table_info(plates)")}
        if "color" not in columns:  # gateway.db tạo trước khi có nhận diện màu biển
            self._db.execute("ALTER TABLE plates ADD COLUMN color TEXT")
        columns = {row["name"] for row in self._db.execute("PRAGMA table_info(commands)")}
        if "code" not in columns:  # gateway.db tạo trước khi lưu mã lý do của YoloUNO
            self._db.execute("ALTER TABLE commands ADD COLUMN code TEXT")

    def close(self):
        with self._lock:
            self._db.close()

    def image_path(self, frame_id):
        return str(self._frames_dir / f"{frame_id.node_id}_{frame_id.boot_id}_{frame_id.frame_seq}.jpg")

    def save_image(self, frame_id, data):
        path = Path(self.image_path(frame_id))
        path.write_bytes(data)
        with self._lock:
            if path not in self._files:
                self._files.append(path)
            while len(self._files) > self._max_files:
                oldest = self._files.popleft()
                oldest.unlink(missing_ok=True)
                with self._db:
                    self._db.execute("UPDATE frames SET image_path = NULL WHERE image_path = ?", (str(oldest),))
        return str(path)

    def save_frame(self, frame_id, received_at, image_age_ms, image_path, quality):
        if image_path and not Path(image_path).exists():
            image_path = None
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO frames VALUES (?, ?, ?, ?, ?, ?, ?)",
                (*_frame_key(frame_id), received_at, image_age_ms, image_path, quality),
            )

    def save_slots(self, frame_id, slots, quality, age_ms, received_at):
        rows = [
            (*_frame_key(frame_id), name, reading.state.value, reading.conf, quality, age_ms, received_at)
            for name, reading in slots.items()
        ]
        with self._lock, self._db:
            self._db.executemany("INSERT OR REPLACE INTO slot_states VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)

    def save_plate(self, frame_id, slot, reading, image_path, created_at):
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO plates (node_id, boot_id, frame_seq, slot, status, plate, det_conf, ocr_conf,"
                " image_path, created_at, color) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    *_frame_key(frame_id),
                    slot,
                    reading.status.value,
                    reading.plate,
                    reading.det_conf,
                    reading.ocr_conf,
                    image_path,
                    created_at,
                    reading.color.value if reading.color else None,
                ),
            )

    def save_command(self, cmd):
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO commands (command_id, action, source, ttl_ms, status, gate, created_at,"
                " finished_at, code) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    cmd.command_id,
                    cmd.action,
                    cmd.source,
                    cmd.ttl_ms,
                    cmd.status.value,
                    cmd.gate,
                    cmd.wall_time,
                    cmd.finished_wall_time,
                    cmd.code,
                ),
            )

    def get_command(self, command_id):
        with self._lock:
            row = self._db.execute("SELECT * FROM commands WHERE command_id = ?", (command_id,)).fetchone()
        return dict(row) if row else None

    def _slots_of(self, node_id, boot_id, frame_seq):
        rows = self._db.execute(
            "SELECT slot, state, conf, quality, age_ms FROM slot_states"
            " WHERE node_id = ? AND boot_id = ? AND frame_seq = ?",
            (node_id, boot_id, frame_seq),
        ).fetchall()
        return {row["slot"]: {k: row[k] for k in ("state", "conf", "quality", "age_ms")} for row in rows}

    def get_frame(self, frame_id):
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM frames WHERE node_id = ? AND boot_id = ? AND frame_seq = ?",
                _frame_key(frame_id),
            ).fetchone()
            if row is None:
                return None
            return {**dict(row), "slots": self._slots_of(*_frame_key(frame_id))}

    def history(self, limit):
        with self._lock:
            frames = self._db.execute(
                "SELECT * FROM frames ORDER BY received_at DESC, rowid DESC LIMIT ?", (limit,)
            ).fetchall()
            frame_rows = [
                {**_with_frame_id(row), "slots": self._slots_of(row["node_id"], row["boot_id"], row["frame_seq"])}
                for row in frames
            ]
            plates = self._db.execute("SELECT * FROM plates ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            commands = self._db.execute("SELECT * FROM commands ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return {
            "frames": frame_rows,
            "plates": [_with_frame_id(row) for row in plates],
            "commands": [dict(row) for row in commands],
        }
