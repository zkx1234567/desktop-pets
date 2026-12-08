"""Render every agent view of the Codex pet into one sheet: python agent_sheet.py out.png"""
import sys

from PIL import Image, ImageDraw

from effects import font
from pet import Pet

VIEWS = ["think", "edit", "terminal", "read", "web", "subagent", "plan", "wait", "other", "multi", "talk", "typing"]


def frame(atlas, view, t=0.9):
    pet = Pet(atlas, 1.0, {}, (0, 0, 800, 600), now=0.0, rng=None)
    pet.entered = True
    pet.y = pet.bounds()[2]
    pet.agent_born = -100
    if view == "typing":
        pet.typing_along = True
        pet.actions.begin("agent", 0.0)
    elif view == "talk":
        pet.actions.begin("talk", 0.0)
    else:
        cat = {"think": None, "wait": "ask", "multi": "edit"}.get(view, view)
        phase = "thinking" if view == "think" else "waiting" if view == "wait" else "working"
        tool = {"edit": "apply_patch", "terminal": "shell", "read": "read", "web": "web", "subagent": "agents",
                "plan": "plan", "other": "tool", "multi": "apply_patch"}.get(view)
        pet.agent_feed([], {"online": True, "phase": phase, "cat": cat, "tool": tool,
                            "active": 3 if view == "multi" else 1, "steps": 7, "turn_secs": 83}, 0.0)
        pet.actions.begin("agent", 0.0)
    pet.last = t - .016
    pet.render(t)
    return pet.render(t + .5) or pet.render(t + .55)


def main(out):
    atlas = Image.open("spritesheet.png").convert("RGBA")
    tiles = [frame(atlas, v) for v in VIEWS]
    w, h = tiles[0].size
    cols = 4
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGBA", (w * cols, h * rows), (88, 120, 150, 255))
    d = ImageDraw.Draw(sheet)
    for i, (v, im) in enumerate(zip(VIEWS, tiles)):
        x, y = i % cols * w, i // cols * h
        sheet.alpha_composite(im, (x, y))
        d.text((x + 6, y + 4), v, font=font(14), fill=(255, 255, 255))
    sheet.save(out)
    print(out, sheet.size)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "agent_sheet.png")
