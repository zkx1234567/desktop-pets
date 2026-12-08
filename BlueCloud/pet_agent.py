"""Agent & computer-activity sensing for the Codex pet (mixed into Pet).

The host feeds two things:
  * pet.senses  - {"idle": s, "typing": bool, "typing_for": s, "fullscreen": bool} every tick
  * pet.agent_feed(events, info, now) - CodexWatcher events plus a snapshot, ~2.5 times a second
Chat turns (no tools) get a short "talk"; agent turns switch to a work pose with a prop per tool kind.
"""
import math
from functools import lru_cache

from PIL import Image, ImageDraw

from agent_lines import LINES
from anim import approach, clamp
from effects import faded, font

BLUE = (63, 123, 255)
DARK = (32, 38, 52)
SCREEN = (24, 30, 44)
GREEN = (94, 214, 160)
RED = (240, 84, 84)
GOLD = (255, 208, 64)
PAPER = (250, 247, 238)
INK = (70, 78, 96)

VIEW_NAMES = {"think": "思考", "edit": "写代码", "terminal": "跑命令", "read": "读代码", "web": "查资料",
              "subagent": "派分身", "plan": "做计划", "wait": "等你确认", "other": "调工具"}
CAT_VIEW = {"edit": "edit", "terminal": "terminal", "read": "read", "web": "web", "subagent": "subagent",
            "plan": "plan", "ask": "wait", "other": "other"}


def clock_text(secs):
    secs = int(max(0, secs))
    return f"{secs // 60}:{secs % 60:02d}" if secs < 3600 else f"{secs // 3600}:{secs // 60 % 60:02d}:{secs % 60:02d}"


# ------------------------------------------------------------------ props (cached, supersampled)
@lru_cache(maxsize=256)
def prop(view, frame, unit):
    """Small RGBA prop image. unit = pixels per prop-unit (scales with the pet)."""
    n = 4
    size = {"edit": (26, 14), "terminal": (18, 20), "read": (18, 18), "web": (14, 14), "subagent": (40, 16),
            "plan": (13, 17), "wait": (8, 12), "think": (10, 10), "other": (12, 12), "multi": (30, 14),
            "talk": (12, 4), "bang": (5, 13), "check": (12, 12)}[view]
    W, H = round(size[0] * unit * n), round(size[1] * unit * n)
    u = unit * n
    im = Image.new("RGBA", (max(1, W), max(1, H)))
    d = ImageDraw.Draw(im)

    def R(x0, y0, x1, y1, fill, r=0, outline=None, width=0):
        box = (x0 * u, y0 * u, x1 * u, y1 * u)
        if r:
            d.rounded_rectangle(box, radius=r * u, fill=fill, outline=outline, width=round(width * u))
        else:
            d.rectangle(box, fill=fill, outline=outline, width=round(width * u))

    if view == "edit":                       # laptop seen from behind, glowing logo, typing glow
        R(2, 0, 24, 11, (58, 66, 84), 1.2)
        R(3, 1, 23, 10, (72, 82, 104), 1)
        glow = 150 + 105 * (frame % 2)
        d.ellipse((11 * u, 3.6 * u, 15 * u, 7.6 * u), fill=(140, 200, 255, glow))
        R(0, 11, 26, 14, (44, 50, 66), 1)
        R(1, 11.4, 25, 12.2, (90, 100, 124))
    elif view == "terminal":                 # monitor on a stand with scrolling green lines
        R(0, 0, 18, 13, DARK, 1)
        R(1, 1, 17, 12, SCREEN, .6)
        for i in range(5):
            row = (i + frame) % 6
            if row == 5:
                continue
            width = (4, 9, 6, 11, 7, 3)[(i + frame * 2) % 6]
            color = GREEN if row != 4 else (170, 220, 255)
            R(2.2, 2 + row * 1.9, 2.2 + width * 1.1, 2.9 + row * 1.9, color)
        if frame % 2 == 0:
            R(2.2, 11.0 - 1.9, 3.4, 11.0 - 1.0, (255, 255, 255))
        R(8, 13, 10, 18, (90, 96, 110))
        R(5, 18, 13, 19.4, (90, 96, 110), .6)
    elif view == "read":                     # a page and a magnifier sweeping over it
        R(0, 2, 12, 18, PAPER, .8, outline=(200, 196, 186), width=.4)
        for i in range(6):
            R(2, 4.5 + i * 2, 2 + (8, 6, 9, 5, 8, 7)[i], 5.3 + i * 2, (150, 156, 170))
        t = frame / 8 * 2 * math.pi
        cx, cy = 6.5 + 3.5 * math.sin(t), 9 + 4 * math.sin(t * 2) * .5
        d.line(((cx + 2.6) * u, (cy + 2.6) * u, (cx + 6) * u, (cy + 6) * u), fill=(120, 86, 60), width=round(1.6 * u))
        d.ellipse(((cx - 3.4) * u, (cy - 3.4) * u, (cx + 3.4) * u, (cy + 3.4) * u), outline=DARK, width=round(1 * u),
                  fill=(200, 230, 255, 110))
    elif view == "web":                      # spinning globe
        d.ellipse((0, 0, 14 * u, 14 * u), fill=(70, 150, 255))
        off = (frame / 12) * 14
        for k in (-14, 0, 14):
            x = 2 + off + k
            d.ellipse((x * u, 3 * u, (x + 5) * u, 7 * u), fill=(110, 200, 120))
            d.ellipse(((x + 6) * u, 8 * u, (x + 9.5) * u, 11.5 * u), fill=(110, 200, 120))
        mask = Image.new("L", im.size)
        ImageDraw.Draw(mask).ellipse((0, 0, 14 * u, 14 * u), fill=255)
        im.putalpha(Image.composite(im.getchannel("A"), Image.new("L", im.size), mask))
        d = ImageDraw.Draw(im)
        d.ellipse((0, 0, 14 * u, 14 * u), outline=(200, 230, 255), width=round(.6 * u))
        d.arc((3 * u, 0, 11 * u, 14 * u), 0, 360, fill=(200, 230, 255, 150), width=round(.4 * u))
        d.line((0, 7 * u, 14 * u, 7 * u), fill=(200, 230, 255, 150), width=round(.4 * u))
    elif view == "subagent":                 # mini Codex clouds hopping in turn
        for i in range(3):
            hop = max(0.0, math.sin((frame / 12 + i / 3) * 2 * math.pi)) * 4
            x, y = 2 + i * 13, 6 - hop
            for cx, cy, r in ((x + 3, y + 5, 3), (x + 6.5, y + 3.6, 3.4), (x + 9.5, y + 5.4, 2.6)):
                d.ellipse(((cx - r) * u, (cy - r) * u, (cx + r) * u, (cy + r) * u), fill=BLUE)
            d.rectangle(((x + 1) * u, (y + 5) * u, (x + 11.5) * u, (y + 8) * u), fill=BLUE)
            d.line(((x + 4) * u, (y + 3.8) * u, (x + 5.3) * u, (y + 5) * u, (x + 4) * u, (y + 6.2) * u),
                   fill=(255, 255, 255), width=round(.7 * u))
            d.line(((x + 6.2) * u, (y + 6.3) * u, (x + 8.4) * u, (y + 6.3) * u), fill=(255, 255, 255), width=round(.7 * u))
    elif view == "plan":                     # clipboard, ticks appear one by one
        R(0, 1.5, 13, 17, (196, 150, 98), 1)
        R(1.2, 3, 11.8, 16, PAPER, .5)
        R(4, 0, 9, 3, (120, 126, 140), .6)
        for i in range(4):
            y = 5 + i * 2.7
            R(5, y + .4, 10.6, y + 1.2, (150, 156, 170))
            if i < frame % 5:
                d.line((2.2 * u, (y + .8) * u, 2.9 * u, (y + 1.5) * u, 4.2 * u, (y - .1) * u), fill=(60, 170, 110),
                       width=round(.6 * u))
            else:
                R(2.2, y, 3.8, y + 1.6, None, .2, outline=(150, 156, 170), width=.3)
    elif view == "wait":                     # bouncing question mark
        f = font(round(12 * u))
        d.text((4 * u, 6 * u), "?", font=f, fill=GOLD, anchor="mm", stroke_width=round(.8 * u), stroke_fill=DARK)
    elif view == "bang":
        f = font(round(13 * u))
        d.text((2.5 * u, 6.5 * u), "!", font=f, fill=RED, anchor="mm", stroke_width=round(.8 * u), stroke_fill=(255, 255, 255))
    elif view == "check":
        d.ellipse((0, 0, 12 * u, 12 * u), fill=GREEN)
        d.line((3 * u, 6.2 * u, 5.2 * u, 8.6 * u, 9.2 * u, 3.8 * u), fill=(255, 255, 255), width=round(1.4 * u),
               joint="curve")
    elif view == "think":                    # a little rotating spark
        a0 = frame / 8 * math.pi / 2
        for k in range(4):
            a = a0 + k * math.pi / 2
            d.line((5 * u, 5 * u, (5 + 4.4 * math.cos(a)) * u, (5 + 4.4 * math.sin(a)) * u), fill=(255, 255, 255),
                   width=round(1.2 * u))
            a += math.pi / 4
            d.line((5 * u, 5 * u, (5 + 2.8 * math.cos(a)) * u, (5 + 2.8 * math.sin(a)) * u), fill=(190, 215, 255),
                   width=round(.9 * u))
    elif view == "other":                    # spinning gear
        a0 = frame / 8 * math.pi / 4
        pts = []
        for k in range(16):
            a = a0 + k * math.pi / 8
            r = 6 if k % 2 == 0 else 4.6
            pts.append(((6 + r * math.cos(a)) * u, (6 + r * math.sin(a)) * u))
        d.polygon(pts, fill=(150, 158, 176))
        d.ellipse((3.8 * u, 3.8 * u, 8.2 * u, 8.2 * u), fill=(0, 0, 0, 0))
        d.ellipse((3.8 * u, 3.8 * u, 8.2 * u, 8.2 * u), fill=(60, 66, 80))
    elif view == "multi":                    # juggling balls, one per busy session
        colors = (BLUE, (255, 140, 90), GOLD, GREEN)
        for i in range(3):
            t = (frame / 12 + i / 3) * 2 * math.pi
            x, y = 15 + 11 * math.cos(t), 8 - 6 * abs(math.sin(t))
            d.ellipse(((x - 2.4) * u, (y - 2.4) * u, (x + 2.4) * u, (y + 2.4) * u), fill=colors[i])
    elif view == "talk":
        for i in range(3):
            on = i <= frame % 3
            d.ellipse(((1 + i * 4) * u, 1 * u, (3 + i * 4) * u, 3 * u), fill=(255, 255, 255, 255 if on else 90))
    return im.resize((max(1, round(W / n)), max(1, round(H / n))), Image.Resampling.LANCZOS)


@lru_cache(maxsize=64)
def chip(label, dot, scale):
    f = font(max(10, round(11 * scale)))
    left, top, right, bottom = f.getbbox(label)
    h = round(17 * scale)
    w = right - left + round(24 * scale)
    n = 3
    big = Image.new("RGBA", (w * n, h * n))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle((0, 0, w * n - 1, h * n - 1), radius=h * n // 2, fill=(28, 30, 38, 225))
    r = 2.6 * scale * n
    cy = h * n / 2
    d.ellipse((9 * scale * n - r, cy - r, 9 * scale * n + r, cy + r), fill=dot)
    im = big.resize((w, h), Image.Resampling.LANCZOS)
    ImageDraw.Draw(im).text((round(16 * scale), h / 2), label, font=f, fill=(236, 240, 248), anchor="lm")
    return im


class AgentMixin:
    def agent_init(self, now):
        for key in ("agent", "chip", "senses", "fullhide"):
            self.cfg.setdefault(key, True)
        self.senses = None
        self.agent = {"online": False, "phase": "idle", "cat": None, "tool": None, "active": 0, "steps": 0,
                      "turn_secs": 0.0}
        self.agent_busy = False
        self.agent_view = None
        self.agent_since = now
        self.typing_along = False
        self.typing_quiet = 0.0
        self.full_alpha = 1.0
        self.hidden_full = False
        self.agent_cool = {}
        self.last_active = 0
        self.agent_born = now
        self.err_cool = 0.0
        self.cheer_next = now + 60

    # ---------------------------------------------------------- helpers
    def agent_line(self, key, now, chance=1.0, cool=0.0, important=False, extra=""):
        if self.fast or self.hidden_full or key not in LINES:
            return False
        if cool and now < self.agent_cool.get(key, 0):
            return False
        if chance < 1 and self.rng.random() > chance:
            return False
        if cool:
            self.agent_cool[key] = now + cool
        text = self.rng.choice(LINES[key]) + extra
        self.say(text, now, important=important)
        return True

    def agent_free(self):
        """May the pet drop what it does to go to work? (never mid-game, mid-air or while held)"""
        act = self.actions.name
        return (not self.dragging and not self.airborne and self.jump_at is None and not self.focusing
                and not self.hidden and not self.racing and not self.seeking and not self.fleeing
                and (act in (None, "fidget", "look", "think", "wave", "stretch", "agent")
                     or (act == "sleep" and self.nap_until is None)))

    # ---------------------------------------------------------- watcher input
    def agent_feed(self, events, info, now):
        if not self.cfg["agent"]:
            info = None
            events = []
        if info is None:
            info = {"online": False, "phase": "idle", "cat": None, "tool": None, "active": 0, "steps": 0,
                    "turn_secs": 0.0}
        self.agent = info
        for ev in events:
            self.agent_event(ev, now)
        if info["active"] >= 2 and self.last_active < 2:
            self.agent_line("multi", now, cool=90)
        self.last_active = info["active"]
        busy = info["online"] and info["phase"] != "idle"
        if busy and not self.agent_busy:
            self.agent_since = now
        self.agent_busy = busy
        phase, cat = info["phase"], info["cat"]
        self.agent_view = None if not busy else "wait" if phase == "waiting" else \
            "think" if phase == "thinking" or cat is None else CAT_VIEW.get(cat, "other")

    def agent_event(self, ev, now):
        kind = ev.kind
        if kind == "online":
            if now - self.agent_born > 7:
                self.agent_line("online", now)
        elif kind == "offline":
            self.agent_line("offline", now)
            if self.actions.name == "agent":
                self.actions.cancel()
        elif kind == "thinking":
            self.agent_line("thinking", now, chance=.4, cool=40)
        elif kind == "agent_start":
            self.agent_line("agent_start", now, cool=20)
        elif kind == "tool":
            self.agent_line("tool_" + (ev.cat or "other"), now, chance=.35, cool=25)
        elif kind == "waiting":
            self.agent_line("waiting", now, cool=15, important=True)
            if self.agent_free():
                self.squash.kick(-2.0)
        elif kind == "chat_done":
            if (self.agent_free() or self.actions.name == "agent") and self.agent["phase"] != "waiting":
                self.actions.begin("talk", now)
                self.walking = False
            self.agent_line("chat_done", now)
        elif kind == "agent_done":
            # another session still waits for the user: keep the "?" pose, celebrate with sparkles only
            if (self.agent_free() or self.actions.name == "agent") and self.agent["phase"] != "waiting":
                self.actions.cancel()
                self.do("celebrate", now)
            self.particles.emit("check", self.x + self.W / 2, self.y + self.H * .1, vy=-40 * self.S, life=1.4,
                                size=round(16 * self.S), color=GREEN)
            self.burst("star", 4, now)
            self.agent_line("agent_done", now, extra=f"（{ev.steps} 步 · {clock_text(ev.secs)}）")
            self.send(50, min(255, ev.steps))
        elif kind == "error":
            if now < self.err_cool:
                return
            self.err_cool = now + 12
            if self.agent_free():
                self.actions.begin("dizzy", now)
                self.next_fx = now
            self.agent_line("error", now)
            self.send(51)
        elif kind in ("interrupted", "denied"):
            if self.agent_free():
                self.actions.cancel()
                self.hop(now, 280)
            self.agent_line("interrupted", now)
        elif kind == "long_task":
            self.agent_line("long_task", now, important=True)

    # ---------------------------------------------------------- per-tick behaviour
    def agent_tick(self, now, dt, grounded):
        senses = self.senses if self.cfg["senses"] else None
        full = bool(senses and senses.get("fullscreen") and self.cfg["fullhide"])
        if full and not self.hidden_full:
            self.hidden_full = True
            self.bubble = None
        elif not full and self.hidden_full:
            self.hidden_full = False
        self.full_alpha = approach(self.full_alpha, 0.0 if full else 1.0, dt * 3)

        act = self.actions.name
        if self.typing_along and act != "agent":
            self.typing_along = False             # something else took over (a pat, a game, a nap)
        if self.agent_busy:
            if self.typing_along:
                self.typing_along = False
            if act != "agent" and grounded and self.agent_free() and act not in ("celebrate", "talk", "dizzy"):
                if act == "sleep":
                    self.wake(now)
                self.actions.begin("agent", now)
                self.walking = False
                self.speed = 0.0
            return
        if act == "agent" and not self.typing_along:
            self.actions.cancel()
            self.next_change = now + 2
            act = None
        # keep the human company while they type
        if senses and senses.get("typing_for", 0) > 2.5 and not self.typing_along and grounded \
                and act in (None, "fidget", "look") and self.agent_free() and not self.walking:
            self.typing_along = True
            self.actions.begin("agent", now)
            self.walking = False
            self.agent_line("user_typing", now, chance=.5, cool=600)
        if self.typing_along:
            if senses and senses.get("typing"):
                self.typing_quiet = now
            elif now - self.typing_quiet > 2.5 or not senses:
                self.typing_along = False
                if self.actions.name == "agent":
                    self.actions.cancel()
                    self.next_change = now + 3

    def buddy_cheer(self, now):
        """The other pet's agent is busy: say something nice once in a while."""
        if self.buddy and self.buddy["flags"] & 8 and not self.agent_busy and now >= self.cheer_next \
                and self.available():
            self.cheer_next = now + self.rng.uniform(420, 720)
            self.agent_line("buddy_working", now)

    # ---------------------------------------------------------- presentation
    def view_now(self):
        if self.actions.name == "talk":
            return "talk"
        if self.actions.name != "agent":
            return None
        return "edit" if self.typing_along else (self.agent_view or "think")

    def agent_clip(self, sp, elapsed, now):
        """(name, frames, phase, loop, crisp) for the agent/talk actions."""
        view = self.view_now()
        if view == "talk":
            return "talk", sp.wave, elapsed * 3, True, False
        rows = {"think": (sp.review, 3), "edit": (sp.carry, 7), "terminal": (sp.carry, 5), "read": (sp.review, 3.5),
                "web": (sp.look, 4), "subagent": (sp.wave, 5), "plan": (sp.review, 3), "wait": (sp.wait, 2.5),
                "other": (sp.carry, 4)}
        frames, rate = rows.get(view, (sp.review, 3))
        return "agent-" + view, frames, elapsed * rate, True, view not in ("wait", "subagent")

    def agent_animating(self):
        return self.view_now() is not None or self.full_alpha < .995

    def agent_key(self, now):
        view = self.view_now()
        if view is None:
            return (None, round(self.full_alpha * 20))
        return (view, int(now * 8), self.chip_label(), round(self.full_alpha * 20))

    def chip_label(self):
        if not self.cfg["chip"] or not self.agent_busy or self.actions.name != "agent" or self.typing_along:
            return None
        info = self.agent
        if info["phase"] == "waiting":
            label = "等你确认"
        elif info["phase"] == "thinking":
            label = f"思考中 · 第 {info['steps']} 步" if info["steps"] else "思考中"
        else:
            label = f"{info['tool'] or 'tool'} · {clock_text(info['turn_secs'])}"
        if info["active"] >= 2:
            label = f"{info['active']} 个会话 · {label}"
        return label

    def draw_agent(self, canvas, now, anchor_x, anchor_y):
        """Props around the pet and the status chip under its feet."""
        view = self.view_now()
        if view is None:
            return
        S, W, H = self.S, self.W, self.H
        unit = S * 2.1
        top = anchor_y - self.feet          # sprite top on the canvas
        face = 1                            # props sit on the right, mirrored for the left ones

        def put(image, x, y):
            canvas.alpha_composite(image, (max(0, round(x)), max(0, round(y))))

        t = now - self.actions.started
        if view == "edit":
            im = prop("edit", int(now * 6) % 2, unit)
            put(im, anchor_x - im.width / 2, anchor_y - im.height + 1 * S)
        elif view == "terminal":
            im = prop("terminal", int(now * 4) % 6, unit)
            put(im, anchor_x + W * .42 * face, anchor_y - im.height)
        elif view == "read":
            im = prop("read", int(now * 5) % 8, unit)
            put(im, anchor_x - W * .5 - im.width * .75, anchor_y - im.height - H * .12)
        elif view == "web":
            im = prop("web", int(now * 8) % 12, unit)
            put(im, anchor_x + W * .4, top + H * .05 + 2 * S * math.sin(t * 2.4))
        elif view == "subagent":
            im = prop("subagent", int(now * 10) % 12, unit * .9)
            put(im, anchor_x - im.width / 2, top - im.height + H * .12)
        elif view == "plan":
            im = prop("plan", int(now * 1.4) % 5, unit)
            put(im, anchor_x - W * .5 - im.width * .6, anchor_y - im.height - H * .18)
        elif view == "wait":
            im = prop("wait", 0, unit * 1.2)
            put(im, anchor_x + W * .18, top - im.height * .55 - abs(math.sin(t * 4)) * 5 * S)
        elif view == "think":
            im = prop("think", int(now * 6) % 8, unit * 1.1)
            put(im, anchor_x + W * .3, top + H * .02 - 2 * S * math.sin(t * 2))
        elif view == "other":
            im = prop("other", int(now * 6) % 8, unit * 1.1)
            put(im, anchor_x + W * .45, anchor_y - im.height - H * .3)
        elif view == "talk":
            im = prop("talk", int(now * 3) % 3, unit * 1.2)
            put(im, anchor_x + W * .42, top + H * .3)
        if self.agent_busy and self.agent["active"] >= 2 and view not in ("subagent", "talk"):
            im = prop("multi", int(now * 9) % 12, unit)
            put(im, anchor_x - im.width / 2, top - im.height + H * .05)
        label = self.chip_label()
        if label:
            info = self.agent
            dot = RED if info["phase"] == "waiting" else GOLD if info["phase"] == "thinking" else \
                (GREEN if int(now * 2) % 2 else (120, 180, 255))
            im = chip(label, dot, round(self.D * 4) / 4)
            put(im, anchor_x - im.width / 2, anchor_y + 7 * self.D)

    def agent_status(self, now):
        view = self.view_now()
        if view == "talk":
            return "Codex 在回你的话"
        if self.typing_along:
            return "Codex 陪你一起打字"
        info = self.agent
        name = VIEW_NAMES.get(view, "干活")
        extra = f" · {info['tool']}" if info["tool"] and view not in ("think", "wait") else ""
        multi = f" · {info['active']} 个会话" if info["active"] >= 2 else ""
        return f"Codex 正在{name}{extra} · {clock_text(info['turn_secs'])}{multi}"

    def agent_menu_state(self):
        if not self.cfg["agent"]:
            return "已关闭"
        if not self.agent["online"]:
            return "Codex 未打开（感应暂停）"
        if self.agent["phase"] == "idle":
            return "Codex 在线，空闲中"
        return f"Codex 正在工作（{self.agent['active']} 个会话）"

    def apply_fullscreen_fade(self, canvas):
        if self.full_alpha >= .995:
            return canvas
        return faded(canvas, clamp(self.full_alpha, 0, 1))
