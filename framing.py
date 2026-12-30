"""Camera-operator motion: where the crop should be, frame by frame."""

from dataclasses import dataclass

DEAD_ZONE = 0.12  # fraction of the crop the face may move before we follow
# Sideways, the face has to stay near the middle: the square and vertical webcams
# only show the middle of the picture, so a face off to one side is cut off.
WALKING = 0.02  # fraction of the crop per second: faster than this counts as moving
X_DEAD_ZONE = 0.05
X_PATIENCE = 1.0
X_SMOOTH_TIME = 0.5
SETTLE = 0.025
PATIENCE = 2.5  # seconds slightly off-center before we correct it anyway
SMOOTH_TIME = 0.8  # seconds, roughly, to catch up
RECENTER_AFTER = 3.0  # seconds without a face
MAX_EXTRA_ZOOM = 0.8  # how far auto zoom may go beyond the chosen zoom
ZOOM_IN_TIME = 1.2
ZOOM_OUT_TIME = 2.4
ZOOM_MARGIN = 0.2  # ignore smaller zoom changes, so the picture does not breathe
HEADROOM = 0.08  # the face sits this far above the middle of the crop
HAIR = 1.0  # from the middle of the face to the top of the hair, in face widths
HEAD_MARGIN = 0.06  # empty space kept above the hair, as a fraction of the crop
HEAD_SMOOTH = 0.1  # how fast the measured top of the hair is trusted (0 to 1)
CLOSE_SHOT = 1.4  # how much closer than the chosen zoom
NARROW_ZOOM = 1.0  # medium shot in a tall narrow window, which already crops the sides
COMIC_FACE = 0.34  # close-up: the face takes this much of the picture width
COMIC_MIN_ZOOM = 1.8  # still a visible close-up, even if you are already near
COMIC_MAX_ZOOM = 4.0
COMIC_HEADROOM = -0.04  # the face sits about in the middle
COMIC_DEAD_ZONE = 0.05  # a close-up needs the face closer to the middle
COMIC_TIME = 0.18  # seconds: a punch in, not a glide
COMIC_SIZE_SMOOTH = 0.03  # how fast the measured face width is trusted (0 to 1)
COMIC_HOLD = 0.08  # the close-up zoom ignores changes smaller than this, in proportion
COMIC_TRACK_TIME = 0.9  # seconds: how slowly it follows you coming closer or farther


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
    dead: float = DEAD_ZONE
    patience: float = PATIENCE
    smooth: float = SMOOTH_TIME

    def aim(self, wanted, span, dt):
        """The target drags behind the face: it stays put while the face is inside
        the dead zone and, once it leaves, moves just enough to keep it at the edge.
        That is continuous, so there are no jumps and no stop-and-go."""
        error = wanted - self.target
        limit = self.dead * span
        before = self.target
        if abs(error) > limit:
            self.target = wanted - limit * (1 if error > 0 else -1)
        if abs(self.target - before) > WALKING * span * dt:
            self.off_for = 0.0  # still travelling: not the time to center
        elif abs(error) > SETTLE * span:
            self.off_for += dt
            if self.off_for > self.patience:  # slightly off for long: center it anyway
                self.target, self.off_for = wanted, 0.0
        else:
            self.off_for = 0.0

    def step(self, dt, low, high):
        # The target itself is kept, so it is reached once zooming in makes room.
        goal = min(max(self.target, low), high)
        self.pos, self.vel = smooth_damp(self.pos, self.vel, goal, dt, self.smooth)
        self.pos = min(max(self.pos, low), high)


class Framer:
    def __init__(self, width, height, zoom=1.25, auto=True):
        self.width, self.height, self.zoom = width, height, zoom
        self.auto = auto
        self.rest_zoom = zoom
        self.current_zoom, self.zoom_target, self.zoom_vel = zoom, zoom, 0.0
        self.x = Axis(
            width / 2,
            width / 2,
            dead=X_DEAD_ZONE,
            patience=X_PATIENCE,
            smooth=X_SMOOTH_TIME,
        )
        self.y = Axis(height / 2, height / 2)
        self.lost_for = 0.0
        self.comic = False
        self.comic_back = False  # still snapping in or out of the close-up
        self.face_size = None  # smoothed face width, so the close-up does not wobble
        self.comic_target = None
        self.saved = None  # frozen frame (x, y, zoom) to return to after a close-up
        self.ease_time = COMIC_TIME  # how slowly to go to the saved frame
        self.shot, self.gliding = "medium", False
        self.narrow, self.narrow_zoom = False, NARROW_ZOOM
        self.head = None  # smoothed distance from the face to the top of the hair

    def shot_zoom(self, zoom):
        """What the chosen zoom becomes in the current shot."""
        if self.shot == "wide":
            return 1.0
        if self.narrow:
            zoom = self.narrow_zoom
        return min(zoom * CLOSE_SHOT, 3.0) if self.shot == "close" else zoom

    def set_shot(self, shot, frozen=False):
        """Glides to a wider or closer shot. Frozen, it zooms around where it is."""
        self.shot, self.gliding = shot, True
        self.zoom_target = self.shot_zoom(self.zoom)
        if frozen:
            self.saved = (self.x.pos, self.y.pos, self.zoom_target)
            self.ease_time = ZOOM_IN_TIME

    def set_narrow(self, narrow, face=None):
        """The picture now goes to a tall narrow window, or no longer does.

        It has its own zoom and starts in the medium shot. The window has just cut
        to its new place, so the picture cuts too instead of gliding."""
        self.narrow = narrow
        if narrow:
            self.shot = "medium"
        if self.comic:
            return
        self.current_zoom = self.zoom_target = self.shot_zoom(self.zoom)
        self.zoom_vel, self.gliding = 0.0, False
        if face:
            self.x.pos = self.x.target = face[0]
            self.y.pos = self.y.target = (
                face[1] + HEADROOM * self.height / self.current_zoom
            )
            self.x.vel = self.y.vel = 0.0

    def _measure_head(self, face):
        if len(face) > 2:
            size = face[2] * HAIR
            self.head = size if self.head is None else self.head
            self.head += HEAD_SMOOTH * (size - self.head)

    def set_comic(self, comic):
        self.comic, self.comic_back = comic, True
        self.x.dead = COMIC_DEAD_ZONE if comic else X_DEAD_ZONE
        self.y.dead = COMIC_DEAD_ZONE if comic else DEAD_ZONE
        self.face_size = self.comic_target = None

    def _comic_zoom(self, face):
        """The close-up zoom for this face, or None when comic zoom is off or no face."""
        if not self.comic or not face or len(face) < 3:
            return None
        size = max(face[2], 1.0)
        if self.face_size is None:
            self.face_size = size
        self.face_size += COMIC_SIZE_SMOOTH * (size - self.face_size)
        zoom = self.width * COMIC_FACE / self.face_size
        zoom = min(max(zoom, COMIC_MIN_ZOOM), COMIC_MAX_ZOOM)
        held = self.comic_target
        if held is None or abs(zoom - held) > COMIC_HOLD * held:
            self.comic_target = zoom
        return self.comic_target

    def _update_zoom(self, face, dt):
        """Zoom in only as far as it takes to frame a face near the edges."""
        punch = self._comic_zoom(face)
        if punch:
            self.zoom_target = punch
        elif face:
            room = max(min(face[0], self.width - face[0]), 1.0)
            resting = self.shot_zoom(self.zoom)
            limit = resting
            if self.auto and self.shot == "medium" and not self.narrow:
                limit += MAX_EXTRA_ZOOM
                if self.head:  # centering a near face is not worth cutting the hair
                    fits = self.height * (0.5 - HEADROOM - HEAD_MARGIN) / self.head
                    limit = max(resting, min(limit, fits))
            face_at = 0.5 - HEADROOM  # where the face should be, from the top
            above = max(face[1], 1.0)
            below = max(self.height - face[1], 1.0)
            needed = max(
                self.width / (2 * room),
                self.height * face_at / above,
                self.height * (1 - face_at) / below,
            )
            needed = min(max(needed, resting), limit)
            if abs(needed - self.zoom_target) > ZOOM_MARGIN or needed == resting:
                self.zoom_target = needed
        elif self.lost_for > RECENTER_AFTER:
            self.zoom_target = self.shot_zoom(self.zoom)
        smooth = ZOOM_IN_TIME if self.zoom_target > self.current_zoom else ZOOM_OUT_TIME
        if self.gliding:
            smooth = ZOOM_IN_TIME
        if punch:
            smooth = COMIC_TRACK_TIME
        if self.comic_back:
            smooth = COMIC_TIME
        self.current_zoom, self.zoom_vel = smooth_damp(
            self.current_zoom, self.zoom_vel, self.zoom_target, dt, smooth
        )
        self.current_zoom = max(self.current_zoom, 1.0)
        if abs(self.current_zoom - self.zoom_target) < 0.03:
            self.comic_back = self.gliding = False

    def update(self, face, dt):
        """face is (center_x, center_y) in source pixels, or None.

        Returns the crop as (left, top, width, height), floats, inside the frame.
        """
        if face:
            self._measure_head(face)
        self._update_zoom(face, dt)
        crop_w, crop_h = self.width / self.current_zoom, self.height / self.current_zoom
        if face:
            self.lost_for = 0.0
            self.x.aim(face[0], crop_w, dt)
            # Keep the face a bit above the middle, as a person would frame it.
            headroom = COMIC_HEADROOM if self.comic else HEADROOM
            self.y.aim(face[1] + headroom * crop_h, crop_h, dt)
            if self.head and not self.comic:
                hair = face[1] - self.head
                highest = hair + (0.5 - HEAD_MARGIN) * crop_h
                self.y.target = min(self.y.target, highest)
        else:
            self.lost_for += dt
            if self.lost_for > RECENTER_AFTER:
                self.x.target, self.y.target = self.width / 2, self.height / 2
        self.x.step(dt, crop_w / 2, self.width - crop_w / 2)
        self.y.step(dt, crop_h / 2, self.height - crop_h / 2)
        return self._crop()

    def keep_frame(self):
        """Remembers the frozen frame; call before a close-up starts, and as it ends."""
        if self.saved is None:
            zoom = self.shot_zoom(self.zoom) if self.comic else self.current_zoom
            self.saved = (self.x.pos, self.y.pos, zoom)
        self.ease_time = COMIC_TIME

    def ease_back(self, dt):
        """Eases to the remembered frozen frame, then holds it."""
        x, y, zoom = self.saved
        self.zoom_target = zoom
        self.current_zoom, self.zoom_vel = smooth_damp(
            self.current_zoom, self.zoom_vel, zoom, dt, self.ease_time
        )
        self.current_zoom = max(self.current_zoom, 1.0)
        crop_w, crop_h = self.width / self.current_zoom, self.height / self.current_zoom
        self.x.target, self.y.target = x, y
        self.x.step(dt, crop_w / 2, self.width - crop_w / 2)
        self.y.step(dt, crop_h / 2, self.height - crop_h / 2)
        done = abs(self.current_zoom - zoom) < 0.01 and abs(self.x.pos - x) < 2
        if done and abs(self.y.pos - y) < 2:
            self.saved = None
            return self.hold()
        return self._crop()

    def hold(self):
        """Stops all motion and returns the crop exactly where it is."""
        self.lost_for = 0.0
        self.comic_back = False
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
            self.rest_zoom = self.zoom
            if not self.narrow:
                self.zoom = self.zoom_target = self.current_zoom
                self.zoom_vel = 0.0
        self.auto = auto

    def change_zoom(self, delta, held=False):
        """Choosing a zoom by hand takes over from auto zoom."""
        self.shot = "medium"
        if self.narrow:
            zoom = self.narrow_zoom = min(max(self.narrow_zoom + delta, 1.0), 3.0)
        else:
            self.set_auto(False)
            zoom = self.zoom = min(max(self.zoom + delta, 1.0), 3.0)
        self.zoom_target = zoom
        if held:  # nothing else moves the zoom while held, so apply it now
            self.current_zoom = zoom

    def center(self, zoom, dt):
        """Eases to the middle of the picture at this zoom, ignoring any face."""
        self.zoom_target, self.lost_for = zoom, 0.0
        smooth = COMIC_TIME if self.comic_back else ZOOM_IN_TIME
        self.current_zoom, self.zoom_vel = smooth_damp(
            self.current_zoom, self.zoom_vel, zoom, dt, smooth
        )
        self.current_zoom = max(self.current_zoom, 1.0)
        if abs(self.current_zoom - zoom) < 0.03:
            self.comic_back = False
        crop_w, crop_h = self.width / self.current_zoom, self.height / self.current_zoom
        self.x.target, self.y.target = self.width / 2, self.height / 2
        self.x.step(dt, crop_w / 2, self.width - crop_w / 2)
        self.y.step(dt, crop_h / 2, self.height - crop_h / 2)
        return self._crop()

    def _crop(self):
        crop_w, crop_h = self.width / self.current_zoom, self.height / self.current_zoom
        return self.x.pos - crop_w / 2, self.y.pos - crop_h / 2, crop_w, crop_h
