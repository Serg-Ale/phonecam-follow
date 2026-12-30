"""Keeps the face inside the palco webcam window when it shows only part of the picture.

The square and vertical windows show the middle of the 16:9 picture. mpv can slide
the picture behind the window (video-pan-x), so the window follows the face instead.
"""

import json
import os
import socket
import time
from pathlib import Path

from framing import smooth_damp

RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
SOCKET = RUNTIME / "palco-cam.sock"
ASPECT = 16 / 9  # of the picture sent to the virtual camera
LOOK_EVERY = 0.2  # seconds between looks at the window's size and mirror
RETRY_EVERY = 1.0
SMOOTH = 0.4  # seconds, roughly, for the window to catch up with the face
HOLD = 0.015  # the window ignores smaller moves of the face
NARROW = 0.4  # a window showing less than this share of the width is a column
LOST_AFTER = 2.0  # seconds without a face before the window goes back to the middle


def pan_for(face_x, visible, mirrored=False):
    """video-pan-x that puts the face in the middle of the window, never past the edge.

    face_x: where the face is in the picture, 0 (left) to 1 (right).
    visible: the share of the picture's width the window shows, 0 to 1.
    """
    if visible >= 1:
        return 0.0
    pan = (face_x - 0.5) if mirrored else (0.5 - face_x)
    limit = (1 - visible) / 2
    return min(max(pan, -limit), limit)


class Pan:
    def __init__(self, path=SOCKET):
        self.path, self.sock = Path(path), None
        self.pan = self.sent = self.vel = self.target = 0.0
        self.visible, self.mirrored = 1.0, False
        self.next_try = self.next_look = self.seen = 0.0
        self.last = None
        self.buffer = b""
        self.reply_id = 0
        self.off = False

    @property
    def narrow(self):
        return self.sock is not None and self.visible < NARROW

    def _close(self):
        if self.sock:
            self.sock.close()
        self.sock, self.buffer = None, b""

    def _open(self, now):
        if self.sock or now < self.next_try:
            return self.sock is not None
        self.next_try = now + RETRY_EVERY
        try:
            sock = socket.socket(socket.AF_UNIX)
            sock.settimeout(0.05)
            sock.connect(str(self.path))
        except OSError:
            return False
        self.sock, self.next_look = sock, 0.0
        return True

    def _send(self, *command):
        self.reply_id += 1
        line = json.dumps({"command": list(command), "request_id": self.reply_id})
        try:
            self.sock.sendall(line.encode() + b"\n")
        except OSError:
            self._close()
            return None
        return self.reply_id

    def _ask(self, *command):
        """Sends a command and returns its answer's data, or None."""
        wanted = self._send(*command)
        deadline = time.monotonic() + 0.1
        while wanted and self.sock and time.monotonic() < deadline:
            try:
                self.buffer += self.sock.recv(65536)
            except (TimeoutError, BlockingIOError):
                continue
            except OSError:
                self._close()
                return None
            while b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                try:
                    reply = json.loads(line)
                except ValueError:
                    continue
                if reply.get("request_id") == wanted:
                    return reply.get("data")
        return None

    def _drain(self):
        """Throw away answers to moves, so they never pile up."""
        self.sock.setblocking(False)
        try:
            while self.sock.recv(65536):
                pass
        except (BlockingIOError, OSError):
            pass
        finally:
            if self.sock:
                self.sock.settimeout(0.05)
        self.buffer = b""

    def _look(self):
        width, height = (
            self._ask("get_property", "osd-width"),
            self._ask("get_property", "osd-height"),
        )
        filters = self._ask("get_property", "vf")
        if width and height:
            self.visible = min(width / height / ASPECT, 1.0)
        if isinstance(filters, list):
            self.mirrored = any("hflip" in str(f) for f in filters)

    def _cut(self, face_x):
        """The window changed shape: go straight there, as sliding would show black edges."""
        if face_x is not None:
            self.target = pan_for(float(face_x), self.visible, self.mirrored)
        limit = (1 - self.visible) / 2
        self.target = min(max(self.target, -limit), limit)
        self.pan, self.vel = self.target, 0.0

    def update(self, face_x, now=None):
        """face_x: the face in the picture sent out (0 to 1), or None if not seen."""
        now = time.monotonic() if now is None else now
        dt = 0.0 if self.last is None else min(now - self.last, 0.1)
        self.last = now
        if self.off or not self._open(now):
            return
        if now >= self.next_look:
            self.next_look = now + LOOK_EVERY
            before = self.visible, self.mirrored
            self._look()
            if not self.sock:
                return
            if (self.visible, self.mirrored) != before:
                self._cut(face_x)
        if face_x is not None:
            self.seen = now
            wanted = pan_for(float(face_x), self.visible, self.mirrored)
            if abs(wanted - self.target) > HOLD:
                self.target = wanted
        elif now - self.seen > LOST_AFTER:
            self.target = 0.0
        self.pan, self.vel = smooth_damp(self.pan, self.vel, self.target, dt, SMOOTH)
        if abs(self.pan - self.sent) > 0.0004:
            self._drain()
            if self.sock and self._send("set_property", "video-pan-x", self.pan):
                self.sent = self.pan

    def disable(self, error):
        """Something went wrong: stop moving the window, say why once."""
        print(f"Window follow off: {error!r}")
        self.off = True
        self._close()

    def reset(self):
        """Back to the middle, when the app closes."""
        if self.sock:
            self._send("set_property", "video-pan-x", 0.0)
        self._close()
