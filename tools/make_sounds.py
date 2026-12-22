"""Makes the hub's sound effects from scratch (plain Python, no libraries).

    python tools/make_sounds.py
"""
import math
import random
import struct
import wave
from pathlib import Path

RATE = 44100
OUT = Path(__file__).resolve().parent.parent / "assets" / "sfx"
OUT.mkdir(parents=True, exist_ok=True)
rnd = random.Random(7)


def save(name, seconds, fn, gain=0.6):
    n = int(RATE * seconds)
    data = [fn(i / RATE) for i in range(n)]
    peak = max(1e-6, max(abs(x) for x in data))
    fade = int(RATE * 0.006)
    out = bytearray()
    for i, x in enumerate(data):
        edge = min(1, i / fade, (n - 1 - i) / fade)
        out += struct.pack("<h", int(x / peak * gain * edge * 32000))
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(out))
    print(name, f"{seconds:.2f}s")


def tone(t, f, decay, harm=(1, 0.25, 0.1)):
    return math.exp(-t * decay) * sum(a * math.sin(math.tau * f * (k + 1) * t) for k, a in enumerate(harm))


def woody(t, f):
    """A marimba-like toy block."""
    return tone(t, f, 26, (1, 0, 0, 0.35)) + 0.25 * tone(t, f * 2.7, 60)


save("move", 0.12, lambda t: woody(t, 523), 0.28)
save("click", 0.16, lambda t: woody(t, 659) + (woody(t - 0.035, 880) if t > 0.035 else 0), 0.36)
save("back", 0.18, lambda t: woody(t, 587) + (woody(t - 0.05, 392) if t > 0.05 else 0), 0.34)
save("on", 0.2, lambda t: woody(t, 587) + (woody(t - 0.06, 988) if t > 0.06 else 0), 0.34)

_lp = [0.0]


def launch(t):
    # a rush of air that opens up, with a rising four-note chime on top
    cut = 0.02 + 0.22 * min(1, t / 0.7)
    _lp[0] += cut * (rnd.uniform(-1, 1) - _lp[0])
    air = _lp[0] * math.sin(math.pi * min(1, t / 1.1)) ** 1.5 * 1.6
    chime = 0.0
    for k, f in enumerate((523.25, 659.25, 783.99, 1046.5)):
        s = 0.1 + k * 0.095
        if t > s:
            chime += tone(t - s, f, 4.5, (1, 0.3, 0.12)) * 0.42
    return air + chime


save("launch", 1.5, launch, 0.5)
save("welcome", 1.3, lambda t: sum(tone(t - s, f, 4.0, (1, 0.25, 0.08)) for f, s in
     ((392.0, 0.0), (587.33, 0.11), (783.99, 0.22), (987.77, 0.36)) if t > s), 0.38)
save("error", 0.4, lambda t: tone(t, 220, 9) + (tone(t - 0.13, 174.6, 9) if t > 0.13 else 0), 0.36)
save("done", 0.7, lambda t: sum(tone(t - s, f, 6.0) for f, s in ((659.25, 0.0), (987.77, 0.12)) if t > s), 0.38)
