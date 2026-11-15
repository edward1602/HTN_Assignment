"""Log minh chứng cho báo cáo: mỗi sự kiện một dòng.

- T08: Gateway tổng hợp dữ liệu, gửi CoreIOT, nhận lệnh từ CoreIOT và phân phối xuống thiết bị local.
- T09: AI chạy trên Gateway phân tích ảnh, phát hiện biển số và gửi kết quả lên server.
- T10: giao diện giám sát - điều khiển trên Gateway local.

Dòng log in ra terminal và ghi vào DATA_DIR/evidence.log (xem __main__.setup_evidence_log).
"""

import json
import logging

LOGGER_NAME = "parking_gateway.evidence"
FILE_NAME = "evidence.log"
MAX_PAYLOAD_CHARS = 400

logger = logging.getLogger(LOGGER_NAME)


def log(tag, message, *args):
    """Ghi một sự kiện; `tag` (T08/T09/T10) chỉ để đọc code biết sự kiện thuộc tiêu chí nào, không in ra."""
    logger.info(message, *args, extra={"criterion": tag})


def compact(payload):
    """JSON gọn để in payload telemetry/RPC, cắt bớt khi quá dài."""
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)
    return text if len(text) <= MAX_PAYLOAD_CHARS else text[:MAX_PAYLOAD_CHARS] + "…"


def frame_text(frame_id):
    return f"{frame_id.node_id}·{frame_id.boot_id}·{frame_id.frame_seq}"
