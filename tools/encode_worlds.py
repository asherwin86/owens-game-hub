"""Turns the PNG frames from render_worlds.py into see-through looping videos and still pictures.

    python tools/encode_worlds.py <frames folder>

Makes, per game: assets/previews/<id>.webm (big), <id>-s.webm (tile) and <id>.webp (still).
Needs ffmpeg on the PATH.
"""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FRAMES = Path(sys.argv[1])
OUT = Path(__file__).resolve().parent.parent / "assets" / "previews"
OUT.mkdir(parents=True, exist_ok=True)


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def encode(folder):
    src = ["-framerate", "24", "-i", folder / "%04d.png"]
    vp9 = ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0", "-b:v", "0",
           "-row-mt", "1", "-cpu-used", "4", "-threads", "2", "-an"]
    ff(*src, *vp9, "-crf", "26", OUT / f"{folder.name}.webm")
    ff(*src, "-vf", "scale=400:300:flags=lanczos", *vp9, "-crf", "30", OUT / f"{folder.name}-s.webm")
    ff("-i", folder / "0020.png", "-c:v", "libwebp", "-quality", "88", OUT / f"{folder.name}.webp")
    return folder.name


folders = sorted(d for d in FRAMES.iterdir() if (d / "0071.png").exists())
with ThreadPoolExecutor(5) as pool:
    for name in pool.map(encode, folders):
        print("encoded", name, flush=True)
