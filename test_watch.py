from phone import bit_rate, parse_devices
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


def test_wireless_phones_get_a_lighter_stream():
    assert bit_rate("abc123def456") == "24M"
    assert bit_rate("192.0.2.5:40000") == "8M"
    assert bit_rate("adb-abc123-Xy12._adb-tls-connect._tcp") == "8M"
