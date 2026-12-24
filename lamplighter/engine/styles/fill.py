"""Fill and Shuffle: bulbs change color hard, with no fade. Fill turns the whole tree from one color
to another a bulb at a time and back (a loop); Shuffle has bulbs trade colors in pairs, so the mix
never changes (an endless stream). Also the limits on what a look of either may ask for."""
import random

from lamplighter.engine.named_colors import CLASSIC_6_ALT
from lamplighter.engine.trees import FPS, clamp


FILL_REST_MAX = 30   # the most seconds a fill may rest on one color


def fill(tree, colors=((0, 110, 0), (255, 0, 0)), seconds=45, rest=3, seed=1):
    """The whole tree turns from the first of `colors` (A) to the second (B), one bulb at a time.
    Every bulb starts on A and switches to B in a random order at an even rate, the last one as
    `seconds` ends. The tree rests on B for `rest` seconds, runs back to A the same way in another
    random order, and rests on A. A loop of 2 * (seconds + rest) seconds, seamless, since its first
    frame is all A but for one bulb. Every pixel is exactly A or exactly B."""
    a, b = colors
    T, R = int(FPS * seconds), int(round(FPS * rest))
    if T < 1 or R < 0 or a == b:
        raise ValueError("fill needs seconds > 0, rest >= 0 and two different colors")
    rng = random.Random(seed)
    frames = []
    buf = bytearray(clamp(a) * tree.leds)
    for frm, to in ((a, b), (b, a)):
        order = list(range(tree.leds))
        rng.shuffle(order)
        px = clamp(to)
        k = 0
        for f in range(T):
            while k < tree.leds and (k * T) // tree.leds <= f:      # the k-th bulb switches at frame k*T//leds
                i = order[k]
                buf[3 * i:3 * i + 3] = px
                k += 1
            frames.append(bytes(buf))
        frames.extend([frames[-1]] * R)
    return frames


SHUFFLE_COLORS_MAX = 12    # the longest repeating pattern a shuffle takes
SHUFFLE_HOLD = 1.0         # seconds a bulb keeps a color at least, between two of its changes
SHUFFLE_EVERY = (2, 60)    # the least and most `every` may be


def shuffle(tree, colors=None, every=8, seed=1):
    """Bulbs trade colors and the mix never changes. Returns an endless generator that never repeats.

    The string starts as the repeating pattern `colors`. Then pairs of bulbs on two different colors
    swap them in the same frame, so every change gives a bulb a new color, and each color keeps the
    number of bulbs it had in the first frame.
    Pace: a bulb changes about every `every` seconds. The changes due each frame are added to a budget
    that carries over, so they come at an even rate.
    Fairness: the bulb that changes is the one most overdue (its next turn is drawn 0.6-1.4 times
    `every` after its last; the first turns are spread over the first `every` seconds). It takes the
    color it has shown least for that color's share of the tree, near ties broken at random. Its
    partner is a bulb on that color, overdue and short of the first bulb's color. A bulb keeps a color
    for SHUFFLE_HOLD seconds at least."""
    pat = [tuple(c) for c in (colors or CLASSIC_6_ALT)]
    n = tree.leds
    if not pat or len(set(pat)) < 2:
        raise ValueError("shuffle needs a pattern of at least two different colors")
    if not SHUFFLE_EVERY[0] <= every <= SHUFFLE_EVERY[1]:
        raise ValueError("shuffle: every is %g to %g seconds" % SHUFFLE_EVERY)
    palette = sorted(set(pat), key=pat.index)
    K = len(palette)
    px = [clamp(c) for c in palette]
    col = [palette.index(pat[i % len(pat)]) for i in range(n)]
    share = [col.count(k) / float(n) for k in range(K)]
    rng = random.Random(seed)
    period = every * FPS
    hold = int(round(SHUFFLE_HOLD * FPS))
    rate = n / float(period)                       # bulb changes per frame

    def gen():
        by = [set(i for i in range(n) if col[i] == k) for k in range(K)]
        shown = [[0] * K for _ in range(n)]
        for i in range(n):
            shown[i][col[i]] = 1
        visits = [1] * n
        last = [-hold] * n
        due = [rng.uniform(0, period) for _ in range(n)]
        buf = bytearray(b"".join(px[c] for c in col))
        f, budget = 0, 0.0

        def over(i, k):                            # how far bulb i has shown color k above (+) or below (-) its fair share
            return shown[i][k] - visits[i] * share[k]

        def set_color(i, k):
            by[col[i]].discard(i)
            by[k].add(i)
            col[i] = k
            shown[i][k] += 1
            visits[i] += 1
            last[i] = f
            due[i] = f + period * rng.uniform(0.6, 1.4)
            buf[3 * i:3 * i + 3] = px[k]

        def one_swap():
            ready = sorted((i for i in range(n) if f - last[i] >= hold), key=due.__getitem__)
            for a in ready[:8]:
                ka = col[a]
                for kb in sorted((k for k in range(K) if k != ka), key=lambda k: over(a, k) + rng.random() * 0.5):
                    best = None
                    for b in by[kb]:
                        if f - last[b] >= hold:
                            s = due[b] + period * 0.5 * over(b, ka)
                            if best is None or s < best[0]:
                                best = (s, b)
                    if best:
                        b = best[1]
                        set_color(a, kb)
                        set_color(b, ka)
                        return True
            return False

        yield bytes(buf)
        while True:
            f += 1
            budget += rate
            while budget >= 2 and one_swap():
                budget -= 2
            yield bytes(buf)
    return gen()
