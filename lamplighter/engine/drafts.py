"""Looks as data: the styles a look may name, and parsing one look entry (a draft, or a library look
in settings/looks.json) into a Look.

A look entry names a style and its settings. STYLES is every style an entry may point at: the general
ones (repeat, blink, sparkle, ...) and the one-off builders some library looks have to themselves, as
NAMED styles (red sparkles, leaf drift, strings, candle strings, ...), so every library look is an entry.
A color may be written [r, g, b] or by name ("candle", "classic gold"), and a list of colors by a
palette's name (settings/colors.json).

Drafts are entries in settings/looks.json with status "draft", and `lamplighter keep` keeps one. A
separate drafts file, {"drafts": [entry, ...]} at DRAFTS_PATH, may hold more for the on-screen viewer to
show, which reads it at every request (load_drafts).
"""
import collections, functools, json, os

from lamplighter.engine import unknown
from lamplighter.engine.clear_lights import CLEAR_LIGHTS, CLEAR_MODES
from lamplighter.engine.named_colors import CLASSIC6
from lamplighter.engine.styles.blink import BLINK_OFF_FRAMES, BLINK_OFF_SECONDS, BLINK_ON_FRAMES, BLINK_ON_SECONDS, classic6_blink
from lamplighter.engine.styles.chase import BRIGHTER, chase, chaser_over, multi_chase
from lamplighter.engine.styles.drift import drift, leaf_drift
from lamplighter.engine.styles.fill import FILL_REST_MAX, SHUFFLE_COLORS_MAX, SHUFFLE_EVERY, fill, shuffle
from lamplighter.engine.styles.glow import ember, gold_glow, gold_toggle, harvest_glow, toggle
from lamplighter.engine.styles.night import starry_night
from lamplighter.engine.styles.repeat import alternate, blue_test, classic4, speckle, swap
from lamplighter.engine.styles.snowfall import falling_leaves, snowfall
from lamplighter.engine.styles.sparkle import FADE_COLORS, HOLD_MAX, gold_on_green, red_sparkles, sparkle
from lamplighter.engine.styles.strings import candle_strings, warm_strings
from lamplighter.engine.styles.twist import candy_twist, harvest_twist, swirl
from lamplighter.engine.trees import FPS

# A look: a name, how to build its frames, whether it is kept (approved),
# what the tree's built-in lights do under it, its style's label, and a note.
Look = collections.namedtuple("Look", "name build approved clear_lights style note")

# The named colors and palettes a setting may use by name (settings/colors.json; library.load sets
# them). Empty: only [r, g, b] is understood.
NAMED_COLORS = {}
NAMED_PALETTES = {}

# For the pairing rules (rules.py), by draft name: the tags a draft names itself ("tags": ["solid"]),
# and the distinct colors (not black) its settings use, which a rules tag may count ("color_count").
DRAFT_TAGS = {}
DRAFT_COLORS = {}


DRAFTS_PATH = os.environ.get("LAMPLIGHTER_DRAFTS") or os.path.expanduser("~/.config/lamplighter/drafts.json")
DRAFTS_MAX_BYTES = 256 * 1024   # the most of the file we read
DRAFTS_MAX = 100                # the most drafts we list
SECONDS_MAX = 120               # the longest loop a draft may ask for (2400 frames)
CHASE_VARY_MAX = 0.5            # chasers' vary: a pair's speed swings by at most half the pace (never stops)
CHASERS_MAX = 20                # the most chasers on a tree at once (past about 20, near heads run together)
CHASER_TAIL_MAX = 60            # a chaser over's longest tail, in bulbs
SIDE_SWING_MAX = 20             # chasers' side_swing: past this the cap means nothing (about 10 heads)


def _drift_draft(tree, seconds=SECONDS_MAX, **kw):
    """Drift for a draft: the same builder, but its length defaults to the longest loop a draft
    may ask for, not drift()'s 600 s, and the frames are collected into a list so a draft loops."""
    return list(drift(tree, seconds=seconds, **kw))


def _endless_drift(tree, **kw):
    """Snowdrift's engine with no end (the library's Snowdrift): streamed, never a loop."""
    return drift(tree, seconds=None, **kw)


_endless_drift.fills = True          # begins empty and fills as it plays: takes skip (streams.stream_from)


# Setting kinds: color (an RGB list), colors (a list of 1-COLORS_MAX RGB lists), num, int, range (two
# whole numbers, low then high), secs_range (two numbers of seconds, low then high), ints (a list of 1-6
# whole numbers), level (a whole number 0-255), bool, fade ("flash" or "soft"), fade_color ("linear" or
# "warm", FADE_COLORS), hold (extra frames at full, 0-HOLD_MAX), accent ([color, share, low, high]),
# seconds (a whole number 2-SECONDS_MAX), every (seconds between flakes, 0.2-30), sigma (a flake's
# softness, 0.02-0.5), rest (seconds a fill holds one color, 0-FILL_REST_MAX), pattern (shuffle's repeat:
# 2-SHUFFLE_COLORS_MAX colors, at least two different), shuffle_every (seconds between one bulb's changes,
# SHUFFLE_EVERY), scatter (how uneven chasers' launches are, 0-1), vary (how far a pair of chasers' speed
# swings, 0-CHASE_VARY_MAX of the pace), side_swing (the most a side's count of chaser heads may swing,
# 1-SIDE_SWING_MAX), base (chasers': a color, or a pattern as colors), head (a color, or "brighter"), count
# (chasers on the tree at once, 1-CHASERS_MAX), tail (bulbs, 1-CHASER_TAIL_MAX), look (the name of the look
# underneath), sky (one color, or two for a gradient), pair (two colors), strings_layout (STRINGS_LAYOUTS).
# A fill's loop, 2 x (seconds + rest), is at most SECONDS_MAX. A shuffle is an endless stream, like the
# Drift and Strings looks.
#
# style key -> (style label, builder, {setting: kind}, required settings). Styles in STREAM_STYLES
# build a generator (a simulation, streamed, never saved as a movie: streams.STREAM_ONLY).
STYLES = {
    "repeat": ("Repeat", alternate, {"colors": "colors"}, ("colors",)),
    "blink": ("Blink", classic6_blink, {"colors": "colors", "share": "num", "blink_colors": "colors",
                                        "on": "secs_range", "off": "secs_range", "seconds": "seconds",
                                        "pat": "colors"}, ()),
    "speckle": ("Speckle", speckle, {"base": "color", "dot": "color", "share": "num", "seed": "int"},
                ("base", "dot")),
    "swap": ("Swap", swap, {"colors": "colors", "every": "seconds"}, ("colors",)),
    "sparkle": ("Sparkle", sparkle, {"flash": "color", "base": "color", "steady": "color", "share": "num",
                                     "per_bulb": "range", "length": "range", "fade": "fade",
                                     "fade_color": "fade_color", "hold": "hold",
                                     "seconds": "seconds", "seed": "int"}, ("flash",)),
    "toggle": ("Toggle", toggle, {"state_a": "color", "state_b": "color", "flash_a": "color", "flash_b": "color",
                                  "per_bulb": "ints", "start_b_frac": "num", "seconds": "seconds", "seed": "int"},
               ()),
    "glow": ("Glow", gold_glow, {"palette": "colors", "lo": "num", "hi": "num", "depth": "num", "accent": "accent",
                                 "seconds": "seconds", "seed": "int"}, ()),
    "chase": ("Chase", chase, {"base": "color", "head": "color", "seconds": "seconds", "pause": "num",
                               "tail": "int"}, ("base", "head")),
    "chasers": ("Chase", multi_chase, {"base": "base", "head": "head", "seconds": "seconds", "every": "seconds", "count": "count",
                                       "tail": "int", "scatter": "scatter", "vary": "vary",
                                       "side_swing": "side_swing"}, ("base", "head")),
    "chaser over": ("Chase", chaser_over, {"over": "look", "head": "head", "seconds": "seconds", "count": "count",
                                           "tail": "tail", "scatter": "scatter", "vary": "vary",
                                           "side_swing": "side_swing"}, ("over",)),
    "twist": ("Twist", candy_twist, {"colors": "colors", "stripes": "int", "slant": "num", "edge": "num",
                                     "seconds": "seconds"}, ()),
    "swirl": ("Swirl", swirl, {"colors": "colors", "turns": "num", "sharp": "num", "seconds": "seconds"}, ()),
    "snowfall": ("Snowfall", snowfall, {"sky": "color", "snow": "color", "flakes": "int", "sigma": "num",
                                        "seconds": "seconds"}, ()),
    "drift": ("Drift", _drift_draft, {"sky_top": "color", "sky_bottom": "color", "flake_cols": "colors",
                                      "pile_col": "color", "every": "every", "fall": "range", "sigma": "sigma",
                                      "seconds": "seconds", "seed": "int"}, ()),
    "night sky": ("Night Sky", starry_night, {"sky": "colors", "stars": "colors", "star_share": "num",
                                              "gold_share": "num", "shots": "int", "seconds": "seconds",
                                              "star_sets": "int", "star_every": "int"}, ()),
    "fill": ("Fill", fill, {"colors": "colors", "seconds": "seconds", "rest": "rest", "seed": "int"}, ("colors",)),
    "shuffle": ("Shuffle", shuffle, {"colors": "pattern", "every": "shuffle_every", "seed": "int"}, ("colors",)),
    # The named styles: one-off builders, each with the settings its looks use.
    "classic 4": ("Repeat", classic4, {}, ()),
    "red sparkles": ("Sparkle", red_sparkles, {"green": "level", "per_bulb": "range", "length": "range",
                                               "sparkle_frac": "num", "steady": "color", "seconds": "seconds"}, ()),
    "gold on green": ("Sparkle", gold_on_green, {"per_bulb": "range", "length": "range", "seconds": "seconds"}, ()),
    "gold toggle": ("Toggle over Glow (Layer)", gold_toggle, {"seconds": "seconds", "seed": "int"}, ()),
    "ember": ("Glow", ember, {"seconds": "seconds"}, ()),
    "harvest glow": ("Glow", harvest_glow, {"seconds": "seconds"}, ()),
    "harvest twist": ("Twist", harvest_twist, {"seconds": "seconds", "slant": "num", "edge": "num"}, ()),
    "falling leaves": ("Snowfall", falling_leaves, {"seconds": "seconds"}, ()),
    "snowdrift": ("Drift", _endless_drift, {"stick": "num", "pile_level": "num", "seed": "int"}, ()),
    "leaf drift": ("Drift", leaf_drift, {"sky": "sky", "sky2": "pair", "seed": "int"}, ()),
    "strings": ("Strings", warm_strings, {"blink_share": "num", "warm": "color", "level": "num", "even": "bool",
                                          "blink_seed": "int", "layout": "strings_layout", "pattern": "colors",
                                          "string_colors": "colors", "pass_colors": "pair"}, ()),
    "candle strings": ("Strings", candle_strings, {"warm": "color", "every_string": "bool"}, ()),
    "blue test": ("test card", blue_test, {}, ()),
}
# The named styles: each was made for one look or a small family (a draft may use them too).
NAMED_STYLES = frozenset(["classic 4", "red sparkles", "gold on green", "gold toggle", "ember", "harvest glow",
                          "harvest twist", "falling leaves", "snowdrift", "leaf drift", "strings", "candle strings",
                          "blue test"])
LAYER_STYLE = "chaser over"     # drawn over another look (its setting "over")
STREAM_STYLES = frozenset([LAYER_STYLE, "shuffle", "snowdrift", "leaf drift", "strings", "candle strings"])
_PAIRS = {("twist", "colors"), ("swirl", "colors"), ("night sky", "sky"), ("night sky", "stars"),
          ("fill", "colors")}  # exactly two
# (style, setting): the least and most of a number or whole number, as far as its builder draws something a person can
# tell apart in good time. A setting that is not here takes its kind's (KIND_LIMITS). limits() gives either: the
# parser below and the pages' look editor (pages/styles.py) both ask it, so they cannot differ.
LIMITS = {
    ("blink", "share"): (0, 1), ("speckle", "share"): (0, 1),
    ("blink", "on"): BLINK_ON_SECONDS, ("blink", "off"): BLINK_OFF_SECONDS,
    ("sparkle", "share"): (0, 1), ("sparkle", "per_bulb"): (1, 40), ("sparkle", "length"): (1, 200),
    ("toggle", "per_bulb"): (1, 40), ("toggle", "start_b_frac"): (0, 1),
    ("glow", "lo"): (0, 1), ("glow", "hi"): (0, 1), ("glow", "depth"): (0, 1),
    ("chase", "pause"): (0, 30), ("chase", "tail"): (1, CHASER_TAIL_MAX), ("chasers", "tail"): (1, CHASER_TAIL_MAX),
    ("twist", "stripes"): (1, 12), ("twist", "slant"): (-10, 10), ("twist", "edge"): (0.01, 0.5),
    ("swirl", "turns"): (-10, 10), ("swirl", "sharp"): (0.2, 10),
    ("snowfall", "flakes"): (0, 80), ("snowfall", "sigma"): (0.02, 0.5), ("drift", "fall"): (2, 120),
    ("night sky", "star_share"): (0, 1), ("night sky", "gold_share"): (0, 1), ("night sky", "shots"): (1, 60),
    ("night sky", "star_sets"): (1, 6), ("night sky", "star_every"): (1, 600),
    ("red sparkles", "sparkle_frac"): (0, 1), ("red sparkles", "per_bulb"): (1, 40), ("red sparkles", "length"): (1, 200),
    ("gold on green", "per_bulb"): (1, 40), ("gold on green", "length"): (1, 200),
    ("harvest twist", "slant"): (-10, 10), ("harvest twist", "edge"): (0.01, 0.3),
    ("snowdrift", "stick"): (0, 1), ("snowdrift", "pile_level"): (0, 1),
    ("strings", "blink_share"): (0, 1), ("strings", "level"): (0, 1),
}
COLORS_MAX = 12          # the most colors in a list setting (Classic 6 Alt's repeat is 10)
STRINGS_LAYOUTS = ("patches", "wrap")
NAME_MAX = 15            # Twinkly's movie-name limit (16+ gets HTTP 400)
STREAM_NAME_MAX = 40     # a streamed library look is never a movie, so its name may be longer
# kind: its least and most, for every style; whole numbers, then any numbers
WHOLE_LIMITS = {"int": (0, 1000), "level": (0, 255), "seconds": (2, SECONDS_MAX), "count": (1, CHASERS_MAX),
                "tail": (1, CHASER_TAIL_MAX), "side_swing": (1, SIDE_SWING_MAX), "hold": (0, HOLD_MAX)}
NUMBER_LIMITS = {"num": (-1000, 1000), "every": (0.2, 30), "sigma": (0.02, 0.5), "scatter": (0, 1),
                 "vary": (0, CHASE_VARY_MAX), "rest": (0, FILL_REST_MAX), "shuffle_every": SHUFFLE_EVERY}
KIND_LIMITS = dict(WHOLE_LIMITS, range=(1, 1000), ints=(1, 100), secs_range=(0, 1000), **NUMBER_LIMITS)
COUNT_LIMITS = {"colors": (1, COLORS_MAX), "base": (1, COLORS_MAX), "pattern": (2, SHUFFLE_COLORS_MAX), "pair": (2, 2),
                "sky": (1, 2)}        # how many colors
STATUSES = ("kept", "tried", "test card", "draft")   # kept = approved; tried = in the library, not approved


def limits(style, key):
    """(least, most) of a setting: of its number, of each number of a range, or of how many colors it takes. None for
    a setting that is neither."""
    kind = STYLES[style][2][key]
    if kind in COUNT_LIMITS:
        return (2, 2) if (style, key) in _PAIRS else COUNT_LIMITS[kind]
    return LIMITS.get((style, key)) or KIND_LIMITS.get(kind)


def name_limit(style):
    """The most characters in the name of a look of this style."""
    return STREAM_NAME_MAX if style in STREAM_STYLES else NAME_MAX


def _color(v, where):
    if isinstance(v, str):
        c = NAMED_COLORS.get(v.strip().lower())
        if c is None:
            raise ValueError("%s: no color called %r (have: %s)" % (where, v, ", ".join(sorted(NAMED_COLORS)) or "none"))
        return c
    if (not isinstance(v, list) or len(v) != 3
            or not all(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255 for c in v)):
        raise ValueError('%s: a color is three whole numbers 0-255, like [255, 28, 0], or a color\'s name, like "candle"'
                         % where)
    return tuple(v)


def _colors(v, where, lo=1, hi=COLORS_MAX):
    """A list of colors (each [r, g, b] or a name), or a palette's name."""
    if isinstance(v, str):
        pal = NAMED_PALETTES.get(v.strip().lower())
        if pal is None:
            if v.strip().lower() in NAMED_COLORS:
                return [NAMED_COLORS[v.strip().lower()]] if lo <= 1 else _colors([v], where, lo, hi)
            raise ValueError("%s: no palette called %r (have: %s)" % (where, v, ", ".join(sorted(NAMED_PALETTES)) or "none"))
        v = [list(c) for c in pal]
    if not isinstance(v, list) or not lo <= len(v) <= hi:
        raise ValueError("%s: %s" % (where, "exactly two colors" if (lo, hi) == (2, 2) else "a list of %d-%d colors" % (lo, hi)))
    return [_color(c, where) for c in v]


def _num(v, where, lo=-1000.0, hi=1000.0):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not lo <= v <= hi:
        raise ValueError("%s: expected a number %g to %g" % (where, lo, hi))
    return v


def _int(v, where, lo=0, hi=1000):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError("%s: expected a whole number %d-%d" % (where, lo, hi))
    return v


def _is_one_color(v):
    """Whether a setting that may be one color or several is one: a color's name, or [r, g, b]."""
    return (isinstance(v, str) and v.strip().lower() in NAMED_COLORS
            or isinstance(v, list) and len(v) == 3 and not any(isinstance(c, (list, str)) for c in v))


def _setting(style, key, kind, v):
    if kind == "color":
        return _color(v, key)
    if kind == "base":
        if _is_one_color(v):
            return _color(v, key)
        if isinstance(v, str) and v.strip().lower() not in NAMED_PALETTES:
            raise ValueError("%s: no color or palette called %r (colors: %s; palettes: %s)" % (
                key, v, ", ".join(sorted(NAMED_COLORS)) or "none", ", ".join(sorted(NAMED_PALETTES)) or "none"))
        return _colors(v, key)
    if kind == "head":
        return BRIGHTER if v == BRIGHTER else _color(v, key)
    if kind in WHOLE_LIMITS:
        return _int(v, key, *limits(style, key))
    if kind in NUMBER_LIMITS:
        return _num(v, key, *limits(style, key))
    if kind == "colors":
        cols = _colors(v, key)
        if (style, key) in _PAIRS and len(cols) != 2:
            raise ValueError("%s: exactly two colors" % key)
        return cols
    if kind == "pair":
        return tuple(_colors(v, key, 2, 2))
    if kind == "sky":                      # one color, or two (a gradient): leaf drift's sky
        if _is_one_color(v):
            return _color(v, key)
        cols = _colors(v, key, 1, 2)
        return tuple(cols) if len(cols) == 2 else cols[0]
    if kind == "pattern":
        if isinstance(v, list) and not 2 <= len(v) <= SHUFFLE_COLORS_MAX:
            raise ValueError("%s: a repeating pattern of 2-%d colors" % (key, SHUFFLE_COLORS_MAX))
        cols = _colors(v, key, 2, SHUFFLE_COLORS_MAX)
        if len(set(cols)) < 2:
            raise ValueError("%s: at least two different colors (bulbs trade colors)" % key)
        return cols
    if kind == "bool":
        if not isinstance(v, bool):
            raise ValueError("%s: true or false" % key)
        return v
    if kind == "strings_layout":
        if v not in STRINGS_LAYOUTS:
            raise ValueError("%s: %s" % (key, " or ".join('"%s"' % k for k in STRINGS_LAYOUTS)))
        return v
    if kind == "range":
        if not isinstance(v, list) or len(v) != 2:
            raise ValueError("%s: two whole numbers, low then high" % key)
        lo, hi = (_int(x, key, *limits(style, key)) for x in v)
        if lo > hi:
            raise ValueError("%s: low is above high" % key)
        return (lo, hi)
    if kind == "secs_range":
        if not isinstance(v, list) or len(v) != 2:
            raise ValueError("%s: two numbers of seconds, low then high, like [0.2, 2.0]" % key)
        lo, hi = _num(v[0], key, 0, 1000), _num(v[1], key, 0, 1000)
        if lo > hi:
            raise ValueError("%s: low is above high" % key)
        return (lo, hi)
    if kind == "ints":
        if not isinstance(v, list) or not 1 <= len(v) <= 6:
            raise ValueError("%s: a list of 1-6 whole numbers" % key)
        return tuple(_int(x, key, *limits(style, key)) for x in v)
    if kind == "fade":
        if v not in ("flash", "soft"):
            raise ValueError('%s: "flash" or "soft"' % key)
        return v
    if kind == "fade_color":
        if v not in FADE_COLORS:
            raise ValueError("%s: %s" % (key, " or ".join('"%s"' % k for k in sorted(FADE_COLORS))))
        return v
    if kind == "accent":
        if not isinstance(v, list) or len(v) != 4:
            raise ValueError("%s: [color, share, low, high]" % key)
        return (_color(v[0], key),) + tuple(_num(x, key, 0, 1) for x in v[1:])
    raise ValueError("%s: unknown kind %s" % (key, kind))


ENTRY_KEYS = ("number", "name", "style", "settings", "clear_lights", "tags", "note", "status", "label", "season", "skips")


def _look_under(name, under):
    """The Look a layer's "over" names, from `under` ({name: Look}). ValueError says why not."""
    if not isinstance(name, str):
        raise ValueError("over: the name of the look underneath")
    lk = under.get(name)
    if lk is None:
        raise ValueError("over: there is no look called %r to put a chaser over (a chaser look itself cannot be "
                         "underneath, nor a look that does not check)" % name)
    return lk


def looks_under(entries, library=True):
    """{name: Look}: the looks of `entries` (raw) a layer may go over: every one that checks and is not a
    layer itself, a kept look before a draft of its name. {} when no entry is a layer (nothing needs it)."""
    entries = [e for e in entries if isinstance(e, dict)]
    if not any(e.get("style") == LAYER_STYLE for e in entries):
        return {}
    return _looks_by_name(entries, library)


def _looks_by_name(entries, library=True):
    out = {}
    rows = [(library and e.get("status", "kept") != "draft", e) for e in entries if isinstance(e, dict)]
    for lib, e in sorted(rows, key=lambda r: not r[0]):
        if e.get("style") != LAYER_STYLE:
            try:
                lk = entry_look(e, out, library=lib)
            except (ValueError, TypeError):
                continue
            out[lk.name] = lk
    return out


def entry_look(d, taken=(), library=False, under=None):
    """One look entry -> a Look. library False (a draft): approved False. library True (settings/looks.json,
    status kept / tried / test card): approved is status "kept". A streamed look's name may be longer
    (name_limit). ValueError says what is wrong, in words.
    Records the entry's own tags (DRAFT_TAGS) and its distinct colors (DRAFT_COLORS) by name.
    A layer (style "chaser over") takes the look underneath from `under` ({name: Look}; default the
    loaded library's, drafts included), and that look's clear_lights, tags and colors where it names
    none of its own: a chaser over a look pairs like the look."""
    if not isinstance(d, dict):
        raise ValueError("a look is an object with name, style and settings")
    name = d.get("name")
    style = d.get("style")
    limit = name_limit(style)
    if not isinstance(name, str) or not name.strip() or len(name) > limit:
        raise ValueError("name: 1-%d characters (%s)" % (
            limit, "Twinkly's movie-name limit" if limit == NAME_MAX else "a streamed look"))
    if name in taken:
        raise ValueError("name %r is already a look" % name)
    extra = unknown.extra(d, ENTRY_KEYS, 'look "%s"' % name)
    if extra:
        raise ValueError("unknown key(s) %s (a look has %s)" % (", ".join(extra), ", ".join(ENTRY_KEYS)))
    status = d.get("status", "kept" if library else "draft")
    if status not in STATUSES or (status == "draft") == library:
        raise ValueError("status: %s" % (" or ".join('"%s"' % x for x in STATUSES[:3]) if library else '"draft"'))
    if style not in STYLES:
        raise ValueError('style: %s "%s". The look is left out; the others play.' % (unknown.WORDS, style))
    beneath = None
    if style == LAYER_STYLE:
        if under is None:
            from lamplighter.engine.library import UNDER as under
        over = d["settings"].get("over") if isinstance(d.get("settings"), dict) else None
        beneath = _look_under(over, under) if over is not None else None
    clear = d.get("clear_lights", beneath.clear_lights if beneath else "either")
    if clear not in CLEAR_LIGHTS:
        raise ValueError("clear_lights: on, off, either, or a mode of the built-in lights (%s)" % ", ".join(CLEAR_MODES))
    note = d.get("note", "")
    if not isinstance(note, str):
        raise ValueError("note: text")
    label = d.get("label")
    if label is not None and (not isinstance(label, str) or not 0 < len(label) <= 40):
        raise ValueError("label: a short text (the style's name as the book shows it)")
    tags = d.get("tags", [])
    if (not isinstance(tags, list) or len(tags) > 8
            or not all(isinstance(t, str) and 0 < len(t) <= 20 for t in tags)):
        raise ValueError("tags: a list of up to 8 short words (the pairing rules' tags, settings/rules.json)")
    season = d.get("season")
    if season is not None and (not isinstance(season, str) or not 0 < len(season) <= 20):
        raise ValueError("season: the name of a season in seasons.json (the schedule check)")
    skips = d.get("skips", [])
    if (not isinstance(skips, list) or len(skips) > 8
            or not all(isinstance(x, str) and 0 < len(x) <= 20 for x in skips)):
        raise ValueError("skips: a list of seasons in seasons.json the look sits out (the schedule check)")
    settings = d.get("settings", {})
    if not isinstance(settings, dict):
        raise ValueError("settings: an object")
    style_label, fn, kinds, required = STYLES[style]
    more = unknown.extra(settings, kinds, 'look "%s"' % name)
    if more:
        raise ValueError("%s takes %s; not %s" % (style, ", ".join(sorted(kinds)) or "no settings", ", ".join(more)))
    missing = [k for k in required if k not in settings]
    if missing:
        raise ValueError("%s needs %s" % (style, ", ".join(missing)))
    kw = dict((k, beneath if kinds[k] == "look" else _setting(style, k, kinds[k], v)) for k, v in settings.items())
    if "count" in kw and "every" in kw:
        raise ValueError("count or every, not both: count is how many chasers are on the tree at once, "
                         "every the seconds between launches")
    if "steady" in kinds and "steady" not in kw and kw.get("sparkle_frac", 1) < 1:
        raise ValueError("steady: the color of the bulbs that do not sparkle")
    if kw.get("star_sets", 1) > 1 and "star_every" not in kw:
        raise ValueError("star_every: how many seconds each of the star_sets shines")
    if style == "fill":
        a, b = kw["colors"]
        if a == b:
            raise ValueError("colors: two different colors, the tree's first color then its second")
        loop = 2 * (kw.get("seconds", 45) + kw.get("rest", 3))
        if loop > SECONDS_MAX:   # the loop is out, rest, back, rest
            raise ValueError("seconds + rest: one change and its rest take at most %g seconds together; these take %g"
                             % (SECONDS_MAX / 2, loop / 2))
    if style == "blink":
        if not 0 <= kw.get("share", 0.1) <= 1:
            raise ValueError("share: 0 to 1")
        if "blink_colors" in kw:
            pal = [tuple(c) for c in kw.get("colors") or kw.get("pat") or CLASSIC6]
            stray = [list(c) for c in kw["blink_colors"] if c not in pal]
            if stray:
                raise ValueError("blink_colors: %s is not one of the look's colors" % stray[0])
        for key, (lo, hi) in (("on", BLINK_ON_SECONDS), ("off", BLINK_OFF_SECONDS)):
            if key in kw and not (lo <= kw[key][0] and kw[key][1] <= hi):
                raise ValueError("%s: seconds from %g to %g" % (key, lo, hi))
        loop = kw.get("seconds", 20)
        on_hi = kw["on"][1] if "on" in kw else BLINK_ON_FRAMES[1] / FPS
        off_hi = kw["off"][1] if "off" in kw else BLINK_OFF_FRAMES[1] / FPS
        if ("on" in kw or "off" in kw) and on_hi + off_hi > loop:   # a whole blink, its longest on and off, fits in one loop
            raise ValueError("on + off: the longest on and off together (%g s) must fit in the %g s loop"
                             % (on_hi + off_hi, loop))
    DRAFT_TAGS[name] = list(tags if "tags" in d or not beneath else DRAFT_TAGS.get(beneath.name, ()))
    cols = set(DRAFT_COLORS.get(beneath.name, ())) if beneath else set()
    for k, v in kw.items() if not beneath else ():       # a layer counts the colors underneath, not its light
        kind = kinds[k]
        if kind == "base":
            kind = "color" if isinstance(v[0], int) else "colors"
        elif kind == "head" and v != BRIGHTER:
            kind = "color"
        for c in ([v] if kind == "color" else v if kind in ("colors", "pattern", "pair") else [v[0]] if kind == "accent"
                  else ([v] if isinstance(v[0], int) else v) if kind == "sky" else []):
            if any(c):
                cols.add(c)
    DRAFT_COLORS[name] = sorted(cols)
    return Look(name, functools.partial(fn, **kw), status == "kept", clear, label or style_label, note[:200] if not library else note)


def draft_look(d, taken=(), under=None):
    """One draft entry -> a Look (approved False). ValueError says what is wrong, in words."""
    return entry_look(d, taken, library=False, under=under)


def load_drafts(path=None):
    """(looks, errors) from a drafts file ({"drafts": [...]}). No file: ([], []). Read
    fresh every call; a bad entry is skipped with its error, it never takes the others down."""
    from lamplighter.engine.library import LOOKS, TEST_CARDS
    path = path or DRAFTS_PATH
    try:
        with open(path, "rb") as fh:
            raw = fh.read(DRAFTS_MAX_BYTES + 1)
    except FileNotFoundError:
        return [], []
    except OSError as e:
        return [], ["%s: %s" % (path, e.strerror)]
    if len(raw) > DRAFTS_MAX_BYTES:
        return [], ["%s is over %d KB" % (path, DRAFTS_MAX_BYTES // 1024)]
    try:
        doc = json.loads(raw.decode("utf-8"))
    except ValueError as e:
        return [], ["%s is not valid JSON: %s" % (path, e)]
    entries = doc.get("drafts") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        return [], ['%s: expected {"drafts": [...]}' % path]
    out, errors, _ = parse_drafts(entries, set(lk.name for lk in LOOKS + TEST_CARDS))
    return out, errors


def parse_drafts(entries, taken):
    """(looks, errors, {name: why}) from a list of draft entries. A bad entry is skipped with its error;
    why maps a bad draft's name to its error, so a pick or hold of that name can say it."""
    from lamplighter.engine import library
    taken = set(taken)
    out, errors, why = [], [], {}
    under = dict(looks_under(entries[:DRAFTS_MAX], library=False), **library.UNDER)
    for n, d in enumerate(entries[:DRAFTS_MAX]):
        try:
            lk = draft_look(d, taken, under)
        except ValueError as e:
            label = d.get("name") if isinstance(d, dict) and isinstance(d.get("name"), str) else "#%d" % (n + 1)
            errors.append("draft %s: %s" % (label, e))
            if label not in why:
                why[label] = str(e)
            continue
        taken.add(lk.name)
        out.append(lk)
    if len(entries) > DRAFTS_MAX:
        errors.append("only the first %d drafts are read" % DRAFTS_MAX)
    return out, errors, why
