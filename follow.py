#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "opencv-python-headless", "PySide6-Essentials"]
# ///
"""Reads the phone camera, follows the face, writes 1080p to a second virtual camera."""

import argparse
import queue
import signal
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np

from framing import Framer

OUT_W, OUT_H = 1920, 1080
DETECT_W = 480
DETECT_EVERY = 3
START_TIMEOUT = 20  # seconds for the phone picture to arrive


def largest_face(detector, frame):
    scale = DETECT_W / frame.shape[1]
    small = cv2.resize(frame, (DETECT_W, round(frame.shape[0] * scale)))
    detector.setInputSize((small.shape[1], small.shape[0]))
    _, faces = detector.detect(small)
    if faces is None:
        return None
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])[:4] / scale
    return x + w / 2, y + h / 2


def open_source(path):
    """Waits for the first frame: the phone takes a few seconds to start sending."""
    deadline = time.monotonic() + START_TIMEOUT
    while True:
        source = cv2.VideoCapture(path, cv2.CAP_V4L2)
        ok, frame = source.read()
        if ok:
            return source, frame
        source.release()
        if time.monotonic() > deadline:
            raise SystemExit(
                f"No picture on {path}. Is the phone unlocked and connected?"
            )
        time.sleep(0.5)


class Camera:
    """One source, one virtual camera. `commands` is safe to fill from another thread."""

    def __init__(self, args):
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        self.source, self.frame = open_source(args.source)
        height, width = self.frame.shape[:2]
        self.size = f"{height}p → {OUT_H}p"
        print(f"Source {width}x{height} -> {args.sink} {OUT_W}x{OUT_H}")

        model = str(Path(__file__).with_name("face_yunet.onnx"))
        self.detector = cv2.FaceDetectorYN.create(model, "", (DETECT_W, 270), 0.7)
        self.framer = Framer(width, height, args.zoom, auto=not args.fixed_zoom)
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
        self.follow, self.face, self.ok = True, None, True
        self.count, self.found, self.checks, self.busy = 0, 0, 0, 0.0
        self.start = self.last = time.monotonic()

    def _apply(self, command):
        if command == "follow":
            self.follow, self.face = not self.follow, None
        elif command == "auto":
            self.framer.auto = not self.framer.auto
        elif command in ("zoom+", "zoom-"):
            self.framer.change_zoom(
                0.1 if command == "zoom+" else -0.1, held=not self.follow
            )

    def step(self):
        """Frames one picture and sends it out. Returns it, or None when the source ends."""
        if self.count:
            self.ok, self.frame = self.source.read()
        if not self.ok:
            return None
        while not self.commands.empty():
            self._apply(self.commands.get())
        now = time.monotonic()
        dt, self.last = min(now - self.last, 0.1), now
        if self.follow and self.count % DETECT_EVERY == 0:
            self.face = largest_face(self.detector, self.frame)
            self.checks += 1
            self.found += self.face is not None
        crop = self.framer.update(self.face, dt) if self.follow else self.framer.hold()
        left, top, crop_w, _ = crop
        # Sub-pixel crop, so slow moves do not judder.
        scale = OUT_W / crop_w
        matrix = np.float32([[scale, 0, -left * scale], [0, scale, -top * scale]])
        out = cv2.warpAffine(self.frame, matrix, (OUT_W, OUT_H), flags=cv2.INTER_LINEAR)
        self.writer.stdin.write(cv2.cvtColor(out, cv2.COLOR_BGR2YUV_I420).tobytes())
        self.busy += time.monotonic() - now
        self.count += 1
        return out

    def close(self):
        self.writer.stdin.close()
        self.writer.wait(timeout=5)
        self.source.release()
        elapsed = time.monotonic() - self.start
        print(
            f"{self.count / elapsed:.1f} fps, {1000 * self.busy / max(self.count, 1):.1f} ms per frame, "
            f"face found in {self.found}/{self.checks} checks"
        )


def run_headless(camera, seconds):
    stop = []
    signal.signal(signal.SIGINT, lambda *_: stop.append(True))
    signal.signal(signal.SIGTERM, lambda *_: stop.append(True))
    start = time.monotonic()
    while not stop and camera.step() is not None:
        if seconds and time.monotonic() - start >= seconds:
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="/dev/video10")
    parser.add_argument("--sink", default="/dev/video11")
    parser.add_argument("--zoom", type=float, default=1.25, help="resting zoom")
    parser.add_argument("--fixed-zoom", action="store_true", help="no automatic zoom")
    parser.add_argument("--no-window", action="store_true")
    parser.add_argument("--seconds", type=float, help="stop after this long")
    args = parser.parse_args()

    camera = Camera(args)
    try:
        if args.no_window:
            run_headless(camera, args.seconds)
        else:
            import window

            window.run(camera, args.seconds)
    finally:
        camera.close()


if __name__ == "__main__":
    main()
