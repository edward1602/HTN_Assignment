"""API HTTP và trang giám sát tối giản của Gateway.

Sensor chỉ dùng POST /api/frames và /api/device/* (kèm X-Device-Token khi đặt DEVICE_TOKEN).
Mọi đường dẫn khác là Web UI, chỉ nhận yêu cầu từ chính máy chạy Gateway.
"""

import hmac
import math
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from .commands import CommandStatus
from .device import CAPTURE, DEVICE_ID, OCCUPANCY, RESET
from .protocol import MAX_U32

MAX_PERIOD_S = 3600
LOCAL_HOSTS = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})
_REQUIRED = object()

PAGE = """<!doctype html>
<html lang="vi">
<head><meta charset="utf-8"><title>Smart Parking Gateway</title>
<style>
body{font-family:system-ui,sans-serif;margin:16px;max-width:760px}
.cells{display:flex;gap:8px;flex-wrap:wrap}
.cell{flex:1;min-width:140px;border:1px solid #888;padding:8px}
.FREE{background:#d7f5d7}.OCCUPIED{background:#f7d4d4}.UNKNOWN{background:#eee}
img{max-width:100%;margin-top:8px}
</style></head>
<body>
<h1>Smart Parking Gateway</h1>
<div class="cells" id="cells"></div>
<p id="summary"></p>
<p id="links"></p>
<p id="sensor"></p>
<p><button onclick="gate('OPEN')">Mở cổng</button>
<button onclick="gate('CLOSE')">Đóng cổng</button> <span id="result"></span></p>
<p><button onclick="capture()">Chụp ngay</button> <span id="capture"></span></p>
<img id="image" alt="Ảnh gần nhất">
<script>
const SLOTS = ["P1", "P2", "P3"];
const cells = document.getElementById("cells");
const views = {};
for (const slot of SLOTS) {
  const el = document.createElement("div");
  cells.appendChild(el);
  views[slot] = el;
}
async function refresh() {
  const s = await (await fetch("/api/status")).json();
  for (const slot of SLOTS) {
    const p = s.plates[slot];
    const age = p.age_s === null ? "" : ` (${p.age_s} s trước)`;
    views[slot].className = "cell " + s.slots[slot].state;
    views[slot].textContent = `${slot}: ${s.slots[slot].state} · biển số: ${p.plate || "-"}${age}`;
  }
  document.getElementById("summary").textContent =
    `Trống ${s.summary.free}, có xe ${s.summary.occupied}, chưa rõ ${s.summary.unknown}, ` +
    `lấp đầy ${s.summary.occupancy_pct}%, dữ liệu ${s.data_quality}, ` +
    `cổng ${s.gate}, bãi đầy: ${s.alarm.active ? "CÓ" : "không"}`;
  const c = s.connections;
  document.getElementById("links").textContent =
    `UART: ${c.uart ? "nối" : "mất"}, CoreIOT: ${c.coreiot_enabled ? (c.coreiot ? "nối" : "mất") : "tắt"}, ` +
    `dịch vụ biển số: ${c.plate_service === null ? "chưa gọi" : (c.plate_service ? "tốt" : "lỗi")}`;
  const last = s.sensor.last, cmd = s.sensor.command;
  document.getElementById("sensor").textContent =
    "Sensor: " + (last ? `${last.device_id} khung ${last.frame_id.frame_seq} (${last.age_s} s trước)` : "chưa gửi ảnh") +
    (cmd ? `, lệnh ${cmd.kind} ${cmd.command_id} đang chờ` : "");
  document.getElementById("image").src = "/api/frames/latest?t=" + Date.now();
}
async function capture() {
  const r = await fetch("/api/sensor/capture", {method: "POST"});
  const body = await r.json();
  document.getElementById("capture").textContent =
    r.ok ? `lệnh ${body.command_id} chờ Sensor lấy` : `không tạo được: ${body.detail}`;
}
async function gate(action) {
  const r = await fetch("/api/gate", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({action})});
  const body = await r.json();
  document.getElementById("result").textContent = `${action}: ${body.status}`;
  if (body.status === "PENDING") {
    setTimeout(async () => {
      const c = await (await fetch("/api/commands/" + body.command_id)).json();
      document.getElementById("result").textContent = `${action}: ${c.status}`;
    }, 1000);
  }
}
setInterval(() => refresh().catch(() => {}), 1000);
refresh().catch(() => {});
</script>
</body></html>
"""


class GateRequest(BaseModel):
    action: Literal["OPEN", "CLOSE"]
    ttl_ms: int | None = Field(default=None, gt=0, le=60000)


def _uint_header(headers, name, default=_REQUIRED):
    raw = headers.get(name, "").strip()
    if not raw:
        if default is _REQUIRED:
            raise HTTPException(400, f"thiếu {name}")
        return default
    if not (raw.isascii() and raw.isdigit()) or int(raw) > MAX_U32:
        raise HTTPException(400, f"{name} phải là số nguyên 32 bit không âm")
    return int(raw)


def _parse_frame_headers(headers, default_period_s):
    """Đọc header ảnh của firmware Sensor thành tham số cho GatewayCore.ingest_sensor_frame."""
    device_id = headers.get("x-device-id", "")
    if not DEVICE_ID.fullmatch(device_id):
        raise HTTPException(400, "X-Device-Id phải gồm 1–48 ký tự A-Z, a-z, 0-9, _ hoặc -")
    frame_no = _uint_header(headers, "X-Frame-Id")
    if frame_no == 0:
        raise HTTPException(400, "X-Frame-Id phải lớn hơn 0")
    occupancy = headers.get("x-occupancy", "").strip() or None
    if occupancy is not None and not OCCUPANCY.fullmatch(occupancy):
        raise HTTPException(400, "X-Occupancy phải gồm 3 ký tự E/F theo P1, P2, P3")
    period_raw = headers.get("x-period-s", "").strip()
    if period_raw:
        try:
            period_s = float(period_raw)
        except ValueError:
            raise HTTPException(400, "X-Period-S phải là số") from None
        if not (math.isfinite(period_s) and 0 < period_s <= MAX_PERIOD_S):
            raise HTTPException(400, "X-Period-S ngoài miền")
    else:
        period_s = default_period_s
    return {
        "device_id": device_id,
        "frame_no": frame_no,
        "boot_id": _uint_header(headers, "X-Boot-Id", None),
        "command_id": _uint_header(headers, "X-Command-Id", 0),
        "occupancy": occupancy,
        "age_ms": _uint_header(headers, "X-Image-Age-Ms", 0),
        "period_s": period_s,
    }


def _is_device_path(path):
    return path == "/api/frames" or path.startswith("/api/device/")


def _token_ok(given, expected):
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def _is_jpeg(data):
    return data[:3] == b"\xff\xd8\xff" and data.rstrip(b"\x00").endswith(b"\xff\xd9")


async def _read_body(request, limit):
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, "ảnh quá lớn")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise HTTPException(413, "ảnh quá lớn")
    return bytes(body)


def create_app(core, config):
    @asynccontextmanager
    async def lifespan(app):
        await run_in_threadpool(core.start)
        yield
        await run_in_threadpool(core.stop)

    app = FastAPI(title="Smart Parking Gateway", lifespan=lifespan)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if _is_device_path(request.url.path):
            token = request.headers.get("x-device-token", "")
            if config.device_token and not _token_ok(token, config.device_token):
                return JSONResponse({"detail": "X-Device-Token sai hoặc thiếu"}, status_code=401)
        elif request.client is None or request.client.host not in LOCAL_HOSTS:
            return JSONResponse({"detail": "Web UI chỉ mở cho máy chạy Gateway"}, status_code=403)
        return await call_next(request)

    @app.get("/", response_class=HTMLResponse)
    def index():
        return PAGE

    @app.post("/api/frames")
    async def post_frame(request: Request):
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type != "image/jpeg":
            raise HTTPException(415, "Content-Type phải là image/jpeg")
        fields = _parse_frame_headers(request.headers, config.period_s)
        body = await _read_body(request, config.max_image_bytes)
        if not _is_jpeg(body):
            raise HTTPException(400, "không phải JPEG đầy đủ")
        device_id, frame_no = fields.pop("device_id"), fields.pop("frame_no")
        result = await run_in_threadpool(lambda: core.ingest_sensor_frame(device_id, frame_no, body, **fields))
        return {"result": result}

    @app.get("/api/device/command", response_class=PlainTextResponse)
    def device_command():
        return core.device_commands.poll_text()

    @app.post("/api/device/reset_ack")
    def device_reset_ack(request: Request):
        command_id = _uint_header(request.headers, "X-Command-Id")
        if not core.ack_sensor_reset(command_id):
            raise HTTPException(409, "không có lệnh reset này đang chờ")
        return {"ok": True}

    @app.post("/api/sensor/{kind}", status_code=202)
    def sensor_command(kind: Literal["capture", "reset"]):
        cmd = core.device_commands.create(CAPTURE if kind == "capture" else RESET)
        if cmd is None:
            raise HTTPException(409, "đang có lệnh khác chờ Sensor")
        return {"command_id": cmd.command_id, "kind": cmd.kind}

    @app.get("/api/frames/latest")
    def latest_frame():
        path = core.latest_image()
        if path is None:
            raise HTTPException(404, "chưa có ảnh")
        return FileResponse(path, media_type="image/jpeg")

    @app.get("/api/status")
    def get_status():
        return core.status()

    @app.post("/api/gate")
    def post_gate(request: GateRequest):
        cmd = core.request_gate(request.action, source="web", ttl_ms=request.ttl_ms)
        code = 503 if cmd.status is CommandStatus.UART_OFFLINE else 202
        body = {"command_id": cmd.command_id, "action": cmd.action, "status": cmd.status.value}
        return JSONResponse(body, status_code=code)

    @app.get("/api/commands/{command_id}")
    def get_command(command_id: str):
        row = core.get_command(command_id)
        if row is None:
            raise HTTPException(404, "không có lệnh này")
        return row

    @app.get("/api/history")
    def get_history(limit: int = Query(50, ge=1, le=500)):
        return core.history(limit)

    return app
