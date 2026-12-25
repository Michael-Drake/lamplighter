"""Ring transitions between shows: the settings, and drawing one frame of a change.

A tree is cut into `rings` equal bands of height on its bulb map, ring 0 at the top. A front runs down
them all in `seconds`, and what a ring shows depends only on how far the front has passed it: a stack
of LAYERS, the first ones a set number of rings deep, the last (the new show) all the rest. Rings the
front has not reached still show the old show.

    type 1  wave        new
    type 2  ring        lit ring (thickness), new
    type 3  two rings   [lit ring,] base (gap), [lit ring,] new

settings/transitions.json is read by Reader (the player's, re-read when it changes) and checked by
settings.check. A missing file means no transitions; a bad one means none either, and says why. Nothing
here renders a look, touches a string or keeps time: waves.py plays a transition on a tree, and
pages/viewer.py draws one on the screen.
"""
import collections

from lamplighter.engine import named_colors
from lamplighter.engine import drafts
from lamplighter.engine import library
from lamplighter.engine import settings, unknown
from lamplighter.engine.clear_lights import CLEAR_MODES
from lamplighter.engine.trees import FPS, tree_coords

FILE = settings.TRANSITIONS_FILE
TYPES = collections.OrderedDict(((1, "wave"), (2, "ring"), (3, "two rings")))
SECONDS = (0.5, 60)
RINGS = (4, 200)
WIDTH = (1, 200)           # thickness and gap, in rings
TOTAL_MAX_S = 120          # the longest a whole transition may take, last ring included
EDGES = ("plain", "ring")
OWN_CLEAR = "steady-warm-white"      # what base_own_lights "clear" means (plain on where there are no modes)
OWN_DWELL_S = 6.0          # the shortest time worth switching a tree's built-in lights for
OLD, NEW, BASE, RING = "old", "new", "base", "ring"
BUILT_IN = {"white": named_colors.WHITE, "candle": named_colors.CLEAR_MATCH}

Cfg = collections.namedtuple("Cfg", "on type seconds rings color brightness thickness between base_look "
                                    "base_own_lights gap ring_one ring_two")


# ---------------------------------------------------------------- the settings ----

def _obj(v, where, keys):
    if not isinstance(v, dict) or unknown.extra(v, keys, where[len(FILE):].strip()):
        raise ValueError("%s is {%s}" % (where, ", ".join('"%s"' % k for k in keys)))
    return v


def _number(v, where, lo, hi, whole=True):
    if isinstance(v, bool) or not isinstance(v, int if whole else (int, float)) or not lo <= v <= hi:
        raise ValueError("%s: a %snumber %s-%s" % (where, "whole " if whole else "", lo, hi))
    return v


def _one_of(v, where, words):
    if not isinstance(v, str) or v not in words:
        raise ValueError("%s: one of %s" % (where, ", ".join(words)))
    return v


def _between(v, named, palettes, where):
    """between_color -> its colors, one after another along the string: a named color, [r, g, b], or a
    palette (by name, or a list of colors)."""
    if isinstance(v, list) and v and not all(isinstance(x, int) for x in v):
        if len(v) > settings.PALETTE_MAX:
            raise ValueError("%s: at most %d colors" % (where, settings.PALETTE_MAX))
        return tuple(_between(x, named, {}, where)[0] for x in v)
    if isinstance(v, str):
        got = named.get(v) or BUILT_IN.get(v)
        if got is None and v not in palettes:
            raise ValueError("%s: no color or palette called %r in colors.json" % (where, v))
        return (tuple(got),) if got is not None else tuple(tuple(c) for c in palettes[v])
    return (settings._rgb(v, where),)


def type_of(v, where="transition"):
    """1, 2 or 3 from a number or its text (HTTP)."""
    n = int(v) if isinstance(v, str) and v.isdigit() else v
    if isinstance(n, bool) or not isinstance(n, int) or n not in TYPES:
        raise ValueError("%s: type is %s" % (where, ", ".join("%d (%s)" % t for t in TYPES.items())))
    return n


def parse(doc, named=None, is_look=None, palettes=None):
    """transitions.json -> Cfg. ValueError names the entry. `named`, `palettes`: colors.json's (default
    the running library's); `is_look(name)`: whether there is a look of that name (base_look)."""
    named = drafts.NAMED_COLORS if named is None else named
    palettes = drafts.NAMED_PALETTES if palettes is None else palettes
    doc = _obj(doc, FILE, ("note", "said", "on", "type", "seconds", "rings", "ring", "two_rings"))
    on = doc.get("on", True)
    if not isinstance(on, bool):
        raise ValueError("%s on: true or false" % FILE)
    if isinstance(doc.get("type"), str):
        raise ValueError("%s type: 1, 2 or 3" % FILE)
    kind = type_of(doc.get("type", 2), FILE)
    seconds = _number(doc.get("seconds", 4), FILE + " seconds", *SECONDS, whole=False)
    rings = _number(doc.get("rings", 40), FILE + " rings", *RINGS)
    ring = _obj(doc.get("ring", {}), FILE + " ring", ("said", "color", "brightness", "thickness"))
    two = _obj(doc.get("two_rings", {}), FILE + " two_rings",
               ("said", "between_color", "base_look", "base_own_lights", "gap", "ring_one", "ring_two"))
    color = ring.get("color", "white")
    if isinstance(color, str):
        rgb = named.get(color) or BUILT_IN.get(color)
        if rgb is None:
            raise ValueError("%s ring color: no color called %r in colors.json" % (FILE, color))
    else:
        rgb = settings._rgb(color, FILE + " ring color")
    between = _between(two.get("between_color", "candle"), named, palettes, FILE + " two_rings between_color")
    base_look = two.get("base_look")
    if base_look is not None and not (isinstance(base_look, str) and is_look is not None and is_look(base_look)):
        raise ValueError("%s two_rings base_look: null (between_color is drawn) or a look's name; there is no look "
                         "called %r" % (FILE, base_look))
    own = _one_of(two.get("base_own_lights", "clear"), FILE + " two_rings base_own_lights",
                  ("clear", "on", "off") + tuple(CLEAR_MODES))
    cfg = Cfg(on, kind, seconds, rings, tuple(rgb),
              _number(ring.get("brightness", 100), FILE + " ring brightness", 0, 100),
              _number(ring.get("thickness", 4), FILE + " ring thickness", *WIDTH),
              between, base_look, OWN_CLEAR if own == "clear" else own,
              _number(two.get("gap", max(1, round(rings / 3))), FILE + " two_rings gap", *WIDTH),
              _one_of(two.get("ring_one", "plain"), FILE + " two_rings ring_one", EDGES),
              _one_of(two.get("ring_two", "plain"), FILE + " two_rings ring_two", EDGES))
    for k in TYPES:            # every type, not only the one set: a pick may ask for any
        total = ticks(cfg._replace(type=k)) / FPS
        if total > TOTAL_MAX_S:
            raise ValueError("%s: type %d would take %d s with these settings; the most is %d s"
                             % (FILE, k, total, TOTAL_MAX_S))
    return cfg


def read_doc(folder):
    """transitions.json as it is (a dict). FileNotFoundError when there is none."""
    return settings.read_file(folder, FILE)


def _is_look(name):
    return any(lk.name == name for lk in library.LOOKS + library.drafts_of()[0])


def check(folder, named=None, names=None, palettes=None):
    """transitions.json's problems ([] when it is good or absent). `names`: the folder's look names."""
    try:
        parse(read_doc(folder), named, _is_look if names is None else lambda n: n in names, palettes)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        return [str(e) if str(e).startswith(FILE) else "%s: %s" % (FILE, e)]
    return []


class Reader(object):
    """The player's transitions.json: cfg (None: no file, or a bad one) and problem (why it is bad)."""

    def __init__(self, folder):
        self.folder, self.cfg, self.problem, self._key = folder, None, None, None

    def refresh(self):
        """Read it again when it, the colors or the looks changed. Returns cfg."""
        if not self.folder:
            return None
        key = settings.key(self.folder, FILE, settings.COLORS_FILE, settings.LOOKS_FILE)
        if key != self._key:
            self._key = key
            library.refresh(self.folder)
            try:
                self.cfg, self.problem = parse(read_doc(self.folder), is_look=_is_look), None
            except FileNotFoundError:
                self.cfg = self.problem = None
            except (OSError, ValueError) as e:
                self.cfg = None
                self.problem = str(e) if str(e).startswith(FILE) else "%s: %s" % (FILE, e)
        return self.cfg


# ---------------------------------------------------------------- the drawing ----

def layers(cfg):
    """What follows the front, nearest first: [(what, how many rings deep)]; the new show after them all."""
    ring = [(RING, cfg.thickness)]
    if cfg.type == 1:
        return []
    if cfg.type == 2:
        return ring
    return ((ring if cfg.ring_one == "ring" else []) + [(BASE, cfg.gap)]
            + (ring if cfg.ring_two == "ring" else []))


def lead(cfg, tick):
    """How many rings the front has reached `tick` ticks (at FPS) in: 0 at the start."""
    return int(tick * cfg.rings / (cfg.seconds * FPS) + 1e-9)


def _tick_at(cfg, rings):
    """The first tick the front has reached `rings` rings."""
    n = max(0, int(rings * cfg.seconds * FPS / cfg.rings) - 1)
    while lead(cfg, n) < rings:
        n += 1
    return n


def ticks(cfg):
    """The transition's length: the tick at which every ring shows the new show."""
    return _tick_at(cfg, cfg.rings + sum(n for _, n in layers(cfg)))


def shown(cfg, tick, ring):
    """What `ring` shows at `tick`: OLD, RING, BASE or NEW."""
    past = lead(cfg, tick) - 1 - ring
    if past < 0:
        return OLD
    for what, deep in layers(cfg):
        if past < deep:
            return what
        past -= deep
    return NEW


def middle(cfg, what):
    """The first tick at which the middle ring shows `what` (BASE or NEW): when the tree's built-in lights
    follow. None when this transition never shows it."""
    before = 0
    for name, deep in layers(cfg):
        if name == what:
            break
        before += deep
    else:
        if what != NEW:
            return None
    return _tick_at(cfg, cfg.rings // 2 + 1 + before)


def own_steps(cfg):
    """(the tick the tree's built-in lights go to base_own_lights or None, the tick they go to the new
    show's). None when the base is at the middle too briefly for Home Assistant to do both."""
    base, new = middle(cfg, BASE), middle(cfg, NEW)
    return (base if base is not None and new - base >= OWN_DWELL_S * FPS else None), new


_BANDS = {}
BANDS_MAX = 32             # ring maps kept


def bands(tree, rings):
    """Each ring's bulbs, top ring first, from the bulb map of `tree` (a TreeString): equal bands of
    height, so a ring may hold no bulb."""
    key = (tree.name, tree.layout, tree.leds, rings)
    got = _BANDS.get(key)
    if got is None:
        ys = [c[1] for c in tree_coords(tree)][:tree.leds]
        top, tall = max(ys), (max(ys) - min(ys)) or 1.0
        got = [[] for _ in range(rings)]
        for i, y in enumerate(ys):
            got[min(rings - 1, int((top - y) / tall * rings))].append(i)
        if len(_BANDS) >= BANDS_MAX:
            _BANDS.clear()
        _BANDS[key] = got
    return got


def ring_rgb(cfg):
    return bytes(int(round(c * cfg.brightness / 100.0)) for c in cfg.color)


def between_frame(cfg, leds):
    """The band between the two rings with no base_look: between_color, steady, on every bulb."""
    row = b"".join(bytes(c) for c in cfg.between)
    return (row * (leds // len(cfg.between) + 1))[:3 * leds]


def compose(cfg, tree, tick, old, new, base=None):
    """One frame of the transition: `old`, `new` and `base` are this moment's frames of each (base
    defaults to between_color)."""
    if tick >= ticks(cfg):
        return bytes(new)
    out, lit = bytearray(old), ring_rgb(cfg)
    base = base if base is not None else between_frame(cfg, tree.leds)
    for r, bulbs in enumerate(bands(tree, cfg.rings)):
        what = shown(cfg, tick, r)
        if what == OLD:
            break                  # the front has reached none below either
        src = new if what == NEW else base if what == BASE else None
        for i in bulbs:
            o = 3 * i
            out[o:o + 3] = lit if src is None else src[o:o + 3]
    return bytes(out)
