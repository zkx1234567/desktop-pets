"""Motion in pixels and seconds, independent of UI timers."""


def fall(y, velocity, floor, dt, gravity=1300.0, terminal=900.0):
    """Vertical motion with a small bounce and a guaranteed settle."""
    dt = max(0.0, min(dt, 0.05))
    if y >= floor and velocity == 0:
        return float(floor), 0.0, False
    velocity = min(terminal, velocity + gravity * dt)
    y += velocity * dt
    landed = y >= floor
    if landed:
        y = float(floor)
        velocity = -velocity * 0.22 if velocity > 160 * gravity / 1300.0 else 0.0
    return y, velocity, landed


def slide(x, velocity, lo, hi, dt, grounded, friction=900.0, bounce=0.45):
    """Horizontal momentum: walls bounce, the ground brakes, air barely drags."""
    dt = max(0.0, min(dt, 0.05))
    if velocity == 0:
        return min(hi, max(lo, x)), 0.0, False
    drag = friction * dt if grounded else abs(velocity) * 0.25 * dt
    velocity = max(0.0, velocity - drag) if velocity > 0 else min(0.0, velocity + drag)
    x += velocity * dt
    hit = False
    if x <= lo or x >= hi:
        x = min(hi, max(lo, x))
        velocity = -velocity * bounce
        hit = True
    if abs(velocity) < 8:
        velocity = 0.0
    return x, velocity, hit
