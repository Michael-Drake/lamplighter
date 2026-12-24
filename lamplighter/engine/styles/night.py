"""Night sky: a midnight-blue sky with slow swirls (camera map), shimmering stars and shooting stars.
starry_night() is a loop, which can be saved on a string as a movie. starry_stream() is the same sky as
an endless stream that never repeats, and is what plays when the look is streamed (streams.STREAMED_AS)."""
import math
import random

from lamplighter.engine.named_colors import WHITE
from lamplighter.engine.trees import FPS, clamp, top_down_path, tree_coords


def _starry_stars(tree, rng, star_share, gold_share, star_white, star_gold):
    """One star field: bulb -> (color, brightness, shimmer speed, shimmer phase)."""
    st = {}
    for i in rng.sample(range(tree.leds), int(tree.leds * star_share)):
        col = star_gold if rng.random() < gold_share else star_white
        st[i] = (col, rng.uniform(0.35, 0.9), rng.choice((3, 4, 5, 6, 7)), rng.uniform(0, 2 * math.pi))
    return st


def _starry_path(rng, path, ang_of, lo_start):
    """(first path index, length in bulbs) for one shooting star: a stretch of the spiral below the very
    top, 70-150 degrees round the tree, at most 45 bulbs, at least 8."""
    p0 = rng.randrange(lo_start, max(lo_start + 1, len(path) - 50))
    limit = math.radians(rng.uniform(70, 150))
    turned, length = 0.0, 0
    while p0 + length + 1 < len(path) and length < 45:
        d = (ang_of[p0 + length + 1] - ang_of[p0 + length] + math.pi) % (2 * math.pi) - math.pi
        if turned + abs(d) > limit:
            break
        turned += abs(d)
        length += 1
    return p0, max(length, 8)


STARRY_TAIL, STARRY_FADE = 12, 24   # tail bulbs; frames for the tail to fade after the head stops


def _starry_frame(co, path, dark, light, swirl, shimmer, layers, shoot, f):
    """Frame `f` as bytes. swirl: turns the sky has made; shimmer: shimmer periods gone by; layers:
    [(star field, weight 0-1)]; shoot: [(start frame, path index, length in bulbs, frames it runs)]."""
    tail, fade = STARRY_TAIL, STARRY_FADE
    cols = []
    for i, (ang, y, *_) in enumerate(co):
        v = 0.5 + 0.5 * math.sin(2 * math.pi * (ang / (2 * math.pi) + 1.3 * y - swirl))
        v = v ** 2  # thinner, softer bright swirls
        sky = tuple(d + (l - d) * v for d, l in zip(dark, light))
        for st, w in layers:
            if w > 0 and i in st:
                col, br, k, ph = st[i]
                a = br * (0.7 + 0.3 * math.sin(k * 2 * math.pi * shimmer + ph))
                # the star replaces the sky: blended over the blue, a gold star turns pink
                star = tuple(c * a for c in col)
                sky = star if w >= 1 else tuple(sk + (sc - sk) * w for sk, sc in zip(sky, star))
        cols.append(sky)
    for s0, p0, length, run in shoot:
        k = f - s0
        if 0 <= k < run + fade:
            head = min(k, run) * length / run
            out = 1.0 if k < run else max(0.0, 1 - (k - run) / fade)
            for j in range(int(max(0, head - tail)), int(head) + 1):
                d = head - j
                if 0 <= d <= tail and p0 + j < len(path):
                    a = (1 - d / tail) ** 1.2 * out
                    i = path[p0 + j]
                    cols[i] = tuple(c + (w - c) * a for c, w in zip(cols[i], WHITE))
    return b"".join(clamp(c) for c in cols)


def starry_night(tree, seconds=60, star_share=0.125, gold_share=0.35, shots=6, star_sets=1, star_every=None, star_fade=10,
                 sky=((0, 0, 24), (0, 14, 62)), stars=((255, 215, 160), (255, 85, 0))):
    """A sky with slow swirls that turn once in 20 s, shimmering white and gold stars, and shooting stars.
    A loop of `seconds` (a multiple of 20 keeps it seamless) with `shots` shooting stars, each on its own
    stretch of the spiral.
    star_share: the share of bulbs that are stars; gold_share: the share of the stars that are gold.
    sky: its dark and light blue; stars: the white and the gold.
    star_sets > 1: that many star fields in turn, each for `star_every` seconds, cross-fading over
    `star_fade` seconds."""
    co = tree_coords(tree)
    path = top_down_path(tree)
    F = FPS * seconds
    rng = random.Random(81)
    dark, light = sky
    star_white, star_gold = stars  # the gold has no blue and extra green, since a dim gold drifts red
    stars = _starry_stars(tree, rng, star_share, gold_share, star_white, star_gold)
    sets = [stars] + [_starry_stars(tree, rng, star_share, gold_share, star_white, star_gold) for _ in range(star_sets - 1)]
    ang_of = [co[i][0] for i in path]
    lo_start = int(len(path) * 0.15)  # skip the very top, where a lap is only a few bulbs
    shoot = []  # (start frame, path index, length in bulbs, run frames)
    slot = F // shots
    for n in range(shots):
        start = n * slot + rng.randrange(0, max(1, slot - 60))
        p0, length = _starry_path(rng, path, ang_of, lo_start)
        shoot.append((start, p0, length, rng.randint(14, 20)))
    frames = []
    for f in range(F):
        t = f / F
        sec = f / FPS
        if star_sets > 1:
            cur = int(sec // star_every) % star_sets
            into = sec - (sec // star_every) * star_every
            w_new = min(1.0, into / star_fade)
            layers = [(sets[cur], w_new), (sets[(cur - 1) % star_sets], 1 - w_new)]
        else:
            layers = [(stars, 1.0)]
        frames.append(_starry_frame(co, path, dark, light, t * seconds / 20, t, layers, shoot, f))
    return frames


def _starry_plan(tree, rng, seconds=60, star_share=0.125, gold_share=0.35, shots=6, star_every=600, star_fade=10,
                 stars=((255, 215, 160), (255, 85, 0))):
    """The endless sky's schedule, one item per frame, forever: (frame, layers, shooting stars), as
    _starry_frame takes them. One shooting star comes in each slot of seconds / shots, at a random time
    in it (so never two at once at the default rate), on a fresh random path. Every `star_every` seconds
    a fresh star field fades in over `star_fade` seconds while the old one fades to sky. It is separate
    from the drawing so that hours of it can be checked quickly."""
    co = tree_coords(tree)
    path = top_down_path(tree)
    star_white, star_gold = stars
    ang_of = [co[i][0] for i in path]
    lo_start = int(len(path) * 0.15)  # skip the very top, as the loop does
    slot = FPS * seconds // shots if shots > 0 else None
    cur, prev, field = _starry_stars(tree, rng, star_share, gold_share, star_white, star_gold), None, 0
    shoot, n = [], 0
    f = -1
    while True:
        f += 1
        sec = f / FPS
        now = int(sec // star_every)
        if now > field:                    # a fresh field: the old one fades to sky as it fades in
            prev, field = cur, now
            cur = _starry_stars(tree, rng, star_share, gold_share, star_white, star_gold)
        if prev is None:
            layers = [(cur, 1.0)]
        else:
            w_new = min(1.0, (sec - field * star_every) / star_fade)
            layers = [(cur, w_new), (prev, 1 - w_new)]
            if w_new >= 1:
                prev = None
        while slot and n * slot <= f:      # plan the shooting star for each slot as it opens
            start = n * slot + rng.randrange(0, max(1, slot - 60))
            p0, length = _starry_path(rng, path, ang_of, lo_start)
            shoot.append((start, p0, length, rng.randint(14, 20)))
            n += 1
        shoot = [s for s in shoot if f - s[0] < s[3] + STARRY_FADE]
        yield f, layers, shoot


def starry_stream(tree, seconds=60, star_share=0.125, gold_share=0.35, shots=6, star_every=600, star_fade=10,
                  sky=((0, 0, 24), (0, 14, 62)), stars=((255, 215, 160), (255, 85, 0)), seed=None):
    """starry_night() as a generator that never ends and never repeats: the same swirls, colors and
    shimmer, but the shooting stars come at random times on fresh paths, and the stars move every
    `star_every` seconds. seed None: another stream every time it is built, so each tree gets its own."""
    co = tree_coords(tree)
    path = top_down_path(tree)
    dark, light = sky
    plan = _starry_plan(tree, random.Random(seed), seconds, star_share, gold_share, shots, star_every, star_fade, stars)
    for f, layers, shoot in plan:
        sec = f / FPS
        yield _starry_frame(co, path, dark, light, sec / 20, sec / seconds, layers, shoot, f)
