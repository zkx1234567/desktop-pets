import random
import tempfile
from datetime import datetime
from pathlib import Path

from PIL import Image

import settings
from actions import Actions
from anim import Spring, sample
from pet import Pet
from physics import fall, slide

# --- physics -----------------------------------------------------------------
for hz in (30, 60, 144):
    y, v = 50.0, 0.0
    bounced = False
    for _ in range(hz * 6):
        y, v, landed = fall(y, v, 800, 1 / hz)
        assert y <= 800
        bounced |= landed and v < 0
    assert y == 800 and v == 0 and bounced
    assert fall(y, v, 800, 1 / hz) == (800.0, 0.0, False)
    x, vx, hits = 500.0, 900.0, 0
    for _ in range(hz * 6):
        x, vx, hit = slide(x, vx, 0, 600, 1 / hz, True)
        assert 0 <= x <= 600
        hits += hit
    assert vx == 0 and hits == 1

# --- actions -----------------------------------------------------------------
a = Actions()
for name, duration in [('stretch', 3), ('celebrate', 2.8), ('look', 3.2), ('wave', 2.4), ('think', 3.6)]:
    a.begin(name, 0)
    assert a.current(duration / 2) == name
    assert a.current(duration) is None
a.begin('sleep', 0)
assert a.current(99999) == 'sleep'
a.cancel()
assert a.current(99999) is None

# --- animation helpers -------------------------------------------------------
spring = Spring(190, 11)
spring.kick(5)
peak = 0
for _ in range(600):
    peak = max(peak, abs(spring.step(1 / 60)))
assert 0.1 < peak < 0.4 and spring.value == 0 and spring.velocity == 0
assert sample(8, 7.9)[:2] == (7, 0) and sample(8, 99, loop=False) == (7, 7, 0.0)

# --- settings ----------------------------------------------------------------
with tempfile.TemporaryDirectory() as folder:
    file = Path(folder) / "settings.json"
    assert settings.load(file) == settings.DEFAULTS
    assert settings.save({**settings.DEFAULTS, "size": 9, "remind": 7, "chat": "yes", "affinity": 12}, file)
    loaded = settings.load(file)
    assert loaded["size"] == 2 and loaded["remind"] == 0 and loaded["chat"] is True and loaded["affinity"] == 12

# --- pet brain ---------------------------------------------------------------
atlas = Image.open(Path(__file__).with_name("spritesheet.png")).convert("RGBA")
AREA = (0, 0, 1600, 900)
CLOCK = datetime(2026, 11, 11, 15, 30)


def run(pet, start, seconds, hz=60, idle=0.0, clock=CLOCK, each=None):
    now = start
    for i in range(round(seconds * hz)):
        now = start + (i + 1) / hz
        if each:
            each(pet, now)
        pet.update(now, AREA, (800, 400), idle, clock)
        image = pet.render(now)
        assert image is None or image.size == pet.canvas_size
        lo, hi, floor = pet.bounds()
        assert lo <= pet.x <= hi and pet.y <= floor
    return now


pet = Pet(atlas, 1.0, {}, AREA, 0.0, rng=random.Random(1))
assert pet.airborne                                  # drops in from above
t = run(pet, 0.0, 2.0)
assert not pet.airborne and pet.actions.name == "wave" and pet.bubble   # lands, then greets
t = run(pet, t, 3.0)
assert pet.actions.name is None

pet.grab(pet.x + 40, pet.y + 40, t)                  # press without moving = click
assert pet.release(t + .05) is True and pet.cfg["affinity"] == 1
t = run(pet, t + .05, .3)
assert pet.airborne                                  # the click hop left the ground
t = run(pet, t, 4.0)

pet.do("sleep", t)                                   # sleep survives time, wakes on click
t = run(pet, t, 20.0)
assert pet.actions.name == "sleep"
pet.click(t)
assert pet.actions.name is None and pet.bubble
t = run(pet, t, 4.0)

pet.grab(pet.x + 40, pet.y + 40, t)                  # carry up, fling sideways
for i in range(1, 31):
    pet.drag(pet.x + 40 + 12, 200 + 40, t + i / 60)
    pet.update(t + i / 60, AREA, (800, 400), 0.0, CLOCK)
assert pet.dragged and pet.status(t) == "Codex 被拎起来啦"
assert pet.release(t + 31 / 60) is False and pet.vx > 300
t = run(pet, t + 31 / 60, 1.6)
assert pet.actions.name == "dizzy"                   # a long fall leaves it dizzy
t = run(pet, t, 6.0)
assert not pet.airborne and pet.vx == 0 and pet.actions.name is None

pet.start_focus(25, t)                               # focus timer
t = run(pet, t, 5.0)
assert pet.actions.name == "work" and not pet.walking and pet.status(t).startswith("专注中")
pet.focus_end = t + .5
t = run(pet, t, 1.0)
assert not pet.focusing and pet.cfg["focus_done"] == 1 and pet.notifications
t = run(pet, t, 6.0)

pet.cfg["follow"] = True                             # follow the pointer
start_gap = abs(800 - (pet.x + pet.W / 2))
t = run(pet, t, 6.0)
assert abs(800 - (pet.x + pet.W / 2)) < min(start_gap, 80)
pet.cfg["follow"] = False

pet.next_idle_action = pet.next_fidget = 1e9         # dozes off when you leave, wakes on return
t = run(pet, t, 12.0, idle=600)
assert pet.actions.name == "sleep" and pet.auto_sleep
t = run(pet, t, .2, idle=0.0)
assert pet.actions.name == "wave"

for size in (0, 2, 1):                               # resizing keeps the feet planted
    feet = pet.y + pet.feet
    pet.set_size(size)
    assert abs(pet.y + pet.feet - feet) < 1e-6
    t = run(pet, t, .5)

# --- the other pet ------------------------------------------------------------
pal = Pet(atlas, 1.0, {"x": 600}, AREA, 0.0, rng=random.Random(5))
t = run(pal, 0.0, 6.0)
feet = round(pal.y + pal.feet)
beacon = lambda p, now: p.buddy_state(1300, feet, 0, now)
pal.seek(t)                                          # nobody there yet
assert not pal.seeking
t = run(pal, t, 1.0, each=beacon)
assert pal.buddy and pal.link_state()[1] == feet
pal.seek(t)                                          # walks over, then starts a shared moment
t = run(pal, t, 12.0, each=beacon)
assert not pal.seeking and abs(1300 - (pal.x + pal.W / 2)) < 220
assert pal.outbox and pal.outbox[0][0] in (1, 2, 3, 4) and pal.next_meet > t
pal.outbox.clear()
t = run(pal, t, 12.0, each=beacon)
pal.buddy_event(5, 0, t)                             # buddy got petted -> jealous hop
assert pal.bubble.text == "我也要摸摸！"
t = run(pal, t, 8.0, each=beacon)
pal.buddy_event(12, 0, t)                            # buddy asks to play
assert pal.outbox
pal.outbox.clear()
for game in (20, 21, 30, 32, 35, 37, 38, 39, 24, 25):                        # every game can be requested by the buddy
    t = run(pal, t, 14.0, each=beacon)
    if pal.actions.name == "sleep":
        pal.wake(t)
        t = run(pal, t, 1.0, each=beacon)
    pal.x = 1300 - 200 - pal.W / 2
    pal.outbox.clear()
    pal.buddy_event(12, game, t)
    t = run(pal, t, 4.0, each=beacon)
    assert [kind for kind, _ in pal.outbox][:1] == [game], (game, pal.outbox)
    if game == 21:
        assert abs(1300 - (pal.x + pal.W / 2)) > 350    # ran away
        pal.buddy_event(22, 0, t)
        assert not pal.fleeing
    if game == 30:
        assert abs(1100 - (pal.x + pal.W / 2)) > 200     # ran the race
    if game == 32:
        assert pal.hidden and pal.ghost > .9 and pal.status(t).startswith("Codex 躲")
        pal.buddy_event(33, 0, t)
        assert not pal.hidden
    if game == 35:
        pal.buddy_event(36, 0, t)
    if game == 24:
        assert abs(1300 - (pal.x + pal.W / 2)) < pal.reach(24) + 8
    if game == 25:
        assert pal.actions.name == "sleep" and pal.nap_until
        pal.buddy_event(26, 0, t)                    # buddy woke up -> wake together
        assert pal.actions.name is None
t = run(pal, t, 12.0, each=beacon)
assert pal.cfg["bond"] >= 5
pal.outbox.clear()
pal.x, pal.y, pal.vx, pal.thrown = 900.0, pal.bounds()[2] - 5.0, 900.0, True   # thrown into the buddy
t = run(pal, t, 1.0, each=beacon)
assert (27, 0) in pal.outbox and pal.x + pal.W / 2 < 1300
t = run(pal, t, 12.0, each=beacon)
pal.outbox.clear()
pal.stroke(t + 9)
assert (5, 0) in pal.outbox
t = run(pal, t + 9, 3.0)                             # beacon stops -> buddy forgotten
assert pal.buddy is None

wander = Pet(atlas, 1.0, {}, AREA, 0.0, rng=random.Random(3))    # long unattended soak
moved = set()
run(wander, 0.0, 240.0, hz=30, each=lambda p, now: moved.add(round(p.x / 40)))
assert len(moved) > 3

smoke = Pet(atlas, 1.0, {}, AREA, 0.0, fast=True)
run(smoke, 0.0, 1.2)
assert smoke.transitions[:2] == ["walk", "rest"] and smoke.bubble is None

print('PASS: physics, actions, springs, settings, click/drag/throw, sleep, focus, follow, away, resize, soak')
