"""Sparkle: bulbs flash at random times and fade back to a base color. Loops of frames.

sparkle() is the general builder, and the one to use for a new look. red_sparkles() and gold_on_green()
do the same for one look family each, and draw their random numbers in another order: they stay because
a kept look's pixels never change."""
import random

from lamplighter.engine.trees import FPS, clamp


def red_sparkles(tree, seconds=20, green=150, per_bulb=(1, 3), length=(6, 14), sparkle_frac=1.0, steady=None):
    """Red sparkles on a green tree; `green` is the green's level, 0 for a dark tree.
    sparkle_frac < 1: only that share of bulbs sparkle; the rest hold `steady`."""
    F = FPS * seconds
    rng = random.Random(1)
    if sparkle_frac >= 1:
        sparklers = set(range(tree.leds))
    else:
        sparklers = set(random.Random(7).sample(range(tree.leds), int(tree.leds * sparkle_frac)))
    # each bulb gets a few sparkles at random times; the fade wraps, so the loop is seamless
    events = []
    for i in range(tree.leds):
        for _ in range(rng.randint(*per_bulb)):
            ev = (i, rng.randrange(F), rng.randint(*length))  # bulb, start, length
            if i in sparklers:
                events.append(ev)
    frames = []
    level = [[0.0] * tree.leds for _ in range(F)]
    for i, s, L in events:
        for k in range(L):
            f = (s + k) % F
            a = 1.0 if k == 0 else (1 - k / L) ** 2  # flash then fade
            level[f][i] = max(level[f][i], a)
    for f in range(F):
        buf = bytearray()
        for i in range(tree.leds):
            if i not in sparklers:
                buf += clamp(steady)
                continue
            a = level[f][i]
            # The sparkle is pure red. Green drops out three times as fast as red leaves, so the fade
            # does not pass through a muddy yellow.
            r = 255 * a
            g = green * max(0.0, 1 - 3 * a)
            buf += clamp((r, g, 0))
        frames.append(bytes(buf))
    return frames


def gold_on_green(tree, seconds=20, per_bulb=(3, 5), length=(10, 22)):
    """An evergreen: steady deep green with slow gold twinkles, each fading in and out."""
    F = FPS * seconds
    rng = random.Random(61)
    base = (0, 110, 0)
    gold = (255, 72, 6)
    level = [[0.0] * tree.leds for _ in range(F)]
    for i in range(tree.leds):
        for _ in range(rng.randint(*per_bulb)):
            s, L = rng.randrange(F), rng.randint(*length)
            for k in range(L):
                a = 1 - abs(2 * k / L - 1)  # rise then fall
                f = (s + k) % F
                level[f][i] = max(level[f][i], a)
    frames = []
    for f in range(F):
        buf = bytearray()
        for i in range(tree.leds):
            a = level[f][i]
            buf += clamp(tuple(b + (g - b) * a for b, g in zip(base, gold)))
        frames.append(bytes(buf))
    return frames


# How a flash fades back to its base: an exponent on the fade for each of red, green and blue.
# "linear" blends the three alike. "warm" lets blue leave first, then green, red last (white, cream,
# yellow-gold, gold), the way a warm bulb cools: a white flash over gold then never passes through
# pink, as the linear blend does half way, nor through blue-green.
FADE_COLORS = {"linear": (1.0, 1.0, 1.0), "warm": (1.0, 1.6, 3.0)}
HOLD_MAX = 40   # the most frames a look may ask a flash to hold at full (2 s)


def sparkle(tree, flash, base=(0, 0, 0), per_bulb=(1, 3), length=(6, 14), share=1.0, steady=None, fade="flash",
            seconds=20, seed=1, fade_color="linear", hold=0):
    """Bulbs flash `flash` at random times and fade back to `base`.

    per_bulb: how many flashes a bulb gets in a loop, and length: frames a flash lasts, each (low, high).
    fade: "flash" pops to full, then fades; "soft" rises, then falls. fade_color: see FADE_COLORS.
    hold: extra frames the peak stays at full before the fade (0: one frame).
    share < 1: only that share of bulbs flash, and the rest hold `steady` (default `base`).
    The fades wrap round the end, so the loop is seamless."""
    F = FPS * seconds
    rng = random.Random(seed)
    if share >= 1:
        sparklers = set(range(tree.leds))
    else:
        sparklers = set(random.Random(seed + 6).sample(range(tree.leds), int(tree.leds * share)))
    held = steady if steady is not None else base
    level = [[0.0] * tree.leds for _ in range(F)]
    for i in sorted(sparklers):
        for _ in range(rng.randint(*per_bulb)):
            s, L = rng.randrange(F), rng.randint(*length)
            if fade == "soft":
                env = [1 - abs(2 * k / L - 1) for k in range(L)]
                peak = L // 2
            else:
                env = [1.0 if k == 0 else (1 - k / L) ** 2 for k in range(L)]
                peak = 0
            if hold:
                env = env[:peak] + [1.0] * (hold + 1) + env[peak + 1:]
            for k, a in enumerate(env):
                f = (s + k) % F
                level[f][i] = max(level[f][i], a)
    curve = FADE_COLORS[fade_color]
    frames = []
    for f in range(F):
        buf = bytearray()
        for i in range(tree.leds):
            if i not in sparklers:
                buf += clamp(held)
                continue
            a = level[f][i]
            if fade_color == "linear":
                buf += clamp(tuple(b + (c - b) * a for b, c in zip(base, flash)))
            else:
                buf += clamp(tuple(b + (c - b) * a ** p for b, c, p in zip(base, flash, curve)))
        frames.append(bytes(buf))
    return frames
