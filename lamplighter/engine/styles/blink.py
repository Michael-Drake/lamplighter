"""Blink: a repeating color pattern where some bulbs go dark briefly, each on its own uneven beat.
A loop of frames. Also the limits on the timing a look may ask for."""
import random

from lamplighter.engine.named_colors import CLASSIC6
from lamplighter.engine.trees import FPS, clamp


BLINK_ON_FRAMES = (FPS * 1, FPS * 4)   # the timing of a look that names none, in frames
BLINK_OFF_FRAMES = (4, 12)
BLINK_ON_SECONDS = (0.25, 30.0)        # the shortest and longest a look's `on` may ask for
BLINK_OFF_SECONDS = (0.05, 10.0)       # and its `off` (0.05 s is one frame)


def _blink_frames(span):
    """(low, high) seconds -> (low, high) frames, at least one frame each."""
    lo, hi = span
    return max(1, int(round(lo * FPS))), max(1, int(round(hi * FPS)))


def classic6_blink(tree, seconds=20, colors=None, share=0.1, pat=None, blink_colors=None, on=None, off=None):
    """A repeating pattern with some bulbs blinking. The defaults are the look Classic 6 Blink.

    `colors`: the repeat (`pat` is another name for it). `share`: the share of bulbs that blink.
    `blink_colors`: only bulbs of these colors blink, and `share` is the share of those bulbs (1.0:
    every one of them); the others hold steady. Without it, any bulb may blink.
    `on` and `off`: (low, high) seconds; each blink draws its own from the range. Without them a bulb
    is on for 1-4 s and off for 4-12 frames (0.2-0.6 s)."""
    F = FPS * seconds
    on_f = BLINK_ON_FRAMES if on is None else _blink_frames(on)
    off_f = BLINK_OFF_FRAMES if off is None else _blink_frames(off)
    rng = random.Random(3)
    pat = list(pat or colors or CLASSIC6)
    if blink_colors is None:
        blinkers = set(rng.sample(range(tree.leds), int(tree.leds * share)))
    else:
        want = set(tuple(c) for c in blink_colors)
        pool = [i for i in range(tree.leds) if tuple(pat[i % len(pat)]) in want]
        blinkers = set(rng.sample(pool, int(len(pool) * share)))
    off = [[False] * tree.leds for _ in range(F)]
    for i in blinkers:
        t = rng.randrange(F)
        end = t + F
        while t < end:
            t += rng.randint(*on_f)
            dur = rng.randint(*off_f)
            for k in range(dur):
                off[(t + k) % F][i] = True
            t += dur
    frames = []
    for f in range(F):
        frames.append(b"".join(clamp((0, 0, 0) if off[f][i] else pat[i % len(pat)]) for i in range(tree.leds)))
    return frames
