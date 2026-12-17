"""Colors and corner radius of the current Omarchy theme, with a dark fallback."""

import json
import subprocess
import tomllib
from pathlib import Path

COLORS = Path.home() / ".local/state/omarchy/current/theme/colors.toml"
FALLBACK = {
    "background": "#0e0e10",
    "foreground": "#eeeef0",
    "accent": "#8fc38a",
    "muted": "#77777f",
    "surface": "#1c1c1e",
}


def load_colors(path=COLORS):
    try:
        theme = tomllib.loads(Path(path).read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return dict(FALLBACK)
    colors = {key: theme.get(key, value) for key, value in FALLBACK.items()}
    colors["surface"] = theme.get("lighter_background", colors["background"])
    return colors


def corner_radius():
    try:
        out = subprocess.run(
            ["hyprctl", "-j", "getoption", "decoration:rounding"],
            capture_output=True,
            text=True,
            timeout=1,
            check=True,
        ).stdout
        return int(json.loads(out)["int"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return 0
