"""Turns the PNG frames from render_worlds.py into see-through looping videos and still pictures.

    python tools/encode_worlds.py <frames folder> [--only a,b] [--tiles]

Makes, per game: assets/previews/<id>.webm (big: 1600x1200 at 60 a second),
<id>-s.webm (tile: 320x240 at 30 a second) and <id>.webp (still). Needs ffmpeg on the PATH.
Tiles are twice the size the hub shows them at. Any bigger and the graphics card shrinks them
roughly, which looks jagged. --tiles makes only those.
"""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FRAMES = Path(sys.argv[1])
ONLY = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
TILES = "--tiles" in sys.argv
OUT = Path(__file__).resolve().parent.parent / "assets" / "previews"
OUT.mkdir(parents=True, exist_ok=True)
LAST, STILL = "0239.png", "0066.png"


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def encode(folder):
    src = ["-framerate", "60", "-i", folder / "%04d.png"]
    vp9 = ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0", "-b:v", "0",
           "-row-mt", "1", "-cpu-used", "2", "-threads", "3", "-an"]
    ff(*src, "-vf", "fps=30,scale=320:240:flags=lanczos", *vp9, "-crf", "24", OUT / f"{folder.name}-s.webm")
    if TILES:
        return folder.name
    ff("-i", folder / STILL, "-c:v", "libwebp", "-quality", "86", OUT / f"{folder.name}.webp")
    ff(*src, *vp9, "-crf", "37", OUT / f"{folder.name}.webm")
    return folder.name


folders = sorted(d for d in FRAMES.iterdir() if (d / LAST).exists() and (not ONLY or d.name in ONLY))
with ThreadPoolExecutor(4) as pool:
    for name in pool.map(encode, folders):
        print("encoded", name, flush=True)
