"""Twist and Swirl: bands of color wound round the tree (camera map), slowly turning. Loops of frames."""
import math

from lamplighter.engine.named_colors import RED, WHITE
from lamplighter.engine.trees import FPS, clamp, tree_coords


def candy_twist(tree, seconds=20, stripes=2, slant=2.5, edge=0.06, colors=(RED, WHITE)):
    """Two `colors` in stripes wound diagonally round the tree like a candy cane, slowly turning.
    `stripes`: pairs of stripes round the tree; `slant`: how steeply they climb; `edge`: how soft their
    borders are. The stripes move one whole step a loop, which keeps it seamless."""
    co = tree_coords(tree)
    F = FPS * seconds
    frames = []
    for f in range(F):
        t = f / F
        buf = bytearray()
        for ang, y, *_ in co:
            s = (stripes * ang / (2 * math.pi) + slant * y - t) % 1.0
            # the first color where the sine is above 0, the second below, a short blend between
            w = min(1.0, max(0.0, 0.5 - math.sin(2 * math.pi * s) / (2 * edge * 2 * math.pi)))
            buf += clamp(tuple(r + (wh - r) * w for r, wh in zip(*colors)))
        frames.append(bytes(buf))
    return frames


def harvest_twist(tree, seconds=40, slant=2.0, edge=0.05):
    """Three slow bands, deep red, pumpkin and gold, wound round the tree and turning once a loop."""
    co = tree_coords(tree)
    cols = [(170, 4, 0), (255, 34, 0), (255, 66, 4)]
    F = FPS * seconds
    frames = []
    for f in range(F):
        t = f / F
        buf = bytearray()
        for ang, y, *_ in co:
            s = (ang / (2 * math.pi) * 1 + slant * y - t) % 1.0 * 3        # 3 bands round the tree
            k = int(s) % 3
            fr = s - int(s)
            c = cols[k]
            if fr > 1 - edge * 3:                                            # soft edge into the next band
                w = (fr - (1 - edge * 3)) / (edge * 3)
                c = tuple(a + (b - a) * w for a, b in zip(c, cols[(k + 1) % 3]))
            buf += clamp(c)
        frames.append(bytes(buf))
    return frames


def swirl(tree, colors=((0, 0, 24), (0, 14, 62)), seconds=20, turns=1.3, sharp=2.0):
    """Soft swirls slowly turning round the tree between two close colors: the sky of a night sky
    look on its own. `turns`: how far a swirl winds from bottom to top; `sharp`: higher is thinner.
    One full turn a loop keeps it seamless."""
    co = tree_coords(tree)
    dark, light = colors
    F = FPS * seconds
    frames = []
    for f in range(F):
        t = f / F
        buf = bytearray()
        for ang, y, *_ in co:
            v = (0.5 + 0.5 * math.sin(2 * math.pi * (ang / (2 * math.pi) + turns * y - t))) ** sharp
            buf += clamp(tuple(d + (l - d) * v for d, l in zip(dark, light)))
        frames.append(bytes(buf))
    return frames
