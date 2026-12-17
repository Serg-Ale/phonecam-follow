from phone import parse_devices
from watch import Plug


def test_only_a_newly_arrived_phone_is_announced():
    plug = Plug("device")
    assert not plug.update("device", 0)
    assert not plug.update("none", 2)
    assert plug.update("device", 4)


def test_a_flapping_connection_is_announced_once():
    plug = Plug("none")
    assert plug.update("device", 0)
    plug.update("none", 2)
    assert not plug.update("device", 4)
    plug.update("none", 40)
    assert plug.update("device", 42)


def test_parse_devices_prefers_a_ready_phone():
    head = "List of devices attached\n"
    assert parse_devices(head) == ("none", None)
    assert parse_devices(head + "a\tunauthorized\nb\tdevice\n") == ("device", "b")
    assert parse_devices(head + "a\tunauthorized\n") == ("unauthorized", "a")
