# phonecam-follow

A webcam that follows your face, using an Android phone as the camera. It crops a 1440p
phone picture to 1080p, pans and zooms gently to keep you framed, and shows up as a
virtual camera called **Phone Camera Follow**. Everything runs on your computer.

Built and tested on [Omarchy](https://omarchy.org) (Arch Linux, Hyprland) with
Monologue. Other Linux setups and apps are untested.

## Requirements

- An Android phone, version 12 or newer, with USB debugging turned on
- These packages:

```bash
sudo pacman -S --needed scrcpy android-tools v4l2loopback-dkms v4l2loopback-utils v4l-utils ffmpeg uv
```

`v4l2loopback-dkms` also needs the headers package for your kernel (`linux-headers` on stock Arch).

## Use

Connect the phone by USB, accept the debugging prompt on it, then:

```bash
./run.sh           # back camera
./run.sh --front   # front camera
```

Pick **Phone Camera Follow** as the camera in your app. The first run asks for `sudo`
to create the virtual cameras, `/dev/video10` and `/dev/video11`.

Everything is in the window, which follows your Omarchy theme. Its preview is mirrored.

| Control | Key | What it does |
|---|---|---|
| Follow me | `F` | keeps your face framed |
| Freeze here | `F` or Space | keeps the framing still |
| Whole picture | `W` | shows everything the phone sees |
| Back / Front camera | `C` | switches the phone camera |
| Zoom − / + | `-` / `+` | picks a zoom by hand, turning Auto off |
| Auto | `A` | zooms in by itself near the edges; off keeps the current zoom |
| | `q` | quits |

Options: `--zoom 1.25` sets the resting zoom, `--fixed-zoom` starts with automatic zoom off.

To open it from your app launcher, create `~/.local/share/applications/phonecam-follow.desktop`
with `Exec=` pointing to `run.sh`.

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
