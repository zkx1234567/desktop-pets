"""Timing helpers: easing, springs and frame sampling. Pure math, no UI."""
import math


def clamp(value, lo, hi):
    return lo if value < lo else hi if value > hi else value


def smooth(t):
    t = clamp(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def ease_out_back(t, overshoot=1.70158):
    t = clamp(t, 0.0, 1.0) - 1
    return 1 + t * t * ((overshoot + 1) * t + overshoot)


def approach(value, target, step):
    if value < target:
        return min(target, value + step)
    return max(target, value - step)


class Spring:
    """Damped spring used for squash/stretch and body tilt."""

    def __init__(self, stiffness, damping):
        self.stiffness, self.damping = stiffness, damping
        self.value = 0.0
        self.velocity = 0.0

    def kick(self, velocity):
        self.velocity += velocity

    def step(self, dt, target=0.0):
        # Sub-step so a slow timer tick cannot blow the integration up.
        steps = max(1, math.ceil(dt / 0.008))
        h = dt / steps
        for _ in range(steps):
            force = (target - self.value) * self.stiffness - self.velocity * self.damping
            self.velocity += force * h
            self.value += self.velocity * h
        if abs(self.value - target) < 1e-4 and abs(self.velocity) < 1e-3:
            self.value, self.velocity = target, 0.0
        return self.value


def sample(count, phase, loop=True, crisp=True):
    """Return (index_a, index_b, blend) for a clip of `count` frames at `phase`."""
    if count == 1:
        return 0, 0, 0.0
    index = math.floor(phase)
    fraction = phase - index
    if loop:
        a, b = index % count, (index + 1) % count
    else:
        a = int(clamp(index, 0, count - 1))
        b = min(count - 1, a + 1)
        if index >= count - 1:
            fraction = 0.0
    if crisp:
        # Hold each pose, then melt into the next: keeps silhouettes sharp.
        fraction = max(0.0, (fraction - 0.72) / 0.28)
    return a, b, smooth(fraction)
