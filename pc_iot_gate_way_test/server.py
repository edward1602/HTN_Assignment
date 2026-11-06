"""HTTPS gateway thu anh tu ESP32-S3 va tao bo mau TinyML. Python stdlib only."""
import json
import os
import re
import ssl
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import settings

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SAMPLES = DATA / "samples"
LATEST = DATA / "latest.jpg"
MANIFEST = SAMPLES / "labels.jsonl"
INDEX = ROOT / "index.html"
lock = threading.Lock()
state = {"latest": None, "pending": None, "next_command": int(time.time()) & 0xFFFFFFFF, "sample_count": 0}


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
    if MANIFEST.exists():
        with MANIFEST.open(encoding="utf-8") as file:
            state["sample_count"] = sum(1 for line in file if line.strip())


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def reply(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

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
                command = pending["id"] if pending else 0
            return self.reply(200, str(command).encode(), "text/plain; charset=utf-8")
        if not self.local_browser():
            return self.json_reply(403, {"error": "browser UI is localhost only"})
        if path == "/":
            return self.reply(200, INDEX.read_bytes(), "text/html; charset=utf-8")
        if path == "/api/status":
            with lock:
                payload = {
                    "latest": state["latest"],
                    "pending": state["pending"],
                    "sample_count": state["sample_count"],
                }
            return self.json_reply(200, payload)
        if path == "/api/latest.jpg":
            if not LATEST.exists():
                return self.json_reply(404, {"error": "chua co anh"})
            return self.reply(200, LATEST.read_bytes(), "image/jpeg")
        return self.json_reply(404, {"error": "not found"})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/frames":
            return self.receive_frame()
        if not self.local_browser():
            return self.json_reply(403, {"error": "browser UI is localhost only"})
        if path not in ("/api/capture", "/api/samples/request"):
            return self.json_reply(404, {"error": "not found"})
        try:
            payload = json.loads(self.read_body(4096))
            if not isinstance(payload, dict):
                raise ValueError("JSON object required")
            sample = None
            if path == "/api/samples/request":
                number = payload.get("sample_number")
                slots = payload.get("slots")
                if type(number) is not int or not 1 <= number <= 999999:
                    raise ValueError("So lan lay mau phai la so nguyen duong")
                if not isinstance(slots, list) or len(slots) != 3 or any(x not in ("E", "F") for x in slots):
                    raise ValueError("Ba o phai la E hoac F")
                sample = {"sample_number": number, "slots": slots}
            with lock:
                if state["pending"]:
                    return self.json_reply(409, {"error": "Dang cho anh tu lenh truoc"})
                if sample and any(SAMPLES.glob(f"sample_{sample['sample_number']:06d}_*.jpg")):
                    return self.json_reply(409, {"error": "So mau da ton tai"})
                command_id = state["next_command"]
                state["next_command"] = (state["next_command"] + 1) & 0xFFFFFFFF
                if state["next_command"] == 0:
                    state["next_command"] = 1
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
            device_id = self.headers.get("X-Device-Id", "")
            if frame_id <= 0 or command_id < 0 or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", device_id):
                raise ValueError("Frame/device ID khong hop le")
            jpeg = self.read_body(settings.MAX_JPEG_BYTES)
            if len(jpeg) != int(self.headers["Content-Length"]):
                raise ValueError("Anh bi thieu byte")
            width, height = jpeg_dimensions(jpeg)
        except (ValueError, TypeError) as exc:
            return self.json_reply(400, {"error": str(exc)})
        now = datetime.now(timezone.utc).isoformat()
        info = {"device_id": device_id, "frame_id": frame_id, "bytes": len(jpeg),
                "width": width, "height": height, "received_at": now, "command_id": command_id}
        with lock:
            pending = state["pending"]
            if command_id and (not pending or pending["id"] != command_id):
                return self.json_reply(409, {"error": "unknown command ID"})
            if command_id and pending["type"] == "sample":
                sample = pending["sample"]
                filename = f"sample_{sample['sample_number']:06d}_{device_id}_{frame_id:010d}.jpg"
                path = SAMPLES / filename
                if path.exists():
                    return self.json_reply(409, {"error": "sample already exists"})
                write_atomic(path, jpeg)
                record = {**info, **sample, "file": filename}
                with MANIFEST.open("a", encoding="utf-8") as file:
                    file.write(json.dumps(record, ensure_ascii=False) + "\n")
                state["sample_count"] += 1
            write_atomic(LATEST, jpeg)
            state["latest"] = info
            if command_id:
                state["pending"] = None
        self.json_reply(200, {"ok": True, "frame_id": frame_id})

    def log_message(self, format: str, *args: object) -> None:
        print(f"[{self.log_date_time_string()}] {self.client_address[0]} " + format % args)


def main() -> None:
    DATA.mkdir(exist_ok=True)
    load_samples()
    cert = ROOT / "certs" / "gateway.crt"
    key = ROOT / "certs" / "gateway.key"
    if not cert.exists() or not key.exists():
        raise SystemExit("Chay 'python generate_cert.py --ip <IPv4_PC>' truoc.")
    server = ThreadingHTTPServer((settings.HOST, settings.PORT), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile=cert, keyfile=key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    print(f"Gateway: https://localhost:{settings.PORT}/")
    print(f"ESP endpoint: https://{settings.PC_LAN_IP}:{settings.PORT}/api/frames")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
