"""MQTT tới CoreIOT theo LAB1; không có token thì tắt kết nối, Gateway vẫn chạy."""

import json
import logging
import time

import paho.mqtt.client as mqtt

from . import evidence
from .protocol import ACTIONS

logger = logging.getLogger(__name__)

TELEMETRY_TOPIC = "v1/devices/me/telemetry"
RPC_REQUEST_TOPIC = "v1/devices/me/rpc/request/+"
RPC_RESPONSE_TOPIC = "v1/devices/me/rpc/response/{}"
ATTRIBUTES_TOPIC = "v1/devices/me/attributes"
GATE_ATTRIBUTE = "gate_state"  # như LAB1: client attribute <tên>_state, widget Switch đọc được
# khóa telemetry -> client attribute cùng giá trị (widget Switch: Initial state = gate_state, Disabled state = gate_locked)
ATTRIBUTE_MIRROR = {"gate_open": GATE_ATTRIBUTE, "gate_locked": "gate_locked"}
# Gửi lại đủ mọi khóa sau chừng này giây để dashboard/alarm CoreIOT không coi thiết bị là im lặng
FULL_SYNC_S = 60
_MISSING = object()


GET_STATE_METHOD = "getStateGate"  # widget Switch của CoreIOT: đọc trạng thái ban đầu
SET_STATE_METHOD = "setStateGate"  # widget Switch: params true = mở, false = đóng
_BOOL_TEXT = {"true": True, "false": False}


def _switch_action(params):
    """Đổi params của setStateGate (true/false, có thể bọc trong {"value": ...}) thành OPEN/CLOSE."""
    if isinstance(params, dict):
        params = params.get("value")
    if isinstance(params, str):
        params = _BOOL_TEXT.get(params.strip().lower(), params)
    if not isinstance(params, bool):
        raise ValueError("params của setStateGate phải là true hoặc false")
    return "OPEN" if params else "CLOSE"


def _parse_rpc(body):
    """Trả (method, action): action là OPEN/CLOSE cho lệnh đổi cổng, None cho getStateGate."""
    method = body.get("method") if isinstance(body, dict) else None
    if method == GET_STATE_METHOD:
        return method, None
    if method == SET_STATE_METHOD:
        return method, _switch_action(body.get("params"))
    if method != "setGate":
        raise ValueError("method không hỗ trợ")
    params = body.get("params")
    action = params.get("action") if isinstance(params, dict) else params
    if action not in ACTIONS:
        raise ValueError("params phải là OPEN hoặc CLOSE")
    return method, action


class CoreIotClient:
    def __init__(
        self,
        token,
        host="app.coreiot.io",
        port=1883,
        client_factory=None,
        clock=time.monotonic,
        full_sync_s=FULL_SYNC_S,
    ):
        self._token = token
        self._host = host
        self._port = port
        self._factory = client_factory or self._build_client
        self._clock = clock
        self._full_sync_s = full_sync_s
        self._client = None
        self._sent = {}  # giá trị CoreIOT đang giữ cho từng khóa
        self._last_full = None  # None: lần gửi tới phải đủ mọi khóa (mới kết nối/kết nối lại)
        self.on_rpc = None
        self.get_gate_open = None  # () -> bool, trả lời getStateGate/setStateGate
        self._switch_requests = {}  # request_id của setStateGate -> giá trị người dùng gạt (True = mở)
        self.connected = False

    def __repr__(self):
        return f"CoreIotClient(host={self._host!r}, port={self._port}, enabled={self.enabled})"

    @property
    def enabled(self):
        return bool(self._token)

    def _build_client(self):
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

    def start(self):
        if not self.enabled:
            logger.info("Chưa có COREIOT_TOKEN, tắt kết nối CoreIOT")
            return
        client = self._factory()
        client.username_pw_set(self._token)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=1, max_delay=30)
        client.connect_async(self._host, self._port, keepalive=60)
        client.loop_start()
        self._client = client

    def stop(self):
        if self._client:
            self._client.disconnect()
            self._client.loop_stop()

    @property
    def sync_due(self):
        """Đã kết nối và tới lúc gửi đủ mọi khóa (vừa kết nối lại hoặc quá FULL_SYNC_S)."""
        return self.connected and (self._last_full is None or self._clock() - self._last_full >= self._full_sync_s)

    def publish_telemetry(self, values, force=()):
        """Chỉ gửi khóa đổi giá trị so với lần gửi trước (và các khóa trong force); trả False khi chưa gửi được.

        Bỏ khóa None: CoreIOT ngắt kết nối MQTT khi telemetry có null.
        """
        if not self.connected or self._client is None:
            return False
        clean = {key: value for key, value in values.items() if value is not None}
        full = self.sync_due
        payload = clean if full else {k: v for k, v in clean.items() if k in force or self._sent.get(k, _MISSING) != v}
        if not payload:
            return True
        if not self._publish(TELEMETRY_TOPIC, payload):
            return False
        kind = "đủ khóa" if full else "khóa đổi"
        evidence.log("T08", "Gửi telemetry lên CoreIOT (%s): %s", kind, evidence.compact(payload))
        attrs = {attr: payload[key] for key, attr in ATTRIBUTE_MIRROR.items() if key in payload}
        if attrs:  # đổi, bị ép gửi lại, hoặc đồng bộ đủ: cập nhật luôn attribute
            self._publish(ATTRIBUTES_TOPIC, attrs)
        self._sent.update(payload)
        if full:
            self._last_full = self._clock()
        return True

    def respond(self, request_id, payload):
        """Trả lời RPC. setStateGate nhận true/false là trạng thái THẬT của cổng sau lệnh (như LAB1),
        nên Switch không báo mở khi YoloUNO từ chối; setGate vẫn nhận object chi tiết."""
        if request_id in self._switch_requests:
            wanted = self._switch_requests.pop(request_id)
            payload = bool(self.get_gate_open and self.get_gate_open())
            if payload != wanted:
                # YoloUNO từ chối (hết chỗ, xe dưới barrier...): widget đã tự gạt sang 'wanted' nhưng
                # ThingsBoard chỉ vẽ lại khi attribute ĐỔI giá trị -> gửi 'wanted' rồi giá trị thật
                self._publish(ATTRIBUTES_TOPIC, {GATE_ATTRIBUTE: wanted})
                self._publish(ATTRIBUTES_TOPIC, {GATE_ATTRIBUTE: payload})
        sent = self._publish(RPC_RESPONSE_TOPIC.format(request_id), payload)
        evidence.log("T08", "Phản hồi RPC %s về CoreIOT: %s", request_id, evidence.compact(payload))
        return sent

    def _publish(self, topic, payload):
        if not self.connected or self._client is None:
            return False
        return self._client.publish(topic, json.dumps(payload), qos=1).rc == 0

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            logger.warning("CoreIOT từ chối kết nối: %s", reason_code)
            self.connected = False
            return
        self._last_full = None
        self.connected = True
        client.subscribe(RPC_REQUEST_TOPIC, qos=1)
        logger.info("Đã kết nối CoreIOT")

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.connected = False
        logger.warning("Mất kết nối CoreIOT: %s", reason_code)

    def _on_message(self, client, userdata, message):
        request_id = message.topic.rsplit("/", 1)[-1]
        try:
            method, action = _parse_rpc(json.loads(message.payload))
            evidence.log("T08", "Nhận lệnh RPC %s từ CoreIOT: method=%s, action=%s", request_id, method, action or "-")
        except ValueError as exc:
            self.respond(request_id, {"status": "ERROR", "error": str(exc)})
            return
        if method == GET_STATE_METHOD:
            # Switch hiểu true/false; chưa biết trạng thái thì coi như đang đóng
            self.respond(request_id, bool(self.get_gate_open and self.get_gate_open()))
            return
        if method == SET_STATE_METHOD:
            self._switch_requests[request_id] = action == "OPEN"
        if self.on_rpc:
            self.on_rpc(request_id, action)
