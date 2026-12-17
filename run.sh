#!/bin/bash
# ./run.sh [--front] [follow.py options]
# Starts the phone camera in 1440p and opens the control window.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"

options=()
if [[ ${1:-} == --front ]]; then
  options=(--camera front)
  shift
fi

if [[ ! -e /dev/video10 ]]; then
  sudo modprobe v4l2loopback video_nr=10 card_label="Phone Camera" exclusive_caps=1
fi
if [[ ! -e /dev/video11 ]]; then
  sudo v4l2loopback-ctl add -x 1 -n "Phone Camera Follow" /dev/video11
fi

exec ./follow.py "${options[@]}" "$@"
