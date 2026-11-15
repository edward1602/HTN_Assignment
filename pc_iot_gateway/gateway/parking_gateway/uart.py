"""Liên kết UART tới YoloUNO; serial_for_url nhận cả COM5 và socket://host:port."""

import logging
import threading
import time

import serial

from .protocol import LineBuffer, ProtocolError, encode_message, parse_message

logger = logging.getLogger(__name__)


# YoloUNO đọc USB CDC mỗi 5 ms với bộ đệm nhận mặc định ~256 byte; 3 plate_result (~125 byte mỗi bản)
# gửi dồn một lúc sẽ tràn và mất bản cuối (P3). Giãn các bản tin để board kịp đọc hết từng bản.
MIN_GAP_S = 0.02


class UartLink:
    def __init__(self, url, baudrate=115200, heartbeat_s=2.0, link_timeout_s=6.0, reconnect_s=1.0, min_gap_s=MIN_GAP_S):
        self._url = url
        self._baudrate = baudrate
        self._heartbeat_s = heartbeat_s
        self._link_timeout_s = link_timeout_s
        self._reconnect_s = reconnect_s
        self.on_message = None
        self.on_state = None
        self.bad_lines = 0
        self.open_attempts = 0
        self.connected = False
        self._session = 0
        self._port = None
        self._write_lock = threading.Lock()
        self._min_gap_s = min_gap_s
        self._last_write = 0.0
        self._stop = threading.Event()
        self._thread = None
        self._last_rx = 0.0
        self._hello_due = False

    def start(self):
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="uart", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def send(self, msg):
        try:
            data = encode_message(msg)
        except ProtocolError as exc:
            logger.warning("Bỏ bản tin UART: %s", exc)
            return False
        with self._write_lock:
            if self._port is None:
                return False
            try:
                wait = self._last_write + self._min_gap_s - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                self._port.write(data)
                self._last_write = time.monotonic()
                return True
            except (serial.SerialException, OSError) as exc:
                logger.warning("Lỗi ghi UART: %s", exc)
                return False

    def _run(self):
        while not self._stop.is_set():
            self.open_attempts += 1
            try:
                port = serial.serial_for_url(
                    self._url,
                    baudrate=self._baudrate,
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    timeout=0.05,
                    write_timeout=1,
                    do_not_open=True,
                )
                # YoloUNO (PC_LINK_USB=1) nói qua USB-Serial-JTAG của ESP32-S3: DTR=1 báo có PC
                # mở cổng, RTS=0 để không kéo chân reset của board (giống tools/fake_pc.py của TV2).
                port.dtr = True
                port.rts = False
                port.open()
            except (serial.SerialException, OSError, ValueError) as exc:
                logger.debug("Chưa mở được UART %s: %s", self._url, exc)
            else:
                logger.info("Đã mở UART %s", self._url)
                self._serve(port)
            self._stop.wait(self._reconnect_s)

    def _serve(self, port):
        with self._write_lock:
            self._port = port
        buffer = LineBuffer()
        self._send_hello()
        next_heartbeat = time.monotonic() + self._heartbeat_s
        try:
            while not self._stop.is_set():
                data = port.read(256)
                if data:
                    dropped = buffer.dropped
                    lines = buffer.feed(data)
                    self.bad_lines += buffer.dropped - dropped
                    for line in lines:
                        self._handle(line)
                now = time.monotonic()
                if self.connected and now - self._last_rx > self._link_timeout_s:
                    self._hello_due = True
                    self._set_connected(False)
                if now >= next_heartbeat:
                    next_heartbeat = now + self._heartbeat_s
                    self.send({"type": "heartbeat"})
        except (serial.SerialException, OSError) as exc:
            logger.warning("Mất UART: %s", exc)
        finally:
            with self._write_lock:
                self._port = None
            try:
                port.close()
            except (serial.SerialException, OSError):
                pass
            self._set_connected(False)

    def _handle(self, line):
        try:
            msg = parse_message(line)
        except ProtocolError as exc:
            self.bad_lines += 1
            logger.debug("Bỏ dòng UART sai định dạng: %s", exc)
            return
        self._last_rx = time.monotonic()
        if not self.connected:
            self._set_connected(True)
            if self._hello_due:
                self._hello_due = False
                self._send_hello()
        if self.on_message:
            self.on_message(msg)

    def _send_hello(self):
        self._session += 1
        self.send({"type": "hello", "role": "gateway", "session": self._session})

    def _set_connected(self, value):
        if value == self.connected:
            return
        self.connected = value
        if self.on_state:
            self.on_state(value)
