# phonecam-follow

Your Android phone as a webcam on Linux, one that can follow your face.

Good webcams are expensive and the phone in your pocket has a better camera. This crops
its 1440p picture to 1080p, pans and zooms gently to keep you framed (or just stays still),
and shows up as a virtual camera called **Phone Camera Follow**. Everything runs on your
computer.

Built and tested on [Omarchy](https://omarchy.org) (Arch Linux, Hyprland).

## Install

You need an Android phone, version 12 or newer, with USB debugging turned on, and the
kernel headers package (`linux-headers` on stock Arch).

```bash
git clone https://github.com/Serg-Ale/phonecam-follow
cd phonecam-follow
./install.sh
```

It installs the packages, creates the two virtual cameras (`/dev/video10` and
`/dev/video11`), adds the app to your launcher, binds **Super+Alt+C** if it is free, and
starts a small service that offers to open the webcam when you plug the phone in.

`--no-system` skips the packages and `/etc`; `--no-keybinding` leaves Hyprland alone.

## Use

Press **Super+Alt+C**, or click the notification after plugging in the phone. The app waits
for the phone, wakes it and starts the camera. With a PIN or pattern, unlock the phone
yourself, or press `P` to see its screen on your computer and unlock it there.

Pick **Phone Camera Follow** as the camera in your app. Your choices are remembered.

| Control | Key | What it does |
|---|---|---|
| Follow me | `F` | keeps your face framed |
| Freeze here | `F` or Space | keeps the framing still |
| Normal | `N` | a plain centered camera; zoom 1.00 shows everything |
| Back / Front camera | `C` | switches the phone camera |
| Zoom − / + | `-` / `+` | picks a zoom by hand, turning Auto off |
| Auto | `A` | zooms in by itself near the edges; off keeps the current zoom |
| Close shot | `X` | glides closer; again goes back to your zoom |
| Wide shot | `W` | glides out to everything the camera sees; again goes back |
| Comic zoom | `Z` | a close-up on your face while it is on |
| 1080p / 1080p light / 720p, 30 / 24 / 15 fps | | output quality; light asks the phone for 1080p, not 1440p, for slower computers and hot phones |
| Grid | `G` | thirds, a center mark and a dot on your face, in the preview only |
| Phone screen | `P` | shows or hides the mirror |
| Notify on plug | | turns the notification on or off |
| | `q` | quits |

Close the apps using the camera before changing quality: they keep the old size.

## Uninstall

```bash
systemctl --user disable --now phonecam-follow-watch
rm ~/.config/systemd/user/phonecam-follow-watch.service
rm ~/.local/share/applications/phonecam-follow.desktop
rm -r ~/.config/phonecam-follow
sudo rm /etc/modules-load.d/phonecam-follow.conf /etc/modprobe.d/phonecam-follow.conf
```

Then remove the `phonecam-follow` lines from `~/.config/hypr/bindings.lua`.

## Limits

- It can only crop what the phone sees. Near the edges of the picture you will drift off center.
- Zoom above about 1.33x enlarges the picture slightly, so it gets a bit softer.
- With several faces, it follows the largest one.

## Tuning

The motion settings are constants at the top of `framing.py`. Tests:

```bash
uv run --with pytest pytest
```

## Credits

- Face detection: [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
  by Shiqi Yu, MIT license (`LICENSE.face_yunet`)
- Phone capture: [scrcpy](https://github.com/Genymobile/scrcpy)

## License

MIT, see `LICENSE`.
