"""Cong cu PC thu anh ESP32-S3 va luu frame + ROI co nhan cho TinyML/OCR."""
import json
import os
import re
import ssl
import tempfile
import threading
import time
from io import BytesIO
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

import settings

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "parking_dataset" / "data"
SAMPLES = DATA / "samples"
ARCHIVE = DATA / "archive"
LATEST = DATA / "latest.jpg"
FROZEN = DATA / "frozen.jpg"
MANIFEST = SAMPLES / "labels.jsonl"
INDEX = ROOT / "index.html"
PLATES = json.loads((ROOT / "plates.json").read_text(encoding="utf-8"))
PLATE_STYLES = {plate: style for style, values in PLATES.items() for plate in values}
if len(PLATE_STYLES) != 40 or set(PLATES) != {"white", "blue"}:
    raise RuntimeError("plates.json must contain 40 distinct plates in white/blue groups")
PLAN_FILE = ROOT / "sample_plan.json"


def load_sample_plan() -> dict[int, dict]:
    """Load the tracked capture plan without depending on local-only docs."""
    raw = json.loads(PLAN_FILE.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or set(raw) != {str(number) for number in range(1, 321)}:
        raise RuntimeError("sample_plan.json must contain exactly samples 001-320")
    plan = {}
    for number in range(1, 321):
        row = raw[str(number)]
        session_id = "S1" if number <= 160 else "S2"
        slots = row.get("slots")
        if (row.get("sample_id") != f"{session_id}-{number:03d}"
                or row.get("session_id") != session_id
                or not isinstance(slots, list) or len(slots) != 3
                or row.get("combination") != "".join(slot.get("state", "") for slot in slots)):
            raise RuntimeError(f"Invalid sample plan entry: {number}")
        occupied = []
        for slot in slots:
            if slot["state"] == "E":
                if slot.get("plate") != "NONE" or slot.get("car") is not None:
                    raise RuntimeError(f"Invalid empty slot in sample {number}")
            elif slot["state"] == "F":
                if slot.get("plate") not in PLATE_STYLES or slot.get("car") not in ("xe A", "xe B", "xe C"):
                    raise RuntimeError(f"Invalid occupied slot in sample {number}")
                occupied.append(slot["plate"])
            else:
                raise RuntimeError(f"Invalid slot state in sample {number}")
        if len(occupied) != len(set(occupied)):
            raise RuntimeError(f"Duplicate plate in sample {number}")
        plan[number] = row
    return plan


SAMPLE_PLAN = load_sample_plan()
lock = threading.Lock()
state = {"latest": None, "frozen": None, "pending": None,
         "next_command": int(time.time()) & 0xFFFFFFFF, "sample_count": 0,
         "next_sample_number": 1}


def jpeg_dimensions(data: bytes) -> tuple[int, int]:
    """Doc kich thuoc tu JPEG SOF, khong phu thuoc Pillow."""
    if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        raise ValueError("JPEG thieu SOI/EOI")
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            raise ValueError("JPEG marker khong hop le")
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            break
        marker = data[pos]
        pos += 1
        if marker == 0xDA:
            break
        if marker in (0x01, 0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            continue
        if pos + 2 > len(data):
            break
        size = int.from_bytes(data[pos:pos + 2], "big")
        if size < 2 or pos + size > len(data):
            break
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB):
            if size < 7:
                break
            height = int.from_bytes(data[pos + 3:pos + 5], "big")
            width = int.from_bytes(data[pos + 5:pos + 7], "big")
            if width and height:
                return width, height
        pos += size
    raise ValueError("Khong doc duoc kich thuoc JPEG")


def write_atomic(path: Path, data: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def load_samples() -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    numbers = []
    if MANIFEST.exists():
        with MANIFEST.open(encoding="utf-8") as file:
            records = [json.loads(line) for line in file if line.strip()]
        state["sample_count"] = len(records)
        numbers.extend(record["sample_number"] for record in records)
    for path in SAMPLES.iterdir():
        match = re.fullmatch(r"sample_(\d{6})(?:_.*)?", path.name)
        if path.is_dir() and match:
            numbers.append(int(match.group(1)))
    state["next_sample_number"] = max(numbers, default=0) + 1


def validate_sample(payload: dict) -> dict:
    number = payload.get("sample_number")
    session_id = payload.get("session_id", "S1")
    slots = payload.get("slots")
    if number is not None and (type(number) is not int or not 1 <= number <= 999999):
        raise ValueError("So lan lay mau phai la so nguyen duong")
    if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,24}", session_id):
        raise ValueError("Ma buoi chup chi gom chu, so, gach ngang hoac gach duoi")
    if not isinstance(slots, list) or len(slots) != 3:
        raise ValueError("Can nhap dung 3 o P1, P2, P3")
    normalized = []
    occupied_plates = []
    for index, entry in enumerate(slots, start=1):
        if not isinstance(entry, dict) or entry.get("slot") != f"P{index}":
            raise ValueError("Thu tu o do phai la P1, P2, P3")
        state_code, plate = entry.get("state"), entry.get("plate")
        if state_code not in ("E", "F"):
            raise ValueError(f"P{index}: trang thai phai la E hoac F")
        if plate != "NONE" and plate not in PLATE_STYLES:
            raise ValueError(f"P{index}: bien so khong thuoc danh sach 40 bien")
        if state_code == "E" and plate != "NONE":
            raise ValueError(f"P{index}: o trong phai chon NONE")
        if plate != "NONE":
            occupied_plates.append(plate)
        normalized.append({"slot": f"P{index}", "state": state_code, "plate": plate,
                           "plate_style": PLATE_STYLES.get(plate)})
    if len(occupied_plates) != len(set(occupied_plates)):
        raise ValueError("Mot bien so khong the xuat hien o hai o trong cung anh")
    return {"sample_number": number, "session_id": session_id, "slots": normalized}


def sample_exists(number: int) -> bool:
    return (SAMPLES / f"sample_{number:06d}").exists() or any(
        SAMPLES.glob(f"sample_{number:06d}_*"))


def assign_sample_number(sample: dict) -> None:
    if sample["sample_number"] is None:
        number = state["next_sample_number"]
        while number <= 999999 and sample_exists(number):
            number += 1
        if number > 999999:
            raise ValueError("Da het so thu tu mau")
        sample["sample_number"] = number


def save_sample(jpeg: bytes, info: dict, sample: dict, source: str) -> dict:
    if sample_exists(sample["sample_number"]):
        raise ValueError("So mau da ton tai")
    folder = f"sample_{sample['sample_number']:06d}"
    destination = SAMPLES / folder
    roi_files = {}
    full_filename = "__".join(
        f"{entry['slot']}-{entry['state']}-{entry['plate']}" for entry in sample["slots"]
    ) + ".jpg"
    with Image.open(BytesIO(jpeg)) as image:
        image.load()
        if image.size != (info["width"], info["height"]):
            raise ValueError("Kich thuoc JPEG va metadata khong khop")
        with tempfile.TemporaryDirectory(prefix=".staging_", dir=SAMPLES) as staging_name:
            staging = Path(staging_name)
            (staging / "full").mkdir()
            (staging / "full" / full_filename).write_bytes(jpeg)
            for entry in sample["slots"]:
                slot = entry["slot"]
                x1, y1, x2, y2 = settings.ROI_BY_SLOT[slot]
                if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
                    raise ValueError(f"ROI {slot} khong hop le trong settings.py")
                box = (round(x1 * image.width), round(y1 * image.height),
                       round(x2 * image.width), round(y2 * image.height))
                filename = f"{slot}-{entry['state']}-{entry['plate']}.jpg"
                image.crop(box).save(staging / filename, format="JPEG", quality=95, subsampling=0)
                roi_files[slot] = f"{folder}/{filename}"
            staging.rename(destination)
    record = {**info, **sample, "full_file": f"{folder}/full/{full_filename}",
              "roi_files": roi_files, "source": source}
    with MANIFEST.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")
    state["sample_count"] += 1
    state["next_sample_number"] = max(state["next_sample_number"], sample["sample_number"] + 1)
    return record


def next_command_id() -> int:
    command_id = state["next_command"]
    state["next_command"] = (command_id + 1) & 0xFFFFFFFF or 1
    return command_id


def archive_session() -> str | None:
    """Reset is recoverable: move current images and labels under data/archive/."""
    if not any(path.exists() for path in (LATEST, FROZEN, SAMPLES)):
        return None
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    destination = ARCHIVE / f"reset_{time.time_ns()}"
    destination.mkdir()
    for path in (LATEST, FROZEN, SAMPLES):
        if path.exists():
            path.rename(destination / path.name)
    SAMPLES.mkdir()
    return str(destination)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def reply(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def json_reply(self, status: int, value: dict) -> None:
        self.reply(status, json.dumps(value, ensure_ascii=False).encode("utf-8"))

    def device_auth(self) -> bool:
        return self.headers.get("X-Device-Token") == settings.DEVICE_TOKEN

    def local_browser(self) -> bool:
        return self.client_address[0] in ("127.0.0.1", "::1")

    def read_body(self, limit: int) -> bytes:
        size = int(self.headers.get("Content-Length", "0"))
        if size <= 0 or size > limit:
            raise ValueError("Content-Length vuot gioi han hoac khong hop le")
        return self.rfile.read(size)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/device/command":
            if not self.device_auth():
                return self.json_reply(401, {"error": "invalid device token"})
            with lock:
                pending = state["pending"]
                command = ("R" if pending["type"] == "reset" else "") + str(pending["id"]) if pending else "0"
            return self.reply(200, command.encode(), "text/plain; charset=utf-8")
        if not self.local_browser():
            return self.json_reply(403, {"error": "browser UI is localhost only"})
        if path == "/":
            return self.reply(200, INDEX.read_bytes(), "text/html; charset=utf-8")
        if path == "/api/plates":
            return self.json_reply(200, PLATES)
        if path == "/api/sample-plan":
            return self.json_reply(200, SAMPLE_PLAN)
        if path == "/api/status":
            with lock:
                payload = {
                    "latest": state["latest"],
                    "display": state["frozen"] or state["latest"],
                    "paused": state["frozen"] is not None,
                    "pending": state["pending"],
                    "sample_count": state["sample_count"],
                    "next_sample_number": state["next_sample_number"],
                    "roi_by_slot": settings.ROI_BY_SLOT,
                }
            return self.json_reply(200, payload)
        if path == "/api/view.jpg":
            with lock:
                selected = FROZEN if state["frozen"] else LATEST
                if not selected.exists():
                    return self.json_reply(404, {"error": "chua co anh"})
                jpeg = selected.read_bytes()
            return self.reply(200, jpeg, "image/jpeg")
        if path == "/api/latest.jpg":
            if not LATEST.exists():
                return self.json_reply(404, {"error": "chua co anh"})
            return self.reply(200, LATEST.read_bytes(), "image/jpeg")
        return self.json_reply(404, {"error": "not found"})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/frames":
            return self.receive_frame()
        if path == "/api/device/reset_ack":
            return self.reset_ack()
        if not self.local_browser():
            return self.json_reply(403, {"error": "browser UI is localhost only"})
        if path not in ("/api/capture", "/api/samples/request", "/api/samples/save",
                        "/api/pause", "/api/resume", "/api/reset"):
            return self.json_reply(404, {"error": "not found"})
        try:
            payload = json.loads(self.read_body(4096))
            if not isinstance(payload, dict):
                raise ValueError("JSON object required")
            sample = validate_sample(payload) if path in ("/api/samples/request", "/api/samples/save") else None
            with lock:
                if path == "/api/pause":
                    if not state["latest"] or not LATEST.exists():
                        return self.json_reply(409, {"error": "Chua co anh de tam dung"})
                    if not state["frozen"]:
                        write_atomic(FROZEN, LATEST.read_bytes())
                        state["frozen"] = state["latest"].copy()
                    return self.json_reply(200, {"paused": True, "frame_id": state["frozen"]["frame_id"]})
                if path == "/api/resume":
                    state["frozen"] = None
                    FROZEN.unlink(missing_ok=True)
                    return self.json_reply(200, {"paused": False})
                if path == "/api/reset":
                    archived = archive_session()
                    state["latest"] = None
                    state["frozen"] = None
                    state["sample_count"] = 0
                    state["next_sample_number"] = 1
                    command_id = next_command_id()
                    state["pending"] = {"id": command_id, "type": "reset",
                                        "created_at": datetime.now(timezone.utc).isoformat()}
                    return self.json_reply(202, {"command_id": command_id, "archived": archived})
                if path == "/api/samples/save":
                    if not state["frozen"] or not FROZEN.exists():
                        return self.json_reply(409, {"error": "Hay Pause anh truoc khi luu mau dang xem"})
                    if state["pending"]:
                        return self.json_reply(409, {"error": "Dang cho lenh truoc hoan tat"})
                    assign_sample_number(sample)
                    if sample_exists(sample["sample_number"]):
                        return self.json_reply(409, {"error": "So mau da ton tai"})
                    record = save_sample(FROZEN.read_bytes(), state["frozen"], sample, "paused_frame")
                    return self.json_reply(201, {"saved": record})
                if state["pending"]:
                    return self.json_reply(409, {"error": "Dang cho anh tu lenh truoc"})
                if sample:
                    assign_sample_number(sample)
                    if sample_exists(sample["sample_number"]):
                        return self.json_reply(409, {"error": "So mau da ton tai"})
                command_id = next_command_id()
                state["pending"] = {"id": command_id, "type": "sample" if sample else "capture",
                                    "sample": sample, "created_at": datetime.now(timezone.utc).isoformat()}
            return self.json_reply(202, {"command_id": command_id, "message": "Dang cho ESP chụp ảnh mới"})
        except (ValueError, json.JSONDecodeError) as exc:
            return self.json_reply(400, {"error": str(exc)})

    def receive_frame(self) -> None:
        if not self.device_auth():
            return self.json_reply(401, {"error": "invalid device token"})
        if self.headers.get("Content-Type") != "image/jpeg":
            return self.json_reply(415, {"error": "expected image/jpeg"})
        try:
            frame_id = int(self.headers.get("X-Frame-Id", ""))
            command_id = int(self.headers.get("X-Command-Id", "0"))
            boot_id = int(self.headers.get("X-Boot-Id", ""))
            image_age_ms = int(self.headers.get("X-Image-Age-Ms", ""))
            capture_period_ms = int(self.headers.get("X-Capture-Period-Ms", ""))
            device_id = self.headers.get("X-Device-Id", "")
            occupancy = self.headers.get("X-Occupancy")
            if (frame_id <= 0 or command_id < 0 or not 0 <= boot_id <= 0xFFFFFFFF or
                    not 0 <= image_age_ms <= 0xFFFFFFFF or not 1 <= capture_period_ms <= 3600000 or
                    not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", device_id)):
                raise ValueError("Frame/device ID khong hop le")
            if occupancy is not None and not re.fullmatch(r"[EF]{3}", occupancy):
                raise ValueError("X-Occupancy phai gom 3 trang thai E/F")
            jpeg = self.read_body(settings.MAX_JPEG_BYTES)
            if len(jpeg) != int(self.headers["Content-Length"]):
                raise ValueError("Anh bi thieu byte")
            width, height = jpeg_dimensions(jpeg)
        except (ValueError, TypeError) as exc:
            return self.json_reply(400, {"error": str(exc)})
        now = datetime.now(timezone.utc).isoformat()
        info = {"device_id": device_id, "boot_id": boot_id, "frame_id": frame_id,
                "image_age_ms": image_age_ms, "capture_period_ms": capture_period_ms,
                "bytes": len(jpeg),
                "width": width, "height": height, "received_at": now, "command_id": command_id,
                "occupancy": occupancy}
        with lock:
            pending = state["pending"]
            if pending and pending["type"] == "reset":
                return self.json_reply(409, {"error": "reset in progress"})
            if command_id and (not pending or pending["id"] != command_id):
                return self.json_reply(409, {"error": "unknown command ID"})
            if command_id and pending["type"] == "sample":
                sample = pending["sample"]
                if sample_exists(sample["sample_number"]):
                    return self.json_reply(409, {"error": "sample already exists"})
                save_sample(jpeg, info, sample, "new_capture")
            write_atomic(LATEST, jpeg)
            state["latest"] = info
            if command_id:
                state["pending"] = None
        self.json_reply(200, {"ok": True, "frame_id": frame_id})

    def reset_ack(self) -> None:
        if not self.device_auth():
            return self.json_reply(401, {"error": "invalid device token"})
        try:
            command_id = int(self.headers.get("X-Command-Id", ""))
        except ValueError:
            return self.json_reply(400, {"error": "invalid command ID"})
        with lock:
            pending = state["pending"]
            if not pending or pending["type"] != "reset" or pending["id"] != command_id:
                return self.json_reply(409, {"error": "unknown reset command"})
            state["pending"] = None
        self.json_reply(200, {"ok": True})

    def log_message(self, format: str, *args: object) -> None:
        pass


class TLSServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, address: tuple[str, int], context: ssl.SSLContext):
        self.tls_context = context
        super().__init__(address, Handler)

    def process_request_thread(self, request, client_address) -> None:
        try:
            request.settimeout(10)
            secure_request = self.tls_context.wrap_socket(request, server_side=True)
            secure_request.settimeout(20)
        except (OSError, ssl.SSLError):
            request.close()
            return
        super().process_request_thread(secure_request, client_address)


def main() -> None:
    DATA.mkdir(exist_ok=True)
    load_samples()
    cert = ROOT / "certs" / "gateway.crt"
    key = ROOT / "certs" / "gateway.key"
    if not cert.exists() or not key.exists():
        raise SystemExit("Chay 'python generate_cert.py --ip <IPv4_PC>' truoc.")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile=cert, keyfile=key)
    server = TLSServer((settings.HOST, settings.PORT), context)
    print(f"PC sample collector: https://localhost:{settings.PORT}/")
    print(f"ESP endpoint: https://{settings.PC_LAN_IP}:{settings.PORT}/api/frames")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
