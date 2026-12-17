#!/bin/bash
# ./run.sh [--front] [follow.py options]
# Uses Phone Cam if it is already open, otherwise starts the phone camera in 1440p.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"

facing=back
if [[ ${1:-} == --front ]]; then
  facing=front
  shift
fi

if [[ ! -e /dev/video10 ]]; then
  sudo modprobe v4l2loopback video_nr=10 card_label="Phone Camera" exclusive_caps=1
fi
if [[ ! -e /dev/video11 ]]; then
  sudo v4l2loopback-ctl add -x 1 -n "Phone Camera Follow" /dev/video11
fi

log=
if ! pgrep -f '^scrcpy .*--v4l2-sink=/dev/video10' >/dev/null; then
  # An app still holding the camera keeps it at the old resolution, and no picture arrives.
  if holders=$(fuser /dev/video10 2>/dev/null); then
    echo "Another app still has Phone Camera open. Close it, or switch it to Phone Camera Follow:" >&2
    for pid in $holders; do ps -o pid=,comm= -p "$pid" >&2; done
    exit 1
  fi
  log=$(mktemp)
  scrcpy --video-source=camera --camera-facing="$facing" --camera-size=2560x1440 \
    --camera-fps=30 --video-bit-rate=24M --v4l2-sink=/dev/video10 --no-audio --no-window >"$log" 2>&1 &
  phone=$!
  trap 'kill "$phone" 2>/dev/null || true; rm -f "$log"' EXIT
  echo "Starting the phone camera ($facing, 2560x1440)..."
fi

if ! ./follow.py "$@"; then
  # Show what the phone side said, which is usually the real reason.
  if [[ -n $log ]]; then
    cat "$log" >&2
  fi
  exit 1
fi
