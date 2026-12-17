"""Camera-operator motion: where the crop should be, frame by frame."""

from dataclasses import dataclass

DEAD_ZONE = 0.05  # fraction of the crop the face may move before we follow
SETTLE = 0.012
PATIENCE = 1.2  # seconds slightly off-center before we correct it anyway
SMOOTH_TIME = 0.35  # seconds, roughly, to catch up
RECENTER_AFTER = 3.0  # seconds without a face
MAX_EXTRA_ZOOM = 0.45  # how far auto zoom may go beyond the chosen zoom
ZOOM_IN_TIME = 0.6
ZOOM_OUT_TIME = 1.4
ZOOM_MARGIN = 0.08  # ignore smaller zoom changes, so the picture does not breathe
HEADROOM = 0.08  # the face sits this far above the middle of the crop
COMIC_START = 0.85  # face this small, compared to where you started, counts as far
COMIC_STOP = 0.88  # and this big again ends it (the gap stops flickering)
COMIC_POWER = 2.2  # above 1, you end up bigger than normal the farther you go
COMIC_MAX_ZOOM = 4.0
COMIC_TIME = 0.18  # seconds: a punch in, not a glide
NORMAL_FACE = (0.13, 0.2)  # bounds for a desk-distance face, of the picture width


def smooth_damp(pos, vel, target, dt, smooth_time=SMOOTH_TIME):
    """Critically damped spring: eases in and out, no overshoot."""
    omega = 2.0 / smooth_time
    x = omega * dt
    decay = 1.0 / (1.0 + x + 0.48 * x * x + 0.235 * x**3)
    delta = pos - target
    temp = (vel + omega * delta) * dt
    return target + (delta + temp) * decay, (vel - omega * temp) * decay


@dataclass
class Axis:
    pos: float
    target: float
    vel: float = 0.0
    moving: bool = False
    off_for: float = 0.0

    def aim(self, wanted, span, dt):
        error = abs(wanted - self.target)
        if error < SETTLE * span:
            self.moving, self.off_for = False, 0.0
        else:
            self.off_for += dt
            if error > DEAD_ZONE * span or self.off_for > PATIENCE:
                self.moving = True
        if self.moving:
            self.target = wanted

    def step(self, dt, low, high):
        # The target itself is kept, so it is reached once zooming in makes room.
        goal = min(max(self.target, low), high)
        self.pos, self.vel = smooth_damp(self.pos, self.vel, goal, dt)
        self.pos = min(max(self.pos, low), high)


class Framer:
    def __init__(self, width, height, zoom=1.25, auto=True):
        self.width, self.height, self.zoom = width, height, zoom
        self.auto = auto
        self.rest_zoom = zoom
        self.current_zoom, self.zoom_target, self.zoom_vel = zoom, zoom, 0.0
        self.x = Axis(width / 2, width / 2)
        self.y = Axis(height / 2, height / 2)
        self.lost_for = 0.0
        self.comic = False
        self.comic_far = False
        self.normal_size = None  # face width when comic zoom was turned on

    def set_comic(self, comic):
        self.comic, self.comic_far, self.normal_size = comic, False, None

    def _comic_zoom(self, face):
        """The zoom for a face that moved away, or None while at a normal distance."""
        if not self.comic or not face or len(face) < 3:
            return None
        size = max(face[2], 1.0)
        if self.normal_size is None:
            # Turned on while already far away, the desk distance is assumed.
            low, high = (self.width * f for f in NORMAL_FACE)
            self.normal_size = min(max(size, low), high)
        ratio = size / self.normal_size
        self.comic_far = ratio < (COMIC_STOP if self.comic_far else COMIC_START)
        if not self.comic_far:
            return None
        return min(self.zoom * ratio**-COMIC_POWER, COMIC_MAX_ZOOM)

    def _update_zoom(self, face, dt):
        """Zoom in only as far as it takes to frame a face near the edges."""
        was_far = self.comic_far
        punch = self._comic_zoom(face)
        if punch:
            self.zoom_target = punch
        elif face:
            if was_far:
                self.zoom_target = self.zoom
            room = max(min(face[0], self.width - face[0]), 1.0)
            limit = self.zoom + (MAX_EXTRA_ZOOM if self.auto else 0.0)
            face_at = 0.5 - HEADROOM  # where the face should be, from the top
            above = max(face[1], 1.0)
            below = max(self.height - face[1], 1.0)
            needed = max(
                self.width / (2 * room),
                self.height * face_at / above,
                self.height * (1 - face_at) / below,
            )
            needed = min(max(needed, self.zoom), limit)
            if abs(needed - self.zoom_target) > ZOOM_MARGIN or needed == self.zoom:
                self.zoom_target = needed
        elif self.lost_for > RECENTER_AFTER:
            self.zoom_target = self.zoom
        smooth = ZOOM_IN_TIME if self.zoom_target > self.current_zoom else ZOOM_OUT_TIME
        if punch or was_far:
            smooth = COMIC_TIME
        self.current_zoom, self.zoom_vel = smooth_damp(
            self.current_zoom, self.zoom_vel, self.zoom_target, dt, smooth
        )
        self.current_zoom = max(self.current_zoom, 1.0)

    def update(self, face, dt):
        """face is (center_x, center_y) in source pixels, or None.

        Returns the crop as (left, top, width, height), floats, inside the frame.
        """
        self._update_zoom(face, dt)
        crop_w, crop_h = self.width / self.current_zoom, self.height / self.current_zoom
        if face:
            self.lost_for = 0.0
            self.x.aim(face[0], crop_w, dt)
            # Keep the face a bit above the middle, as a person would frame it.
            self.y.aim(face[1] + HEADROOM * crop_h, crop_h, dt)
        else:
            self.lost_for += dt
            if self.lost_for > RECENTER_AFTER:
                self.x.target, self.y.target = self.width / 2, self.height / 2
        self.x.step(dt, crop_w / 2, self.width - crop_w / 2)
        self.y.step(dt, crop_h / 2, self.height - crop_h / 2)
        return self._crop()

    def hold(self):
        """Stops all motion and returns the crop exactly where it is."""
        self.lost_for = 0.0
        self.zoom_target, self.zoom_vel = self.current_zoom, 0.0
        crop_w, crop_h = self.width / self.current_zoom, self.height / self.current_zoom
        for axis, size, crop in (
            (self.x, self.width, crop_w),
            (self.y, self.height, crop_h),
        ):
            # Zooming out while held may need the crop pushed back inside the picture.
            axis.pos = axis.target = min(max(axis.pos, crop / 2), size - crop / 2)
            axis.vel, axis.moving, axis.off_for = 0.0, False, 0.0
        return self._crop()

    def set_auto(self, auto):
        """Turning auto zoom off keeps the zoom you see; turning it on restores the resting one."""
        if auto == self.auto:
            return
        if auto:
            self.zoom = self.rest_zoom
        else:
            self.rest_zoom, self.zoom = self.zoom, self.current_zoom
            self.zoom_target, self.zoom_vel = self.current_zoom, 0.0
        self.auto = auto

    def change_zoom(self, delta, held=False):
        """Choosing a zoom by hand takes over from auto zoom."""
        self.set_auto(False)
        self.zoom = self.zoom_target = min(max(self.zoom + delta, 1.0), 3.0)
        if held:  # nothing else moves the zoom while held, so apply it now
            self.current_zoom = self.zoom

    def center(self, zoom, dt):
        """Eases to the middle of the picture at this zoom, ignoring any face."""
        self.zoom_target, self.lost_for = zoom, 0.0
        self.current_zoom, self.zoom_vel = smooth_damp(
            self.current_zoom, self.zoom_vel, zoom, dt, ZOOM_IN_TIME
        )
        self.current_zoom = max(self.current_zoom, 1.0)
        crop_w, crop_h = self.width / self.current_zoom, self.height / self.current_zoom
        self.x.target, self.y.target = self.width / 2, self.height / 2
        self.x.step(dt, crop_w / 2, self.width - crop_w / 2)
        self.y.step(dt, crop_h / 2, self.height - crop_h / 2)
        return self._crop()

    def _crop(self):
        crop_w, crop_h = self.width / self.current_zoom, self.height / self.current_zoom
        return self.x.pos - crop_w / 2, self.y.pos - crop_h / 2, crop_w, crop_h
