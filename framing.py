"""Camera-operator motion: where the crop should be, frame by frame."""

from dataclasses import dataclass

DEAD_ZONE = 0.05  # fraction of the crop the face may move before we follow
SETTLE = 0.012
PATIENCE = 1.2  # seconds slightly off-center before we correct it anyway
SMOOTH_TIME = 0.35  # seconds, roughly, to catch up
RECENTER_AFTER = 3.0  # seconds without a face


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

    def step(self, dt):
        self.pos, self.vel = smooth_damp(self.pos, self.vel, self.target, dt)


class Framer:
    def __init__(self, width, height, zoom=1.4):
        self.width, self.height, self.zoom = width, height, zoom
        self.x = Axis(width / 2, width / 2)
        self.y = Axis(height / 2, height / 2)
        self.lost_for = 0.0

    def update(self, face, dt):
        """face is (center_x, center_y) in source pixels, or None.

        Returns the crop as (left, top, width, height), floats, inside the frame.
        """
        crop_w, crop_h = self.width / self.zoom, self.height / self.zoom
        if face:
            self.lost_for = 0.0
            self.x.aim(face[0], crop_w, dt)
            # Keep the face a bit above the middle, as a person would frame it.
            self.y.aim(face[1] + 0.08 * crop_h, crop_h, dt)
        else:
            self.lost_for += dt
            if self.lost_for > RECENTER_AFTER:
                self.x.target, self.y.target = self.width / 2, self.height / 2
        # A target outside the reachable area would make the motion hit a wall.
        for axis, size, crop in (
            (self.x, self.width, crop_w),
            (self.y, self.height, crop_h),
        ):
            axis.target = min(max(axis.target, crop / 2), size - crop / 2)
            axis.step(dt)
            axis.pos = min(max(axis.pos, crop / 2), size - crop / 2)
        return self.x.pos - crop_w / 2, self.y.pos - crop_h / 2, crop_w, crop_h
