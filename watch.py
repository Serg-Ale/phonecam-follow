#!/usr/bin/env python3
"""Offers to open the webcam when a phone is plugged in. Runs as a user service."""

import fcntl
import os
import subprocess
import threading
import time
from pathlib import Path

import settings
from phone import Phone

APP = Path(__file__).with_name("run.sh")
LOCK_FILE = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "phonecam-follow.lock"
INTERVAL = 2.0
QUIET = 30.0  # seconds; a flaky USB hub must not repeat the question


class Plug:
    """Decides when a phone that appeared is worth announcing."""

    def __init__(self, state):
        self.state, self.announced = state, float("-inf")

    def update(self, state, now):
        arrived = state == "device" and self.state != "device"
        self.state = state
        if arrived and now - self.announced >= QUIET:
            self.announced = now
            return True
        return False


def app_is_open():
    with LOCK_FILE.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def ask():
    answer = subprocess.run(
        [
            "notify-send",
            "--app-name=Phone Camera Follow",
            "--icon=camera-web",
            "--expire-time=15000",
            "--action=default=Open webcam",
            "--action=open=Open webcam",
            "Phone connected",
            "Click to use it as your webcam.",
        ],
        check=False,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if answer in ("default", "open") and not app_is_open():
        subprocess.Popen(["uwsm-app", "--", str(APP)], start_new_session=True)


def main():
    phone = Phone()
    plug = Plug(phone.state())
    while True:
        time.sleep(INTERVAL)
        if (
            plug.update(phone.state(), time.monotonic())
            and settings.load()["notify"]
            and not app_is_open()
        ):
            # In a thread: waiting for the click must not stop the watching.
            threading.Thread(target=ask, daemon=True).start()


if __name__ == "__main__":
    main()
