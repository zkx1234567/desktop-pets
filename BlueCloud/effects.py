"""Particles, speech bubbles and the ground shadow, drawn with Pillow."""
import math
import os
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from anim import clamp, ease_out_back

BLUE = (63, 123, 255)
INK = (31, 42, 68)
COLORS = {"heart": (255, 107, 154), "star": (255, 208, 64), "z": (255, 255, 255),
          "dust": (236, 241, 250), "bang": (255, 160, 40)}
CONFETTI = [(255, 107, 154), (255, 208, 64), (94, 214, 160), (63, 123, 255), (178, 132, 255)]
ALPHA_STEPS = 8


@lru_cache(maxsize=None)
def font(pixels):
    fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc"):
        try:
            return ImageFont.truetype(os.path.join(fonts, name), pixels)
        except OSError:
            continue
    return ImageFont.load_default()


def faded(image, alpha):
    if alpha >= 0.995:
        return image
    result = image.copy()
    result.putalpha(image.getchannel("A").point(lambda value: int(value * alpha)))
    return result


@lru_cache(maxsize=512)
def glyph(kind, size, color, level):
    """A small anti-aliased particle sprite at one of ALPHA_STEPS opacity levels."""
    if level < ALPHA_STEPS:
        return faded(glyph(kind, size, color, ALPHA_STEPS), level / ALPHA_STEPS)
    n = 4
    s = size * n
    image = Image.new("RGBA", (s, s))
    draw = ImageDraw.Draw(image)
    if kind == "heart":
        draw.ellipse((.05 * s, .10 * s, .53 * s, .58 * s), fill=color)
        draw.ellipse((.47 * s, .10 * s, .95 * s, .58 * s), fill=color)
        draw.polygon([(.09 * s, .45 * s), (.91 * s, .45 * s), (.5 * s, .93 * s)], fill=color)
        draw.ellipse((.18 * s, .2 * s, .32 * s, .34 * s), fill=(255, 255, 255, 150))
    elif kind == "star":
        points = []
        for i in range(8):
            radius = .48 * s if i % 2 == 0 else .17 * s
            angle = math.pi * i / 4
            points.append((.5 * s + radius * math.sin(angle), .5 * s - radius * math.cos(angle)))
        draw.polygon(points, fill=color)
    elif kind == "z":
        path = [(.24 * s, .26 * s), (.76 * s, .26 * s), (.24 * s, .74 * s), (.76 * s, .74 * s)]
        draw.line(path, fill=BLUE, width=max(2, round(.26 * s)), joint="curve")
        draw.line(path, fill=color, width=max(1, round(.11 * s)), joint="curve")
    elif kind == "bang":
        draw.rounded_rectangle((.4 * s, .06 * s, .6 * s, .66 * s), radius=.1 * s, fill=color)
        draw.ellipse((.39 * s, .74 * s, .61 * s, .96 * s), fill=color)
    elif kind == "dust":
        draw.ellipse((.12 * s, .12 * s, .88 * s, .88 * s), fill=color + (190,))
        image = image.filter(ImageFilter.GaussianBlur(.07 * s))
    elif kind == "note":
        for fill, grow in ((BLUE, .05), ((255, 255, 255), 0)):
            draw.ellipse(((.12 - grow) * s, (.58 - grow) * s, (.5 + grow) * s, (.9 + grow) * s), fill=fill)
            draw.rectangle(((.42 - grow) * s, (.14 - grow) * s, (.5 + grow) * s, .74 * s), fill=fill)
            draw.polygon([((.46 - grow) * s, (.12 - grow) * s), ((.86 + grow) * s, (.26 - grow) * s),
                          ((.86 + grow) * s, (.44 + grow) * s), ((.46 - grow) * s, (.3 + grow) * s)], fill=fill)
    elif kind == "check":
        draw.ellipse((.04 * s, .04 * s, .96 * s, .96 * s), fill=color)
        draw.line([(.26 * s, .52 * s), (.43 * s, .7 * s), (.75 * s, .32 * s)], fill=(255, 255, 255),
                  width=max(2, round(.13 * s)), joint="curve")
    elif kind == "dot":
        draw.ellipse((.1 * s, .1 * s, .9 * s, .9 * s), fill=color)
    else:  # confetti strip
        draw.rounded_rectangle((.12 * s, .32 * s, .88 * s, .68 * s), radius=.1 * s, fill=color)
    return image.resize((size, size), Image.Resampling.LANCZOS)


class Particles:
    """Short-lived sprites living in screen coordinates."""

    def __init__(self):
        self.items = []

    def emit(self, kind, x, y, vx=0.0, vy=0.0, life=1.0, size=14, color=None,
             gravity=0.0, grow=0.0, delay=0.0, sway=0.0):
        self.items.append({"kind": kind, "x": x, "y": y, "vx": vx, "vy": vy, "life": life,
                           "size": size, "color": color or COLORS.get(kind, BLUE),
                           "gravity": gravity, "grow": grow, "age": -delay, "sway": sway})

    def step(self, dt):
        alive = []
        for p in self.items:
            p["age"] += dt
            if p["age"] < 0:
                alive.append(p)
                continue
            if p["age"] >= p["life"]:
                continue
            p["vy"] += p["gravity"] * dt
            p["x"] += (p["vx"] + p["sway"] * math.sin(p["age"] * 5)) * dt
            p["y"] += p["vy"] * dt
            alive.append(p)
        self.items = alive

    def draw(self, canvas, origin_x, origin_y):
        for p in self.items:
            if p["age"] < 0:
                continue
            t = p["age"] / p["life"]
            alpha = min(1.0, t / .12) if t < .12 else min(1.0, (1 - t) / .4)
            level = round(alpha * ALPHA_STEPS)
            if level <= 0:
                continue
            size = max(3, round(p["size"] * (1 + p["grow"] * t)))
            image = glyph(p["kind"], size, p["color"], level)
            left, top = round(p["x"] - origin_x - size / 2), round(p["y"] - origin_y - size / 2)
            if -size < left < canvas.width and -size < top < canvas.height:
                canvas.alpha_composite(image, (max(0, left), max(0, top)),
                                       (max(0, -left), max(0, -top)))


def wrap(text, face, limit):
    lines, current = [], ""
    for char in text:
        if char == "\n" or (current and face.getlength(current + char) > limit):
            lines.append(current)
            current = "" if char == "\n" else char
        else:
            current += char
    if current:
        lines.append(current)
    return lines or [""]


class Bubble:
    POP, FADE = 0.2, 0.35

    def __init__(self, text, dpi, now, life):
        self.text, self.dpi, self.born, self.life = text, dpi, now, life
        self.face = font(round(14 * dpi))
        self.lines = wrap(text, self.face, round(172 * dpi))
        self.line_height = round(21 * dpi)
        self.pad_x, self.pad_y = round(12 * dpi), round(7 * dpi)
        self.tail = round(9 * dpi)
        text_width = max(self.face.getlength(line) for line in self.lines)
        self.width = math.ceil(text_width) + 2 * self.pad_x
        self.body = len(self.lines) * self.line_height + 2 * self.pad_y
        self.height = self.body + self.tail
        self._cache = {}

    def alive(self, now):
        return now - self.born < self.life

    def dismiss(self, now):
        self.life = min(self.life, now - self.born + self.FADE)

    def animating(self, now):
        age = now - self.born
        return age < self.POP + .05 or age > self.life - self.FADE - .05

    def image(self, tail_x):
        """Bubble with its tail tip at horizontal offset `tail_x` (pixels from the left)."""
        tail_x = int(clamp(tail_x, self.tail * 2, self.width - self.tail * 2))
        if tail_x not in self._cache:
            n = 3
            line = max(1, round(1.6 * self.dpi))
            big = Image.new("RGBA", (self.width * n, self.height * n))
            draw = ImageDraw.Draw(big)
            radius = round(12 * self.dpi) * n
            box = (0, 0, self.width * n - 1, self.body * n - 1)
            draw.rounded_rectangle(box, radius=radius, fill=BLUE)
            half, tip = self.tail * .85 * n, (tail_x * n, self.height * n - 1)
            base = self.body * n - line * n
            draw.polygon([(tip[0] - half, base), (tip[0] + half, base), tip], fill=BLUE)
            inset = line * n
            draw.rounded_rectangle((inset, inset, box[2] - inset, box[3] - inset),
                                   radius=radius - inset, fill=(255, 255, 255))
            draw.polygon([(tip[0] - half + inset * 1.3, base - inset), (tip[0] + half - inset * 1.3, base - inset),
                          (tip[0], tip[1] - inset * 2.2)], fill=(255, 255, 255))
            image = big.resize((self.width, self.height), Image.Resampling.LANCZOS)
            draw = ImageDraw.Draw(image)
            for index, text in enumerate(self.lines):
                y = self.pad_y + index * self.line_height + self.line_height / 2
                draw.text((self.pad_x, y), text, font=self.face, fill=INK, anchor="lm")
            self._cache = {tail_x: image}
        return self._cache[tail_x], tail_x

    def frame(self, now, tail_x):
        """Return (image, tail tip offset x, tail tip offset y) for this moment."""
        image, tail_x = self.image(tail_x)
        age = now - self.born
        scale = .55 + .45 * ease_out_back(age / self.POP) if age < self.POP else 1.0
        alpha = clamp(age / .1, 0, 1) * clamp((self.life - age) / self.FADE, 0, 1)
        if abs(scale - 1) > .004:
            size = (max(1, round(self.width * scale)), max(1, round(self.height * scale)))
            image = image.resize(size, Image.Resampling.BILINEAR)
        return faded(image, alpha), round(tail_x * scale), image.height


@lru_cache(maxsize=64)
def shadow(width, height, strength):
    """Soft ellipse under the feet; `strength` is 0..10."""
    n = 2
    mask = Image.new("L", (width * n, height * n))
    ImageDraw.Draw(mask).ellipse((width * .1 * n, height * .22 * n, width * .9 * n, height * .78 * n),
                                 fill=round(9 * strength))
    mask = mask.filter(ImageFilter.GaussianBlur(height * n * .13)).resize((width, height),
                                                                          Image.Resampling.BILINEAR)
    image = Image.new("RGBA", (width, height), (8, 20, 60, 0))
    image.putalpha(mask)
    return image
