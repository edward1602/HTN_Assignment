"""MQTT tới CoreIOT theo LAB1; không có token thì tắt kết nối, Gateway vẫn chạy."""

import json
import logging

import paho.mqtt.client as mqtt

from .protocol import ACTIONS

logger = logging.getLogger(__name__)

TELEMETRY_TOPIC = "v1/devices/me/telemetry"
RPC_REQUEST_TOPIC = "v1/devices/me/rpc/request/+"
RPC_RESPONSE_TOPIC = "v1/devices/me/rpc/response/{}"


def _parse_set_gate(body):
    if not isinstance(body, dict) or body.get("method") != "setGate":
        raise ValueError("method không hỗ trợ")
    params = body.get("params")
    action = params.get("action") if isinstance(params, dict) else params
    if action not in ACTIONS:
        raise ValueError("params phải là OPEN hoặc CLOSE")
    return action


class CoreIotClient:
    def __init__(self, token, host="app.coreiot.io", port=1883, client_factory=None):
        self._token = token
        self._host = host
        self._port = port
        self._factory = client_factory or self._build_client
        self._client = None
        self.on_rpc = None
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

    def publish_telemetry(self, values):
        return self._publish(TELEMETRY_TOPIC, values)

    def respond(self, request_id, payload):
        return self._publish(RPC_RESPONSE_TOPIC.format(request_id), payload)

    def _publish(self, topic, payload):
        if not self.connected or self._client is None:
            return False
        return self._client.publish(topic, json.dumps(payload), qos=1).rc == 0

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            logger.warning("CoreIOT từ chối kết nối: %s", reason_code)
            self.connected = False
            return
        self.connected = True
        client.subscribe(RPC_REQUEST_TOPIC, qos=1)
        logger.info("Đã kết nối CoreIOT")

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.connected = False
        logger.warning("Mất kết nối CoreIOT: %s", reason_code)

    def _on_message(self, client, userdata, message):
        request_id = message.topic.rsplit("/", 1)[-1]
        try:
            action = _parse_set_gate(json.loads(message.payload))
        except ValueError as exc:
            self.respond(request_id, {"status": "ERROR", "error": str(exc)})
            return
        if self.on_rpc:
            self.on_rpc(request_id, action)
