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


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def timed():
    fake, clock = FakeMqtt(), Clock()
    client = CoreIotClient("tok", client_factory=lambda: fake, clock=clock, full_sync_s=60)
    client.start()
    client._on_connect(fake, None, None, SUCCESS, None)
    return SimpleNamespace(fake=fake, client=client, clock=clock)


def sent_payloads(rig):
    return [payload for topic, payload in rig.fake.published if topic == "v1/devices/me/telemetry"]


def test_null_values_are_never_sent(timed):
    # CoreIOT ngắt kết nối MQTT khi telemetry có null (đã thử trên app.coreiot.io)
    assert timed.client.publish_telemetry({"P1": "FREE", "last_plate": None, "available": None}) is True
    assert sent_payloads(timed) == [{"P1": "FREE"}]


def test_only_changed_keys_are_sent(timed):
    timed.client.publish_telemetry({"P1": "FREE", "P2": "FREE", "free": 2})
    timed.client.publish_telemetry({"P1": "FREE", "P2": "OCCUPIED", "free": 1})
    assert timed.client.publish_telemetry({"P1": "FREE", "P2": "OCCUPIED", "free": 1}) is True
    assert sent_payloads(timed) == [{"P1": "FREE", "P2": "FREE", "free": 2}, {"P2": "OCCUPIED", "free": 1}]


def test_forced_keys_are_resent_even_when_unchanged(timed):
    timed.client.publish_telemetry({"gate": "CLOSED", "gate_open": False, "free": 3})
    timed.client.publish_telemetry({"gate": "CLOSED", "gate_open": False, "free": 3}, force=("gate", "gate_open"))
    assert sent_payloads(timed) == [{"gate": "CLOSED", "gate_open": False, "free": 3}, {"gate": "CLOSED", "gate_open": False}]


def test_full_snapshot_after_reconnect(timed):
    timed.client.publish_telemetry({"P1": "FREE", "free": 3})
    timed.client._on_disconnect(timed.fake, None, None, SUCCESS, None)
    assert timed.client.publish_telemetry({"P1": "FREE", "free": 3}) is False
    timed.client._on_connect(timed.fake, None, None, SUCCESS, None)
    assert timed.client.sync_due is True
    timed.client.publish_telemetry({"P1": "FREE", "free": 3})
    assert sent_payloads(timed)[-1] == {"P1": "FREE", "free": 3}


def test_full_snapshot_every_full_sync_period(timed):
    timed.client.publish_telemetry({"P1": "FREE", "free": 3})
    timed.clock.t = 59
    assert timed.client.sync_due is False
    timed.clock.t = 60
    assert timed.client.sync_due is True
    timed.client.publish_telemetry({"P1": "FREE", "free": 3})
    assert sent_payloads(timed) == [{"P1": "FREE", "free": 3}] * 2
    assert timed.client.sync_due is False


def test_sync_due_false_while_disconnected():
    client = CoreIotClient("tok", client_factory=FakeMqtt)
    client.start()
    assert client.sync_due is False


@pytest.mark.parametrize("params", ["OPEN", {"action": "OPEN"}])
def test_set_gate_rpc_is_forwarded_without_replying(rig, params):
    connect(rig)
    rpc(rig, "12", {"method": "setGate", "params": params})
    assert rig.calls == [("12", "OPEN")]
    assert rig.fake.published == []


@pytest.mark.parametrize(
    "params, action",
    [(True, "OPEN"), (False, "CLOSE"), ("true", "OPEN"), ({"value": False}, "CLOSE")],
)
def test_switch_set_state_gate_maps_bool_to_action(rig, params, action):
    connect(rig)
    rpc(rig, "21", {"method": "setStateGate", "params": params})
    assert rig.calls == [("21", action)]
    assert rig.fake.published == []


@pytest.mark.parametrize("is_open", [True, False])
def test_switch_get_state_gate_answers_bool(rig, is_open):
    connect(rig)
    rig.client.get_gate_open = lambda: is_open
    rpc(rig, "22", {"method": "getStateGate", "params": {}})
    assert rig.calls == []
    assert rig.fake.published == [("v1/devices/me/rpc/response/22", is_open)]


def test_switch_set_state_gate_answers_real_bool_like_lab1(rig):
    connect(rig)
    rig.client.get_gate_open = lambda: True
    rpc(rig, "31", {"method": "setStateGate", "params": True})
    assert rig.fake.published == []  # chờ kết quả thật của YoloUNO
    rig.client.respond("31", {"command_id": "c", "status": "APPLIED", "gate": "OPEN_WAIT", "code": "OK"})
    assert rig.fake.published == [("v1/devices/me/rpc/response/31", True)]


def test_rejected_switch_open_flips_attribute_so_widget_reverts(rig):
    # Hết chỗ: YoloUNO REJECTED_FULL, cổng vẫn đóng. Widget đã tự gạt sang ON và chỉ vẽ lại khi attribute đổi.
    connect(rig)
    rig.client.get_gate_open = lambda: False
    rpc(rig, "33", {"method": "setStateGate", "params": True})
    rig.client.respond("33", {"command_id": "c", "status": "REJECTED", "gate": "CLOSED", "code": "REJECTED_FULL"})
    assert rig.fake.published == [
        ("v1/devices/me/attributes", {"gate_state": True}),
        ("v1/devices/me/attributes", {"gate_state": False}),
        ("v1/devices/me/rpc/response/33", False),
    ]


def test_set_gate_still_gets_detailed_object(rig):
    connect(rig)
    rpc(rig, "32", {"method": "setGate", "params": "OPEN"})
    rig.client.respond("32", {"status": "APPLIED"})
    assert rig.fake.published == [("v1/devices/me/rpc/response/32", {"status": "APPLIED"})]


def test_gate_open_is_mirrored_to_gate_state_attribute(timed):
    timed.client.publish_telemetry({"gate": "OPEN_WAIT", "gate_open": True, "free": 1})
    timed.client.publish_telemetry({"gate": "OPEN_WAIT", "gate_open": True, "free": 0})  # cổng không đổi
    timed.client.publish_telemetry({"gate": "CLOSED", "gate_open": False, "free": 0})
    attrs = [payload for topic, payload in timed.fake.published if topic == "v1/devices/me/attributes"]
    assert attrs == [{"gate_state": True}, {"gate_state": False}]


def test_switch_get_state_gate_without_source_is_closed(rig):
    connect(rig)
    rpc(rig, "23", {"method": "getStateGate"})
    assert rig.fake.published == [("v1/devices/me/rpc/response/23", False)]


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
        {"method": "setStateGate", "params": "TOGGLE"},
        {"method": "setStateGate"},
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
