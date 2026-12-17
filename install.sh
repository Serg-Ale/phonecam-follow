#!/bin/bash
# ./install.sh [--no-system] [--no-keybinding]
# Installs Phone Camera Follow for this user. --no-system skips packages and /etc.
set -euo pipefail
dir=$(dirname "$(realpath "$0")")
system=true keybinding=true
for arg in "$@"; do
  case $arg in
    --no-system) system=false ;;
    --no-keybinding) keybinding=false ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

if $system; then
  sudo pacman -S --needed scrcpy android-tools v4l2loopback-dkms v4l2loopback-utils \
    v4l-utils ffmpeg uv libnotify psmisc
  # Creates both virtual cameras at boot, so opening the app never asks for a password.
  echo v4l2loopback | sudo tee /etc/modules-load.d/phonecam-follow.conf >/dev/null
  echo 'options v4l2loopback video_nr=10,11 card_label="Phone Camera,Phone Camera Follow" exclusive_caps=1,1' |
    sudo tee /etc/modprobe.d/phonecam-follow.conf >/dev/null
fi

apps=${XDG_DATA_HOME:-$HOME/.local/share}/applications
mkdir -p "$apps"
cat >"$apps/phonecam-follow.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Phone Camera Follow
Comment=Use your phone as a webcam that follows you
Exec="$dir/run.sh"
Icon=camera-web
Categories=AudioVideo;Video;
DESKTOP

units=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
mkdir -p "$units"
cat >"$units/phonecam-follow-watch.service" <<UNIT
[Unit]
Description=Offer the webcam when a phone is plugged in
PartOf=graphical-session.target
After=graphical-session.target

[Service]
ExecStart=/usr/bin/python3 "$dir/watch.py"
Restart=on-failure

[Install]
WantedBy=graphical-session.target
UNIT
systemctl --user daemon-reload
systemctl --user enable phonecam-follow-watch.service
systemctl --user restart phonecam-follow-watch.service

bindings=$HOME/.config/hypr/bindings.lua
if $keybinding && [[ -f $bindings ]] && ! grep -q 'phonecam-follow' "$bindings"; then
  # 72 is Super+Alt. Never take a shortcut that is already in use.
  if hyprctl binds -j | jq -e 'any(.[]; .modmask == 72 and (.key | ascii_upcase) == "C")' >/dev/null; then
    echo "Super+Alt+C is taken: add your own shortcut for $dir/run.sh"
  else
    cp "$bindings" "$bindings.bak.$(date +%s)"
    printf '\n-- phonecam-follow\no.bind("SUPER + ALT + C", "Phone Camera", [["%s/run.sh"]])\n' "$dir" >>"$bindings"
    hyprctl reload >/dev/null
    echo "Shortcut: Super+Alt+C"
  fi
fi

echo "Installed. Open Phone Camera Follow from the app launcher."
