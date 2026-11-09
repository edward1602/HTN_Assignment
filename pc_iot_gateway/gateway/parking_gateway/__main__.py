import logging

import uvicorn

from .config import Config
from .core import GatewayCore
from .coreiot import CoreIotClient
from .plates import PlateClient, load_rois
from .storage import Storage
from .uart import UartLink
from .web import create_app


def build_core(config):
    return GatewayCore(
        config,
        Storage(config.data_dir, config.max_frame_files),
        UartLink(config.uart_port, config.uart_baud),
        CoreIotClient(config.coreiot_token, config.coreiot_host, config.coreiot_port),
        PlateClient(config.plate_service_url, config.ocr_timeout_s),
        load_rois(config.roi_config),
    )


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = Config.from_env()
    app = create_app(build_core(config), config)
    uvicorn.run(app, host=config.host, port=config.port, log_level="warning")


if __name__ == "__main__":
    main()
