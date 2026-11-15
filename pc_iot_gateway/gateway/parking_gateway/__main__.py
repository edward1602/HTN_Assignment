import logging
from pathlib import Path

import uvicorn

from . import evidence
from .config import Config
from .core import GatewayCore
from .coreiot import CoreIotClient
from .plates import PlateClient, load_rois
from .storage import Storage
from .uart import UartLink
from .web import create_app

logger = logging.getLogger("parking_gateway")


def build_core(config):
    return GatewayCore(
        config,
        Storage(config.data_dir, config.max_frame_files),
        UartLink(config.uart_port, config.uart_baud),
        CoreIotClient(config.coreiot_token, config.coreiot_host, config.coreiot_port),
        PlateClient(config.plate_service_url, config.ocr_timeout_s),
        load_rois(config.roi_config),
    )


def tls_options(config):
    """Tham số HTTPS cho uvicorn; cần đặt cả TLS_CERT và TLS_KEY."""
    if config.tls_cert is None and config.tls_key is None:
        return {}
    if config.tls_cert is None or config.tls_key is None:
        raise SystemExit("Cần đặt cả TLS_CERT và TLS_KEY, hoặc bỏ trống cả hai")
    for path in (config.tls_cert, config.tls_key):
        if not path.is_file():
            raise SystemExit(f"Không thấy file chứng chỉ {path}")
    return {"ssl_certfile": str(config.tls_cert), "ssl_keyfile": str(config.tls_key)}


def setup_evidence_log(data_dir):
    """Ghi thêm log minh chứng (T08/T09/T10) vào DATA_DIR/evidence.log để đưa vào báo cáo."""
    path = Path(data_dir) / evidence.FILE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logging.getLogger(evidence.LOGGER_NAME).addHandler(handler)
    return path


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = Config.from_env()
    logger.info("Log minh chứng ghi vào %s", setup_evidence_log(config.data_dir))
    tls = tls_options(config)
    if config.host not in ("127.0.0.1", "::1", "localhost") and not config.device_token:
        logger.warning("Gateway mở ra mạng nhưng DEVICE_TOKEN trống: ai trong mạng cũng gửi được ảnh")
    app = create_app(build_core(config), config)
    scheme = "https" if tls else "http"
    logger.info("Gateway chạy tại %s://%s:%s", scheme, config.host, config.port)
    uvicorn.run(app, host=config.host, port=config.port, log_level="warning", **tls)


if __name__ == "__main__":
    main()
