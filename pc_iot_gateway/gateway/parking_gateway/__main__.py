import logging

import uvicorn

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


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = Config.from_env()
    tls = tls_options(config)
    if config.host not in ("127.0.0.1", "::1", "localhost") and not config.device_token:
        logger.warning("Gateway mở ra mạng nhưng DEVICE_TOKEN trống: ai trong mạng cũng gửi được ảnh")
    app = create_app(build_core(config), config)
    scheme = "https" if tls else "http"
    logger.info("Gateway chạy tại %s://%s:%s", scheme, config.host, config.port)
    uvicorn.run(app, host=config.host, port=config.port, log_level="warning", **tls)


if __name__ == "__main__":
    main()
