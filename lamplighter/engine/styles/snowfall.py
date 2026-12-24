"""Snowfall: soft dots drifting down the tree on a sky color (camera map), as snow or as leaves.
Loops of frames."""
import math
import random

from lamplighter.engine.named_colors import LEAVES, WHITE
from lamplighter.engine.trees import FPS, clamp, tree_coords


def snowfall(tree, seconds=20, flakes=24, sigma=0.13, sky=(0, 0, 28), snow=WHITE, dots=None, drift_amt=0.6, speeds=(1, 2),
             seed=71):
    """Soft flakes drifting down the tree on a deep midnight blue.
    `flakes`: how many; `sigma`: how soft; `snow`: their color, or `dots`: a list each flake picks its
    own color from. `drift_amt`: how far a flake sways sideways. `speeds`: how many times a flake may
    fall top to bottom in a loop; whole numbers, which keeps the loop seamless."""
    co = tree_coords(tree)
    F = FPS * seconds
    rng = random.Random(seed)
    # radius of the tree at a given height, from the map
    rs = sorted((y, math.hypot(x, z)) for _, _, x, y, z in co)
    def radius(h):
        near = [r for y, r in rs if abs(y - h) < 0.06] or [0.5]
        return sum(near) / len(near)
    fl = [(rng.uniform(-math.pi, math.pi), rng.choice(speeds), rng.random(), rng.uniform(-drift_amt, drift_amt))
          for _ in range(flakes)]
    # a flake's color has its own random numbers, so the same flakes fall with `dots` or without
    fcol = [random.Random(seed + 500 + n).choice(dots) for n in range(flakes)] if dots else [snow] * flakes
    frames = []
    for f in range(F):
        t = f / F
        pts = []
        for ang0, speed, ph, drift in fl:
            u = (t * speed + ph) % 1.0               # 0 = top, 1 = bottom
            h = 1.08 - 1.16 * u
            ang = ang0 + drift * u                   # slight sideways drift as it falls
            r = radius(max(0.0, min(1.0, h)))
            pts.append((r * math.cos(ang), h, r * math.sin(ang)))
        buf = bytearray()
        for _, _, x, y, z in co:
            a, col = 0.0, snow
            for n, (px, py, pz) in enumerate(pts):
                d2 = (x - px) ** 2 + (2 * (y - py)) ** 2 + (z - pz) ** 2
                if d2 < 9 * sigma * sigma:
                    e = math.exp(-d2 / (2 * sigma * sigma))
                    if e > a:
                        a, col = e, fcol[n]
            buf += clamp(tuple(s + (w - s) * a for s, w in zip(sky, col)))
        frames.append(bytes(buf))
    return frames


def falling_leaves(tree, seconds=40):
    """Leaves drifting down the tree: red, orange, gold and rust, falling slowly with a wide sway over a
    faint warm glow."""
    return snowfall(tree, seconds=seconds, flakes=22, sigma=0.12, sky=(16, 4, 0), dots=LEAVES, drift_amt=1.4,
                    speeds=(1, 2), seed=93)
