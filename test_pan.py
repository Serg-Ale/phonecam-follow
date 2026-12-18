import json
import socket
import threading

import pan


def test_the_window_slides_toward_the_face_and_never_past_the_picture():
    assert pan.pan_for(0.5, 0.56) == 0
    assert (
        abs(pan.pan_for(0.3, 0.56) - 0.2) < 1e-9
    )  # face on the left: picture moves right
    assert abs(pan.pan_for(0.7, 0.56) + 0.2) < 1e-9
    assert (
        abs(pan.pan_for(0.05, 0.56) - 0.22) < 1e-9
    )  # stops at the edge: no black bars
    assert pan.pan_for(0.1, 1.0) == 0  # a wide window shows everything


def test_a_mirrored_picture_slides_the_other_way():
    assert pan.pan_for(0.3, 0.56, mirrored=True) < 0 < pan.pan_for(0.3, 0.56)


class FakeMpv:
    """Answers like mpv over its socket: a 420x420 window, mirrored or not."""

    def __init__(self, path, vf):
        self.got, self.vf = [], vf
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(path))
        self.server.listen(1)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        conn, _ = self.server.accept()
        data = {"osd-width": 420, "osd-height": 420, "vf": self.vf}
        buffer = b""
        while chunk := conn.recv(4096):
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                command = json.loads(line)
                name, *args = command["command"]
                self.got.append((name, *args))
                reply = {"request_id": command["request_id"], "error": "success"}
                if name == "get_property":
                    reply["data"] = data[args[0]]
                conn.sendall(json.dumps(reply).encode() + b"\n")


def drive(tmp_path, vf, face_x, steps=40):
    path = tmp_path / "mpv.sock"
    mpv = FakeMpv(path, vf)
    window = pan.Pan(path)
    now = 100.0
    for _ in range(steps):
        window.update(face_x, now)
        now += 0.11
    return window, mpv, [x for x in mpv.got if x[0] == "set_property"]


def test_it_reads_the_window_and_moves_the_picture_toward_the_face(tmp_path):
    window, _, moves = drive(tmp_path, [], 0.25)
    assert abs(window.visible - 0.5625) < 1e-3
    assert moves and moves[-1][1] == "video-pan-x"
    assert moves[-1][2] > 0.15  # face on the left: picture goes right


def test_it_notices_the_mirror(tmp_path):
    window, _, moves = drive(tmp_path, [{"name": "hflip"}], 0.25)
    assert window.mirrored and moves[-1][2] < -0.15


def test_without_mpv_it_does_nothing_and_does_not_fail(tmp_path):
    window = pan.Pan(tmp_path / "missing.sock")
    window.update(0.2, 1.0)
    window.reset()


def test_numpy_numbers_from_the_detector_are_fine(tmp_path):
    import numpy as np

    _, _, moves = drive(tmp_path, [], np.float32(0.25))
    assert moves and isinstance(moves[-1][2], float)


def test_a_failure_turns_the_feature_off_instead_of_raising(tmp_path):
    window = pan.Pan(tmp_path / "missing.sock")
    window.disable(ValueError("boom"))
    window.update(0.2, 1.0)
