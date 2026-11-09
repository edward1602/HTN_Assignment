"""Cấu hình Gateway từ biến môi trường và file .env."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    host: str = "127.0.0.1"
    port: int = 8000
    uart_port: str = "socket://127.0.0.1:7777"
    uart_baud: int = 115200
    plate_service_url: str = "http://127.0.0.1:8080"
    roi_config: Path = BASE_DIR / "rois.example.json"
    data_dir: Path = BASE_DIR / "data"
    max_frame_files: int = 2000
    max_image_bytes: int = 2 * 1024 * 1024
    period_s: float = 10.0
    match_ttl_s: float = 15.0
    max_pending_frames: int = 32
    stale_s: float = 30.0
    ocr_queue_size: int = 8
    ocr_timeout_s: float = 10.0
    command_ttl_ms: int = 3000
    coreiot_host: str = "app.coreiot.io"
    coreiot_port: int = 1883
    coreiot_token: str = field(default="", repr=False)

    @classmethod
    def from_env(cls, env_file=BASE_DIR / ".env"):
        if env_file:
            load_dotenv(env_file)
        env = {
            "host": ("GATEWAY_HOST", str),
            "port": ("GATEWAY_PORT", int),
            "uart_port": ("UART_PORT", str),
            "uart_baud": ("UART_BAUD", int),
            "plate_service_url": ("PLATE_SERVICE_URL", str),
            "roi_config": ("ROI_CONFIG", lambda value: BASE_DIR / value),
            "data_dir": ("DATA_DIR", lambda value: BASE_DIR / value),
            "max_frame_files": ("MAX_FRAME_FILES", int),
            "max_image_bytes": ("MAX_IMAGE_BYTES", int),
            "period_s": ("PERIOD_S", float),
            "ocr_queue_size": ("OCR_QUEUE_SIZE", int),
            "ocr_timeout_s": ("OCR_TIMEOUT_S", float),
            "command_ttl_ms": ("COMMAND_TTL_MS", int),
            "coreiot_host": ("COREIOT_HOST", str),
            "coreiot_port": ("COREIOT_PORT", int),
            "coreiot_token": ("COREIOT_TOKEN", str),
        }
        values = {
            name: convert(os.environ[key])
            for name, (key, convert) in env.items()
            if os.environ.get(key) not in (None, "")
        }
        return cls(**values)
