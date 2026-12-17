#!/bin/bash
# ./run.sh [--front] [follow.py options]
# Opens Phone Camera Follow.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"

options=()
if [[ ${1:-} == --front ]]; then
  options=(--camera front)
  shift
fi

# Root without a password prompt if possible, else the desktop's dialog:
# the app launcher has no terminal to type into.
as_root() { sudo -n "$@" 2>/dev/null || pkexec "$@"; }

if [[ ! -e /dev/video10 ]]; then
  as_root modprobe v4l2loopback video_nr=10 card_label="Phone Camera" exclusive_caps=1
fi
if [[ ! -e /dev/video11 ]]; then
  as_root v4l2loopback-ctl add -x 1 -n "Phone Camera Follow" /dev/video11
fi

exec ./follow.py "${options[@]}" "$@"
