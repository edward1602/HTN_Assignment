import pytest

from parking_gateway.commands import CommandManager, CommandStatus


class Rig:
    def __init__(self, clock):
        self.sent = []
        self.finished = []
        self.online = True
        self.send_ok = True
        self.clock = clock
        self.manager = CommandManager(
            send=self._send,
            is_online=lambda: self.online,
            on_finish=self.finished.append,
            result_grace_ms=500,
            clock=clock,
        )

    def _send(self, msg):
        self.sent.append(msg)
        return self.send_ok


@pytest.fixture
def rig(clock):
    return Rig(clock)


def result(cmd, outcome="APPLIED", gate="OPEN"):
    return {"type": "command_result", "command_id": cmd.command_id, "result": outcome, "gate": gate}


def test_submit_then_pump_sends_command(rig):
    cmd = rig.manager.submit("OPEN", source="web", ttl_ms=3000)
    assert cmd.status is CommandStatus.PENDING
    assert rig.sent == []
    rig.manager.pump()
    assert rig.sent == [{"type": "command", "command_id": cmd.command_id, "action": "OPEN", "ttl_ms": 3000}]
    assert rig.manager.get(cmd.command_id) is cmd


def test_command_ids_are_unique(rig):
    assert rig.manager.submit("OPEN", "web").command_id != rig.manager.submit("OPEN", "web").command_id


def test_rejects_invalid_action(rig):
    with pytest.raises(ValueError):
        rig.manager.submit("TOGGLE", "web")


def test_expired_before_send_is_not_sent(rig, clock):
    cmd = rig.manager.submit("OPEN", "web", ttl_ms=1000)
    clock.advance(1.0)
    rig.manager.pump()
    assert rig.sent == []
    assert cmd.status is CommandStatus.TIMEOUT


def test_wire_ttl_is_remaining_time(rig, clock):
    rig.manager.submit("CLOSE", "web", ttl_ms=3000)
    clock.advance(1.0)
    rig.manager.pump()
    assert rig.sent[0]["ttl_ms"] == 2000


def test_offline_is_marked_and_not_sent(rig):
    rig.online = False
    cmd = rig.manager.submit("OPEN", "web")
    rig.manager.pump()
    assert rig.sent == []
    assert cmd.status is CommandStatus.UART_OFFLINE
    assert rig.finished == [cmd]


def test_failed_write_is_uart_offline(rig):
    rig.send_ok = False
    cmd = rig.manager.submit("OPEN", "web")
    rig.manager.pump()
    assert cmd.status is CommandStatus.UART_OFFLINE


def test_applied_result_records_gate(rig):
    cmd = rig.manager.submit("OPEN", "web")
    rig.manager.pump()
    assert rig.manager.handle_result(result(cmd)) is True
    assert (cmd.status, cmd.gate) == (CommandStatus.APPLIED, "OPEN")
    assert rig.finished == [cmd]


def test_rejected_result(rig):
    cmd = rig.manager.submit("OPEN", "web")
    rig.manager.pump()
    rig.manager.handle_result(result(cmd, "REJECTED", "CLOSED"))
    assert cmd.status is CommandStatus.REJECTED


def test_no_result_times_out_after_ttl_plus_grace(rig, clock):
    cmd = rig.manager.submit("OPEN", "web", ttl_ms=1000)
    rig.manager.pump()
    clock.advance(1.4)
    rig.manager.expire()
    assert cmd.status is CommandStatus.PENDING
    clock.advance(0.2)
    rig.manager.expire()
    assert cmd.status is CommandStatus.TIMEOUT


def test_late_result_is_ignored(rig, clock):
    cmd = rig.manager.submit("OPEN", "web", ttl_ms=1000)
    rig.manager.pump()
    clock.advance(2)
    rig.manager.expire()
    assert rig.manager.handle_result(result(cmd)) is False
    assert cmd.status is CommandStatus.TIMEOUT
    assert cmd.gate is None
    assert len(rig.finished) == 1


def test_result_for_unknown_id_is_ignored(rig):
    assert rig.manager.handle_result({"command_id": "x", "result": "APPLIED", "gate": "OPEN"}) is False


def test_link_down_marks_pending_offline(rig):
    sent = rig.manager.submit("OPEN", "web")
    rig.manager.pump()
    rig.manager.on_link_down()
    assert sent.status is CommandStatus.UART_OFFLINE
    assert rig.manager.handle_result(result(sent)) is False


def test_commands_go_out_in_submit_order(rig):
    first = rig.manager.submit("OPEN", "web")
    second = rig.manager.submit("CLOSE", "coreiot", rpc_id="9")
    rig.manager.pump()
    assert [m["command_id"] for m in rig.sent] == [first.command_id, second.command_id]
    assert second.rpc_id == "9"


def test_finished_commands_are_bounded(clock):
    manager = CommandManager(send=lambda m: True, is_online=lambda: False, max_items=3, clock=clock)
    ids = [manager.submit("OPEN", "web").command_id for _ in range(5)]
    manager.pump()
    manager.submit("OPEN", "web")
    assert manager.get(ids[0]) is None
    assert manager.get(ids[4]) is not None
