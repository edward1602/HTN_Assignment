"""Điều phối Gateway: nối UART, HTTP, ghép khung, cảnh báo, OCR, lưu trữ và CoreIOT."""

import logging
import threading
import time
from collections import Counter, deque
from dataclasses import dataclass
from pathlib import Path

from . import evidence
from .alarm import HIGH_PCT, LOW_PCT, REQUIRED_OBSERVATIONS, AlarmEngine, occupancy_percent
from .commands import CommandManager
from .device import BootSessions, DeviceCommands, occupancy_slots
from .matcher import Arrival, FrameMatcher
from .plates import OcrQueue, PlateReading, PlateStatus, PlateTracker, crop_rois
from .protocol import SLOT_NAMES, SlotReading, SlotState

logger = logging.getLogger(__name__)

# Trạng thái cổng của YoloUNO (INTERFACE_CONTRACT §B) coi là "đóng"; còn lại (OPEN_WAIT, PASSING...) là mở
GATE_CLOSED_STATES = frozenset({"CLOSED", "CLOSING", "UNKNOWN"})
GATE_KEYS = ("gate", "gate_open", "gate_locked")  # khóa telemetry CoreIOT của cổng, gửi lại sau mỗi lệnh


@dataclass
class ImagePart:
    path: str
    age_ms: int
    received_at: float


@dataclass
class StatusPart:
    slots: dict
    age_ms: int
    received_at: float


@dataclass
class Current:
    frame_id: object
    slots: dict
    sampled_at: float


@dataclass
class OcrJob:
    frame_id: object
    jpeg: bytes
    path: str
    order: int


class GatewayCore:
    def __init__(self, config, storage, uart, coreiot, plate_client, rois, clock=time.monotonic, wall=time.time):
        self._config = config
        self._storage = storage
        self._uart = uart
        self._coreiot = coreiot
        self._plates = plate_client
        self._rois = rois
        self._clock = clock
        self._wall = wall
        self._lock = threading.RLock()
        self._matcher = FrameMatcher(config.match_ttl_s, config.max_pending_frames, clock=clock)
        self._alarm = AlarmEngine(config.period_s, config.stale_s, clock=clock)
        self._commands = CommandManager(
            send=uart.send,
            is_online=lambda: uart.connected,
            on_finish=self._on_command_finish,
            default_ttl_ms=config.command_ttl_ms,
            clock=clock,
            wall=wall,
        )
        self._sessions = BootSessions(config.node_id, wall=wall)
        self.device_commands = DeviceCommands(config.device_command_ttl_s, clock=clock, wall=wall)
        self._last_sensor = None
        self._ocr = OcrQueue(config.ocr_queue_size)
        self._tracker = PlateTracker()
        self._plate_meta = {}
        self._stats = Counter()
        self._alarm_events = deque(maxlen=20)
        self._current = None
        self._gate = "UNKNOWN"  # từ heartbeat/hello/command_result của YoloUNO; chưa nghe gì thì UNKNOWN
        self._gate_at = None  # đồng hồ clock() lúc YoloUNO báo trạng thái cổng gần nhất
        self._order = 0
        self._latest_image = None
        self._last_plate = None
        self._last_plate_slot = None
        self._last_plate_color = None
        self._ocr_frame = None  # khung gần nhất đã OCR xong, để Web UI biết biển số thuộc ảnh nào
        self._plate_service_ok = None
        self._published_quality = None
        self._started = clock()
        self._stop = threading.Event()
        self._threads = []
        uart.on_message = self.on_uart_message
        uart.on_state = self.on_uart_state
        coreiot.on_rpc = self.on_rpc
        coreiot.get_gate_open = self.gate_open

    def gate_open(self):
        """Cổng đang mở hay không, cho widget Switch CoreIOT (getStateGate)."""
        with self._lock:
            return self._gate not in GATE_CLOSED_STATES

    def start(self):
        self._stop.clear()
        self._threads = [
            threading.Thread(target=self._tick_loop, name="tick", daemon=True),
            threading.Thread(target=self._ocr_loop, name="ocr", daemon=True),
        ]
        for thread in self._threads:
            thread.start()
        self._uart.start()
        self._coreiot.start()

    def stop(self):
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=2)
        self._uart.stop()
        self._coreiot.stop()
        with self._lock:
            self._save_finished(self._matcher.flush())

    def _tick_loop(self):
        while not self._stop.wait(0.2):
            try:
                self.tick()
            except Exception:
                logger.exception("Lỗi trong vòng tick")

    def _ocr_loop(self):
        while not self._stop.is_set():
            try:
                self.ocr_step(timeout=0.2)
            except Exception:
                logger.exception("Lỗi trong vòng OCR")

    def tick(self):
        with self._lock:
            self._save_finished(self._matcher.expire())
            self._commands.expire()
            self._alarm.tick()
            if self._data_quality() != self._published_quality or getattr(self._coreiot, "sync_due", False):
                self._publish()

    def ingest_frame(self, frame_id, jpeg, age_ms, period_s):
        """Nhận ảnh từ Sensor; trả về accepted, duplicate hoặc late."""
        with self._lock:
            path = self._storage.image_path(frame_id)
            result = self._matcher.add_image(frame_id, ImagePart(path, age_ms, self._wall()))
            self._stats[f"image_{result.arrival.value}"] += 1
            if result.arrival is Arrival.ACCEPTED:
                self._storage.save_image(frame_id, jpeg)
                self._alarm.set_period(period_s)
                self._latest_image = path
                self._order += 1
                self._ocr.put(OcrJob(frame_id, jpeg, path, self._order))
            self._save_finished(result.finished)
            return result.arrival.value

    def ingest_sensor_frame(
        self, device_id, frame_no, jpeg, *, boot_id=None, command_id=0, occupancy=None, age_ms=0, period_s=None
    ):
        """Nhận ảnh theo header của firmware Sensor.

        X-Occupancy là nguồn duy nhất của trạng thái ô P1-P3 (thiếu header thì cả ba UNKNOWN);
        nó đi qua ghép khung, cảnh báo, Web UI và CoreIOT dưới đúng frame_id của ảnh.
        """
        with self._lock:
            frame_id = self._sessions.resolve(device_id, frame_no, boot_id)
            result = self.ingest_frame(frame_id, jpeg, age_ms, period_s or self._config.period_s)
            if result == Arrival.ACCEPTED.value:
                evidence.log(
                    "T08",
                    "Nhận ảnh %s khung %s qua HTTPS: %.0f KB, X-Occupancy=%s",
                    device_id,
                    evidence.frame_text(frame_id),
                    len(jpeg) / 1024,
                    occupancy or "-",
                )
                self._on_slots({"frame_id": frame_id, "slots": occupancy_slots(occupancy), "age_ms": age_ms})
            self._last_sensor = {
                "device_id": device_id,
                "frame_id": frame_id.to_dict(),
                "occupancy": occupancy,
                "result": result,
                "at": self._wall(),
            }
        self.device_commands.frame_received(command_id)
        return result

    def ack_sensor_reset(self, command_id):
        """Sensor đã đặt lại số khung theo lệnh reset; ảnh kế tiếp mở phiên mới."""
        if not self.device_commands.ack_reset(command_id):
            return False
        with self._lock:
            self._sessions.restart()
        return True

    def on_uart_message(self, msg):
        """command_result kết thúc lệnh; hello/heartbeat của YoloUNO kèm "gate" để đồng bộ cổng.

        Cổng đổi trạng thái cả khi không có lệnh từ PC (hết thời gian chờ xe, xe qua, web local,
        cảm biến), nên chỉ dựa vào command_result thì Gateway và CoreIOT sẽ lệch.
        """
        with self._lock:
            if msg["type"] == "command_result":
                self._commands.handle_result(msg)
            elif msg["type"] in ("hello", "heartbeat") and msg.get("gate") and self._set_gate(msg["gate"]):
                self._publish()

    def on_uart_state(self, connected):
        # Mất UART: giữ trạng thái cổng cuối cùng (gate_age_s tăng dần); nối lại thì hello/heartbeat đồng bộ lại
        with self._lock:
            if not connected:
                self._commands.on_link_down()
            self._publish()

    def _set_gate(self, gate):
        """Ghi trạng thái cổng YoloUNO vừa báo; trả True khi giá trị đổi."""
        changed = gate != self._gate
        self._gate = gate
        self._gate_at = self._clock()
        if changed:
            logger.info("Cổng: %s", gate)
        return changed

    def on_rpc(self, request_id, action):
        self.request_gate(action, source="coreiot", rpc_id=request_id)

    def request_gate(self, action, source, ttl_ms=None, rpc_id=None):
        with self._lock:
            cmd = self._commands.submit(action, source, ttl_ms, rpc_id)
            self._storage.save_command(cmd)
            self._commands.pump()
        if source == "web":
            evidence.log("T10", "Người vận hành bấm %s cổng trên giao diện local, lệnh %s", action, cmd.command_id)
        evidence.log(
            "T08",
            "Phân phối lệnh %s %s (nguồn %s) xuống YoloUNO qua UART: %s",
            action,
            cmd.command_id,
            source,
            "đã gửi, chờ kết quả" if cmd.status.value == "PENDING" else cmd.status.value,
        )
        return cmd

    def get_command(self, command_id):
        return self._storage.get_command(command_id)

    def history(self, limit):
        return self._storage.history(limit)

    def frame_image(self, frame_id):
        path = Path(self._storage.image_path(frame_id))
        return path if path.exists() else None

    def settings(self):
        """Cấu hình không bí mật cho Web UI: ROI, ngưỡng cảnh báo, chu kỳ và các dịch vụ."""
        cfg = self._config
        return {
            "node_id": cfg.node_id,
            "period_s": cfg.period_s,
            "stale_s": cfg.stale_s,
            "match_ttl_s": cfg.match_ttl_s,
            "command_ttl_ms": cfg.command_ttl_ms,
            "device_command_ttl_s": cfg.device_command_ttl_s,
            "uart_port": cfg.uart_port,
            "plate_service_url": cfg.plate_service_url,
            "coreiot_host": cfg.coreiot_host,
            "coreiot_enabled": self._coreiot.enabled,
            "device_token_set": bool(cfg.device_token),
            "tls": cfg.tls_cert is not None,
            "slots": list(SLOT_NAMES),
            "rois": {slot: dict(zip(("x0", "y0", "x1", "y1"), box)) for slot, box in self._rois.items()},
            "alarm": {"high_pct": HIGH_PCT, "low_pct": LOW_PCT, "required_observations": REQUIRED_OBSERVATIONS},
        }

    def latest_image(self):
        with self._lock:
            path = self._latest_image
        return path if path and Path(path).exists() else None

    def ocr_step(self, timeout=0.0):
        """Xử lý một khung trong hàng đợi OCR; trả về False khi không có việc."""
        job = self._ocr.get(timeout)
        if job is None:
            return False
        started = time.perf_counter()
        try:
            crops = crop_rois(job.jpeg, self._rois, self._config.roi_scale)
        except ValueError as exc:
            logger.warning("Không cắt được ROI của %s: %s", job.frame_id, exc)
            readings = {slot: PlateReading(PlateStatus.OCR_UNAVAILABLE) for slot in SLOT_NAMES}
        else:
            free = self._free_slots(job.frame_id)
            readings = {
                slot: PlateReading(PlateStatus.NO_PLATE) if slot in free else self._plates.recognize(data)
                for slot, data in crops.items()
            }
            called = [reading for slot, reading in readings.items() if slot not in free]
            if called:
                self._plate_service_ok = all(reading.status is not PlateStatus.OCR_UNAVAILABLE for reading in called)
            evidence.log(
                "T09",
                "AI trên Gateway phân tích khung %s: %d/%d ô gọi OCR, %.0f ms -> %s",
                evidence.frame_text(job.frame_id),
                len(called),
                len(readings),
                (time.perf_counter() - started) * 1000,
                " ".join(
                    f"{slot}={r.plate or r.status.value}" + (f"/{r.color.value}" if r.color else "")
                    for slot, r in readings.items()
                ),
            )
        self._apply_plates(job, readings)
        return True

    def _free_slots(self, frame_id):
        """Ô đã biết là trống ở đúng khung này thì không có biển, khỏi gọi dịch vụ OCR.

        Chỉ áp dụng khi trạng thái ô của khung đã tới (X-Occupancy); chưa biết thì vẫn đọc cả ba ô.
        """
        with self._lock:
            current = self._current
            if current is None or current.frame_id != frame_id:
                return set()
            return {name for name, reading in current.slots.items() if reading.state is SlotState.FREE}

    def _on_slots(self, msg):
        frame_id = msg["frame_id"]
        now = self._wall()
        result = self._matcher.add_status(frame_id, StatusPart(msg["slots"], msg["age_ms"], now))
        self._stats[f"status_{result.arrival.value}"] += 1
        accepted = result.arrival is Arrival.ACCEPTED
        if accepted:
            if self._is_newer(frame_id):
                self._current = Current(frame_id, msg["slots"], self._clock() - msg["age_ms"] / 1000)
            states = {name: reading.state for name, reading in msg["slots"].items()}
            event = self._alarm.observe(frame_id, states, msg["age_ms"])
            if event:
                logger.warning("Cảnh báo bãi đầy %s tại %s", event.value, frame_id)
                self._alarm_events.append(
                    {
                        "event": event.value,
                        "frame_id": frame_id.to_dict(),
                        "occupancy_pct": round(occupancy_percent(states), 1),
                        "at": now,
                    }
                )
        self._save_finished(result.finished)
        if accepted:
            self._publish()

    def _is_newer(self, frame_id):
        if self._current is None:
            return True
        current = self._current.frame_id
        if (current.node_id, current.boot_id) != (frame_id.node_id, frame_id.boot_id):
            return True
        return frame_id.frame_seq > current.frame_seq

    def _save_finished(self, frames):
        for frame in frames:
            image, status = frame.image, frame.status
            evidence.log(
                "T08",
                "Tổng hợp khung %s: %s, ô %s, lưu SQLite",
                evidence.frame_text(frame.frame_id),
                frame.quality.value,
                " ".join(f"{name}={r.state.value}" for name, r in status.slots.items()) if status else "-",
            )
            received_at = image.received_at if image else status.received_at
            self._storage.save_frame(
                frame.frame_id,
                received_at,
                image.age_ms if image else None,
                image.path if image else None,
                frame.quality.value,
            )
            if status:
                self._storage.save_slots(
                    frame.frame_id, status.slots, frame.quality.value, status.age_ms, status.received_at
                )

    def _apply_plates(self, job, readings):
        with self._lock:
            now = self._wall()
            self._ocr_frame = job.frame_id
            changed = False
            for slot, reading in readings.items():
                self._storage.save_plate(job.frame_id, slot, reading, job.path, now)
                if not self._tracker.update(slot, job.order, reading):
                    continue
                changed = True
                self._plate_meta[slot] = (job.frame_id, now)
                self._last_plate, self._last_plate_slot = reading.plate, slot
                self._last_plate_color = reading.color.value if reading.color else None
                evidence.log(
                    "T09",
                    "Phát hiện biển %s ô %s (màu %s, phát hiện %.0f%%, OCR %.0f%%) -> gửi YoloUNO + CoreIOT",
                    reading.plate,
                    slot,
                    reading.color.value if reading.color else "?",
                    (reading.det_conf or 0) * 100,
                    (reading.ocr_conf or 0) * 100,
                )
                self._uart.send(
                    {
                        "type": "plate_result",
                        "frame_id": job.frame_id,
                        "slot": slot,
                        "plate": reading.plate,
                        "conf": reading.ocr_conf or 0.0,
                    }
                )
            if changed:
                self._publish()

    def _on_command_finish(self, cmd):
        self._storage.save_command(cmd)
        evidence.log(
            "T08",
            "YoloUNO trả kết quả lệnh %s %s: %s, cổng=%s%s",
            cmd.action,
            cmd.command_id,
            cmd.status.value,
            cmd.gate or "-",
            f", phản hồi CoreIOT RPC {cmd.rpc_id}" if cmd.rpc_id is not None else "",
        )
        if cmd.gate:
            self._set_gate(cmd.gate)
        # Gửi lại gate dù không đổi: Switch CoreIOT vừa bật/tắt sẽ quay về trạng thái thật khi lệnh bị từ chối
        self._publish(force=GATE_KEYS)
        if cmd.rpc_id is not None:
            self._coreiot.respond(
                cmd.rpc_id,
                {"command_id": cmd.command_id, "status": cmd.status.value, "gate": cmd.gate, "code": cmd.code},
            )

    def _data_age(self):
        return None if self._current is None else self._clock() - self._current.sampled_at

    def _data_quality(self):
        if self._current is None:
            return "NO_DATA"
        if self._data_age() > self._config.stale_s:
            return "STALE"
        if any(reading.state is SlotState.UNKNOWN for reading in self._current.slots.values()):
            return "UNKNOWN"
        return "OK"

    def _slot_view(self):
        if self._current is None:
            return {name: SlotReading(SlotState.UNKNOWN, 0.0) for name in SLOT_NAMES}
        return self._current.slots

    def _summary(self):
        states = {name: reading.state for name, reading in self._slot_view().items()}
        counts = Counter(states.values())
        return {
            "free": counts[SlotState.FREE],
            "occupied": counts[SlotState.OCCUPIED],
            "unknown": counts[SlotState.UNKNOWN],
            "occupancy_pct": round(occupancy_percent(states), 1),
        }

    def _slot_plate(self, slot, state):
        """(biển số, màu biển) đang đỗ ở ô cho CoreIOT.

        Trả ("", "") khi ô trống hoặc chưa đọc được: CoreIOT không nhận null, chuỗi rỗng xóa giá trị cũ.
        """
        reading = self._tracker.latest.get(slot)
        if state is SlotState.FREE or reading is None or self._tracker.status.get(slot) is not PlateStatus.READ:
            return "", ""
        return reading.plate, reading.color.value if reading.color else ""

    def _publish(self, force=()):
        """Đưa trạng thái cho CoreIotClient; client chỉ gửi khóa đổi giá trị (trừ khóa trong force) và bỏ None."""
        self._published_quality = self._data_quality()
        slots = self._slot_view()
        summary = self._summary()
        values = {name: reading.state.value for name, reading in slots.items()}
        for name, reading in slots.items():
            values[f"{name}_plate"], values[f"{name}_plate_color"] = self._slot_plate(name, reading.state)
        values.update(
            free=summary["free"],
            occupied=summary["occupied"],
            unknown=summary["unknown"],
            data_quality=self._published_quality,
            last_plate=self._last_plate,
            last_plate_slot=self._last_plate_slot,
            last_plate_color=self._last_plate_color,
            parking_full=self._alarm.active,
            gate=self._gate,
            gate_open=self._gate not in GATE_CLOSED_STATES,
            # Cổng đóng và không còn ô FREE: YoloUNO sẽ từ chối mở (REJECTED_FULL/NO_DATA) -> khóa Switch
            gate_locked=self._gate in GATE_CLOSED_STATES and summary["free"] == 0,
        )
        self._coreiot.publish_telemetry(values, force=force)

    def _plate_view(self, slot, now):
        reading = self._tracker.latest.get(slot)
        status = self._tracker.status.get(slot)
        meta = self._plate_meta.get(slot)
        return {
            "status": status.value if status else None,
            "plate": reading.plate if reading else None,
            "conf": reading.ocr_conf if reading else None,
            "color": reading.color.value if reading and reading.color else None,
            "frame_id": meta[0].to_dict() if meta else None,
            "age_s": round(now - meta[1], 1) if meta else None,
        }

    def status(self):
        with self._lock:
            now = self._wall()
            age = self._data_age()
            return {
                "frame_id": self._current.frame_id.to_dict() if self._current else None,
                "data_quality": self._data_quality(),
                "data_age_s": None if age is None else round(age, 1),
                "slots": {
                    name: {"state": reading.state.value, "conf": reading.conf}
                    for name, reading in self._slot_view().items()
                },
                "summary": self._summary(),
                "plates": {slot: self._plate_view(slot, now) for slot in SLOT_NAMES},
                "ocr_frame_id": self._ocr_frame.to_dict() if self._ocr_frame else None,
                "alarm": {**self._alarm.snapshot(), "events": list(self._alarm_events)},
                "gate": self._gate,
                "gate_age_s": None if self._gate_at is None else round(self._clock() - self._gate_at, 1),
                "sensor": {
                    "last": None
                    if self._last_sensor is None
                    else {**self._last_sensor, "age_s": round(now - self._last_sensor["at"], 1)},
                    "command": self.device_commands.snapshot(),
                },
                "connections": {
                    "uart": self._uart.connected,
                    "coreiot": self._coreiot.connected,
                    "coreiot_enabled": self._coreiot.enabled,
                    "plate_service": self._plate_service_ok,
                },
                "uptime_s": round(self._clock() - self._started, 1),
                "period_s": self._alarm.period_s,
                "stats": {**self._stats, "ocr_dropped": self._ocr.dropped, "pending_frames": self._matcher.pending},
            }
