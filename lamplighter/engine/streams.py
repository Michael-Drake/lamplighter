"""Streams: which looks can only be streamed, and what to stream for a look.

A look's build() returns either a list of frames (a loop, which can be saved as a movie) or a
generator (a stream: a simulation with no loop, most never ending). This module tells them apart and
picks a look's endless form when it has one.
"""
import functools, itertools

from lamplighter.engine.styles.night import starry_night, starry_stream

# A string stores at most its movie_frames frames across all saved movies (trees.STRINGS).
# STREAM_ONLY: looks whose build() is a GENERATOR (a simulation: Drift, Strings, Shuffle; their entry's style
# is one of drafts.STREAM_STYLES, and library.load() fills this set from settings/looks.json). They have no loop
# and most never end, so they can only be streamed (the player, the on-screen viewer);
# strings/device.py's upload refuses them. tests/test_looks.py checks that this set is exactly the
# generator looks. Their digests cover the first STREAM_DIGEST_FRAMES frames.
STREAM_ONLY = set()
STREAM_DIGEST_FRAMES = 1200   # 60 s: the leaf drifts' first leaves let go at 20 s and land by about 50 s


def is_stream(frames):
    """True when a build() result is a stream (generator), not a list of frames to loop."""
    return not isinstance(frames, (list, tuple))


def first_frames(frames, n):
    """The first n frames of a build() result, list or stream (fewer if a finite stream ends)."""
    return list(itertools.islice(iter(frames), n))


# STREAMED ENDLESS. A looped look whose builder is listed here has a second,
# never-ending form that is used whenever the look is STREAMED (the player, the on-screen viewer):
# Starry Night and other "night sky" looks. Its build() stays the loop, which is what is saved on a
# string (the movie, the fallback) and what the frame digests cover. builder -> (stream builder, the
# keyword settings the stream takes; a look built with any other setting stays a loop).
STREAMED_AS = {starry_night: (starry_stream, frozenset(["seconds", "star_share", "gold_share", "shots",
                                                       "sky", "stars"]))}


def stream_build(lk, tree):
    """What to stream for Look `lk` on string `tree`: its endless form when it has one (STREAMED_AS),
    else build(tree)."""
    fn, kw = lk.build, {}
    if isinstance(fn, functools.partial) and not fn.args:
        fn, kw = fn.func, dict(fn.keywords)
    try:
        live, takes = STREAMED_AS.get(fn, (None, ()))
    except TypeError:                     # an unhashable builder: never in the table
        live = None
    if live is None or set(kw) - set(takes):
        return lk.build(tree)
    return live(tree, **kw)


def fills(lk):
    """True for a look that begins empty and fills as it plays (Snowdrift, and drafts of its style): its builder
    takes `skip`, so it can be shown part filled (stream_from)."""
    return bool(getattr(getattr(lk.build, "func", lk.build), "fills", False))


def stream_from(lk, tree, start):
    """(stream_build's frames, the number of the first one): from `start` for a look that fills, else from 0."""
    if start and fills(lk):
        return lk.build(tree, skip=start), start
    return stream_build(lk, tree), 0
