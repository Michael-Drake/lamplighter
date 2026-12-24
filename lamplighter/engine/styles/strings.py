"""Strings: the tree dressed in strings of old-fashioned bulbs, some strings blinking as a whole.
Generators, which are streamed.

warm_strings() drapes strings over patches of the tree, or wraps them round it.

candle_strings() winds strings round the tree end to end, as a person would by hand. The strings are
all one length, so a bigger tree has more of them; the winding is a little uneven, and the strings that
blink sit in different places on each tree. The layout (winding()) comes from the tree's name and the
date of the night, so every night has its own and a restart the same evening plays the same one. The
beats of the blinking are the same on every tree and every night."""
import collections
import itertools
import math
import random

from lamplighter.engine import trees
from lamplighter.engine.named_colors import CLEAR_MATCH
from lamplighter.engine.night import tonight
from lamplighter.engine.trees import FPS, clamp, tree_coords


def warm_strings(tree, seconds=None, strings=10, blink_share=1 / 3, level=0.55, warm=(255, 120, 32), seed=301,
                 even=False, blink_seed=None, layout="patches", laps=6, pattern=None, string_colors=None,
                 pass_colors=None):
    """Short strings of bulbs, of which `blink_share` blink: the whole string goes hard off and hard on, on
    its own uneven beat.

    seconds: how long it runs, None for ever. strings: how many, sharing the bulbs evenly.
    layout: "patches" drapes each string over its own patch of the tree. "wrap" winds the steady strings
    round the tree in `laps` laps, then the blinking ones between them, so bands of steady and blinking
    alternate from top to bottom.
    level: the brightness. even: all bulbs alike; otherwise each has its own shade, as old bulbs do.
    blink_seed: picks other strings to blink ("patches" only).
    Color: `warm` for every bulb; or `pattern`, repeating along each string; or `string_colors`, one a
    string in turn; or `pass_colors`, (steady strings, blinking strings)."""
    co = tree_coords(tree)
    F = int(FPS * seconds) if seconds else None
    rng = random.Random(seed)
    ys = [c[1] for c in co]
    y0, y1 = min(ys), max(ys)
    hn = [(y - y0) / (y1 - y0) for y in ys]
    ang = [c[0] for c in co]
    # patches: height tiers with equal bulb counts, each tier split round the tree into sectors
    tiers = 3
    per_tier = [strings // tiers + (1 if k < strings % tiers else 0) for k in range(tiers)]
    by_h = sorted(range(tree.leds), key=lambda i: hn[i])
    which = [0] * tree.leds
    sid, start = 0, 0
    for k in range(tiers):
        tier = by_h[start:start + tree.leds // tiers if k < tiers - 1 else tree.leds]
        start += tree.leds // tiers
        off = rng.uniform(0, 2 * math.pi)                 # so the sectors do not line up from tier to tier
        tier.sort(key=lambda i: (ang[i] - off) % (2 * math.pi))
        n = per_tier[k]
        for q, i in enumerate(tier):
            which[i] = sid + q * n // len(tier)
        sid += n
    brng = random.Random(blink_seed) if blink_seed is not None else rng
    blinkers = set(brng.sample(range(strings), max(1, round(strings * blink_share))))
    if layout == "wrap":
        # Two spirals of the same pitch, one of steady strings and one of blinking ones.
        w = [laps * (1 - hn[i]) + (ang[i] + math.pi) / (2 * math.pi) for i in range(tree.leds)]
        nb = max(1, round(strings * blink_share))
        ns = strings - nb
        blink_pass = sorted((i for i in range(tree.leds) if w[i] % 1 >= 1 - blink_share), key=lambda i: w[i])
        solid_pass = sorted((i for i in range(tree.leds) if w[i] % 1 < 1 - blink_share), key=lambda i: w[i])
        place = {}
        for q, i in enumerate(solid_pass):
            which[i] = q * ns // len(solid_pass)
            place[i] = q
        for q, i in enumerate(blink_pass):
            which[i] = ns + q * nb // len(blink_pass)
            place[i] = q
        blinkers = set(range(ns, strings))
    shade = [1.0 if even else 0.88 + 0.12 * rng.random() for _ in range(tree.leds)]
    if layout != "wrap":
        place = {i: i for i in range(tree.leds)}
    color = [pattern[place[i] % len(pattern)] if pattern else warm for i in range(tree.leds)]
    if string_colors:                                   # the blinking strings begin on the second color
        first_blink = min(blinkers) if blinkers else strings
        color = [string_colors[(which[i] - (first_blink - 1 if which[i] >= first_blink else 0)) % len(string_colors)]
                 for i in range(tree.leds)]
    if pass_colors:
        color = [pass_colors[1] if which[i] in blinkers else pass_colors[0] for i in range(tree.leds)]
    base = [tuple(v * level * shade[i] for v in color[i]) for i in range(tree.leds)]
    # each blinking string has its own uneven beat, as a string with a blinker bulb does
    state = {s: [True, rng.uniform(0, 3.0), 1.0] for s in blinkers}  # on?, seconds left, current level
    f = -1
    while F is None or f + 1 < F:
        f += 1
        for s in blinkers:
            st = state[s]
            st[1] -= 1 / FPS
            if st[1] <= 0:
                st[0] = not st[0]
                st[1] = rng.uniform(1.0, 3.0) if st[0] else rng.uniform(0.6, 1.5)
            st[2] = 1.0 if st[0] else 0.0
        yield b"".join(clamp(tuple(v * (state[which[i]][2] if which[i] in blinkers else 1.0) for v in base[i]))
                       for i in range(tree.leds))


WOUND_BULBS = 40               # bulbs on every string: 5 strings on a tree of 200 bulbs, 25 on one of 1000
WOUND_BLINK_SHARE = 0.4        # of the strings: 2 of 5, 10 of 25
WOUND_LAP_BULBS = (32, 40)     # bulbs to one trip round, on average: sets how many times round
WOUND_UNEVEN = 0.3             # the gap from one turn to the next is up to this much wider or tighter
PLACES_ALL, PLACES_DRAWN = 18, 200
WOUND_STEADY_RUN = 3           # at most this many steady strings in a row, so the blinkers are spread over the tree

# laps, direction (+1 / -1), start (turns): the winding. along: each bulb's place on it, in turns from the top.
# which: each bulb's string, 0 at the top. blinkers: the strings that blink, top to bottom.
Winding = collections.namedtuple("Winding", "laps direction start along which blinkers")


def blinker_places(strings):
    """Every way to put the blinkers on `strings` strings in a line, no two side by side and no more than
    WOUND_STEADY_RUN steady ones in a row. Shuffled, always the same way. On a tree of more than PLACES_ALL
    strings there are too many ways to list: PLACES_DRAWN of them, drawn."""
    n, rng = round(strings * WOUND_BLINK_SHARE), random.Random("Candle Strings")

    def good(p):
        steady = [b - a - 1 for a, b in zip((-1,) + p, p + (strings,))]
        return min(steady[1:-1], default=1) >= 1 and max(steady) <= WOUND_STEADY_RUN
    if strings <= PLACES_ALL:
        out = [p for p in itertools.combinations(range(strings), n) if good(p)]
        rng.shuffle(out)
        return out
    out = []
    while len(out) < PLACES_DRAWN:
        gaps = [0] + [1] * (n - 1) + [0]               # steady strings before, between and after the blinkers
        for _ in range(strings - n - (n - 1)):
            k = rng.choice([k for k, g in enumerate(gaps) if g < WOUND_STEADY_RUN])
            gaps[k] += 1
        out.append(tuple(sum(gaps[:k + 1]) + k for k in range(n)))
    return out


def winding(tree, night=None):
    """The Winding of candle_strings() on `tree` for `night` (a date; default tonight). One line goes round
    the tree from top to bottom, its turns a little unevenly spaced. A bulb belongs to the turn nearest to it
    in height at its own angle, which gives its place along the line; every WOUND_BULBS bulbs along it are
    one string."""
    night = night or tonight()
    rng = random.Random("Candle Strings/%s/%s" % (tree.name, night.isoformat()))
    co = tree_coords(tree)
    # Depth, 0 at the top to 1. The scale leaves out the highest and lowest 1% of the bulbs, which may
    # lie far from the rest. Those bulbs count as at the very end.
    ys = sorted(c[1] for c in co)
    y0, y1 = ys[tree.leds // 100], ys[-1 - tree.leds // 100]
    depth = [min(1.0, max(0.0, (y1 - c[1]) / (y1 - y0))) for c in co]
    laps = tree.leds / rng.uniform(*WOUND_LAP_BULBS)
    direction, start = 1 if rng.random() < 0.5 else -1, rng.random()
    # at[j]: the line's depth after j - 1 turns (one spare turn above the top, two below the bottom)
    at = [0.0]
    for _ in range(int(laps) + 4):
        at.append(at[-1] + rng.uniform(1 - WOUND_UNEVEN, 1 + WOUND_UNEVEN))

    def line(turns):
        j = int(turns + 1)
        return at[j] + (at[j + 1] - at[j]) * (turns + 1 - j)

    top, length = line(0.0), line(laps) - line(0.0)
    along = []
    for c, d in zip(co, depth):
        turn = (direction * c[0] / (2 * math.pi) - start) % 1
        along.append(min((turn + k for k in range(-1, int(laps) + 2)),
                         key=lambda u: abs((line(u) - top) / length - d)))
    which = [0] * tree.leds
    for q, i in enumerate(sorted(range(tree.leds), key=lambda i: (along[i], i))):
        which[i] = q // WOUND_BULBS
    # The blinkers' places are taken in turn, not drawn at random: no two trees share them on the same night, and
    # no tree has the same ones two nights running.
    places = blinker_places(tree.leds // WOUND_BULBS)
    pick = places[(len(trees.STRINGS) * night.toordinal() + list(trees.STRINGS).index(tree.name)) % len(places)]
    return Winding(laps, direction, start, along, which, pick)


def blink_beats(n):
    """The beats of n blinking strings, as a stream of tuples of True (on) and False, one a frame: the same
    on every tree and every night. The first four are the beats of warm_strings() at its default seed; each
    four more come from the next seed."""
    groups = []
    for seed in range(301, 301 + (n + 3) // 4):
        rng = random.Random(seed)
        for _ in range(3):                                   # the draws warm_strings() makes before the beat
            rng.uniform(0, 1)
        rng.sample(range(10), 4)
        groups.append((rng, [[True, rng.uniform(0, 3.0)] for _ in range(4)]))      # on?, seconds left
    while True:
        for rng, state in groups:
            for st in state:
                st[1] -= 1 / FPS
                if st[1] <= 0:
                    st[0] = not st[0]
                    st[1] = rng.uniform(1.0, 3.0) if st[0] else rng.uniform(0.6, 1.5)
        yield tuple(st[0] for _, state in groups for st in state)[:n]


def candle_strings(tree, seconds=None, night=None, warm=CLEAR_MATCH, every_string=False):
    """Strings of WOUND_BULBS bulbs wound round the tree end to end (winding()), all bulbs in the color
    `warm`. WOUND_BLINK_SHARE of the strings blink, each as a whole, hard on and hard off, on its own uneven
    beat; with `every_string`, all of them do, on the same winding.
    The layout is settled when the stream is built, so one that is playing when the night changes, at noon,
    carries on as it is."""
    w = winding(tree, night)
    blinkers = tuple(range(tree.leds // WOUND_BULBS)) if every_string else w.blinkers
    on_px, off_px, n = clamp(warm), bytes(3), tree.leds

    def stream():
        # Only the frame showing is kept: 20 blinkers have 2^20 states, too many to store, and one lasts
        # many frames.
        showing = frame = None
        beats = blink_beats(len(blinkers))
        for lit in beats if seconds is None else itertools.islice(beats, int(FPS * seconds)):
            if lit != showing:
                out = set(s for s, on in zip(blinkers, lit) if not on)
                showing, frame = lit, b"".join(off_px if w.which[i] in out else on_px for i in range(n))
            yield frame
    return stream()
