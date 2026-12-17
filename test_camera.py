import argparse

import follow
import settings


class NoPhone:
    def __init__(self):
        self.found, self.calls = "none", []

    def state(self):
        return self.found

    def stop(self):
        self.calls.append("stop")

    def hide_screen(self):
        self.calls.append("hide")


def camera(tmp_path, phone=None):
    args = argparse.Namespace(
        settings=tmp_path / "settings.json",
        camera=None,
        zoom=None,
        fixed_zoom=False,
        comic=False,
        source=None,
        sink="/dev/null",
    )
    return follow.Camera(args, phone or NoPhone())


def test_without_a_phone_it_waits_and_says_what_to_do(tmp_path):
    phone = NoPhone()
    cam = camera(tmp_path, phone)
    cam.connect()
    assert cam.state == "waiting" and "Plug in" in cam.message
    phone.found = "unauthorized"
    cam.looked = 0
    assert cam.step() is None
    assert cam.state == "waiting" and "allow USB debugging" in cam.message


def test_mode_and_normal_zoom_are_remembered(tmp_path):
    cam = camera(tmp_path)
    for command in ("normal", "zoom+", "zoom+"):
        cam.commands.put(command)
    cam.step()
    saved = settings.load(tmp_path / "settings.json")
    assert saved["mode"] == "normal" and saved["normal_zoom"] == 1.2
    assert camera(tmp_path).mode == "normal"


def test_freeze_is_not_the_mode_to_reopen_in(tmp_path):
    cam = camera(tmp_path)
    cam.commands.put("freeze")
    cam.step()
    assert camera(tmp_path).mode == "follow"


def test_after_an_error_it_reconnects_once_the_phone_is_replugged(tmp_path):
    phone = NoPhone()
    cam = camera(tmp_path, phone)
    cam.state, cam.looked = "error", 0
    cam.step()
    assert cam.state == "waiting"
