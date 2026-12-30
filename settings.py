"""What the app remembers between runs."""

import json
import os
from pathlib import Path

PATH = (
    Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    / "phonecam-follow"
    / "settings.json"
)
DEFAULTS = {
    "camera": "back",
    "mode": "follow",
    "zoom": 1.25,  # resting zoom while following
    "normal_zoom": 1.0,
    "auto": True,
    "quality": "1080p",
    "fps": 30,
    "mirror": False,  # show the phone screen on the computer
    "notify": True,  # offer to open the webcam when the phone is plugged in
    "grid": False,  # thirds grid and a face dot on the preview, never in the video
}
CHOICES = {
    "camera": ("back", "front"),
    "mode": ("follow", "normal"),
    "quality": ("1080p", "1080p-light", "720p"),
    "fps": (15, 24, 30),
}


def _valid(key, value):
    if key in CHOICES:
        return value in CHOICES[key]
    default = DEFAULTS[key]
    if isinstance(default, bool):
        return isinstance(value, bool)
    return isinstance(value, int | float) and 1.0 <= value <= 3.0


def load(path=PATH):
    """A missing or damaged file, or a bad value, falls back to the default."""
    try:
        saved = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {
        key: saved[key] if key in saved and _valid(key, saved[key]) else default
        for key, default in DEFAULTS.items()
    }


def save(values, path=PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(values, indent=2) + "\n")
    partial.replace(path)
