#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "opencv-python"]
# ///
"""Reads the phone camera, follows the face, writes 1080p to a second virtual camera."""

import argparse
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
WINDOW = "Phone Camera Follow"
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="/dev/video10")
    parser.add_argument("--sink", default="/dev/video11")
    parser.add_argument("--zoom", type=float, default=1.25, help="resting zoom")
    parser.add_argument("--fixed-zoom", action="store_true", help="no automatic zoom")
    parser.add_argument("--no-window", action="store_true")
    parser.add_argument("--seconds", type=float, help="stop after this long")
    args = parser.parse_args()

    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    source, frame = open_source(args.source)
    ok = True
    height, width = frame.shape[:2]
    print(f"Source {width}x{height} -> {args.sink} {OUT_W}x{OUT_H}")
    print(
        "Keys in the preview window: + / - zoom, a auto zoom on/off, f follow on/off, q quit"
    )

    model = str(Path(__file__).with_name("face_yunet.onnx"))
    detector = cv2.FaceDetectorYN.create(model, "", (DETECT_W, 270), 0.7)
    framer = Framer(width, height, args.zoom, auto=not args.fixed_zoom)
    writer = subprocess.Popen(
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

    stop = []
    signal.signal(signal.SIGINT, lambda *_: stop.append(True))
    signal.signal(signal.SIGTERM, lambda *_: stop.append(True))
    follow, face, count, found, checks, busy = True, None, 0, 0, 0, 0.0
    start = last = time.monotonic()
    try:
        while ok and not stop:
            now = time.monotonic()
            dt, last = min(now - last, 0.1), now
            if follow and count % DETECT_EVERY == 0:
                face = largest_face(detector, frame)
                checks += 1
                found += face is not None
            left, top, crop_w, _ = framer.update(face, dt) if follow else framer.hold()
            # Sub-pixel crop, so slow moves do not judder.
            scale = OUT_W / crop_w
            matrix = np.float32([[scale, 0, -left * scale], [0, scale, -top * scale]])
            out = cv2.warpAffine(frame, matrix, (OUT_W, OUT_H), flags=cv2.INTER_LINEAR)
            writer.stdin.write(cv2.cvtColor(out, cv2.COLOR_BGR2YUV_I420).tobytes())
            if not args.no_window:
                preview = cv2.resize(out, (1280, 720), interpolation=cv2.INTER_AREA)
                cv2.imshow(WINDOW, cv2.flip(preview, 1))
                key = cv2.waitKey(1) & 0xFF
                if (
                    key == ord("q")
                    or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1
                ):
                    break
                if key in (ord("+"), ord("=")):
                    framer.change_zoom(0.1, held=not follow)
                elif key == ord("-"):
                    framer.change_zoom(-0.1, held=not follow)
                elif key == ord("a"):
                    framer.auto = not framer.auto
                elif key == ord("f"):
                    follow = not follow
                    face = None
            busy += time.monotonic() - now
            count += 1
            if args.seconds and now - start >= args.seconds:
                break
            ok, frame = source.read()
    finally:
        writer.stdin.close()
        writer.wait(timeout=5)
        source.release()
        elapsed = time.monotonic() - start
        print(
            f"{count / elapsed:.1f} fps, {1000 * busy / max(count, 1):.1f} ms per frame, "
            f"face found in {found}/{checks} checks"
        )


if __name__ == "__main__":
    main()
