"""Turns the rendered hub icon into build/icon.ico and icon.png.

    E:\\Blender\\blender.exe -b --factory-startup -P tools/render_worlds.py -- --out <folder> --still --only hub-icon
    python tools/make_icon.py <folder>/hub-icon.png        (needs Pillow)
"""
import sys
from pathlib import Path

from PIL import Image

im = Image.open(sys.argv[1]).convert("RGBA")
im = im.crop(im.getbbox())
side = int(max(im.size) * 1.03)
sq = Image.new("RGBA", (side, side))
sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
out = Path(__file__).resolve().parent.parent / "build"
sq = sq.resize((512, 512), Image.LANCZOS)
sq.save(out / "icon.png")
sq.save(out / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
print("icon", side)
