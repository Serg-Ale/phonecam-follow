#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "opencv-python-headless", "PySide6-Essentials"]
# ///
"""Reads the phone camera, follows the face, writes 1080p to a second virtual camera."""

import argparse
import os
import queue
import signal
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np

from framing import Framer
from phone import Phone, PhoneError

OUT_W, OUT_H = 1920, 1080
DETECT_W = 480
DETECT_EVERY = 3
START_TIMEOUT = 20  # seconds for the phone picture to arrive
# SIGUSR1 toggles comic zoom; the pid file says who to send it to.
PID_FILE = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "phonecam-follow.pid"


def largest_face(detector, frame):
    scale = DETECT_W / frame.shape[1]
    small = cv2.resize(frame, (DETECT_W, round(frame.shape[0] * scale)))
    detector.setInputSize((small.shape[1], small.shape[0]))
    _, faces = detector.detect(small)
    if faces is None:
        return None
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])[:4] / scale
    return x + w / 2, y + h / 2, w


def open_source(path, alive=lambda: True):
    """Waits for the first frame: the phone takes a few seconds to start sending."""
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline and alive():
        source = cv2.VideoCapture(path, cv2.CAP_V4L2)
        ok, frame = source.read()
        if ok:
            return source, frame
        source.release()
        time.sleep(0.5)
    return None, None


class Camera:
    """The phone, the framing and the virtual camera. `commands` is safe to fill from any thread.

    Modes: "follow" tracks the face, "freeze" keeps the frame still, "wide" shows everything.
    """

    def __init__(self, args):
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        self.args = args
        self.phone = None if args.source else Phone()
        self.path = args.source or "/dev/video10"
        self.facing, self.mode = args.camera, "follow"
        self.state, self.message = "connecting", ""
        model = str(Path(__file__).with_name("face_yunet.onnx"))
        self.detector = cv2.FaceDetectorYN.create(model, "", (DETECT_W, 270), 0.7)
        self.framer, self.source, self.frame, self.face = None, None, None, None
        self.comic = args.comic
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
                f"{OUT_W}x{OUT_H}",
                "-framerate",
                "30",
                "-i",
                "-",
                "-f",
                "v4l2",
                args.sink,
            ],
            stdin=subprocess.PIPE,
        )
        self.commands = queue.SimpleQueue()
        self.count, self.found, self.checks, self.busy = 0, 0, 0, 0.0
        self.start = self.last = time.monotonic()

    @property
    def auto(self):
        return self.framer.auto if self.framer else not self.args.fixed_zoom

    @property
    def zoom(self):
        return self.framer.current_zoom if self.framer else self.args.zoom

    def connect(self):
        self._release()
        self.state, self.message, self.face = "connecting", "", None
        try:
            if self.phone:
                self.phone.start(self.facing)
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
        print(f"Source {width}x{height} -> {self.args.sink} {OUT_W}x{OUT_H}")
        if self.framer is None or (self.framer.width, self.framer.height) != (
            width,
            height,
        ):
            self.framer = Framer(
                width, height, self.args.zoom, auto=not self.args.fixed_zoom
            )
            self.framer.set_comic(self.comic)
        self.state = "live"
        self.last = time.monotonic()

    def _release(self):
        if self.source:
            self.source.release()
        self.source = None

    def _apply(self, command):
        if command in ("follow", "freeze", "wide"):
            self.mode, self.face = command, None
        elif command == "toggle-freeze":
            self.mode, self.face = "follow" if self.mode == "freeze" else "freeze", None
        elif command in ("back", "front") and command != self.facing:
            self.facing = command
            self.connect()
        elif command == "comic":
            self.comic = not self.comic
            if self.framer:
                self.framer.set_comic(self.comic)
            print(f"Comic zoom {'on' if self.comic else 'off'}")
        elif command == "retry":
            self.connect()
        elif command == "auto" and self.framer:
            self.framer.set_auto(not self.framer.auto)
        elif command in ("zoom+", "zoom-") and self.framer:
            # A hand-picked zoom needs a cropped mode.
            if self.mode == "wide":
                self.mode = "freeze"
            delta = 0.1 if command == "zoom+" else -0.1
            self.framer.change_zoom(delta, held=self.mode == "freeze")

    def step(self):
        """Frames one picture and sends it out. Returns it, or None if there is no picture."""
        while not self.commands.empty():
            self._apply(self.commands.get())
        if self.state != "live":
            time.sleep(0.05)
            return None
        ok, frame = self.source.read()
        if not ok or (self.phone and not self.phone.alive()):
            self.state = "error"
            self.message = self.phone.error() if self.phone else "The camera stopped."
            self._release()
            return None
        now = time.monotonic()
        dt, self.last = min(now - self.last, 0.1), now
        if self.mode == "follow":
            if self.count % DETECT_EVERY == 0:
                self.face = largest_face(self.detector, frame)
                self.checks += 1
                self.found += self.face is not None
            crop = self.framer.update(self.face, dt)
            if self.comic and self.face and self.count % 30 == 0:
                print(
                    f"face {100 * self.face[2] / frame.shape[1]:.0f}% of width, "
                    f"zoom {self.framer.current_zoom:.1f}x",
                    flush=True,
                )
        elif self.mode == "wide":
            crop = self.framer.widen(dt)
        else:
            crop = self.framer.hold()
        left, top, crop_w, _ = crop
        # Sub-pixel crop, so slow moves do not judder.
        scale = OUT_W / crop_w
        matrix = np.float32([[scale, 0, -left * scale], [0, scale, -top * scale]])
        out = cv2.warpAffine(frame, matrix, (OUT_W, OUT_H), flags=cv2.INTER_LINEAR)
        self.writer.stdin.write(cv2.cvtColor(out, cv2.COLOR_BGR2YUV_I420).tobytes())
        self.busy += time.monotonic() - now
        self.count += 1
        return out

    def close(self):
        self._release()
        if self.phone:
            self.phone.stop()
        self.writer.stdin.close()
        self.writer.wait(timeout=5)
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
    while not stop and camera.state == "live":
        camera.step()
        if seconds and time.monotonic() - start >= seconds:
            break
    if camera.state == "error":
        raise SystemExit(camera.message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", help="read this device instead of starting the phone"
    )
    parser.add_argument("--camera", choices=["back", "front"], default="back")
    parser.add_argument("--sink", default="/dev/video11")
    parser.add_argument("--zoom", type=float, default=1.25, help="resting zoom")
    parser.add_argument("--fixed-zoom", action="store_true", help="no automatic zoom")
    parser.add_argument(
        "--comic", action="store_true", help="punch in hard when you move away"
    )
    parser.add_argument("--no-window", action="store_true")
    parser.add_argument("--seconds", type=float, help="stop after this long")
    args = parser.parse_args()

    camera = Camera(args)
    signal.signal(signal.SIGUSR1, lambda *_: camera.commands.put("comic"))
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
