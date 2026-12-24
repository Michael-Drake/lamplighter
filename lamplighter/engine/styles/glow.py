"""Glow and Toggle: bulbs breathing gently between close colors (gold_glow, and ember and harvest_glow in
their own palettes), and bulbs flipping between two states with a pop (toggle, and gold_toggle over a
glow). Loops of frames."""
import math
import random

from lamplighter.engine.named_colors import EMBERS, GOLDS, GOLDS2, HARVEST
from lamplighter.engine.trees import FPS, clamp


def toggle(tree, seconds=20, state_a=(0, 0, 0), state_b=(190, 0, 0), flash_a=(0, 255, 0), flash_b=(255, 0, 0),
           per_bulb=(2, 4, 6), start_b_frac=0.5, seed=11):
    """Bulbs flip between two steady colors, state_a and state_b: each flip is a short pop in the new
    state's flash color that settles to its steady one. `per_bulb`: how many flips a bulb may get in a
    loop; even numbers, so it ends in the state it began in and the loop is seamless.
    `start_b_frac`: the share of bulbs that begin in state B."""
    F = FPS * seconds
    rng = random.Random(seed)
    frames = [bytearray() for _ in range(F)]
    cols = []
    for i in range(tree.leds):
        n = rng.choice(per_bulb)
        times = sorted(rng.sample(range(F), n))
        in_b = rng.random() < start_b_frac
        col = []
        # state at frame 0 is the state after the last flip of the previous loop pass
        state = in_b
        flips = set(times)
        since = F  # frames since last flip
        for f in range(F):
            if f in flips:
                state = not state
                since = 0
            steady = state_b if state else state_a
            pop = flash_b if state else flash_a
            k = min(1.0, since / 8)  # 0.4 s settle from pop to steady
            col.append(tuple(p + (s - p) * k for p, s in zip(pop, steady)))
            since += 1
        cols.append(col)
    for f in range(F):
        frames[f] = b"".join(clamp(cols[i][f]) for i in range(tree.leds))
    return frames


def gold_glow(tree, seconds=20, lo=0.26, hi=0.48, depth=0.2, seed=21, palette=None, accent=None):
    """Bulbs in close colors of `palette` (default golds and bronzes), each at its own brightness between
    `lo` and `hi`, breathing by `depth` of it and drifting slowly toward a neighboring color.
    accent=(color, share, lo, hi): that share of bulbs keep the one color, in their own brightness range."""
    F = FPS * seconds
    rng = random.Random(seed)
    pal = palette or GOLDS
    bulbs = []
    for i in range(tree.leds):
        a = rng.randrange(len(pal))
        b = (a + rng.choice((-1, 1))) % len(pal)
        bulbs.append((
            pal[a], pal[b],
            rng.uniform(lo, hi),            # this bulb's brightness
            rng.choice((2, 3, 4)),          # breaths per loop: 10 / 6.7 / 5 s
            rng.uniform(0, 2 * math.pi),    # breath phase
            rng.uniform(0, 2 * math.pi),    # color-drift phase (1 cycle per loop)
        ))
    if accent:
        col, share, alo, ahi = accent
        arng = random.Random(seed + 1)
        for i in arng.sample(range(tree.leds), int(tree.leds * share)):
            _, _, _, k, ph, cph = bulbs[i]
            bulbs[i] = (col, col, arng.uniform(alo, ahi), k, ph, cph)
    frames = []
    for f in range(F):
        t = 2 * math.pi * f / F
        buf = bytearray()
        for ca, cb, br, k, ph, cph in bulbs:
            lvl = br * (1 + depth * math.sin(k * t + ph))
            mix = 0.5 + 0.5 * math.sin(t + cph)
            buf += clamp(tuple(lvl * (x + (y - x) * mix) for x, y in zip(ca, cb)))
        frames.append(bytes(buf))
    return frames


def gold_toggle(tree, seconds=20, per_bulb=(2, 4, 6), on_frac=0.5, pop=1.6, seed=31):
    """A gold glow whose bulbs also flip on and off: each flip pops the bulb `pop` times as bright, then
    it settles lit in its gold or dark. Even flips per bulb keep the loop seamless."""
    base = gold_glow(tree, palette=GOLDS2, accent=((255, 70, 0), 0.2, 0.55, 0.75))
    F = len(base)
    rng = random.Random(seed)
    mult = []
    for i in range(tree.leds):
        flips = set(rng.sample(range(F), rng.choice(per_bulb)))
        state = rng.random() < on_frac
        since = F
        m = []
        for f in range(F):
            if f in flips:
                state = not state
                since = 0
            k = min(1.0, since / 8)
            m.append(pop + ((1.0 if state else 0.0) - pop) * k)
            since += 1
        mult.append(m)
    return [b"".join(clamp((v * mult[i][f] for v in base[f][3 * i:3 * i + 3])) for i in range(tree.leds)) for f in range(F)]


def ember(tree, seconds=20):
    """Coals in a fireplace: deep reds and oranges, uneven brightness, a stronger slow flicker."""
    return gold_glow(tree, seconds=seconds, lo=0.22, hi=0.55, depth=0.35, seed=51, palette=EMBERS)


def harvest_glow(tree, seconds=20):
    """A harvest table's colors: deep red, rust, pumpkin, gold and amber, breathing gently."""
    return gold_glow(tree, seconds=seconds, lo=0.26, hi=0.5, depth=0.22, seed=91, palette=HARVEST)
