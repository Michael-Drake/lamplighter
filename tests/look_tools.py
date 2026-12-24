"""What the tests of the looks and the styles share: the pretend trees, and ways to read frames.

A frame is bytes, three a bulb (red, green, blue), in the order of the string."""
import datetime
import hashlib
import json
import os
from unittest import mock

from lamplighter.engine import looks, rules, settings
from lamplighter.engine.styles import strings as style_strings

TREES = tuple(looks.STRINGS)
FIR, SPRUCE, CEDAR = (looks.get_string(t) for t in ("fir", "spruce", "cedar"))
OFF = bytes(3)

NIGHT = datetime.date(2037, 12, 13)     # the candle strings are wound afresh each night: the tests' night


def on_night(night=NIGHT):
    """A patch that makes it `night` for every look built under it."""
    return mock.patch.object(style_strings, "tonight", lambda now=None: night)


def frames_of(lk, tree=FIR, n=looks.STREAM_DIGEST_FRAMES):
    """A looped look's frames, or the first n of a streamed one."""
    fr = lk.build(tree)
    return looks.first_frames(fr, n) if looks.is_stream(fr) else fr


def draft(style, **settings_):
    """A look of the style with these settings, as somebody would write it in looks.json."""
    return looks.draft_look({"name": "a draft", "style": style, "settings": settings_})


def digest(frames):
    return hashlib.sha256(b"".join(frames)).hexdigest()[:24]


def px(frame, i):
    """Bulb i's three bytes."""
    return frame[3 * i:3 * i + 3]


def column(frames, i):
    """Bulb i's three bytes in every frame."""
    return [f[3 * i:3 * i + 3] for f in frames]


def pixels(frame):
    """The three bytes of every bulb."""
    return [frame[k:k + 3] for k in range(0, len(frame), 3)]


def lit_runs(col, lit):
    """The lengths in frames of a bulb's stretches at color `lit`, the end of the loop joined to its start.
    [] for a bulb that never shows it, or never anything else."""
    on = [c == lit for c in col]
    if all(on) or not any(on):
        return []
    start, runs, n = on.index(False), [], 0
    for k in range(len(on)):
        if on[(start + k) % len(on)]:
            n += 1
        elif n:
            runs.append(n)
            n = 0
    return runs + ([n] if n else [])


def heights(tree):
    """Each bulb's height on the tree, 0 at the bottom to 1."""
    ys = [c[1] for c in looks.tree_coords(tree)]
    lo, hi = min(ys), max(ys)
    return [(y - lo) / (hi - lo) for y in ys]


def starter_doc(name):
    with open(os.path.join(settings.STARTER, name)) as fh:
        return json.load(fh)


def starter_rules():
    return rules.load(os.path.join(settings.STARTER, "rules.json"))
