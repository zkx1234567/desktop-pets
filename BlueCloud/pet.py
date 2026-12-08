"""Blue Cloud's brain and renderer. No Win32 here: time, screen area and input are passed in."""
import math
import random

from PIL import Image

import lines
from agent_lines import LINES
from actions import Actions, DURATIONS, LABELS
from anim import Spring, approach, clamp, sample, smooth
from effects import CONFETTI, Bubble, Particles, faded, shadow
from pet_agent import AgentMixin
from physics import fall, slide
from sprites import Sprites

SCALES = (0.75, 1.0, 1.4)
SIZE_NAMES = ("小", "中", "大")
AWAY_SECONDS = 300


class Pet(AgentMixin):
    def __init__(self, atlas, dpi=1.0, config=None, area=(0, 0, 1920, 1040), now=0.0,
                 fast=False, rng=None):
        self.atlas, self.D, self.fast = atlas, dpi, fast
        self.cfg = config if config is not None else {}
        for key, value in (("size", 1), ("paused", False), ("follow", False), ("chat", True),
                           ("topmost", True), ("hourly", True), ("remind", 0), ("affinity", 0),
                           ("focus_done", 0), ("x", None), ("social", True), ("bond", 0)):
            self.cfg.setdefault(key, value)
        self.rng = rng or random.Random()
        self.area = area
        self.actions = Actions()
        self.particles = Particles()
        self.bubble = None
        self.bubble_rect = None
        self.notifications = []
        self.transitions = []
        self.dirty = False
        self._sprite_cache = {}
        self.squash = Spring(190.0, 11.0)
        self.tilt = Spring(120.0, 10.0)
        self.last = self.start = now
        self.facing = -1
        self.speed = 0.0
        self.walk_phase = 0.0
        self.walking = self.running = False
        self.vx = self.vy = 0.0
        self.peak_fall = 0.0
        self.dragging = self.dragged = self.thrown = False
        self.drag_vx = self.drag_vy = 0.0
        self.drag_t = self.grab_t = now
        self.grab_offset = (0.0, 0.0)
        self.grab_origin = (0.0, 0.0)
        self.jump_at = None
        self.jump_v = 0.0
        self.next_hop = 0.0
        self.reaction_until = 0.0
        self.next_change = now + (.25 if fast else 2.5)
        self.next_idle_action = now + self.rng.uniform(25, 50)
        self.next_fidget = now + self.rng.uniform(9, 18)
        self.next_chat = now + self.rng.uniform(70, 150)
        self.next_blink = now + self.rng.uniform(1.5, 4)
        self.blink_until = 0.0
        self.next_z = 0.0
        self.next_fx = 0.0
        self.prev_act = None
        self.auto_sleep = False
        self.focus_end = None
        self.focus_minutes = 0
        self.active_seconds = 0.0
        self.last_hour = None
        self.hour = 12
        self.touch_cool = self.pet_cool = 0.0
        self.hover_since = self.hover_t = -10.0
        self.hover_x, self.hover_dir, self.hover_turns = 0.0, 0, 0
        self.entered = fast
        self.clip_name = None
        self.fade_from = None
        self.fade_t = self.fade_len = 0.0
        self.last_base = None
        self.last_key = None
        self.rendered_at = -1.0
        self.buddy = None           # the other desktop pet: {"x", "y", "flags", "seen"}
        self.outbox = []            # (kind, arg) events for the host to deliver to the buddy
        self.queue = []             # (time, callable) for scripted moments
        self.next_meet = now + 10
        self.react_cool = 0.0
        self.seeking = False
        self.seek_until = 0.0
        self.seek_kind = 0          # which game to start on arrival (0 = surprise)
        self.fleeing = False        # tag: running away from the buddy
        self.flee_until = 0.0
        self.nap_until = None       # shared nap: wake together
        self.bump_cool = 0.0
        self.racing = 0             # race: direction being run (0 = not racing)
        self.race_until = 0.0
        self.race_boost = 1.0
        self.hidden = False         # hide and seek: crouched and see-through
        self.hide_until = 0.0
        self.ghost = 0.0            # 0 solid .. 1 fully "hidden"
        self.buddy_since = now
        self.agent_init(now)
        self.x = self.y = 0.0
        self.set_size(self.cfg["size"], initial=True)
        lo, hi, floor = self.bounds()
        stored = self.cfg.get("x")
        self.x = float(clamp(stored, lo, hi)) if stored is not None else float(hi - 12 * self.D)
        self.y = float(floor if fast else max(area[1], floor - 260 * self.D))

    # ------------------------------------------------------------------ geometry
    def set_size(self, index, initial=False):
        index = int(clamp(index, 0, len(SCALES) - 1))
        feet_x = self.x + self.W / 2 if not initial else 0
        feet_y = self.y + self.feet if not initial else 0
        self.S = self.D * SCALES[index]
        if index not in self._sprite_cache:
            self._sprite_cache[index] = Sprites(self.atlas, self.S)
        self.sprites = self._sprite_cache[index]
        self.W, self.H, self.feet = self.sprites.w, self.sprites.h, self.sprites.feet
        self.pad_x, self.pad_top, self.pad_bottom = round(100 * self.D), round(100 * self.D), round(64 * self.D)
        self.canvas_size = (self.W + 2 * self.pad_x, self.pad_top + self.H + self.pad_bottom)
        self.fade_from = self.last_base = self.last_key = None
        if not initial:
            self.x, self.y = feet_x - self.W / 2, feet_y - self.feet
            if self.cfg["size"] != index:
                self.cfg["size"] = index
                self.dirty = True
            self.squash.kick(-2.5)

    def bounds(self):
        left, top, right, bottom = self.area
        lo = left + 4
        hi = max(lo, right - self.W - 4)
        floor = bottom - self.feet - round(4 * self.S)
        return lo, hi, floor

    def window_pos(self):
        return round(self.x) - self.pad_x, round(self.y) - self.pad_top

    def sprite_rect(self):
        """Sprite cell in window (canvas) coordinates."""
        return self.pad_x, self.pad_top, self.pad_x + self.W, self.pad_top + self.H

    def center(self):
        return self.x + self.W / 2, self.y + self.feet * .55

    @property
    def airborne(self):
        return self.y < self.bounds()[2] - .5 or self.vy != 0

    @property
    def focusing(self):
        return self.focus_end is not None

    # ------------------------------------------------------------------ speech & mood
    def say(self, text, now, important=False, life=None):
        if self.fast or self.hidden_full or not (important or self.cfg["chat"]):
            return
        self.bubble = Bubble(text, self.D, now, life or 2.4 + .13 * len(text))

    def dismiss_bubble(self, now):
        if self.bubble:
            self.bubble.dismiss(now)

    def love(self, amount, now):
        before = lines.level(self.cfg["affinity"])
        self.cfg["affinity"] += amount
        self.dirty = True
        after = lines.level(self.cfg["affinity"])
        if after != before:
            self.say(f"亲密度提升：{after}！", now, important=True)
            self.burst("star", 6, now)

    def hearts(self, count):
        cx, cy = self.center()
        for i in range(count):
            self.particles.emit("heart", cx + self.rng.uniform(-.3, .3) * self.W, self.y + self.H * .2,
                                vx=self.rng.uniform(-14, 14) * self.S, vy=-self.rng.uniform(34, 58) * self.S,
                                life=self.rng.uniform(1.0, 1.5), size=round(self.rng.uniform(12, 17) * self.S),
                                grow=.25, delay=i * .13, sway=18 * self.S)

    def burst(self, kind, count, now):
        cx, cy = self.center()
        for _ in range(count):
            angle = self.rng.uniform(-math.pi, 0)
            speed = self.rng.uniform(90, 210) * self.S
            if kind == "confetti":
                color, size, gravity = self.rng.choice(CONFETTI), round(self.rng.uniform(6, 10) * self.S), 420 * self.S
            else:
                color, size, gravity = None, round(self.rng.uniform(9, 15) * self.S), 160 * self.S
            self.particles.emit(kind, cx + self.rng.uniform(-.25, .25) * self.W, self.y + self.H * .3,
                                vx=math.cos(angle) * speed, vy=math.sin(angle) * speed - 60 * self.S,
                                life=self.rng.uniform(.8, 1.3), size=size, color=color, gravity=gravity)

    def dust(self, strength):
        cx = self.x + self.W / 2
        ground = self.y + self.feet
        for side in (-1, 1):
            for _ in range(2 + round(2 * strength)):
                self.particles.emit("dust", cx + side * self.rng.uniform(.15, .35) * self.W, ground - 3 * self.S,
                                    vx=side * self.rng.uniform(25, 80) * self.S * (.5 + strength),
                                    vy=-self.rng.uniform(8, 30) * self.S, life=self.rng.uniform(.35, .6),
                                    size=round(self.rng.uniform(8, 14) * self.S), grow=.9)

    # ------------------------------------------------------------------ friendship with the other pet
    def later(self, when, action):
        self.queue.append((when, action))

    def send(self, kind, arg=0):
        if self.cfg["social"] and not self.fast:
            self.outbox.append((kind, arg))

    def link_state(self):
        """(center x, feet y, flags) broadcast to the buddy. Flags: 1 asleep, 2 busy, 4 airborne, 8 agent busy."""
        act = self.actions.name
        busy = self.dragging or self.focusing or act == "dizzy" or not self.cfg["social"]
        flags = (1 if act == "sleep" else 0) | (2 if busy else 0) | (4 if self.airborne else 0) \
            | (8 if self.agent_busy else 0)
        return round(self.x + self.W / 2), round(self.y + self.feet), flags

    def buddy_state(self, x, y, flags, now):
        fresh = self.buddy is None
        self.buddy = {"x": x, "y": y, "flags": flags, "seen": now}
        if fresh:
            self.buddy_since = now
        if fresh and self.cfg["social"] and not self.fast:
            self.next_meet = max(self.next_meet, now + 8)
            if now - self.start > 4 and self.actions.name not in ("sleep", "work"):
                self.say(f"咦，{lines.BUDDY}也在！", now)

    def available(self):
        return (not self.dragging and not self.airborne and self.jump_at is None and not self.focusing
                and not self.hidden and not self.racing
                and self.actions.name in (None, "fidget", "look", "think", "wave", "pet"))

    def reach(self, kind):
        """How close (center to center) the two must stand for a game; a hug needs to touch."""
        return (50 if kind == 24 else 135) * self.D + self.W / 2

    def gap(self):
        return abs(self.buddy["x"] - (self.x + self.W / 2))

    def seek(self, now, kind=0):
        if not self.buddy:
            self.say(f"{lines.BUDDY}不在呢……", now, important=True)
            return
        self.wake(now)
        self.fleeing = False
        self.seeking, self.seek_until, self.seek_kind = True, now + 25, kind
        self.say(f"我去找{lines.BUDDY}玩！", now)

    def play(self, now, kind=0):
        """Start `kind` now, or walk closer first when the game needs it."""
        if kind == 24 and self.gap() > self.reach(24) + 6:
            self.seeking, self.seek_until, self.seek_kind = True, now + 14, 24
        else:
            self.meet(now, kind or None)

    def nap(self, now):
        if self.available():
            self.actions.begin("sleep", now)
            self.walking = False
            self.nap_until = now + 24
            self.next_z = now + .8

    def meet(self, now, kind=None):
        """Start a shared moment; the buddy plays its half when the event arrives."""
        buddy = self.buddy
        self.seeking = False
        self.next_meet = now + self.rng.uniform(100, 220)
        self.walking = False
        self.speed = 0.0
        self.facing = 1 if buddy["x"] > self.x + self.W / 2 else -1
        self.rest(now, 9)
        self.next_idle_action = max(self.next_idle_action, now + 14)
        self.next_fidget = max(self.next_fidget, now + 12)
        self.next_chat = max(self.next_chat, now + 25)
        self.actions.cancel()
        self.fleeing, self.hidden, self.racing = False, False, 0
        self.react_cool = now + 9
        if buddy["flags"] & 1:
            self.say(f"嘘……{lines.BUDDY}睡着了，不吵它", now)
            return
        kind = kind or self.rng.choices([1, 2, 3, 4, 20, 21, 25, 30, 32, 35, 37, 38, 39],
                                        [2, 5, 2, 2, 3, 3, 1, 3, 3, 3, 2, 2, 2])[0]
        toward = 1 if buddy["x"] > self.x + self.W / 2 else -1
        self.cfg["bond"] += 1
        self.dirty = True
        if kind == 1:
            self.send(1)
            self.do("wave", now)
            self.say(f"嗨，{lines.BUDDY}！", now)
        elif kind == 2:
            index = self.rng.randrange(len(lines.TALKS))
            self.send(2, index)
            self.say(lines.TALKS[index][0], now, life=2.6)
            self.later(now + 3.6, lambda t: self.say(lines.TALKS[index][2], t, life=2.6))
            self.later(now + 7.0, lambda t: self.hearts(1))
        elif kind == 3:
            self.send(3)
            self.say("来，击个掌！", now, life=2.0)
            self.later(now + .6, lambda t: (self.hop(t, 380), self.burst("star", 7, t)))
            self.later(now + 1.5, lambda t: self.say("耶！", t, life=1.6))
        elif kind == 20:                                  # rock, paper, scissors
            mine, yours = self.rng.randrange(3), self.rng.randrange(3)
            outcome = (yours - mine) % 3                  # 0 tie, 1 I win, 2 I lose
            self.send(20, mine | yours << 2)
            self.say("石头、剪刀、布！", now, life=1.5)
            self.later(now + .5, lambda t: self.hop(t, 200))
            self.later(now + 1.6, lambda t: (self.say(lines.HANDS[mine] + "！", t, life=1.3), self.squash.kick(2.4)))
            if outcome == 1:
                self.later(now + 3.1, lambda t: (self.do("celebrate", t), self.say("我赢啦！", t)))
            elif outcome == 2:
                self.later(now + 3.1, lambda t: (self.squash.kick(3.0), self.say("呜…再来一次！", t)))
            else:
                self.later(now + 3.1, lambda t: self.say("平手！下次再比", t))
        elif kind == 21:                                  # tag: run, get chased
            self.send(21)
            self.say("来追我呀！", now, life=2.0)
            self.rest(now, 12)
            self.later(now + .8, self.flee)
        elif kind == 24:                                  # hug
            self.send(24)
            self.do("pet", now)
            self.say("贴贴～", now)
            self.hearts(4)
        elif kind == 25:                                  # nap together
            self.send(25)
            self.say("一起睡一会儿吧…", now, life=2.2)
            self.later(now + 1.5, self.nap)
        elif kind == 30:                                  # race to the roomier screen edge
            lo, hi, _ = self.bounds()
            side = 1 if hi - self.x > self.x - lo else -1
            win = self.rng.random() < .5
            self.send(30, int(win) | (2 if side > 0 else 0))
            self.say("比赛跑步！预备——", now, life=1.3)
            self.rest(now, 9)

            def go(t):
                if self.available():
                    self.say("跑！", t, life=1.0)
                    self.racing, self.race_until, self.race_boost = side, t + 3.5, 1.3 if win else .9
            self.later(now + 1.2, go)
            if win:
                self.later(now + 5.4, lambda t: self.available() and (self.do("celebrate", t), self.say("我赢啦！", t)))
            else:
                self.later(now + 5.4, lambda t: self.say("呼…你好快！", t))
        elif kind == 32:                                  # hide and seek
            self.send(32)
            self.say("我藏好啦，来找我！", now, life=2.2)
            self.rest(now, 18)

            def hide(t):
                if self.available():
                    self.hidden, self.hide_until = True, t + 15
            self.later(now + .8, hide)
        elif kind == 35:                                  # a present
            self.send(35)
            self.say("送你一颗星星！", now)
            self.hop(now, 240)
            self.particles.emit("star", self.x + self.W / 2 + toward * self.W * .3, self.y + self.H * .35,
                                vx=toward * 230 * self.S, vy=-70 * self.S, gravity=170 * self.S, life=1.0,
                                size=round(20 * self.S))
        elif kind == 37:                                  # sing together
            self.send(37)
            self.do("wave", now)
            self.say("啦啦啦～", now)
            for beat in range(7):
                self.later(now + .3 + beat * .4, self.note)
        elif kind == 38:                                  # boo!
            self.send(38)
            self.say("哇！！", now, life=1.2)
            self.hop(now, 430)
            self.squash.kick(-2.0)
            self.later(now + 1.7, lambda t: self.say("嘿嘿，吓到了吧", t))
        elif kind == 39:                                  # copy me: wave, jump, look around
            self.send(39)
            self.say("跟我做！", now, life=1.6)
            self.rest(now, 10)
            self.later(now + .9, lambda t: self.available() and self.do("wave", t))
            self.later(now + 3.0, lambda t: (self.actions.cancel(), self.hop(t, 380)))
            self.later(now + 4.2, lambda t: self.available() and self.do("look", t))
            self.later(now + 7.6, lambda t: self.say("学得真像！", t))
        else:
            self.send(4)
            self.do("celebrate", now)
            self.say("一起跳舞吧！", now)
        self.love(1, now)

    def note(self, now):
        self.particles.emit("note", self.x + self.W * self.rng.uniform(.25, .75), self.y + self.H * .2,
                            vx=self.rng.uniform(-16, 16) * self.S, vy=-self.rng.uniform(30, 46) * self.S,
                            life=1.3, size=round(self.rng.uniform(14, 19) * self.S), sway=14 * self.S)

    def flee(self, now):
        if self.buddy and self.available():
            self.fleeing, self.flee_until = True, now + 3.5

    def buddy_event(self, kind, arg, now):
        """Something happened to the buddy (or it asks to play)."""
        if not self.cfg["social"] or self.fast:
            return
        if kind == 12:                                    # "play with me" (arg = game, 0 = any)
            if self.buddy and self.available():
                self.play(now, arg)
            return
        if kind in (22, 23):                              # tag ended: caught / buddy gave up
            self.fleeing = False
            self.rest(now, 4)
            if kind == 22:
                self.say("哈哈，被抓到了！", now)
                self.hop(now, 300)
                self.hearts(2)
            elif self.available():
                self.do("wave", now)
                self.say("嘿嘿，我跑得快吧！", now)
            return
        if kind in (33, 34):                              # hide and seek ended: found / buddy gave up
            if self.hidden:
                self.hidden = False
                self.rest(now, 4)
                self.squash.kick(-3.0)
                self.hop(now, 300)
                self.say("被发现了！" if kind == 33 else "嘿嘿，我藏得好吧～", now)
            return
        if kind == 36:                                    # a present back
            self.later(now + .5, lambda t: (self.hearts(3), self.say("好开心！", t),
                                            self.available() and self.do("pet", t)))
            return
        if kind in (50, 51):                              # Clawd's own AI finished / hit an error
            if self.agent_busy or self.actions.name == "sleep" or now < self.react_cool or not self.available():
                return
            self.react_cool = now + 8
            if kind == 50:
                self.do("wave", now)
                self.say(f"{lines.BUDDY}那边做完啦，辛苦～", now)
            else:
                self.do("look", now)
                self.say(f"{lines.BUDDY}别急，慢慢来", now)
            return
        if kind == 26:                                    # buddy woke from the shared nap
            if self.actions.name == "sleep" and self.nap_until is not None:
                self.nap_until = None
                self.wake(now, "唔…一起醒啦")
            return
        if now < self.react_cool or not self.available():
            return
        self.react_cool = now + 6
        name = lines.BUDDY
        if kind == 5:
            self.say("我也要摸摸！", now)
            self.hop(now, 260)
        elif kind == 6:
            if self.hour >= 23 or self.hour < 6:
                self.say("那我也睡啦…晚安", now)
                self.later(now + 1.6, lambda t: self.available() and self.do("sleep", t))
            else:
                self.say(f"嘘……{name}睡着了", now)
        elif kind == 41:
            self.do("celebrate", now)
            self.say("我也来跳！", now)
        elif kind == 7:
            self.do("look", now)
            self.say(f"{name}，你没事吧？", now)
        elif kind == 8:
            self.say("嘘，要开始专注了", now)
        elif kind == 9:
            self.do("celebrate", now)
            self.say(f"{name}辛苦啦！", now)
        elif kind == 10:
            self.do("look", now)
            self.say(f"哇，{name}飞起来了！", now)

    # ------------------------------------------------------------------ commands
    def rest(self, now, seconds):
        self.walking = False
        self.next_change = max(self.next_change, now + seconds)

    def hop(self, now, strength=360.0):
        if self.jump_at is None and not self.airborne and not self.dragging:
            self.jump_at = now + .11
            self.jump_v = strength * self.D

    def do(self, name, now):
        if name == "sleep" and self.actions.name == "sleep":
            return
        self.auto_sleep = False
        self.actions.begin(name, now)
        self.walking = False
        duration = DURATIONS[name]
        self.next_change = now + (duration if duration != float("inf") else 3) + 3
        self.next_idle_action = now + self.rng.uniform(25, 50)
        self.next_fidget = now + self.rng.uniform(9, 18)
        if name == "celebrate":
            self.next_hop = now
        elif name == "sleep":
            self.say(self.rng.choice(lines.SLEEP), now)
            self.next_z = now + .8
            self.send(6)
        elif name == "think":
            self.next_fx = now + .5

    def greet(self, now, text=None):
        self.do("wave", now)
        if text:
            self.say(text, now)

    def wake(self, now, text=None):
        was_asleep = self.actions.name == "sleep"
        self.actions.cancel()
        self.auto_sleep = False
        self.next_change = now + 3
        if was_asleep and self.nap_until is not None:
            self.nap_until = None
            self.send(26)
        if was_asleep:
            self.squash.kick(-2.6)
            self.say(text or self.rng.choice(lines.WAKE), now)

    def toggle_pause(self, now):
        self.cfg["paused"] = not self.cfg["paused"]
        self.dirty = True
        self.rest(now, 2)
        self.say(lines.PAUSED if self.cfg["paused"] else lines.RESUMED, now)

    def toggle(self, key, now):
        self.cfg[key] = not self.cfg[key]
        self.dirty = True
        if key == "follow":
            self.say(lines.FOLLOW_ON if self.cfg[key] else lines.FOLLOW_OFF, now)
            self.rest(now, 1)
        elif key == "chat" and self.cfg[key]:
            self.say("好耶，可以说话啦", now)
        elif key == "chat":
            self.bubble = None
        elif key == "hourly":
            self.say("整点我会提醒你" if self.cfg[key] else "整点报时已关闭", now)

    def set_remind(self, minutes, now):
        self.cfg["remind"] = minutes
        self.active_seconds = 0.0
        self.dirty = True
        self.say(f"每 {minutes} 分钟提醒你休息" if minutes else "休息提醒已关闭", now, important=True)

    def home(self, now):
        lo, hi, floor = self.bounds()
        self.x, self.y = float(hi - 12 * self.D), float(floor)
        self.vx = self.vy = self.speed = 0.0
        self.jump_at = None
        self.rest(now, 4)
        self.squash.kick(2.2)
        self.dust(.4)

    def start_focus(self, minutes, now):
        self.focus_end = now + minutes * 60
        self.focus_minutes = minutes
        self.auto_sleep = False
        self.actions.begin("work", now)
        self.walking = False
        self.say(lines.FOCUS_START.format(m=minutes), now, important=True)
        self.send(8)

    def stop_focus(self, now):
        if self.focusing:
            self.focus_end = None
            if self.actions.name == "work":
                self.actions.cancel()
            self.rest(now, 3)
            self.say(lines.FOCUS_STOP, now, important=True)

    def focus_left(self, now):
        return max(0, math.ceil(self.focus_end - now)) if self.focusing else 0

    # ------------------------------------------------------------------ pointer input
    def click(self, now):
        act = self.actions.name
        if self.hidden:
            self.hidden = False
            self.send(34)
        if act == "sleep":
            self.wake(now)
        elif act == "dizzy":
            return
        elif self.focusing:
            left = self.focus_left(now)
            self.say(lines.FOCUS_BUSY.format(m=left // 60, s=left % 60), now, important=True)
            self.squash.kick(2.0)
            return
        else:
            self.greet(now, self.rng.choice(lines.CLICK))
        self.reaction_until = now + 1.5
        self.hop(now, 290)
        self.hearts(1)
        if now >= self.touch_cool:
            self.touch_cool = now + 2
            self.love(1, now)

    def grab(self, px, py, now):
        self.dragging, self.dragged = True, False
        self.racing, self.fleeing = 0, False
        self.grab_offset = (px - self.x, py - self.y)
        self.grab_origin = (px, py)
        self.grab_t = self.drag_t = now
        self.drag_vx = self.drag_vy = 0.0
        self.vx = self.vy = self.speed = 0.0
        self.jump_at = None
        self.walking = False

    def drag(self, px, py, now):
        if not self.dragging:
            return
        if not self.dragged and abs(px - self.grab_origin[0]) + abs(py - self.grab_origin[1]) > 4 * self.D:
            self.dragged = True
            if self.actions.name == "sleep":
                self.wake(now, "唔…谁在抱我？")
            elif self.actions.name != "work":
                self.actions.cancel()
                if self.rng.random() < .5:
                    self.say(self.rng.choice(lines.PICKED), now)
            self.send(10)
            self.particles.emit("bang", self.x + self.W * .86, self.y + self.H * .12, vy=-26 * self.S,
                                life=.7, size=round(20 * self.S))
        if self.dragged:
            new_x, new_y = px - self.grab_offset[0], py - self.grab_offset[1]
            dt = max(.004, now - self.drag_t)
            self.drag_vx += ((new_x - self.x) / dt - self.drag_vx) * .4
            self.drag_vy += ((new_y - self.y) / dt - self.drag_vy) * .4
            self.x, self.y = new_x, new_y
            self.drag_t = now

    def release(self, now):
        """End a press. Returns True when it was a click rather than a drag."""
        if not self.dragging:
            return False
        self.dragging = False
        self.next_change = now + self.rng.uniform(4, 8)
        if not self.dragged:
            self.click(now)
            return True
        limit = 1700 * self.D
        if now - self.drag_t < .09:
            self.vx, self.vy = clamp(self.drag_vx, -limit, limit), clamp(self.drag_vy, -limit, limit)
        self.thrown = True
        self.peak_fall = 0.0
        self.dragged = False
        return False

    def hover(self, px, now):
        """Rubbing the pointer back and forth over the pet counts as petting."""
        if now - self.hover_t > .45 or now - self.hover_since > 2.5:
            self.hover_since, self.hover_turns, self.hover_dir, self.hover_x = now, 0, 0, px
        self.hover_t = now
        delta = px - self.hover_x
        if abs(delta) >= 5 * self.D:
            direction = 1 if delta > 0 else -1
            if direction != self.hover_dir:
                self.hover_turns += 1
                self.hover_dir = direction
            self.hover_x = px
        if self.hover_turns >= 4 and now >= self.pet_cool:
            self.hover_turns = 0
            self.pet_cool = now + 3
            self.stroke(now)

    def stroke(self, now):
        if self.dragging or self.airborne or self.actions.name == "dizzy":
            return
        self.hearts(3)
        self.love(2, now)
        if self.actions.name in ("sleep", "work"):
            self.squash.kick(1.2)
            return
        self.do("pet", now)
        self.say(self.rng.choice(lines.PET), now)
        self.send(5)

    # ------------------------------------------------------------------ simulation
    def update(self, now, area=None, cursor=None, user_idle=None, clock=None):
        dt = clamp(now - self.last, 0.0, .05)
        self.last = now
        if area:
            self.area = area
        if clock:
            self.hour = clock.hour
        lo, hi, floor = self.bounds()
        if self.buddy and now - self.buddy["seen"] > 1.5:
            self.buddy, self.seeking, self.fleeing = None, False, False
            if now - self.buddy_since > 10 and self.cfg["social"] and self.available() and not self.fast:
                self.say(f"{lines.BUDDY}回家了吗？", now)
        if self.hidden and now >= self.hide_until:
            self.hidden = False
            self.squash.kick(-2.5)
            self.say("我在这儿呢～", now)
        self.ghost = approach(self.ghost, 1.0 if self.hidden else 0.0, dt * 3.5)
        if self.nap_until is not None and now >= self.nap_until:
            if self.actions.name == "sleep":
                self.wake(now, "睡得真香～")
            self.nap_until = None
        if self.seeking and now > self.seek_until:
            self.seeking = False
        if self.queue:
            due = [item for item in self.queue if item[0] <= now]
            self.queue = [item for item in self.queue if item[0] > now]
            for _, action in due:
                action(now)
        running = self.actions.name
        act = self.actions.current(now)
        if running and act is None:
            self.finished(running, now)

        # launch a prepared hop
        if self.jump_at is not None and now >= self.jump_at:
            self.jump_at = None
            if not self.dragging and not self.airborne:
                self.vy = -self.jump_v
                self.squash.kick(-3.2)
                self.thrown = False
                self.peak_fall = 0.0

        # gravity, momentum, landing
        if self.dragging:
            if now - self.drag_t > .05:
                self.drag_vx *= .8
                self.drag_vy *= .8
        else:
            grounded_before = not self.airborne
            self.peak_fall = max(self.peak_fall, self.vy)
            self.y, self.vy, landed = fall(self.y, self.vy, floor, dt, 1300 * self.D, 1150 * self.D)
            if self.vx:
                self.x, self.vx, hit = slide(self.x, self.vx, lo, hi, dt, grounded_before)
                if hit:
                    self.squash.kick(1.6)
                    self.facing = 1 if self.x <= lo else -1
                buddy = self.buddy
                if buddy and self.cfg["social"] and abs(self.vx) > 250 * self.D \
                        and now >= self.bump_cool:
                    offset = buddy["x"] - (self.x + self.W / 2)
                    if abs(offset) < self.W / 2 + 45 * self.D and offset * self.vx > 0 \
                            and abs(self.y + self.feet - buddy["y"]) < 150 * self.D:
                        self.vx = -self.vx * .5                  # thrown into the buddy: bounce off
                        self.bump_cool = now + 3
                        self.squash.kick(2.5)
                        self.burst("star", 5, now)
                        self.send(27)
                        self.say("啊，对不起！", now)
            if landed:
                self.land(now)
        airborne = self.airborne
        grounded = not airborne and not self.dragging

        # focus timer keeps the pet at its desk
        if self.focusing:
            if now >= self.focus_end:
                self.focus_end = None
                self.actions.cancel()
                self.cfg["focus_done"] += 1
                self.love(5, now)
                self.do("celebrate", now)
                self.say(lines.FOCUS_DONE, now, important=True, life=7)
                self.send(9)
                self.notifications.append(("专注完成", f"已完成 {self.focus_minutes} 分钟专注，休息 5 分钟吧。"))
            elif act is None and grounded and self.jump_at is None:
                self.actions.begin("work", now)
        act = self.actions.name

        if not self.fast:
            self.agent_tick(now, dt, grounded)
            self.ambient(now, dt, self.actions.name, grounded, user_idle, clock)
            act = self.actions.name

        # celebrate: a string of hops with confetti
        if act == "celebrate" and grounded and self.jump_at is None and now >= self.next_hop \
                and self.actions.elapsed(now) < 2.1:
            self.hop(now, 330)
            self.burst("confetti", 9, now)
            self.next_hop = now + .72
        if act == "sleep" and now >= self.next_z and grounded:
            self.next_z = now + 1.25
            self.particles.emit("z", self.x + self.W * .78, self.y + self.H * .2, vx=13 * self.S, vy=-24 * self.S,
                                life=2.2, size=round(11 * self.S), grow=.9, sway=10 * self.S)
        if act in ("dizzy", "think") and now >= self.next_fx:
            self.next_fx = now + (.28 if act == "dizzy" else .9)
            if act == "dizzy":
                angle = self.actions.elapsed(now) * 7
                self.particles.emit("star", self.x + self.W / 2 + math.cos(angle) * self.W * .3,
                                    self.y + self.H * .16 + math.sin(angle) * 5 * self.S,
                                    vy=-10 * self.S, life=.7, size=round(12 * self.S))
            else:
                self.particles.emit("dot", self.x + self.W * .8, self.y + self.H * .18, vx=8 * self.S,
                                    vy=-22 * self.S, life=1.1, size=round(7 * self.S), color=(255, 255, 255), grow=.8)

        # wandering
        busy = self.dragging or airborne or act is not None or self.jump_at is not None or self.vx != 0 \
            or self.hidden
        paused = self.cfg["paused"]
        if busy:
            self.walking = False
        elif self.racing:
            at_edge = self.x <= lo + 2 if self.racing < 0 else self.x >= hi - 2
            if now >= self.race_until or at_edge:
                self.racing = 0
                self.rest(now, 5)
            else:
                self.facing = self.racing
                self.walking = self.running = True
        elif self.fleeing and self.buddy:
            away = -1 if self.buddy["x"] > self.x + self.W / 2 else 1
            cornered = self.x <= lo + 2 if away < 0 else self.x >= hi - 2
            if now >= self.flee_until or cornered:
                self.fleeing = False
                self.rest(now, 6)
            else:
                self.facing = away
                self.walking = self.running = True
        elif self.seeking and self.buddy:
            gap = self.buddy["x"] - (self.x + self.W / 2)
            if abs(gap) > self.reach(self.seek_kind) - 10 * self.D:
                self.facing = 1 if gap > 0 else -1
                self.walking, self.running = True, abs(gap) > 420 * self.D
            else:
                self.walking = False
        elif paused:
            self.walking = False
        elif self.cfg["follow"] and cursor is not None:
            gap = cursor[0] - (self.x + self.W / 2)
            near, far = 30 * self.S, 70 * self.S
            if abs(gap) > (near if self.walking else far):
                heading = 1 if gap > 0 else -1
                if heading != self.facing:
                    self.facing = heading
                    self.squash.kick(1.0)
                self.walking = True
                self.running = abs(gap) > 360 * self.D
            else:
                self.walking = False
        elif now >= self.next_change and now >= self.reaction_until:
            self.walking = not self.walking
            self.running = False
            if self.fast:
                self.transitions.append("walk" if self.walking else "rest")
                self.next_change = now + (.5 if self.walking else 4)
            elif self.walking:
                room = (self.x - lo) if self.facing < 0 else (hi - self.x)
                if room < 120 * self.D or self.rng.random() < .3:
                    self.facing = -self.facing
                self.next_change = now + self.rng.uniform(1.6, 3.8)
            else:
                self.next_change = now + self.rng.uniform(4, 10)
        top_speed = (150 if self.running else 72) * self.S * (self.race_boost if self.racing else 1.0)
        target = self.facing * top_speed if self.walking else 0.0
        if busy:
            self.speed = 0.0
        else:
            self.speed = approach(self.speed, target, (340 if self.walking else 460) * self.S * dt)
        if self.speed:
            self.x += self.speed * dt
            self.walk_phase += abs(self.speed) * dt / (7.2 * self.S)
            if self.x <= lo or self.x >= hi:
                self.x = clamp(self.x, lo, hi)
                self.facing = 1 if self.x <= lo else -1
                self.walking = False
                self.speed = 0.0
                self.squash.kick(1.2)
                self.next_change = now + (.3 if self.fast else self.rng.uniform(3, 6))
        self.x = clamp(self.x, lo, hi)
        self.y = clamp(self.y, self.area[1], floor)

        # secondary motion
        squash_target, tilt_target = 0.0, 0.0
        elapsed = self.actions.elapsed(now)
        if self.dragging and self.dragged:
            tilt_target = clamp(-self.drag_vx * .022 / self.D, -30, 30)
            squash_target = -.05
        elif airborne:
            squash_target = -.13 * clamp(abs(self.vy) / (1150 * self.D), 0, 1)
            tilt_target = clamp(-self.vx * .014 / self.D, -22, 22)
        elif self.jump_at is not None:
            squash_target = .2
        elif self.hidden:
            squash_target = .27
        elif act == "stretch":
            squash_target = .13 if elapsed < .4 else -.17 + .012 * math.sin(elapsed * 30) if elapsed < 2.2 else 0.0
        elif act == "sleep":
            squash_target = (.06 + .022 * math.sin(elapsed * 1.7)) * smooth(elapsed / .8)
        elif act == "pet":
            squash_target = .05 + .03 * math.sin(elapsed * 13)
        elif act == "wave":
            tilt_target = 3.5 * math.sin(elapsed * 6.5)
        elif act == "celebrate":
            tilt_target = 5 * math.sin(elapsed * 9)
        elif self.speed:
            tilt_target = -2.5 * self.speed / top_speed
        else:
            squash_target = .008 * math.sin((now - self.start) * 2.3)
        self.squash.step(dt, squash_target)
        self.tilt.step(dt, tilt_target)
        self.particles.step(dt)
        if self.bubble and not self.bubble.alive(now):
            self.bubble = None
        self.prev_act = self.actions.name
        position = round(self.x)
        if grounded and self.cfg.get("x") != position and not self.speed:
            self.cfg["x"] = position

    def land(self, now):
        impact = clamp(self.peak_fall / (1150 * self.D), 0, 1)
        self.peak_fall = 0.0
        self.squash.kick(1.4 + 4.6 * impact)
        if impact > .3:
            self.dust(impact)
        self.next_change = max(self.next_change, now + 2)
        if self.thrown and impact > .85 and not self.focusing:
            self.thrown = False
            self.actions.begin("dizzy", now)
            self.send(7)
            self.next_fx = now
            self.say(self.rng.choice(lines.DIZZY), now)
            self.next_change = now + 4
        elif self.vy == 0:
            if self.thrown and self.buddy and self.entered and self.gap() < self.reach(0) + 60 * self.D:
                # set down right next to the buddy: say hello
                self.later(now + .7, lambda t: self.buddy and self.available() and self.meet(t))
            self.thrown = False
        if not self.entered:
            self.entered = True
            self.greet(now, lines.greeting(self.hour))

    def finished(self, name, now):
        if name == "think":
            self.say(self.rng.choice(lines.THINK), now)
            self.burst("star", 4, now)
            self.squash.kick(-1.8)
        elif name == "dizzy":
            self.squash.kick(-1.5)

    def ambient(self, now, dt, act, grounded, user_idle, clock):
        """Self-started behaviour: idle actions, chatter, reminders, dozing off."""
        calm = act is None and grounded and self.jump_at is None and not self.walking and not self.speed
        if now >= self.next_blink:
            self.blink_until = now + .13
            self.next_blink = now + (.32 if self.rng.random() < .2 else self.rng.uniform(2.4, 6))
        if calm and not self.cfg["paused"] and not self.focusing and now >= self.next_idle_action:
            self.do(self.rng.choice(["stretch", "look", "think"]), now)
            return
        if calm and now >= self.next_fidget:
            self.next_fidget = now + self.rng.uniform(10, 22)
            self.actions.begin("fidget", now)
            return
        if calm and not self.focusing and now >= self.next_chat:
            self.next_chat = now + self.rng.uniform(80, 170)
            late = self.hour >= 23 or self.hour < 5
            self.say(self.rng.choice(lines.IDLE_NIGHT if late and self.rng.random() < .6 else lines.IDLE), now)
        buddy = self.buddy
        if buddy and self.cfg["social"]:
            self.buddy_cheer(now)
        if buddy and self.cfg["social"] and self.available() and act in (None, "fidget") \
                and not buddy["flags"] & 14 and abs(buddy["y"] - (self.y + self.feet)) < 90 * self.D:
            gap = self.gap()
            if self.seeking and gap <= self.reach(self.seek_kind) + 6:
                self.meet(now, self.seek_kind or None)
                return
            if not self.seeking and not self.fleeing and now >= self.next_meet \
                    and gap <= self.reach(0) + 40 * self.D:
                self.play(now, 24 if self.rng.random() < .15 else 0)
                return
        if user_idle is not None:
            if user_idle > AWAY_SECONDS and calm and not self.focusing and not self.agent_busy:
                self.actions.begin("sleep", now)
                self.send(6)
                self.auto_sleep = True
                self.next_z = now + .8
                if self.cfg["senses"] and self.rng.random() < .5:
                    self.agent_line("user_idle_sleep", now)
            elif self.auto_sleep and act == "sleep" and user_idle < 1.5:
                self.wake(now, self.rng.choice(LINES["user_back"] if self.cfg["senses"] and self.rng.random() < .5
                                               else lines.BACK))
                self.do("wave", now)
            if self.cfg["remind"] and user_idle < 60:
                self.active_seconds += dt
                if self.active_seconds >= self.cfg["remind"] * 60:
                    self.active_seconds = 0.0
                    self.say(self.rng.choice(lines.REMIND), now, important=True, life=8)
                    self.notifications.append(("休息提醒", "已经连续使用电脑一段时间了，起来活动一下吧。"))
                    if calm or act in ("fidget", "look", "think", "stretch"):
                        self.do("celebrate", now)
        if clock:
            if self.last_hour is None:
                self.last_hour = clock.hour
            elif clock.hour != self.last_hour:
                self.last_hour = clock.hour
                if self.cfg["hourly"] and clock.minute < 5 and act != "sleep":
                    self.say(f"{clock.hour} 点整啦！{lines.greeting(clock.hour)}", now, important=True, life=6)
                    if calm:
                        self.do("wave", now)

    # ------------------------------------------------------------------ presentation
    def status(self, now):
        act = self.actions.name
        if self.dragging and self.dragged:
            return "Codex 被拎起来啦"
        if self.airborne:
            return "Codex 正在落下"
        if act in ("agent", "talk"):
            return self.agent_status(now)
        if act == "work":
            left = self.focus_left(now)
            return f"专注中 · 剩余 {left // 60}:{left % 60:02d}"
        if act:
            return LABELS[act]
        if self.hidden:
            return "Codex 躲起来了（嘘）"
        if self.cfg["paused"]:
            return "已暂停巡游"
        if self.walking:
            if self.racing:
                return f"Codex 正在和{lines.BUDDY}赛跑"
            if self.fleeing:
                return f"Codex 正被{lines.BUDDY}追着跑"
            if self.seeking:
                return f"Codex 正去找{lines.BUDDY}"
            return "Codex 正跟着鼠标跑" if self.cfg["follow"] else "Codex 正在散步"
        return "Codex 正在休息"

    def summary(self):
        text = f"亲密度 {self.cfg['affinity']} · {lines.level(self.cfg['affinity'])}"
        if self.cfg["focus_done"]:
            text += f" · 已专注 {self.cfg['focus_done']} 次"
        if self.cfg["bond"]:
            text += f" · 和{lines.BUDDY}玩了 {self.cfg['bond']} 次"
        return text

    def clip(self, now):
        """Pick the animation for this instant: (name, frame_a, frame_b, blend)."""
        sp = self.sprites
        act = self.actions.name
        elapsed = self.actions.elapsed(now)

        def play(name, frames, phase, loop=True, crisp=True):
            a, b, blend = sample(len(frames), phase, loop, crisp)
            return name, frames[a], frames[b], blend

        if self.dragging and self.dragged:
            return play("carry", sp.carry, (now - self.grab_t) * 7)
        if self.airborne:
            threshold = 110 * self.D
            index = 1 if self.vy < -threshold else 3 if self.vy > threshold else 2
            return f"air{index}", sp.jump[index], sp.jump[index], 0.0
        if self.jump_at is not None:
            return "crouch", sp.jump[0], sp.jump[0], 0.0
        if act in ("agent", "talk"):
            name, frames, phase, loop, crisp = self.agent_clip(sp, elapsed, now)
            return play(name, frames, phase, loop, crisp)
        if act == "sleep" or act == "pet":
            return "eyes-closed", sp.idle[3], sp.idle[3], 0.0
        if act == "stretch":
            if .35 <= elapsed < 2.3:
                return "eyes-closed", sp.idle[3], sp.idle[3], 0.0
            return "stretch-rest", sp.idle[0], sp.idle[0], 0.0
        if act == "celebrate":
            return play("cheer", sp.wave, elapsed * 9, crisp=False)
        if act == "wave":
            return play("wave", sp.wave, elapsed * 6, crisp=False)
        if act == "look":
            return play("look", sp.look, elapsed * len(sp.look) / DURATIONS["look"], loop=False)
        if act == "think":
            return play("think", sp.review, elapsed * 4)
        if act == "dizzy":
            return play("dizzy", sp.fail, elapsed * len(sp.fail) / DURATIONS["dizzy"], loop=False, crisp=False)
        if act == "work":
            return play("work", sp.carry, elapsed * 5)
        if act == "fidget":
            return play("fidget", sp.wait, elapsed * len(sp.wait) / DURATIONS["fidget"], loop=False, crisp=False)
        if abs(self.speed) > 4 * self.S:
            return play("walk-right" if self.speed > 0 else "walk-left",
                        sp.right if self.speed > 0 else sp.left, self.walk_phase)
        if now < self.blink_until:
            return "blink", sp.idle[3], sp.idle[3], 0.0
        breathing = [sp.idle[i] for i in (0, 1, 2, 4, 5)]
        return play("idle", breathing, (now - self.start) * 2.2, crisp=False)

    def render(self, now):
        """Compose the window image (straight-alpha RGBA) or None when nothing changed."""
        name, a, b, blend = self.clip(now)
        if name != self.clip_name:
            quick = "blink" in (name, self.clip_name)
            self.fade_from, self.fade_t, self.fade_len = self.last_base, now, .05 if quick else .12
            self.clip_name = name
        fade = 1.0
        if self.fade_from is not None:
            fade = (now - self.fade_t) / self.fade_len
            if fade >= 1 or self.fade_from.size != a.size:
                self.fade_from, fade = None, 1.0

        q = clamp(self.squash.value, -.3, .4)
        sx, sy, angle = 1 + .55 * q, 1 - q, clamp(self.tilt.value, -32, 32)
        lo, hi, floor = self.bounds()
        height = max(0.0, floor - self.y)
        width, canvas_h = self.canvas_size
        anchor_x, anchor_y = self.pad_x + self.W / 2, self.pad_top + self.feet
        origin_x, origin_y = self.window_pos()

        placement = None
        if self.bubble:
            body_w = self.bubble.width
            want = origin_x + anchor_x - body_w / 2
            left = clamp(want, self.area[0] + 4, self.area[2] - body_w - 4) - origin_x
            left = round(clamp(left, 0, width - body_w))
            tail_x = round(anchor_x + self.W * .12 - left)
            placement = (left, tail_x // 4)

        blend_step = round(blend * 12)
        animated = (self.fade_from is not None or bool(self.particles.items)
                    or (self.bubble is not None and self.bubble.animating(now)))
        key = (id(a), id(b), blend_step, round(sx * 300), round(sy * 300), round(angle * 4),
               round(height), id(self.bubble), placement, self.canvas_size, round(self.ghost * 24),
               self.agent_key(now))
        if not animated and key == self.last_key:
            return None
        # Fast motion gets every tick; gentle motion (breathing, bubbles) is fine at ~30 fps.
        lively = self.dragging or self.airborne or self.speed or self.jump_at is not None \
            or self.fade_from is not None or abs(self.squash.velocity) > .4
        if not lively and self.last_key is not None and now - self.rendered_at < .03:
            return None
        self.rendered_at = now
        self.last_key = key

        base = a if blend_step == 0 or a is b else Image.blend(a, b, blend_step / 12)
        if self.fade_from is not None:
            base = Image.blend(self.fade_from, base, smooth(fade))
        self.last_base = base

        new_w, new_h = max(1, round(self.W * sx)), max(1, round(self.H * sy))
        posed = base if (new_w, new_h) == (self.W, self.H) else base.resize((new_w, new_h), Image.Resampling.BILINEAR)
        left, top = anchor_x - new_w / 2, anchor_y - self.feet * sy
        if abs(angle) > .2:
            # Rotate only the sprite, then place it so the pivot stays put on the canvas.
            hanging = self.dragging and self.dragged
            pivot = (anchor_x, self.pad_top + self.H * .3) if hanging else \
                (anchor_x, anchor_y - self.feet * .45) if self.airborne else (anchor_x, anchor_y)
            dx, dy = pivot[0] - (left + new_w / 2), pivot[1] - (top + new_h / 2)
            radians = math.radians(angle)
            cos, sin = math.cos(radians), math.sin(radians)
            posed = posed.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
            left = pivot[0] - (dx * cos + dy * sin) - posed.width / 2
            top = pivot[1] - (-dx * sin + dy * cos) - posed.height / 2
        left, top = round(left), round(top)

        canvas = Image.new("RGBA", self.canvas_size)
        shadow_h = max(6, round(13 * self.S))
        if not (self.dragging and self.dragged) and height + shadow_h / 2 < self.pad_bottom:
            closeness = 1 - clamp(height / (70 * self.D), 0, 1) * .6
            shadow_w = max(8, round(self.W * .74 * closeness * (1 + .5 * max(0.0, q))))
            image = shadow(shadow_w, shadow_h, round(10 * closeness))
            canvas.alpha_composite(image, (round(anchor_x - shadow_w / 2),
                                           round(anchor_y + height - shadow_h / 2)))
        canvas.alpha_composite(faded(posed.convert("RGBA"), 1 - .7 * self.ghost), (max(0, left), max(0, top)),
                               (max(0, -left), max(0, -top)))
        self.draw_agent(canvas, now, anchor_x, anchor_y)
        self.particles.draw(canvas, origin_x, origin_y)

        self.bubble_rect = None
        if self.bubble:
            left, _ = placement
            image, tip_x, image_h = self.bubble.frame(now, anchor_x + self.W * .12 - left)
            tip_canvas_x = left + clamp(anchor_x + self.W * .12 - left, self.bubble.tail * 2,
                                        self.bubble.width - self.bubble.tail * 2)
            tip_canvas_y = self.pad_top + round(self.H * .1)
            x0, y0 = round(tip_canvas_x - tip_x), round(tip_canvas_y - image_h)
            canvas.alpha_composite(image, (max(0, x0), max(0, y0)), (max(0, -x0), max(0, -y0)))
            self.bubble_rect = (x0, y0, x0 + image.width, y0 + image.height - self.bubble.tail)
        return self.apply_fullscreen_fade(canvas)
