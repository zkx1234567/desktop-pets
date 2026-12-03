"""Slices the sprite atlas into baseline-aligned, pre-scaled clips."""
from PIL import Image

CELL_W, CELL_H = 192, 208
BASE_W, BASE_H = 108, 117
BASELINE = 188          # feet line inside a source cell
ATLAS_SIZE = (1536, 2288)
ROWS = {"idle": (0, 6), "right": (1, 8), "left": (2, 8), "wave": (3, 4), "jump": (4, 5),
        "fail": (5, 8), "wait": (6, 6), "carry": (7, 6), "review": (8, 6),
        "look1": (9, 8), "look2": (10, 8)}
PER_FRAME = {"jump"}    # physics supplies the height, so every frame stands on the baseline


class Sprites:
    def __init__(self, atlas, scale):
        self.w, self.h = round(BASE_W * scale), round(BASE_H * scale)
        self.feet = round(self.h * BASELINE / CELL_H)
        for name, (row, count) in ROWS.items():
            cells = [atlas.crop((i * CELL_W, row * CELL_H, (i + 1) * CELL_W, (row + 1) * CELL_H))
                     for i in range(count)]
            bottoms = [(cell.getbbox() or (0, 0, 0, BASELINE))[3] for cell in cells]
            row_shift = BASELINE - max(bottoms)
            frames = []
            for cell, bottom in zip(cells, bottoms):
                shift = BASELINE - bottom if name in PER_FRAME else row_shift
                if shift:
                    moved = Image.new("RGBA", cell.size)
                    moved.paste(cell, (0, shift))
                    cell = moved
                frames.append(cell.resize((self.w, self.h), Image.Resampling.LANCZOS).convert("RGBa"))
            setattr(self, name, frames)
        self.look = self.look1 + self.look2

    def all_frames(self):
        return [frame for name in ROWS for frame in getattr(self, name)]
