"""Render a contact sheet of every animation without opening a window.

    python preview.py [out.png]

Each row is one scenario sampled over simulated time, so motion can be reviewed offline.
"""
import random
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from effects import font
from pet import Pet

AREA = (0, 0, 1600, 900)
STEP = 1 / 60
COLUMNS = 9


def scenario(name, seconds, setup, script=None):
    """Simulate `seconds`, returning COLUMNS evenly spaced (canvas, floor offset) frames."""
    atlas = Image.open(Path(__file__).with_name("spritesheet.png")).convert("RGBA")
    pet = Pet(atlas, 1.0, {"x": 700}, AREA, 0.0, rng=random.Random(7))
    pet.entered = True
    pet.y = float(pet.bounds()[2])
    pet.next_idle_action = pet.next_fidget = pet.next_chat = 1e9
    now, frames, last = 0.0, [], None
    setup(pet, now)
    total = round(seconds / STEP)
    marks = {round(i * (total - 1) / (COLUMNS - 1)) for i in range(COLUMNS)}
    for step in range(total):
        now = step * STEP
        if script:
            script(pet, now)
        pet.update(now, AREA, (900, 400), 0.0, datetime(2026, 11, 11, 15, 30))
        last = pet.render(now) or last
        if step in marks:
            frames.append((last, pet.window_pos()))
    return name, frames


def throw(pet, now):
    if now == 0:
        pet.grab(pet.x + 50, pet.y + 50, now)
    elif now < .5:
        pet.drag(pet.x + 50 + now * 500, pet.y + 50 - 14, now)
    elif pet.dragging:
        pet.release(now)


def rub(pet, now):
    if .2 < now < 1.2:
        pet.hover(750 + 30 * (1 if int(now * 12) % 2 else -1), now)


SCENARIOS = [
    ("待机 + 眨眼", 3.0, lambda p, t: setattr(p, "next_blink", 1.5), None),
    ("散步", 1.6, lambda p, t: (setattr(p, "walking", True), setattr(p, "next_change", 9)), None),
    ("单击：挥手小跳", 2.4, lambda p, t: p.click(t), None),
    ("开心庆祝", 2.8, lambda p, t: p.do("celebrate", t), None),
    ("伸懒腰", 3.2, lambda p, t: p.do("stretch", t), None),
    ("睡觉", 5.0, lambda p, t: p.do("sleep", t), None),
    ("四处张望", 3.2, lambda p, t: p.do("look", t), None),
    ("思考", 4.4, lambda p, t: p.do("think", t), None),
    ("抚摸", 2.4, lambda p, t: None, rub),
    ("拖动并抛出", 2.6, lambda p, t: None, throw),
    ("高处落下摔晕", 3.2, lambda p, t: (setattr(p, "y", 60.0), setattr(p, "thrown", True)), None),
    ("专注计时", 2.0, lambda p, t: p.start_focus(25, t), None),
]


def main(out):
    rows = [scenario(*item) for item in SCENARIOS]
    cell_w, cell_h = rows[0][1][0][0].size
    label_h = 26
    sheet = Image.new("RGBA", (cell_w * COLUMNS, (cell_h + label_h) * len(rows)), (58, 62, 74, 255))
    draw = ImageDraw.Draw(sheet)
    for r, (name, frames) in enumerate(rows):
        top = r * (cell_h + label_h)
        draw.text((8, top + 4), name, font=font(16), fill=(255, 255, 255))
        for col, (image, _) in enumerate(frames):
            sheet.alpha_composite(image, (col * cell_w, top + label_h))
    sheet.save(out)
    print("Saved", out, sheet.size)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "preview.png")
