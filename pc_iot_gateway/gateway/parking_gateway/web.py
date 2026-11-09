"""API HTTP và trang giám sát tối giản của Gateway."""

from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .commands import CommandStatus
from .protocol import FrameId

MAX_PERIOD_S = 3600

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
<p><button onclick="gate('OPEN')">Mở cổng</button>
<button onclick="gate('CLOSE')">Đóng cổng</button> <span id="result"></span></p>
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
  document.getElementById("image").src = "/api/frames/latest?t=" + Date.now();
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


def _parse_frame_headers(headers):
    try:
        frame_id = FrameId.from_dict(
            {
                "node_id": int(headers["x-node-id"]),
                "boot_id": int(headers["x-boot-id"]),
                "frame_seq": int(headers["x-frame-seq"]),
            }
        )
        age_ms = int(headers["x-image-age-ms"])
        period_s = float(headers["x-period-s"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, f"header không hợp lệ: {exc}") from exc
    if age_ms < 0 or not 0 < period_s <= MAX_PERIOD_S:
        raise HTTPException(400, "X-Image-Age-Ms hoặc X-Period-S ngoài miền")
    return frame_id, age_ms, period_s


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

    @app.get("/", response_class=HTMLResponse)
    def index():
        return PAGE

    @app.post("/api/frames", status_code=202)
    async def post_frame(request: Request):
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type != "image/jpeg":
            raise HTTPException(415, "Content-Type phải là image/jpeg")
        frame_id, age_ms, period_s = _parse_frame_headers(request.headers)
        body = await _read_body(request, config.max_image_bytes)
        if not _is_jpeg(body):
            raise HTTPException(400, "không phải JPEG đầy đủ")
        result = await run_in_threadpool(core.ingest_frame, frame_id, body, age_ms, period_s)
        return {"result": result}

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
