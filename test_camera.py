import argparse

import numpy as np

import follow
import settings
from framing import Framer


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
    cam = follow.Camera(args, phone or NoPhone())
    cam.pan.path = tmp_path / "no-window.sock"  # never the real webcam window
    return cam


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


class FakeSource:
    def read(self):
        return True, np.zeros((1440, 2560, 3), np.uint8)

    def release(self):
        pass


class FakeWriter:
    def __init__(self):
        self.stdin = self

    def write(self, _):
        pass

    def poll(self):
        return None


def live(tmp_path, monkeypatch, face_width=430):
    """A camera with a fake phone picture and a face sitting in the middle."""
    monkeypatch.setattr(follow, "largest_face", lambda *_: (1280, 640, face_width))
    cam = camera(tmp_path)
    cam.phone = None
    cam.state, cam.source, cam.writer = "live", FakeSource(), FakeWriter()
    cam.writer_format = (1920, 1080, 30)
    cam.framer = Framer(2560, 1440, cam.settings["zoom"])
    cam.clock = [0.0]
    cam.last = 0.0
    monkeypatch.setattr(follow.time, "monotonic", lambda: cam.clock[0])
    return cam


def run(cam, *commands, seconds=3):
    for command in commands:
        cam.commands.put(command)
    for _ in range(int(seconds * 30)):
        cam.clock[0] += 1 / 30
        cam.step()
    return cam.framer.current_zoom


def test_comic_zoom_works_while_frozen_and_the_frozen_frame_comes_back(
    tmp_path, monkeypatch
):
    cam = live(tmp_path, monkeypatch)
    resting = run(cam, "freeze")
    assert run(cam, "comic") > resting * 1.4
    assert cam.mode == "freeze"
    assert abs(run(cam, "comic") - resting) < 0.02
    assert cam.framer.saved is None
    frame = cam.framer.hold()
    assert abs(run(cam, seconds=1) - resting) < 0.02
    assert cam.framer.hold() == frame  # and it stays frozen


def test_freezing_during_a_close_up_goes_back_to_the_resting_zoom(
    tmp_path, monkeypatch
):
    cam = live(tmp_path, monkeypatch)
    resting = run(cam)
    close = run(cam, "comic")
    assert close > resting * 1.4
    assert abs(run(cam, "freeze") - close) < 0.05  # still close while on
    assert abs(run(cam, "comic") - cam.framer.zoom) < 0.02


def test_comic_zoom_works_in_normal_mode_and_ends_there(tmp_path, monkeypatch):
    cam = live(tmp_path, monkeypatch)
    resting = run(cam, "normal")
    assert run(cam, "comic") > resting * 1.4
    assert abs(run(cam, "comic") - 1.0) < 0.02


def test_unfreezing_during_a_close_up_keeps_following(tmp_path, monkeypatch):
    cam = live(tmp_path, monkeypatch)
    run(cam, "freeze")
    close = run(cam, "comic")
    assert abs(run(cam, "follow") - close) < 0.05
    assert cam.framer.saved is None


def test_toggling_comic_fast_never_breaks(tmp_path, monkeypatch):
    cam = live(tmp_path, monkeypatch)
    for _ in range(8):
        run(cam, "comic", "toggle-freeze", seconds=0.2)
    run(cam, "comic", seconds=2) if cam.comic else run(cam, seconds=2)
    left, top, width, height = cam.framer.hold()
    assert 0 <= left and 0 <= top and left + width <= 2560 and top + height <= 1440


def test_comic_zoom_before_the_phone_is_ready_is_remembered(tmp_path):
    cam = camera(tmp_path)
    cam.commands.put("comic")
    cam.step()
    assert cam.comic and cam.framer is None


def test_close_up_survives_losing_the_face_and_comes_back(tmp_path, monkeypatch):
    cam = live(tmp_path, monkeypatch)
    resting = run(cam)
    close = run(cam, "comic")
    faces = iter(())
    monkeypatch.setattr(follow, "largest_face", lambda *_: next(faces, None))
    assert run(cam, seconds=6) < close  # no face for a while: it lets go
    monkeypatch.setattr(follow, "largest_face", lambda *_: (1280, 640, 430))
    assert run(cam, seconds=4) > resting * 1.4  # face is back: close-up again


def test_zoom_keys_while_frozen_in_a_close_up_do_not_break(tmp_path, monkeypatch):
    cam = live(tmp_path, monkeypatch)
    run(cam, "freeze", "comic")
    run(cam, "zoom+", "zoom-", "auto", "normal", "follow", seconds=1)
    left, top, width, height = cam.framer.hold()
    assert 0 <= left and 0 <= top and left + width <= 2560 and top + height <= 1440


def test_face_dot_is_the_face_inside_the_picture_you_send(tmp_path, monkeypatch):
    cam = live(tmp_path, monkeypatch)
    assert cam.face_dot is None
    run(cam, seconds=1)
    x, y = cam.face_dot
    assert 0.4 < x < 0.6 and 0.3 < y < 0.7
    cam.face = None
    assert cam.face_dot is None


def test_grid_toggles_and_is_remembered(tmp_path):
    cam = camera(tmp_path)
    assert cam.settings["grid"] is False
    cam.commands.put("grid")
    cam.step()
    assert settings.load(tmp_path / "settings.json")["grid"] is True


def test_a_window_follow_failure_never_stops_the_camera(tmp_path, monkeypatch):
    cam = live(tmp_path, monkeypatch)

    def boom(_):
        raise TypeError("not serializable")

    cam.pan.update = boom
    cam.pan.disable = lambda error: setattr(cam.pan, "off", True)
    run(cam, seconds=1)
    assert cam.pan.off and cam.count > 0


def test_close_and_wide_shots_toggle_on_their_own_keys(tmp_path, monkeypatch):
    cam = live(tmp_path, monkeypatch, face_width=300)
    resting = run(cam)
    close = run(cam, "close", seconds=5)
    assert close > resting * 1.3
    assert abs(run(cam, "close", seconds=5) - resting) < 0.02
    assert abs(run(cam, "wide", seconds=5) - 1.0) < 0.02
    assert abs(run(cam, "close", seconds=5) - close) < 0.02
    run(cam, "wide", seconds=5)
    assert abs(run(cam, "wide", seconds=5) - resting) < 0.02


def test_shot_works_while_frozen_and_in_normal_mode(tmp_path, monkeypatch):
    cam = live(tmp_path, monkeypatch, face_width=300)
    run(cam, "freeze")
    assert abs(run(cam, "close", seconds=5) - 1.75) < 0.03
    assert cam.mode == "freeze"
    assert abs(run(cam, "normal", seconds=5) - 1.4) < 0.02
    assert abs(run(cam, "wide", seconds=5) - 1.0) < 0.02


def test_comic_zoom_returns_to_the_shot(tmp_path, monkeypatch):
    cam = live(tmp_path, monkeypatch, face_width=300)
    close = run(cam, "close", seconds=5)
    assert run(cam, "comic") > close * 1.2
    assert abs(run(cam, "comic", seconds=5) - close) < 0.05


def test_zoom_by_hand_with_a_detected_face_is_saved(tmp_path, monkeypatch):
    # The detector speaks numpy, which the settings file cannot store.
    class Detector:
        def setInputSize(self, _):
            pass

        def detect(self, _):
            return 1, np.array([[320, 110, 40, 54]], np.float32)

    find = follow.largest_face
    cam = live(tmp_path, monkeypatch)
    monkeypatch.setattr(follow, "largest_face", find)
    cam.detector = Detector()
    run(cam, seconds=1)
    run(cam, "auto", "zoom+", seconds=0.2)
    assert settings.load(tmp_path / "settings.json")["zoom"] > 1.3
