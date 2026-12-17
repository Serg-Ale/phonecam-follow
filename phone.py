"""Runs scrcpy, which puts the phone camera on a virtual camera device."""

import subprocess
import tempfile


class PhoneError(Exception):
    pass


class Phone:
    def __init__(self, device="/dev/video10"):
        self.device = device
        self.process, self.log = None, None

    def start(self, facing):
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
                "--video-source=camera",
                f"--camera-facing={facing}",
                "--camera-size=2560x1440",
                "--camera-fps=30",
                "--video-bit-rate=24M",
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
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self.log:
            self.log.close()
        self.process, self.log = None, None
