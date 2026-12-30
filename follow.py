#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "opencv-python-headless", "PySide6-Essentials"]
# ///
"""Reads the phone camera, follows the face, writes 1080p to a second virtual camera."""

import argparse
import fcntl
import os
import queue
import signal
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np

import settings
from framing import Framer
from pan import Pan
from phone import Phone, PhoneError

# Output size and the phone picture it is cropped from.
QUALITIES = {
    "1080p": ((1920, 1080), "2560x1440"),
    "1080p-light": ((1920, 1080), "1920x1080"),
    "720p": ((1280, 720), "1920x1080"),
}
DETECT_W = 480
DETECT_EVERY = 3
START_TIMEOUT = 20  # seconds for the phone picture to arrive
PHONE_CHECK = 1.0  # seconds between looks for a phone
RETRY_AFTER = 3.0  # seconds for a lost phone to settle before trying again
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
# SIGUSR1 toggles comic zoom, SIGUSR2 toggles follow/freeze, SIGRTMIN toggles the
# close shot, SIGRTMIN+1 the wide one; the pid file says who to send them to.
PID_FILE = RUNTIME / "phonecam-follow.pid"
LOCK_FILE = RUNTIME / "phonecam-follow.lock"
WAITING = {
    "none": "Plug in your phone with a data cable and turn on USB debugging.",
    "unauthorized": "Unlock your phone and allow USB debugging.",
}


def largest_face(detector, frame):
    scale = DETECT_W / frame.shape[1]
    small = cv2.resize(frame, (DETECT_W, round(frame.shape[0] * scale)))
    detector.setInputSize((small.shape[1], small.shape[0]))
    _, faces = detector.detect(small)
    if faces is None:
        return None
    # Plain floats: numpy ones would reach the settings file, which cannot store them.
    x, y, w, h = (max(faces, key=lambda f: f[2] * f[3])[:4] / scale).tolist()
    return x + w / 2, y + h / 2, w


def open_source(path, alive=lambda: True):
    """Waits for the first frame: the phone takes a few seconds to start sending."""
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline and alive():
        source = cv2.VideoCapture(path, cv2.CAP_V4L2)
        source.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # old frames queued up are lag
        ok, frame = source.read()
        if ok:
            return source, frame
        source.release()
        time.sleep(0.5)
    return None, None


class Camera:
    """The phone, the framing and the virtual camera. `commands` is safe to fill from any thread.

    Modes: "follow" tracks the face, "freeze" keeps the frame still, "normal" is a
    plain centered camera.
    """

    def __init__(self, args, phone=None):
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        cv2.setNumThreads(2)  # more threads only fight the phone's decoder for the CPU
        self.args = args
        self.settings = settings.load(args.settings)
        for key, value in (("camera", args.camera), ("zoom", args.zoom)):
            if value is not None:
                self.settings[key] = value
        if args.fixed_zoom:
            self.settings["auto"] = False
        self.phone = None if args.source else phone or Phone()
        self.path = args.source or "/dev/video10"
        self.facing, self.mode = self.settings["camera"], self.settings["mode"]
        self.state, self.message = "connecting", ""
        model = str(Path(__file__).with_name("face_yunet.onnx"))
        self.detector = cv2.FaceDetectorYN.create(model, "", (DETECT_W, 270), 0.7)
        self.framer, self.source, self.frame, self.face = None, None, None, None
        self.pan = Pan()
        self.crop = None  # last crop, in source pixels: left, top, width, height
        self.comic, self.shot = args.comic, "medium"
        self.writer, self.writer_format, self.woken = None, None, False
        self.commands = queue.SimpleQueue()
        self.count, self.found, self.checks, self.busy = 0, 0, 0, 0.0
        self.start = self.last = self.looked = time.monotonic()

    @property
    def auto(self):
        return self.framer.auto if self.framer else self.settings["auto"]

    @property
    def zoom(self):
        if self.mode == "normal":
            zoom = self.settings["normal_zoom"]
            return self.framer.shot_zoom(zoom) if self.framer else zoom
        return self.framer.current_zoom if self.framer else self.settings["zoom"]

    @property
    def face_dot(self):
        """Where the face is in the picture you send, as fractions (x, y), or None."""
        if not self.face or not self.crop:
            return None
        left, top, crop_w, crop_h = self.crop
        x, y = (self.face[0] - left) / crop_w, (self.face[1] - top) / crop_h
        return (float(x), float(y)) if 0 <= x <= 1 and 0 <= y <= 1 else None

    def connect(self):
        self._release()
        self.state, self.message, self.face = "connecting", "", None
        size, source_size = QUALITIES[self.settings["quality"]]
        try:
            if self.phone:
                found = self.phone.state()
                if found != "device":
                    self._wait(found)
                    return
                if not self.woken:
                    self.woken = True
                    self.phone.wake()
                    if self.settings["mirror"]:
                        self.phone.show_screen()
                self.phone.start(self.facing, source_size, self.settings["fps"])
        except PhoneError as error:
            self.state, self.message = "error", str(error)
            return
        alive = self.phone.alive if self.phone else lambda: True
        self.source, self.frame = open_source(self.path, alive)
        if self.source is None:
            self.state = "error"
            self.message = (
                self.phone.error() if self.phone else f"No picture on {self.path}."
            )
            return
        height, width = self.frame.shape[:2]
        self._open_writer(size)
        print(f"Source {width}x{height} -> {self.args.sink} {size[0]}x{size[1]}")
        if self.framer is None or (self.framer.width, self.framer.height) != (
            width,
            height,
        ):
            self.framer = Framer(
                width, height, self.settings["zoom"], auto=self.settings["auto"]
            )
            self.framer.set_comic(self.comic)
            self.framer.set_shot(self.shot)
        self.state = "live"
        self.last = time.monotonic()

    def _wait(self, found):
        self.state, self.message = "waiting", WAITING[found]
        self.woken, self.looked = False, time.monotonic()

    def _open_writer(self, size):
        wanted = (*size, self.settings["fps"])
        if self.writer and self.writer.poll() is None and self.writer_format == wanted:
            return
        self._close_writer()
        self.writer = subprocess.Popen(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "yuv420p",
                "-video_size",
                f"{size[0]}x{size[1]}",
                "-framerate",
                str(wanted[2]),
                "-i",
                "-",
                "-f",
                "v4l2",
                self.args.sink,
            ],
            stdin=subprocess.PIPE,
        )
        self.writer_format = wanted

    def _close_writer(self):
        if self.writer:
            try:
                self.writer.stdin.close()
            except BrokenPipeError:
                pass
            self.writer.wait(timeout=5)
        self.writer = None

    def _release(self):
        if self.source:
            self.source.release()
        self.source = None

    def _sink_in_use(self):
        """True if another app has the virtual camera open, which locks its format."""
        out = subprocess.run(
            ["fuser", self.args.sink], check=False, capture_output=True, text=True
        ).stdout.split()
        own = str(self.writer.pid) if self.writer else None
        return any(pid != own for pid in out)

    def _set_format(self, key, value):
        if self.settings[key] == value:
            return
        if self._sink_in_use():
            self.message = "Close the apps using this camera to change its quality."
            return
        self.settings[key] = value
        self._close_writer()
        self.connect()

    def _apply(self, command):
        if self.state == "live":
            self.message = ""
        if command in ("follow", "freeze", "normal"):
            self.mode, self.face = command, None
        elif command == "toggle-freeze":
            self.mode, self.face = "follow" if self.mode == "freeze" else "freeze", None
            print(f"Mode {self.mode}")
        elif command in ("back", "front") and command != self.facing:
            self.facing = self.settings["camera"] = command
            self.connect()
        elif command in QUALITIES:
            self._set_format("quality", command)
        elif command.startswith("fps:"):
            self._set_format("fps", int(command.removeprefix("fps:")))
        elif command == "mirror":
            self.settings["mirror"] = not self.settings["mirror"]
            if self.phone and self.settings["mirror"]:
                self.phone.show_screen()
            elif self.phone:
                self.phone.hide_screen()
        elif command == "grid":
            self.settings["grid"] = not self.settings["grid"]
        elif command == "notify":
            self.settings["notify"] = not self.settings["notify"]
        elif command == "comic":
            self.comic = not self.comic
            if self.framer:
                if self.mode == "freeze":
                    self.framer.keep_frame()
                self.framer.set_comic(self.comic)
            print(f"Comic zoom {'on' if self.comic else 'off'}")
        elif command in ("close", "wide"):
            self.shot = "medium" if self.shot == command else command
            if self.framer:
                self.framer.set_shot(self.shot, frozen=self.mode == "freeze")
            print(f"Shot {self.shot}")
        elif command == "retry":
            self.woken = False
            self.connect()
        elif command == "auto" and self.framer:
            self.framer.set_auto(not self.framer.auto)
        elif command in ("zoom+", "zoom-"):
            self._zoom(0.1 if command == "zoom+" else -0.1)

    def _zoom(self, delta):
        if self.mode == "normal" and not (self.framer and self.framer.narrow):
            zoom = round(min(max(self.settings["normal_zoom"] + delta, 1.0), 3.0), 2)
            self.settings["normal_zoom"] = zoom
        elif self.framer:
            self.framer.change_zoom(delta, held=self.mode == "freeze")
            self.shot = self.framer.shot

    def _remember(self):
        if self.framer:
            self.settings["auto"] = self.framer.auto
            resting = self.framer.rest_zoom if self.framer.auto else self.framer.zoom
            self.settings["zoom"] = round(min(max(resting, 1.0), 3.0), 2)
        if self.mode != "freeze":
            self.settings["mode"] = self.mode
        settings.save(self.settings, self.args.settings)

    def _lost(self):
        """The picture stopped. Try once more; a cable or USB hub can blink."""
        self._release()
        if not self.phone:
            self.state, self.message = "error", "The camera stopped."
            return
        self.phone.stop()
        self.state, self.message = "waiting", "Lost the phone. Trying again…"
        self.woken, self.looked = False, time.monotonic() + RETRY_AFTER

    def _watch_phone(self):
        """Without a picture: connect when the phone is ready, wait again if it leaves."""
        if not self.phone or time.monotonic() - self.looked < PHONE_CHECK:
            return
        self.looked = time.monotonic()
        found = self.phone.state()
        if found != "device":
            self._wait(found)
        elif self.state == "waiting":
            self.connect()

    def step(self):
        """Frames one picture and sends it out. Returns it, or None if there is no picture."""
        changed = False
        while not self.commands.empty():
            self._apply(self.commands.get())
            changed = True
        if changed:
            self._remember()
        if self.state != "live":
            time.sleep(0.05)
            if self.state in ("waiting", "error"):
                self._watch_phone()
            return None
        ok, frame = self.source.read()
        if not ok or (self.phone and not self.phone.alive()):
            self._lost()
            return None
        now = time.monotonic()
        dt, self.last = min(now - self.last, 0.1), now
        if self.mode != "freeze":
            self.framer.saved = None
        if self.count % DETECT_EVERY == 0:
            self.face = largest_face(self.detector, frame)
            self.checks += 1
            self.found += self.face is not None
        if self.mode == "follow" or self.comic:
            crop = self.framer.update(self.face, dt)
        elif self.mode == "normal":
            zoom = self.framer.shot_zoom(self.settings["normal_zoom"])
            crop = self.framer.center(zoom, dt)
        elif self.framer.saved:
            crop = self.framer.ease_back(dt)
        else:
            crop = self.framer.hold()
        self.crop = crop
        dot = self.face_dot
        try:
            self.pan.update(dot[0] if dot else None)
        except Exception as error:  # noqa: BLE001  a nicety must never stop the camera
            self.pan.disable(error)
        if self.pan.narrow != self.framer.narrow and self.mode != "freeze":
            self.framer.set_narrow(self.pan.narrow, self.face)
            self.shot = self.framer.shot
        left, top, crop_w, _ = crop
        width, height = self.writer_format[:2]
        # Sub-pixel crop, so slow moves do not judder.
        scale = width / crop_w
        matrix = np.float32([[scale, 0, -left * scale], [0, scale, -top * scale]])
        out = cv2.warpAffine(frame, matrix, (width, height), flags=cv2.INTER_LINEAR)
        try:
            self.writer.stdin.write(cv2.cvtColor(out, cv2.COLOR_BGR2YUV_I420).tobytes())
        except BrokenPipeError:
            self._release()
            self._close_writer()
            self.state = "error"
            self.message = (
                "Could not send video. Close apps using the camera, then retry."
            )
            return None
        self.busy += time.monotonic() - now
        self.count += 1
        return out

    def close(self):
        self._remember()
        self.pan.reset()
        self._release()
        if self.phone:
            self.phone.stop()
            self.phone.hide_screen()
        self._close_writer()
        elapsed = time.monotonic() - self.start
        print(
            f"{self.count / elapsed:.1f} fps, "
            f"{1000 * self.busy / max(self.count, 1):.1f} ms per frame, "
            f"face found in {self.found}/{self.checks} checks"
        )


def run_headless(camera, seconds):
    stop = []
    signal.signal(signal.SIGINT, lambda *_: stop.append(True))
    signal.signal(signal.SIGTERM, lambda *_: stop.append(True))
    camera.connect()
    start = time.monotonic()
    while not stop and camera.state in ("live", "waiting"):
        camera.step()
        if seconds and time.monotonic() - start >= seconds:
            break
    if camera.state == "error":
        raise SystemExit(camera.message)


def focus_window():
    """The app is already open: bring its window forward."""
    print("Phone Camera Follow is already open.")
    subprocess.run(
        [
            "hyprctl",
            "dispatch",
            'hl.dsp.focus({ window = "title:^Phone Camera Follow$" })',
        ],
        check=False,
        capture_output=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", help="read this device instead of starting the phone"
    )
    parser.add_argument("--camera", choices=["back", "front"])
    parser.add_argument("--sink", default="/dev/video11")
    parser.add_argument("--zoom", type=float, help="resting zoom")
    parser.add_argument("--settings", type=Path, default=settings.PATH)
    parser.add_argument("--fixed-zoom", action="store_true", help="no automatic zoom")
    parser.add_argument(
        "--comic", action="store_true", help="start with the comic close-up on"
    )
    parser.add_argument("--no-window", action="store_true")
    parser.add_argument("--seconds", type=float, help="stop after this long")
    args = parser.parse_args()

    lock = LOCK_FILE.open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        focus_window()
        return

    camera = Camera(args)
    signal.signal(signal.SIGUSR1, lambda *_: camera.commands.put("comic"))
    signal.signal(signal.SIGUSR2, lambda *_: camera.commands.put("toggle-freeze"))
    signal.signal(signal.SIGRTMIN, lambda *_: camera.commands.put("close"))
    signal.signal(signal.SIGRTMIN + 1, lambda *_: camera.commands.put("wide"))
    PID_FILE.write_text(str(os.getpid()))
    try:
        if args.no_window:
            run_headless(camera, args.seconds)
        else:
            import window

            window.run(camera, args.seconds)
    finally:
        PID_FILE.unlink(missing_ok=True)
        camera.close()


if __name__ == "__main__":
    main()
