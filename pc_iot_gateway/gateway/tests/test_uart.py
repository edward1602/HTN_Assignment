import json
import socket

import pytest
from conftest import wait_until

from parking_gateway.uart import UartLink


class Peer:
    """TCP server dong vai YoloUNO, noi that qua socket:// cua pyserial."""

    def __init__(self):
        self.server = socket.create_server(("127.0.0.1", 0))
        self.server.settimeout(3)
        self.port = self.server.getsockname()[1]
        self.conn = None
        self.buffer = b""

    def accept(self):
        self.conn, _ = self.server.accept()
        self.conn.settimeout(3)
        self.buffer = b""
        # pyserial xoa bo dem nhan luc mo cong, peer that chi noi sau khi nghe hello
        self.hello = self.read_msg()

    def read_msg(self):
        while b"\n" not in self.buffer:
            self.buffer += self.conn.recv(1024)
        line, self.buffer = self.buffer.split(b"\n", 1)
        return json.loads(line)

    def read_until(self, kind):
        for _ in range(50):
            msg = self.read_msg()
            if msg["type"] == kind:
                return msg
        raise AssertionError(f"khong thay {kind}")

    def send(self, raw):
        self.conn.sendall(raw)

    def drop(self):
        self.conn.close()
        self.conn = None

    def close(self):
        if self.conn:
            self.conn.close()
        self.server.close()


@pytest.fixture
def peer():
    item = Peer()
    yield item
    item.close()


@pytest.fixture
def link(peer):
    received, states = [], []
    item = UartLink(
        f"socket://127.0.0.1:{peer.port}",
        heartbeat_s=0.05,
        link_timeout_s=0.3,
        reconnect_s=0.05,
    )
    item.on_message = received.append
    item.on_state = states.append
    item.received, item.states = received, states
    item.start()
    yield item
    item.stop()


def test_sends_hello_on_connect_and_heartbeats(peer, link):
    peer.accept()
    assert peer.hello["type"] == "hello"
    assert peer.read_until("heartbeat")["type"] == "heartbeat"


def test_delivers_valid_messages_and_counts_bad_lines(peer, link):
    peer.accept()
    peer.send(b'{"type":"heartbeat"}\nnot json\n{"type":"io_state","gate":"OPEN"}\n')
    assert wait_until(lambda: len(link.received) == 2)
    assert [m["type"] for m in link.received] == ["heartbeat", "io_state"]
    assert link.bad_lines == 1


def test_overlong_line_is_dropped_and_stream_recovers(peer, link):
    peer.accept()
    peer.send(b"x" * 2000 + b'\n{"type":"heartbeat"}\n')
    assert wait_until(lambda: len(link.received) == 1)
    assert link.bad_lines == 1


def test_connected_only_after_peer_speaks(peer, link):
    peer.accept()
    assert link.connected is False
    peer.send(b'{"type":"heartbeat"}\n')
    assert wait_until(lambda: link.connected)
    assert link.states == [True]


def test_send_writes_one_json_line(peer, link):
    peer.accept()
    peer.send(b'{"type":"heartbeat"}\n')
    assert wait_until(lambda: link.connected)
    assert link.send({"type": "command", "command_id": "c", "action": "OPEN", "ttl_ms": 10}) is True
    assert peer.read_until("command")["command_id"] == "c"


def test_send_while_disconnected_returns_false():
    item = UartLink("socket://127.0.0.1:1", reconnect_s=0.05)
    assert item.send({"type": "heartbeat"}) is False


def test_reconnects_after_drop_and_sends_hello_again(peer, link):
    peer.accept()
    first = peer.hello
    peer.send(b'{"type":"heartbeat"}\n')
    assert wait_until(lambda: link.connected)
    peer.drop()
    assert wait_until(lambda: not link.connected)
    peer.accept()
    second = peer.hello
    assert second["type"] == "hello"
    assert second["session"] == first["session"] + 1
    peer.send(b'{"type":"heartbeat"}\n')
    assert wait_until(lambda: link.connected)
    assert link.states == [True, False, True]


def test_silent_peer_goes_offline_then_recovers_with_hello(peer, link):
    peer.accept()
    peer.send(b'{"type":"heartbeat"}\n')
    assert wait_until(lambda: link.connected)
    assert wait_until(lambda: not link.connected)
    peer.send(b'{"type":"heartbeat"}\n')
    assert wait_until(lambda: link.connected)
    assert peer.read_until("hello")["type"] == "hello"


def test_start_survives_nothing_listening():
    item = UartLink("socket://127.0.0.1:1", reconnect_s=0.05)
    item.start()
    assert wait_until(lambda: item.open_attempts >= 2)
    item.stop()
    assert item.connected is False
