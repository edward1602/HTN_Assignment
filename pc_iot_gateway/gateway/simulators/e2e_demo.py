"""Chạy thật Gateway cùng hai bộ giả lập với chu kỳ 1 giây và in bằng chứng.

Kịch bản: FOF, OOO ×3, OOF, FOF ×5; seq 8 mất ảnh. Cảnh báo phải bật đúng ở seq 3
và xóa ở seq 6. Mọi ảnh đều kèm X-Device-Token.

--status-via uart (mặc định): ảnh đi qua HTTP còn trạng thái đi qua UART, seq 9 mất
trạng thái; biển số đọc từ ảnh khớp trạng thái của cùng frame_id chứng minh ghép đúng.

--status-via http: giống Sensor thật hiện nay. Trạng thái ô đi trong X-Occupancy, không
có X-Boot-Id nên Gateway tự gán boot_id; UART chỉ còn dùng cho lệnh cổng.
"""

import argparse
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from simulators.fake_plate_service import PLATES

GATEWAY_DIR = Path(__file__).resolve().parent.parent
HTTP_PORT, UART_PORT, PLATE_PORT = 18000, 17777, 18080
URL = f"http://127.0.0.1:{HTTP_PORT}"
PATTERN = ["FOF", "OOO", "OOO", "OOO", "OOF", "FOF", "FOF", "FOF", "FOF", "FOF"]
DROP_IMAGE, DROP_STATUS = 8, 9
BOOT_ID = 7
TOKEN = "e2e-token"
LETTERS = {"F": "FREE", "O": "OCCUPIED", "U": "UNKNOWN"}


def spawn(name, args, env, log_dir):
    log = open(log_dir / f"{name}.log", "w", encoding="utf-8")
    return subprocess.Popen(
        [sys.executable, "-m", *args], cwd=GATEWAY_DIR, env=env, stdout=log, stderr=subprocess.STDOUT
    )


def wait_ready(http, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if http.get("/api/status").json()["connections"]["uart"]:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise SystemExit("Gateway không sẵn sàng")


def run_gate(http, action):
    body = http.post("/api/gate", json={"action": action}).json()
    while True:
        row = http.get(f"/api/commands/{body['command_id']}").json()
        if row["status"] != "PENDING":
            return row
        time.sleep(0.05)


def wait_finished(http, timeout=40.0):
    deadline = time.monotonic() + timeout
    status = {}
    while time.monotonic() < deadline:
        status = http.get("/api/status").json()
        frame = status["frame_id"] or {}
        if frame.get("frame_seq", 0) >= len(PATTERN) and status["stats"].get("pending_frames") == 0:
            break
        time.sleep(0.2)
    time.sleep(1)
    return http.get("/api/status").json()


def query(db, sql, *params):
    return [dict(row) for row in db.execute(sql, params).fetchall()]


def check(results, label, passed, detail=""):
    results.append(passed)
    print(f"[{'ĐẠT' if passed else 'LỖI'}] {label} {detail}".rstrip())


def verify(status, db, gate_rows, via):
    results = []
    print("\n--- /api/status ---")
    alarm = status["alarm"]
    events = [(e["event"], e["frame_id"]["frame_seq"], e["occupancy_pct"]) for e in alarm["events"]]
    print(f"alarm: active={alarm['active']} activations={alarm['activations']} clears={alarm['clears']}")
    print(f"events: {events}")
    print(f"gate={status['gate']} stats={status['stats']}")
    print(f"plates: { {slot: (p['status'], p['plate']) for slot, p in status['plates'].items()} }")
    check(
        results,
        "cảnh báo bật đúng một lần ở seq 3 rồi xóa ở seq 6",
        alarm["activations"] == 1
        and alarm["clears"] == 1
        and not alarm["active"]
        and [e[:2] for e in events] == [("ACTIVATED", 3), ("CLEARED", 6)],
    )

    print("\n--- SQLite: frames ---")
    frames = query(db, "SELECT frame_seq, quality, image_path IS NOT NULL AS has_image FROM frames ORDER BY frame_seq")
    print([tuple(row.values()) for row in frames])
    expected = {seq: "COMPLETE" for seq in range(1, len(PATTERN) + 1)}
    if via == "uart":
        expected[DROP_IMAGE], expected[DROP_STATUS] = "MISSING_IMAGE", "MISSING_STATUS"
    else:
        del expected[DROP_IMAGE]  # trạng thái đi cùng ảnh nên mất ảnh là mất cả khung
        boot = status["frame_id"]["boot_id"]
        check(results, "Gateway tự gán boot_id khi thiếu X-Boot-Id", boot != BOOT_ID, f"(boot_id {boot})")
    check(
        results, "chất lượng khung đúng kể cả khung thiếu", {r["frame_seq"]: r["quality"] for r in frames} == expected
    )

    print(f"\n--- SQLite: ghép trạng thái ({via.upper()}) với biển số đọc từ ảnh (HTTP) ---")
    rows = query(
        db,
        "SELECT s.frame_seq, s.slot, s.state, p.status, p.plate FROM slot_states s"
        " LEFT JOIN plates p ON p.frame_seq = s.frame_seq AND p.slot = s.slot AND p.boot_id = s.boot_id"
        " WHERE s.quality = 'COMPLETE' ORDER BY s.frame_seq, s.slot",
    )
    print(*[f"seq {r['frame_seq']} {r['slot']}: {r['state']:8} {r['status']} {r['plate']}" for r in rows[:9]], sep="\n")
    print(f"... tổng {len(rows)} dòng")

    def row_ok(row):
        state = LETTERS[PATTERN[row["frame_seq"] - 1][int(row["slot"][1]) - 1]]
        if state == "OCCUPIED":
            return row["state"] == state and row["status"] == "READ" and row["plate"] == PLATES[row["slot"]]
        return row["state"] == state and row["status"] == "NO_PLATE"

    complete = sum(quality == "COMPLETE" for quality in expected.values())
    check(
        results, "mọi ô ở khung COMPLETE khớp đúng frame_id", len(rows) == 3 * complete and all(row_ok(r) for r in rows)
    )
    read_count = sum(r["status"] == "READ" for r in rows)
    check(results, "biển số đạt READ", read_count > 0, f"({read_count} ô)")

    print("\n--- SQLite: commands ---")
    commands = query(db, "SELECT command_id, action, source, status, gate FROM commands ORDER BY created_at")
    print(*commands, sep="\n")
    outcome = [(r["action"], r["status"], r["gate"]) for r in commands]
    check(
        results,
        "lệnh mở và đóng đi hết vòng",
        outcome == [("OPEN", "APPLIED", "OPEN"), ("CLOSE", "APPLIED", "CLOSED")]
        and [r["status"] for r in gate_rows] == ["APPLIED", "APPLIED"],
    )
    return all(results)


def check_device_api(http):
    """Lệnh chụp ngay đi tới Sensor qua GET /api/device/command, chỉ khi có token đúng."""
    results = []
    print("\n--- Lệnh cho Sensor ---")
    created = http.post("/api/sensor/capture")
    command_id = created.json().get("command_id")
    polled = http.get("/api/device/command", headers={"X-Device-Token": TOKEN})
    no_token = http.get("/api/device/command")
    print(
        f"tạo lệnh {created.status_code} {created.json()}, Sensor hỏi: {polled.text!r}, thiếu token: {no_token.status_code}"
    )
    check(
        results,
        "lệnh chụp ngay trả về cho Sensor có token, thiếu token bị 401",
        created.status_code == 202 and polled.text == str(command_id) and no_token.status_code == 401,
    )
    return all(results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", help="mặc định tạo thư mục tạm mới")
    parser.add_argument("--status-via", choices=("uart", "http"), default="uart", help="đường đi của trạng thái ô")
    args = parser.parse_args()
    data_dir = Path(args.data_dir or tempfile.mkdtemp(prefix="parking_e2e_"))
    data_dir.mkdir(parents=True, exist_ok=True)
    print(f"Dữ liệu và log tại: {data_dir}")
    env = {
        **os.environ,
        "PYTHONUTF8": "1",
        "GATEWAY_HOST": "127.0.0.1",
        "GATEWAY_PORT": str(HTTP_PORT),
        "UART_PORT": f"socket://127.0.0.1:{UART_PORT}",
        "PLATE_SERVICE_URL": f"http://127.0.0.1:{PLATE_PORT}",
        "DATA_DIR": str(data_dir),
        "COREIOT_TOKEN": "",
        "DEVICE_TOKEN": TOKEN,
        "OCCUPANCY_FROM_HTTP": "1" if args.status_via == "http" else "0",
        "TLS_CERT": "",
        "TLS_KEY": "",
    }
    hardware = [
        "simulators.fake_hardware",
        f"--port={UART_PORT}",
        f"--gateway={URL}",
        "--period=1",
        f"--pattern={','.join(PATTERN)}",
        f"--drop-image={DROP_IMAGE}",
        f"--cycles={len(PATTERN)}",
        f"--boot-id={BOOT_ID}",
        f"--token={TOKEN}",
    ]
    hardware.append("--http-occupancy" if args.status_via == "http" else f"--drop-status={DROP_STATUS}")
    processes = [
        spawn("plate", ["simulators.fake_plate_service", f"--port={PLATE_PORT}"], env, data_dir),
        spawn("hardware", hardware, env, data_dir),
        spawn("gateway", ["parking_gateway"], env, data_dir),
    ]
    try:
        with httpx.Client(base_url=URL, timeout=5, trust_env=False) as http:
            wait_ready(http)
            gate_rows = [run_gate(http, "OPEN"), run_gate(http, "CLOSE")]
            status = wait_finished(http)
            db = sqlite3.connect(f"file:{data_dir / 'gateway.db'}?mode=ro", uri=True)
            db.row_factory = sqlite3.Row
            passed = verify(status, db, gate_rows, args.status_via)
            db.close()
            passed = check_device_api(http) and passed
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            process.wait(timeout=5)
    print("\nKẾT QUẢ:", "ĐẠT" if passed else "LỖI")
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
