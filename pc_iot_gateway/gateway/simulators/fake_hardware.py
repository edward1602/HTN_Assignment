"""TCP server đóng vai YoloUNO (UART) và gửi JPEG như Sensor Node.

Gateway nối vào bằng UART_PORT=socket://127.0.0.1:7777. Mỗi chu kỳ gửi một bản
tin slots và một ảnh cùng frame_id, luân phiên thứ tự đến. frame_seq tăng theo
mốc lịch nên mốc bị bỏ sẽ tạo khoảng trống.
"""

import argparse
import io
import logging
import os
import socket
import threading
import time

import httpx
from PIL import Image, ImageDraw

from parking_gateway.protocol import (
    SLOT_NAMES,
    FrameId,
    LineBuffer,
    ProtocolError,
    encode_message,
    parse_message,
)

logger = logging.getLogger("fake_hardware")

LETTERS = {"F": "FREE", "O": "OCCUPIED", "U": "UNKNOWN"}
COLORS = ((220, 40, 40), (40, 220, 40), (40, 40, 220))
FREE_COLOR = (15, 15, 15)
UNKNOWN_COLOR = (128, 128, 128)
HEARTBEAT_S = 2.0


def parse_pattern(text):
    rows = []
    for row in text.split(","):
        if len(row) != len(SLOT_NAMES) or set(row) - set(LETTERS):
            raise ValueError(f"mẫu không hợp lệ: {row!r}")
        rows.append(tuple(LETTERS[letter] for letter in row))
    return rows


def parse_seq_set(text):
    return {int(item) for item in text.split(",") if item}


def make_jpeg(states, size=(800, 600)):
    image = Image.new("RGB", size, FREE_COLOR)
    draw = ImageDraw.Draw(image)
    band = size[0] // len(SLOT_NAMES)
    for index, state in enumerate(states):
        color = {"FREE": FREE_COLOR, "UNKNOWN": UNKNOWN_COLOR}.get(state, COLORS[index])
        draw.rectangle((index * band, 0, (index + 1) * band - 1, size[1]), fill=color)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def build_slots_message(frame_id, states, age_ms=350):
    return {
        "type": "slots",
        "frame_id": frame_id.to_dict(),
        "age_ms": age_ms,
        "slots": {
            name: {"state": state, "conf": 0.4 if state == "UNKNOWN" else 0.97}
            for name, state in zip(SLOT_NAMES, states)
        },
    }


class FakeYolo:
    """Logic bản tin của YoloUNO: lệnh trùng mã hoặc hết hạn không được thực thi."""

    def __init__(self):
        self.gate = "CLOSED"
        self.seen = set()
        self.plates = {}

    def handle(self, msg):
        kind = msg["type"]
        if kind == "hello":
            return [{"type": "hello", "role": "yolouno"}, {"type": "io_state", "gate": self.gate}]
        if kind == "plate_result":
            self.plates[msg["slot"]] = msg["plate"]
            return []
        if kind != "command":
            return []
        command_id = msg["command_id"]
        if command_id in self.seen:
            return [self._result(command_id, "REJECTED")]
        self.seen.add(command_id)
        self.gate = "OPEN" if msg["action"] == "OPEN" else "CLOSED"
        return [self._result(command_id, "APPLIED"), {"type": "io_state", "gate": self.gate}]

    def _result(self, command_id, result):
        return {"type": "command_result", "command_id": command_id, "result": result, "gate": self.gate}


class UartServer:
    def __init__(self, port, yolo):
        self._yolo = yolo
        self._server = socket.create_server(("127.0.0.1", port))
        self._conn = None
        self._lock = threading.Lock()
        self.ready = threading.Event()

    def start(self):
        threading.Thread(target=self._accept_loop, daemon=True).start()
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()

    def send(self, msg):
        with self._lock:
            if self._conn is None:
                return False
            try:
                self._conn.sendall(encode_message(msg))
                return True
            except OSError:
                return False

    def _accept_loop(self):
        while True:
            conn, _ = self._server.accept()
            with self._lock:
                self._conn = conn
            logger.info("Gateway đã nối UART")
            self._read_loop(conn)
            with self._lock:
                self._conn = None
            self.ready.clear()
            conn.close()

    def _read_loop(self, conn):
        buffer = LineBuffer()
        while True:
            try:
                data = conn.recv(1024)
            except OSError:
                return
            if not data:
                return
            for line in buffer.feed(data):
                try:
                    msg = parse_message(line)
                except ProtocolError as exc:
                    logger.warning("Dòng sai từ Gateway: %s", exc)
                    continue
                if msg["type"] == "hello":
                    self.ready.set()
                for reply in self._yolo.handle(msg):
                    self.send(reply)
                if msg["type"] == "command":
                    logger.info("Lệnh %s → cổng %s", msg["action"], self._yolo.gate)
                elif msg["type"] == "plate_result":
                    logger.info("Biển số %s: %s", msg["slot"], msg["plate"])

    def _heartbeat_loop(self):
        while True:
            time.sleep(HEARTBEAT_S)
            self.send({"type": "heartbeat"})


def image_headers(frame_id, states, period, device_id="fake-sensor", token="", http_occupancy=False):
    """Header như firmware Sensor. Khi http_occupancy bật thì giống hẳn Sensor thật:
    gửi X-Occupancy (bỏ khi có ô UNKNOWN) và không gửi X-Boot-Id, X-Image-Age-Ms, X-Period-S."""
    headers = {
        "Content-Type": "image/jpeg",
        "X-Device-Id": device_id,
        "X-Frame-Id": str(frame_id.frame_seq),
        "X-Command-Id": "0",
    }
    if token:
        headers["X-Device-Token"] = token
    if http_occupancy:
        if "UNKNOWN" not in states:
            headers["X-Occupancy"] = "".join("F" if state == "OCCUPIED" else "E" for state in states)
    else:
        headers.update({"X-Boot-Id": str(frame_id.boot_id), "X-Image-Age-Ms": "200", "X-Period-S": str(period)})
    return headers


def post_image(http, gateway, frame_id, states, period, **options):
    headers = image_headers(frame_id, states, period, **options)
    try:
        response = http.post(f"{gateway}/api/frames", content=make_jpeg(states), headers=headers)
        logger.info("Ảnh %s: %s %s", frame_id.frame_seq, response.status_code, response.text)
    except httpx.HTTPError as exc:
        logger.warning("Không gửi được ảnh %s: %s", frame_id.frame_seq, exc)


def wait_for_gateway(http, gateway, server, timeout=30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.ready.wait(0.2):
            try:
                if http.get(f"{gateway}/api/status").status_code == 200:
                    return True
            except httpx.HTTPError:
                pass
    return False


def run_cycles(args, server, http):
    rows = parse_pattern(args.pattern)
    start = time.monotonic()
    next_cycle = 0
    while True:
        delay = start + next_cycle * args.period - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        cycle = int((time.monotonic() - start) / args.period)  # bỏ mốc đã qua, không chụp dồn
        if args.cycles and cycle >= args.cycles:
            return
        next_cycle = cycle + 1
        seq = args.start_seq + cycle
        states = rows[cycle % len(rows)]
        frame_id = FrameId(args.node_id, args.boot_id, seq)
        options = {"device_id": args.device_id, "token": args.token, "http_occupancy": args.http_occupancy}

        def send_status():
            if not (args.http_occupancy or seq in args.drop_status):
                server.send(build_slots_message(frame_id, states))

        def send_image():
            if seq not in args.drop_image:
                post_image(http, args.gateway, frame_id, states, args.period, **options)

        for step in (send_status, send_image) if seq % 2 == 0 else (send_image, send_status):
            step()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=7777)
    parser.add_argument("--gateway", default="http://127.0.0.1:8000")
    parser.add_argument("--period", type=float, default=10.0)
    parser.add_argument("--pattern", default="FOF,OOO,OOO,OOF", help="F/O/U cho từng ô, phân cách bằng dấu phẩy")
    parser.add_argument(
        "--drop-image", type=parse_seq_set, default=set(), help="các frame_seq không gửi ảnh, ví dụ 8,12"
    )
    parser.add_argument("--drop-status", type=parse_seq_set, default=set(), help="các frame_seq không gửi trạng thái")
    parser.add_argument("--cycles", type=int, default=0, help="số chu kỳ, 0 là chạy mãi; hết chu kỳ vẫn nhận lệnh")
    parser.add_argument("--node-id", type=int, default=1)
    parser.add_argument("--boot-id", type=int, default=7)
    parser.add_argument("--start-seq", type=int, default=1)
    parser.add_argument("--device-id", default="fake-sensor")
    parser.add_argument(
        "--token", default=os.environ.get("DEVICE_TOKEN", ""), help="X-Device-Token, mặc định lấy DEVICE_TOKEN"
    )
    parser.add_argument(
        "--http-occupancy",
        action="store_true",
        help="giống Sensor thật: trạng thái ô đi trong X-Occupancy, không gửi slots qua UART, không gửi X-Boot-Id",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    server = UartServer(args.port, FakeYolo())
    server.start()
    logger.info("Chờ Gateway nối vào cổng %s", args.port)
    with httpx.Client(timeout=5, trust_env=False) as http:
        if not wait_for_gateway(http, args.gateway, server):
            raise SystemExit("Gateway không sẵn sàng")
        run_cycles(args, server, http)
    logger.info("Hết chu kỳ, vẫn giữ UART để nhận lệnh")
    while True:
        time.sleep(1)


if __name__ == "__main__":
    main()
