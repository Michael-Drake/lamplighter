"""A string's own bulb map, as the engine draws on it.

The Twinkly app makes the map with the phone's camera and stores it on the string, one {x, y, z} per bulb in
wire order. The engine wants x and z from -1 to 1 around the trunk and y from 0 (bottom) to 1 (top). A map made
from one side only ("2d") has no depth. A string that was never mapped says "linear", says the map was made up
("synthesized"), or gives points that are all in one place.
"""
import math

NEAR = 1e-6


def read(doc, leds):
    """The answer of /led/layout/full -> [{x, y, z}], or None: this string has never been mapped."""
    points = doc.get("coordinates") if isinstance(doc, dict) else None
    if not isinstance(points, list) or len(points) != leds or doc.get("source") == "linear" or doc.get("synthesized") is True:
        return None
    try:
        got = [tuple(float(p.get(k, 0)) for k in "xyz") for p in points]
    except (AttributeError, TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for p in got for v in p):
        return None
    xs, ys, zs = zip(*got)
    low, tall = min(ys), max(ys) - min(ys)
    wide = max(max(abs(v) for v in xs), max(abs(v) for v in zs))
    if tall < NEAR or max(xs) - min(xs) < NEAR:          # a line, or one point: no tree has that shape
        return None
    if doc.get("source") == "2d" or max(zs) - min(zs) < NEAR:
        middle = (max(xs) + min(xs)) / 2
        xs = [x - middle for x in xs]
        wide = max(abs(x) for x in xs)
        zs = _depth(xs, [(y - low) / tall for y in ys])
    scale = 1.0 if 0.5 <= wide <= 1.0 else 1.0 / wide     # most strings fill -1 to 1 already: left as they are
    return [{"x": x * scale, "y": (y - low) / tall, "z": z * scale} for x, y, z in zip(xs, ys, zs)]


def _depth(xs, ys):
    """z for a map seen from the front: a string is wound around the tree, so a stretch of wire that runs to the
    right is taken to be in front and one that runs to the left behind, each as deep as the tree is wide there."""
    rows = 12
    reach = [NEAR] * rows
    for x, y in zip(xs, ys):
        k = min(rows - 1, int(y * rows))
        reach[k] = max(reach[k], abs(x))
    n, out = len(xs), []
    for i, (x, y) in enumerate(zip(xs, ys)):
        r = reach[min(rows - 1, int(y * rows))]
        right = xs[min(n - 1, i + 3)] - xs[max(0, i - 3)] >= 0
        out.append((1 if right else -1) * math.sqrt(max(0.0, r * r - x * x)))
    return out
