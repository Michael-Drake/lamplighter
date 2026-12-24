"""Invented tree shapes: where each bulb would sit on a cone, for a string with no bulb map of its own.

The wire is hung in one common way for a long string: it starts half way
up, winds down the lower branches, runs straight back up, then winds on to the top. x and z are -1 to 1,
y is 0 at the bottom and 1 at the top, one point per bulb in wire order.
"""
import functools, math, random

# the starter set's example trees: bulbs, share of the wire on the lower half, share running back up, laps below, laps above, seed
EXAMPLES = {"fir": (400, 0.45, 0.06, 4, 7, 1), "spruce": (600, 0.46, 0.05, 5, 9, 2), "cedar": (200, 0.44, 0.07, 4, 6, 3)}


def coordinates(leds, lower, back, laps_below, laps_above, seed):
    rng = random.Random(seed)
    down, run = max(1, int(leds * lower)), int(leds * back)
    up = leds - down - run
    middle, out = 0.42, []

    def bulb(y, angle, depth=0.0):
        reach = (1 - 0.93 * y) * rng.uniform(0.86 - depth, 1.0 - depth)       # a cone, some bulbs deeper in the branches
        return [reach * math.cos(angle), y + rng.uniform(-0.008, 0.008), reach * math.sin(angle)]
    for i in range(down):
        # the cone is wider below, so equal lengths of wire drop more slowly there
        t = i / max(1, down - 1)
        out.append(bulb(middle * (1 - t) ** 1.15, 2 * math.pi * laps_below * t))
    for i in range(run):
        out.append(bulb(middle * (i + 1) / (run + 1), 0.0, 0.15))
    for i in range(up):
        t = i / max(1, up - 1)
        out.append(bulb(middle + (1 - middle) * (1 - math.sqrt(1 - 0.985 * t)) / (1 - math.sqrt(0.015)),
                        -2 * math.pi * laps_above * t))
    wide = max(max(abs(p[0]), abs(p[2])) for p in out) or 1.0
    low, high = min(p[1] for p in out), max(p[1] for p in out)
    return [{"x": round(p[0] / wide, 4), "y": round((p[1] - low) / ((high - low) or 1.0), 4), "z": round(p[2] / wide, 4)} for p in out]


@functools.lru_cache(maxsize=64)
def cone(leds):
    """The shape of a string of `leds` bulbs with no map: always the same one."""
    return coordinates(leds, 0.45, 0.06, max(2, round(leds / 100)), max(3, round(leds / 65)), leds)


@functools.lru_cache(maxsize=8)
def made_up(name, leds):
    """The shape of tree `name` when its string has no map: an example tree's own, else the cone."""
    how = EXAMPLES.get(name)
    return coordinates(*how) if how and how[0] == leds else cone(leds)
