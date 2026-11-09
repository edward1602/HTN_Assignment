import json
from types import SimpleNamespace

import pytest
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.reasoncodes import ReasonCode

from parking_gateway.coreiot import CoreIotClient

SUCCESS = ReasonCode(PacketTypes.CONNACK, "Success")
FAILURE = ReasonCode(PacketTypes.CONNACK, "Not authorized")


class FakeMqtt:
    def __init__(self):
        self.username = None
        self.target = None
        self.looping = False
        self.subscriptions = []
        self.published = []

    def username_pw_set(self, username, password=None):
        self.username = username

    def connect_async(self, host, port, keepalive=60):
        self.target = (host, port)

    def reconnect_delay_set(self, min_delay=1, max_delay=120):
        pass

    def loop_start(self):
        self.looping = True

    def loop_stop(self):
        self.looping = False

    def disconnect(self):
        pass

    def subscribe(self, topic, qos=0):
        self.subscriptions.append((topic, qos))

    def publish(self, topic, payload, qos=0):
        self.published.append((topic, json.loads(payload)))
        return SimpleNamespace(rc=0)


@pytest.fixture
def rig():
    fake = FakeMqtt()
    calls = []
    client = CoreIotClient("tok-secret", "app.coreiot.io", 1883, client_factory=lambda: fake)
    client.on_rpc = lambda request_id, action: calls.append((request_id, action))
    client.start()
    return SimpleNamespace(fake=fake, client=client, calls=calls)


def connect(rig):
    rig.client._on_connect(rig.fake, None, None, SUCCESS, None)


def rpc(rig, request_id, body):
    message = SimpleNamespace(topic=f"v1/devices/me/rpc/request/{request_id}", payload=json.dumps(body).encode())
    rig.client._on_message(rig.fake, None, message)


def test_without_token_stays_disabled():
    client = CoreIotClient("", client_factory=lambda: pytest.fail("khong duoc tao client"))
    client.start()
    assert client.enabled is False
    assert client.connected is False
    assert client.publish_telemetry({"a": 1}) is False


def test_uses_token_as_username_and_lab1_endpoint(rig):
    assert rig.fake.username == "tok-secret"
    assert rig.fake.target == ("app.coreiot.io", 1883)
    assert rig.fake.looping is True


def test_token_not_in_repr(rig):
    assert "tok-secret" not in repr(rig.client)


def test_real_paho_client_uses_callback_api_v2():
    client = CoreIotClient("t")
    built = client._build_client()
    assert built.protocol is not None
    assert built._callback_api_version.name == "VERSION2"


def test_subscribes_to_rpc_after_connect(rig):
    connect(rig)
    assert rig.client.connected is True
    assert rig.fake.subscriptions == [("v1/devices/me/rpc/request/+", 1)]


def test_failed_connect_is_not_connected(rig):
    rig.client._on_connect(rig.fake, None, None, FAILURE, None)
    assert rig.client.connected is False
    assert rig.fake.subscriptions == []


def test_disconnect_clears_state(rig):
    connect(rig)
    rig.client._on_disconnect(rig.fake, None, None, SUCCESS, None)
    assert rig.client.connected is False


def test_publish_requires_connection(rig):
    assert rig.client.publish_telemetry({"parking_full": True}) is False
    connect(rig)
    assert rig.client.publish_telemetry({"parking_full": True}) is True
    assert rig.fake.published == [("v1/devices/me/telemetry", {"parking_full": True})]


@pytest.mark.parametrize("params", ["OPEN", {"action": "OPEN"}])
def test_set_gate_rpc_is_forwarded_without_replying(rig, params):
    connect(rig)
    rpc(rig, "12", {"method": "setGate", "params": params})
    assert rig.calls == [("12", "OPEN")]
    assert rig.fake.published == []


def test_respond_uses_request_id_topic(rig):
    connect(rig)
    assert rig.client.respond("12", {"status": "APPLIED"}) is True
    assert rig.fake.published == [("v1/devices/me/rpc/response/12", {"status": "APPLIED"})]


@pytest.mark.parametrize(
    "body",
    [
        {"method": "reboot", "params": {}},
        {"method": "setGate", "params": "TOGGLE"},
        {"method": "setGate"},
    ],
)
def test_invalid_rpc_gets_error_response(rig, body):
    connect(rig)
    rpc(rig, "7", body)
    assert rig.calls == []
    topic, payload = rig.fake.published[0]
    assert topic == "v1/devices/me/rpc/response/7"
    assert payload["status"] == "ERROR"


def test_garbage_rpc_payload_is_ignored(rig):
    connect(rig)
    message = SimpleNamespace(topic="v1/devices/me/rpc/request/1", payload=b"\xff not json")
    rig.client._on_message(rig.fake, None, message)
    assert rig.calls == []
    assert rig.fake.published[0][1]["status"] == "ERROR"
