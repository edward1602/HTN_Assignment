"""API HTTP và dashboard giám sát của Gateway.

Sensor chỉ dùng POST /api/frames và /api/device/* (kèm X-Device-Token khi đặt DEVICE_TOKEN).
Mọi đường dẫn khác là Web UI, chỉ nhận yêu cầu từ chính máy chạy Gateway.
"""

import hmac
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import evidence
from .commands import CommandStatus
from .device import CAPTURE, DEVICE_ID, OCCUPANCY, RESET
from .protocol import MAX_U32, FrameId

MAX_PERIOD_MS = 3_600_000
LOCAL_HOSTS = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})
_REQUIRED = object()

DASHBOARD = Path(__file__).resolve().parent / "static" / "dashboard.html"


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
    period_ms = _uint_header(headers, "X-Capture-Period-Ms", None)
    if period_ms is not None and not 0 < period_ms <= MAX_PERIOD_MS:
        raise HTTPException(400, f"X-Capture-Period-Ms phải từ 1 đến {MAX_PERIOD_MS}")
    return {
        "device_id": device_id,
        "frame_no": frame_no,
        "boot_id": _uint_header(headers, "X-Boot-Id", None),
        "command_id": _uint_header(headers, "X-Command-Id", 0),
        "occupancy": occupancy,
        "age_ms": _uint_header(headers, "X-Image-Age-Ms", 0),
        "period_s": default_period_s if period_ms is None else period_ms / 1000,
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

    page = DASHBOARD.read_text(encoding="utf-8")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        evidence.log("T10", "Mở giao diện giám sát - điều khiển trên Gateway local (%s)", request.client.host)
        return HTMLResponse(page, headers={"Cache-Control": "no-store"})

    @app.get("/api/config")
    def get_config():
        return core.settings()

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
        evidence.log("T10", "Gửi lệnh %s cho Sensor từ giao diện local, mã %s", kind, cmd.command_id)
        return {"command_id": cmd.command_id, "kind": cmd.kind}

    @app.get("/api/frames/latest")
    def latest_frame():
        path = core.latest_image()
        if path is None:
            raise HTTPException(404, "chưa có ảnh")
        return FileResponse(path, media_type="image/jpeg")

    @app.get("/api/frames/{node_id}/{boot_id}/{frame_seq}.jpg")
    def frame_image(node_id: int, boot_id: int, frame_seq: int):
        if not all(0 <= value <= MAX_U32 for value in (node_id, boot_id, frame_seq)):
            raise HTTPException(400, "frame_id phải là số nguyên 32 bit không âm")
        path = core.frame_image(FrameId(node_id, boot_id, frame_seq))
        if path is None:
            raise HTTPException(404, "không còn ảnh của khung này")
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
