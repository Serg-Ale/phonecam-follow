"""Talks to the phone: is it there, wake it, show its screen, stream its camera."""

import subprocess
import tempfile

MIRROR_TITLE = "Phone screen"


class PhoneError(Exception):
    pass


def _adb(*args):
    try:
        return subprocess.run(
            ["adb", *args], check=False, capture_output=True, text=True, timeout=5
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def parse_devices(output):
    """(state, serial) from `adb devices`: a ready phone wins over an unauthorized one."""
    rows = [line.split() for line in output.splitlines()[1:]]
    for wanted in ("device", "unauthorized"):
        for row in rows:
            if len(row) >= 2 and row[1] == wanted:
                return wanted, row[0]
    return "none", None


def bit_rate(serial):
    """Over Wi-Fi (an address or an mDNS name) a lighter stream arrives with less delay."""
    return "8M" if ":" in serial or "._adb" in serial else "24M"


class Phone:
    def __init__(self, device="/dev/video10"):
        self.device, self.serial = device, None
        self.process, self.log, self.mirror = None, None, None

    def state(self):
        state, self.serial = parse_devices(_adb("devices"))
        return state

    def wake(self):
        """Wakes and unlocks. With a PIN or pattern it stops at the lock screen."""
        _adb("-s", self.serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP")
        _adb("-s", self.serial, "shell", "wm", "dismiss-keyguard")

    def show_screen(self):
        running = subprocess.run(
            ["pgrep", "-f", f"scrcpy .*--window-title={MIRROR_TITLE}"],
            check=False,
            capture_output=True,
        )
        if running.returncode == 0 or not self.serial:
            return
        self.mirror = subprocess.Popen(
            [
                "scrcpy",
                f"--serial={self.serial}",
                "--no-audio",
                "--stay-awake",
                f"--window-title={MIRROR_TITLE}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def hide_screen(self):
        """Closes the mirror, if this app is the one that opened it."""
        _stop(self.mirror)
        self.mirror = None

    def start(self, facing, size, fps):
        self.stop()
        # An app still holding the device keeps its old resolution, and no picture arrives.
        holders = subprocess.run(
            ["fuser", self.device], check=False, capture_output=True, text=True
        ).stdout
        if holders.split():
            names = subprocess.run(
                ["ps", "-o", "comm=", "-p", ",".join(holders.split())],
                check=False,
                capture_output=True,
                text=True,
            ).stdout.split()
            raise PhoneError(
                f"{', '.join(names)} is still using Phone Camera. Close it and retry."
            )
        # Stays open while scrcpy writes to it; stop() closes it.
        self.log = tempfile.NamedTemporaryFile("w+", prefix="phonecam-scrcpy-")  # noqa: SIM115
        self.process = subprocess.Popen(
            [
                "scrcpy",
                f"--serial={self.serial}",
                "--video-source=camera",
                f"--camera-facing={facing}",
                f"--camera-size={size}",
                f"--camera-fps={fps}",
                f"--video-bit-rate={bit_rate(self.serial)}",
                f"--v4l2-sink={self.device}",
                "--no-audio",
                "--no-window",
            ],
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )

    def alive(self):
        return self.process is not None and self.process.poll() is None

    def error(self):
        """The phone side's own explanation, which is usually the real reason."""
        if self.log:
            self.log.seek(0)
            for line in self.log.read().splitlines():
                if line.startswith("ERROR:"):
                    return line.removeprefix("ERROR:").strip()
        return "No picture from the phone. Is it unlocked and connected?"

    def stop(self):
        _stop(self.process)
        if self.log:
            self.log.close()
        self.process, self.log = None, None


def _stop(process):
    if process:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
