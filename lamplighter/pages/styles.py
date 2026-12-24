"""What the look editor needs to know of every style (GET /styles.json): its name, what it does, and each of its
settings in plain words with the kind of control it takes, its limits and its default.

Nothing here is a second list of rules. The settings and their kinds are drafts.STYLES', the limits drafts.limits(),
which the parser of a look asks too, and the defaults are read from the builders themselves. WORDS adds the words.
tests/test_styles.py builds every style at each limit and each default.

A setting: {"name", "kind", "label", "help", "required", "default", ...}. A default of null means the setting is
left out, and "none" says what happens then. The kinds:

    color      [r, g, b] or a named color. "or": [value, label], something it may be instead
    colors     a list of "min" to "max" of them. "one": a single color may stand by itself, not in a list
    colors_of  some of the colors of the setting "of"
    number     from "min" to "max" by "step". "unit": what it counts. "scale": the page shows value x scale
    whole      the same in whole numbers. "again": any number does, each is another arrangement
    share      0 to 1, shown as percent
    range      two of them, low then high ("whole": in whole numbers)
    choice     one of "options": [[value, label], ...]
    on_off     true or false
    look       the name of another look, which is not a layer itself
    accent     [color, share, low, high]

"fine": one that most looks never need. Of the settings with the same "group" a look has one at most; "group_label" asks which.
"""
import inspect

from lamplighter.engine import drafts, named_colors as nc, settings
from lamplighter.engine.clear_lights import CLEAR_LIGHTS
from lamplighter.engine.styles.blink import BLINK_OFF_FRAMES, BLINK_ON_FRAMES
from lamplighter.engine.styles.drift import drift
from lamplighter.engine.trees import FPS

ONE_FRAME = 1.0 / FPS
SECONDS, BULBS = "seconds", "bulbs"
NOTE_MAX = 200                      # what the pages take; the starter's own notes are shorter
LAST = ("seconds", "How long before it repeats", "A longer loop looks less regular, and takes longer to prepare.")
AGAIN = ("seed", "Arrangement", "Another number spreads the same thing over the tree in another way.")
HEAD_OR = {"or": ["brighter", "Each bulb's own color, brighter"]}
TAIL = ("tail", "Tail", "How many bulbs glow behind each light.", {"unit": BULBS})
LOOSE = (("scatter", "Uneven gaps", "0 sends the lights off at an even beat; more makes it irregular."),
         ("vary", "Uneven speed", "How much the lights speed up and ease off on their own."),
         ("side_swing", "Balance around the tree", "Lower keeps the same number of lights on every side; higher allows more "
                                                   "irregularity."))
WARM_WAY = {"group": "coloring", "group_label": "How the colors are given out"}
PER_TREE = {"group": "timing", "group_label": "How the lights are counted"}

# style: (name, what it does or None for the Light Book's words, [(setting, label, help, more)], what a new one starts from)
OFFERED = [
    ("repeat", "Repeat", None, [("colors", "Colors", "They repeat bulb by bulb, in this order. One color makes the whole tree plain.")],
     {"colors": [nc.RED, nc.GREEN, nc.ORANGE, nc.BLUE]}),
    ("blink", "Blink", None, [
        ("colors", "Colors", "They repeat bulb by bulb, in this order."),
        ("share", "Bulbs that blink", "How many of the bulbs blink. The others stay lit."),
        ("blink_colors", "Only these colors blink", "", {"of": "colors", "none": "Any bulb may blink"}),
        ("on", "Lit for", "Each blink takes its own time between these two.", {"unit": SECONDS, "step": 0.05}),
        ("off", "Dark for", "Each blink takes its own time between these two.", {"unit": SECONDS, "step": 0.05}), LAST],
     {"colors": [nc.RED, nc.GOLD]}),
    ("speckle", "Speckle", None, [
        ("base", "Main color", ""), ("dot", "Second color", ""), ("share", "Bulbs in the second color", ""), AGAIN],
     {"base": nc.RED, "dot": nc.WHITE}),
    ("swap", "Swap", None, [
        ("colors", "Colors", "They repeat bulb by bulb. At each switch every bulb takes the next bulb's color."),
        ("every", "Time between switches", "")], {"colors": [nc.RED, nc.GREEN]}),
    ("sparkle", "Sparkle", None, [
        ("flash", "Flash", ""), ("base", "Between flashes", "Black is dark."),
        ("share", "Bulbs that flash", "The others stay lit."),
        ("steady", "Bulbs that do not flash", "", {"none": "The same color as between flashes"}),
        ("per_bulb", "Flashes for each bulb", "How many each bulb gets before the look repeats.", {"unit": "flashes"}),
        ("length", "Length of a flash", "", {"unit": SECONDS, "scale": ONE_FRAME}),
        ("hold", "Hold at full", "How long a flash stays at its brightest before it fades.", {"unit": SECONDS, "scale": ONE_FRAME}),
        ("fade", "How it flashes", "", {"options": [["flash", "Pops on, then fades"], ["soft", "Rises and falls softly"]]}),
        ("fade_color", "How the color fades", "", {"options": [["linear", "Straight to the other color"],
                                                              ["warm", "Through warm colors, like a cooling bulb"]]}), LAST, AGAIN],
     {"flash": nc.PWHITE, "base": nc.DIM_GOLD}),
    ("toggle", "Toggle", None, [
        ("state_a", "First color", "Black is dark."), ("state_b", "Second color", ""),
        ("flash_a", "Pop on turning to the first", ""), ("flash_b", "Pop on turning to the second", ""),
        ("per_bulb", "How often a bulb turns", "", {"options": [
            [[2], "Seldom"], [[2, 4], "Now and then"], [[2, 4, 6], "Often"], [[6, 8, 10], "Very often"], [[12, 16, 20], "All the time"]]}),
        ("start_b_frac", "Bulbs that start in the second color", ""), LAST, AGAIN],
     {"state_a": (0, 90, 0), "state_b": (190, 0, 0), "flash_a": nc.GREEN, "flash_b": nc.RED}),
    ("fill", "Fill", None, [
        ("colors", "The two colors", "The tree turns from the first to the second, and back."),
        ("seconds", "Time to turn", "", {"unit": SECONDS}), ("rest", "Rest on each color", "", {"unit": SECONDS, "step": 0.5}), AGAIN],
     {"colors": [(0, 110, 0), nc.RED]}),
    ("shuffle", "Shuffle", None, [
        ("colors", "Colors", "The mix the bulbs trade among themselves. Name a color twice to have twice as much of it."),
        ("every", "Time between a bulb's changes", "", {"unit": SECONDS, "step": 0.5}), AGAIN], {"colors": nc.CLASSIC_6_ALT}),
    ("glow", "Glow", None, [
        ("palette", "Colors", "Close colors look calmest."),
        ("lo", "Dimmest bulbs", "", {"percent": True}), ("hi", "Brightest bulbs", "", {"percent": True}),
        ("depth", "Breathing", "How much each bulb brightens and dims.", {"percent": True}),
        ("accent", "Accent", "A share of the bulbs in one color and brightness of their own.", {"none": "No accent"}), LAST, AGAIN],
     {"palette": nc.GOLDS}),
    ("chase", "Single chase", "One light runs down the tree, then starts again at the top.", [
        ("base", "Tree", "The color it runs over. Black is dark."), ("head", "Light", ""),
        ("seconds", "Time from top to bottom", "", {"unit": SECONDS}),
        ("pause", "Pause before the next", "", {"unit": SECONDS, "step": 0.5}), TAIL], {"base": nc.DIM_GOLD, "head": nc.PWHITE}),
    ("chasers", "Chasers", "Several lights run down the tree, one after another, on a color or a pattern.", [
        ("base", "Tree", "The colors the lights run over. Black is dark."), ("head", "Lights", "", HEAD_OR),
        ("seconds", "Time from top to bottom", "", {"unit": SECONDS}),
        ("every", "A new light every", "", dict(PER_TREE, unit=SECONDS)),
        ("count", "Lights on the tree at once", "", dict(PER_TREE, unit="lights"))] + [TAIL] + list(LOOSE),
     {"base": (110, 26, 2), "head": (255, 100, 12)}),
    ("chaser over", "Chaser over a look", "Lights run down the tree over another look, which plays on underneath.", [
        ("over", "The look underneath", "Any look but another chaser over a look."), ("head", "Lights", "", HEAD_OR),
        ("seconds", "Time from top to bottom", "", {"unit": SECONDS}),
        ("count", "Lights on the tree at once", "", {"unit": "lights"}), TAIL] + list(LOOSE), {}),
    ("twist", "Twist", None, [
        ("colors", "The two colors", ""), ("stripes", "Stripes", "Pairs of stripes around the tree.", {"unit": "pairs"}),
        ("slant", "Slant", "How steeply they climb. Below 0 they lean the other way.", {"step": 0.1}),
        ("edge", "Soft edges", "Lower is crisper.", {"step": 0.01}),
        ("seconds", "Time for one turn", "", {"unit": SECONDS})], {"colors": [nc.RED, nc.WHITE]}),
    ("swirl", "Swirl", None, [
        ("colors", "The two colors", "Two close colors look softest."),
        ("turns", "Winding", "How far a swirl winds from bottom to top. Below 0 it winds the other way.", {"step": 0.1}),
        ("sharp", "Thin swirls", "Higher makes the second color thinner.", {"step": 0.1}),
        ("seconds", "Time for one turn", "", {"unit": SECONDS})], {"colors": [(0, 0, 88), (0, 52, 135)]}),
    ("snowfall", "Snowfall", None, [
        ("snow", "Flakes", ""), ("sky", "Background", ""), ("flakes", "How many flakes", "", {"unit": "flakes"}),
        ("sigma", "Size of a flake", "", {"step": 0.01}), LAST], {"snow": nc.WHITE, "sky": (0, 0, 28)}),
    ("drift", "Drift", "Single lights fall slowly from the top and pile up at the bottom, in drifts that vary around the tree. It starts "
                       "again after two minutes at most.", [
        ("flake_cols", "Flakes", "Each flake takes one of these colors."),
        ("pile_col", "The pile", "", {"none": "The same as the first flake color"}),
        ("sky_top", "Background at the top", ""), ("sky_bottom", "Background at the bottom", ""),
        ("every", "A new flake every", "", {"unit": SECONDS, "step": 0.1}), ("fall", "Time to fall", "", {"unit": SECONDS}),
        ("sigma", "Size of a flake", "", {"step": 0.01}), LAST, AGAIN], {"flake_cols": [nc.WHITE], "every": 1.0}),
    ("strings", "Strings", "Like an old-fashioned tree: the bulbs belong to short strings, and some strings blink as a whole, each on its "
                           "own uneven beat.", [
        ("warm", "One color", "Every string in the same color.", WARM_WAY),
        ("pattern", "Colors along each string", "They repeat bulb by bulb.", WARM_WAY),
        ("string_colors", "A color for each string", "The strings take them in turn.", WARM_WAY),
        ("pass_colors", "Steady strings and blinking strings", "The first color stays lit, the second blinks.", WARM_WAY),
        ("blink_share", "Strings that blink", ""),
        ("layout", "How they hang", "", {"options": [["patches", "Each over its own patch of the tree"],
                                                    ["wrap", "Wound around the tree"]]}),
        ("level", "Brightness of the look", "", {"percent": True}),
        ("even", "Every bulb equally bright", "Off: each bulb has its own shade, as old bulbs do."),
        ("blink_seed", "Which strings blink", "Another number picks other strings.", {"none": "As it comes"})],
     {"warm": nc.CLEAR_MATCH, "layout": "wrap", "level": 1.0}),
    ("candle strings", "Wound strings", "Strings in one color, wound around the tree end to end, a little differently every night. Four in "
                                        "ten blink, each as a whole.", [
        ("warm", "Color", ""), ("every_string", "Every string blinks", "")], {"warm": nc.CLEAR_MATCH}),
    ("night sky", "Night sky", None, [
        ("sky", "Sky", "The dark color, then the lighter swirls."), ("stars", "Stars", "The usual color, then the rarer one."),
        ("star_share", "Bulbs that are stars", ""), ("gold_share", "Stars in the rarer color", ""),
        ("shots", "Shooting stars", "How many in the time below.", {"unit": "stars"}),
        ("seconds", "Time for that many shooting stars", "", {"unit": SECONDS})], {}),
]
# The styles made for one look or a small family: the editor opens their looks, and offers a general style to start from
# that comes near. style: (name, [settings as above], (the general style, its settings))
SPARKS = [("sparkle_frac", "Bulbs that flash", "The others stay lit."), ("steady", "Bulbs that do not flash", "", {"none": "Nothing"}),
          ("per_bulb", "Flashes for each bulb", "How many each bulb gets before the look repeats.", {"unit": "flashes"}),
          ("length", "Length of a flash", "", {"unit": SECONDS, "scale": ONE_FRAME})]
ONE_OFF = [
    ("classic 4", "Repeat", [], ("repeat", {"colors": [nc.RED, nc.GREEN, nc.ORANGE, nc.BLUE]})),
    ("red sparkles", "Sparkle", [("green", "Green between flashes", "0 is dark.")] + SPARKS + [LAST],
     ("sparkle", {"flash": nc.RED, "base": (0, 150, 0)})),
    ("gold on green", "Sparkle", SPARKS[2:] + [LAST],
     ("sparkle", {"flash": (255, 72, 6), "base": (0, 110, 0), "per_bulb": [3, 5], "length": [10, 22], "fade": "soft"})),
    ("gold toggle", "Toggle over a glow", [AGAIN],
     ("toggle", {"state_a": (0, 0, 0), "state_b": (100, 28, 2), "flash_a": (255, 72, 6), "flash_b": (255, 72, 6)})),
    ("ember", "Glow", [LAST], ("glow", {"palette": nc.EMBERS, "lo": 0.22, "hi": 0.55, "depth": 0.35})),
    ("harvest glow", "Glow", [LAST], ("glow", {"palette": nc.HARVEST, "lo": 0.26, "hi": 0.5, "depth": 0.22})),
    ("harvest twist", "Twist", [("slant", "Slant", "", {"step": 0.1}), ("edge", "Soft edges", "", {"step": 0.01}),
                                ("seconds", "Time for one turn", "", {"unit": SECONDS})],
     ("twist", {"colors": [(170, 4, 0), (255, 66, 4)], "seconds": 40})),
    ("falling leaves", "Snowfall", [LAST], ("snowfall", {"snow": (255, 32, 0), "sky": (16, 4, 0), "flakes": 22, "seconds": 40})),
    ("snowdrift", "Drift", [("stick", "Flakes that stay on the pile", "", {"percent": True}),
                            ("pile_level", "Brightness of the pile", "", {"percent": True}), AGAIN], ("drift", {})),
    ("leaf drift", "Drift", [("sky", "Background", "One color, or the top and the bottom."),
                             ("sky2", "Second background", "Mixed in on a third of the bulbs: the top, then the bottom.",
                              {"none": "None"}), AGAIN],
     ("drift", {"flake_cols": nc.LEAVES, "sky_top": (0, 12, 3), "sky_bottom": (0, 18, 5)})),
    ("blue test", "Test card", [], ("repeat", {"colors": [nc.BLUE]})),
]
# what the editor leaves alone: another name for a setting, two that only do something together, and one that does nothing
NOT_SHOWN = {("blink", "pat"), ("night sky", "star_sets"), ("night sky", "star_every"), ("gold toggle", "seconds")}
ALSO = {"blink": {"pat": "colors"}}          # a look may name its colors so; the editor writes the second
# the settings most looks never need: the editor keeps them folded away
FINE = {"fade_color", "hold", "seed", "blink_seed", "scatter", "vary", "side_swing", "sigma", "edge", "sharp", "slant", "steady",
        "pile_col", "flash_a", "flash_b", "start_b_frac", "even", "level", "gold_share"}
# a builder's default of None that stands for something a person can see
REAL_DEFAULTS = {("blink", "colors"): nc.CLASSIC6, ("glow", "palette"): nc.GOLDS, ("shuffle", "colors"): nc.CLASSIC_6_ALT,
                 ("blink", "on"): [n / FPS for n in BLINK_ON_FRAMES], ("blink", "off"): [n / FPS for n in BLINK_OFF_FRAMES],
                 ("drift", "seconds"): drafts.SECONDS_MAX}
KINDS = {"pattern": "colors", "pair": "colors", "base": "colors", "sky": "colors", "head": "color", "level": "whole", "int": "whole",
         "seconds": "whole", "count": "whole", "tail": "whole", "side_swing": "whole", "hold": "whole", "secs_range": "range",
         "ints": "choice", "fade": "choice", "fade_color": "choice", "strings_layout": "choice", "bool": "on_off", "num": "number",
         "every": "number", "sigma": "number", "rest": "number", "shuffle_every": "number", "scatter": "share", "vary": "share"}
CLEAR_WORDS = [("either", "Whatever suits the look"), ("off", "Off"), ("on", "On"), ("steady-warm-white", "Steady warm white"),
               ("twinkle-warm-white", "Twinkling warm white"), ("slow-fade-warm-white", "Slowly fading warm white"),
               ("steady-multi", "Steady multicolor"), ("slow-fade-multi", "Slowly fading multicolor"),
               ("slow-switch", "Flipping slowly"), ("fast-switch", "Flipping fast"), ("slow-color-change", "Changing colors slowly"),
               ("slow-fade", "Slowly fading")]


def plain(v):
    """A setting's value as looks.json writes it: lists, never tuples."""
    return [plain(x) for x in v] if isinstance(v, (list, tuple)) else v


def _defaults(style):
    """{setting: the builder's own default}, None where it has none or decides by itself."""
    fn = drafts.STYLES[style][1]
    fn = drift if style in ("drift", "snowdrift") else fn
    found = dict((k, p.default) for k, p in inspect.signature(fn).parameters.items() if p.default is not p.empty)
    return dict((k, plain(REAL_DEFAULTS.get((style, k), found.get(k)))) for k in drafts.STYLES[style][2])


def _setting(style, key, label, help_, more=None):
    _, _, kinds, required = drafts.STYLES[style]
    kind, more, lim = kinds[key], dict(more or {}), drafts.limits(style, key)
    out = {"name": key, "kind": KINDS.get(kind, kind), "label": label, "help": help_, "required": key in required,
           "default": _defaults(style)[key]}
    if lim is not None and kind != "ints":
        out["min"], out["max"] = lim
    if more.pop("percent", False) or (kind == "num" and lim == (0, 1)):
        out["kind"] = "share"
    if out["kind"] in ("number", "share"):
        out["step"] = 0.01
    if kind in ("base", "sky"):
        out["one"] = True
    if "of" in more:
        out["kind"] = "colors_of"
    if out["kind"] == "range":
        out["whole"] = kind == "range"
        out.setdefault("step", 1)
    if out["kind"] == "whole":
        out["step"] = 1
        out["default"] = None if out["default"] is None else int(out["default"])
    if kind == "seconds":
        out["unit"] = SECONDS
    if key in ("seed", "blink_seed"):
        out["again"] = True
    if key in FINE or (label, help_) == LAST[1:]:
        out["fine"] = True
    if kind == "accent":
        out["start"] = [[255, 70, 0], 0.2, 0.55, 0.75]
    out.update(more)
    return out


def styles_doc(folder):
    """{"styles": [...], "clear_lights": [[value, words]], "note_max"}. A style: {"style", "name", "does",
    "offered": whether a new look may be made in it, "stream", "name_max", "settings": [...], "start": what a new look begins
    with, "also", "near": {"style", "settings"} for one that is not offered}."""
    try:
        rows = settings.read_file(folder, settings.BOOK_FILE)["styles"]["rows"]
        said = dict((r["name"].casefold(), r["does"]) for r in rows)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        said = {}
    out = []
    for style, name, does, parts, start in OFFERED:
        out.append({"style": style, "name": name, "does": does or said.get(name.casefold(), ""), "offered": True,
                    "settings": [_setting(style, *p) for p in parts], "start": dict((k, plain(v)) for k, v in start.items())})
    for style, name, parts, (near, start) in ONE_OFF:
        out.append({"style": style, "name": name, "does": "", "offered": False, "settings": [_setting(style, *p) for p in parts],
                    "start": {}, "near": {"style": near, "settings": dict((k, plain(v)) for k, v in start.items())}})
    for s in out:
        s.update(stream=s["style"] in drafts.STREAM_STYLES, name_max=drafts.name_limit(s["style"]), also=ALSO.get(s["style"], {}))
    return {"styles": out, "note_max": NOTE_MAX, "clear_lights": [list(c) for c in CLEAR_WORDS if c[0] in CLEAR_LIGHTS]}
