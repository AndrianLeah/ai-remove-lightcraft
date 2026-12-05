"""Thin the fine ink of the engraving, for a lighter drawing: every mark loses R px on each side, while ink that holds a
disk of SOLID px (the mask, eyes, nose, ear hollows) and a band of CONTOUR px inside the outline stay as they are.

lighten_ink.py RENDER.png OUT_PREFIX R [SOLID] [CONTOUR]
  RENDER  the artwork rendered at 4x its trace (the app SVGs at 5016 px, the seated raccoon at 4496 px wide)
  writes  OUT_PREFIX-paper.png at half that size: the paper marks in black on white, for VectorCraft's Image Trace
          (Line Art; paths 85, corners 60, noise 4, ignore white), filled #efe9dc over the unchanged ink

The icons use R 2 (ink 52 % -> 44 % of the figure), the seated raccoon R 1.5. Needs numpy, scipy and Pillow.
"""
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

src, out = sys.argv[1], sys.argv[2]
r = float(sys.argv[3])
solid = float(sys.argv[4]) if len(sys.argv) > 4 else 12.0
contour = float(sys.argv[5]) if len(sys.argv) > 5 else 8.0

im = np.asarray(Image.open(src).convert("RGBA")).astype(np.int16)
rgb, alpha = im[..., :3], im[..., 3]
field = (alpha < 128) | ((rgb[..., 0] > 180) & (rgb[..., 2] < 140) & (rgb[..., 0] - rgb[..., 2] > 80))
ink = (rgb.mean(-1) < 110) & ~field
figure = ~field

depth = ndi.distance_transform_edt(ink)
thick = ndi.distance_transform_edt(~(depth > solid)) <= solid  # the ink opened by a disk of SOLID px
edge = ndi.distance_transform_edt(figure) <= contour
kept = ink & ((depth > r) | thick | edge)
print(f"ink {ink.sum() / figure.sum():.3f} -> {kept.sum() / figure.sum():.3f} of the figure")

paper = Image.fromarray(np.where(figure & ~kept, 0, 255).astype(np.uint8))
paper.resize((paper.width // 2, paper.height // 2), Image.BOX).save(out + "-paper.png")
