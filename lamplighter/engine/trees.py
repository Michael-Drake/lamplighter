"""The trees: which light strings exist, and the bulb-map helpers a builder draws with.

STRINGS says what each string is, from the settings folder's trees.json: one entry per tree, in order, any
number from one up. A builder is handed the string it draws for (a TreeString): there is no current string
here. The first tree is the one a tool uses when none is named.

A tree has two names. "label" is the user's: any words at all. "name" is a short word made from the first label
(new_name) that never changes: the schedule, the held looks and Home Assistant know the tree by it, so a new
label loses nothing.

A bulb map holds where each bulb sits on the tree. It comes from the string itself: `layout` names the copy kept
in the settings folder's shapes/ (edits.note_string). A tree whose string has none is drawn as an invented cone
(shape.py).

Looks are always built at FPS (20); a string that draws slower gets every save_step-th frame, so a look
keeps its timing on every tree. Also here: the bulb-map helpers every shape-aware style uses
(load_layout, tree_coords, top_down_path), each given the string, and clamp, which turns a color into
the three wire bytes. Nothing here talks to a string.
"""
import collections, ipaddress, json, math, os, re, unicodedata

from lamplighter.engine import shape, unknown
from lamplighter.engine.clear_lights import CLEAR_MODES, PICK_OWN_LIGHTS

FPS = 20
UDP_PORT = 7777            # where a string takes its frames

# id: what the string calls itself, the same at any address (None: not met yet). host: its IP address, with :port when
# it is not a real one. leds: its bulbs. layout: its bulb map's file name, None: no map. fps: frames a second
# it draws. movie_frames: the most frames its movie memory holds. clear_entity: THE TREE'S BUILT-IN LIGHTS in Home
# Assistant, "" for a tree without any. clear_modes: which modes those have (clear_lights.CLEAR_MODES) and what they are called
# there, ((mode, name), ...); () for only on and off; True: every mode, names not said; None: nobody has looked yet.
TreeString = collections.namedtuple("TreeString", "name host leds layout fps movie_frames device clear_entity clear_modes height_ft "
                                    "label id",
                                    defaults=(None, None, None))    # height_ft: feet, None: not said
DEFAULTS = {"layout": None, "fps": FPS, "movie_frames": 1000, "device": "", "clear_entity": "", "clear_modes": None}
TREES_MAX = 64             # the most trees
LEDS_MIN, LEDS_MAX = 20, 2000     # the fewest and the most bulbs on one string
HEIGHT_FT_MAX = 40
LABEL_MAX = 40             # the longest name a user gives a tree
DOC_KEYS = ("note", "trees", "removed")
NEEDED = ("name", "host", "leds")
OPTIONAL_KEYS = tuple(DEFAULTS) + ("label", "note", "theme", "height_ft", "id")   # theme: the tree's tastes, read by schedule_check.py
TREE_KEYS = NEEDED + OPTIONAL_KEYS
# words the schedule, the settings and the player's state use for something else beside the trees' names
RESERVED = {"all", "at", "note", "brightness", "said", "in_step", "off", "on", "trees", "clear", "slot", "program", "problems",
            "summary", "notes", "looks", "look_numbers", "drafts", "clock_age", "late_ticks", "error", "tree"}
NAME = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
ENTITY = re.compile(r"^(light|switch)\.[a-z0-9_]{1,240}$")
PROBLEM = None             # why a whole folder's trees.json was not used, else None


def plain_label(v):
    """A tree's name as the user typed it, tidied. ValueError says what is wrong with it."""
    if not isinstance(v, str):
        raise ValueError("a tree's name is text")
    v = " ".join(unicodedata.normalize("NFC", v).split())
    if not v or len(v) > LABEL_MAX:
        raise ValueError("a tree's name is 1 to %d characters" % LABEL_MAX)
    if not all(c.isprintable() for c in v):
        raise ValueError("a tree's name cannot hold control characters")
    if v.casefold() == "all":
        raise ValueError('"All" means every tree: give the tree another name')
    return v


def new_name(label, taken):
    """The short word for a new tree called `label`, not one of `taken`: "Grand sapin" -> "grand_sapin"."""
    plain = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()
    word = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:16].strip("_")
    if not word or not word[0].isalpha() or word in RESERVED or word.endswith("_clear"):
        word = ("tree_" + word).strip("_") if word not in ("", "tree") else "tree_1"
    out, n = word, 1
    while out in taken or out in RESERVED or out.endswith("_clear"):
        n += 1
        out = "%s_%d" % (word, n)
    return out


def parse_trees(doc):
    """trees.json -> [TreeString]. ValueError names the file and the tree. "removed" keeps what a tree that is
    gone was, for when it comes back (edits.add_tree)."""
    if not isinstance(doc, dict) or unknown.extra(doc, DOC_KEYS) or not isinstance(doc.get("trees"), list) \
            or not isinstance(doc.get("removed", []), list):
        raise ValueError('trees.json is {"note", "trees": [...], "removed": [...]}')
    if not 1 <= len(doc["trees"]) <= TREES_MAX:
        raise ValueError("trees.json: 1-%d trees" % TREES_MAX)
    out, names, labels = [], set(), set()
    for i, t in enumerate(doc["trees"]):
        s = parse_tree(t, "#%d" % (i + 1))
        where = "trees.json tree %s" % s.name
        if s.name in names:
            raise ValueError("%s: name is one short lower-case word, its own" % where)
        if label(s).casefold() in labels:
            raise ValueError('%s: two trees are called "%s"' % (where, label(s)))
        names.add(s.name)
        labels.add(label(s).casefold())
        out.append(s)
    return out


def parse_tree(t, which=""):
    """One entry of trees.json -> TreeString. ValueError says what is wrong."""
    where = "trees.json tree %s" % (t.get("name") if isinstance(t, dict) and isinstance(t.get("name"), str) else which)
    if not isinstance(t, dict):
        raise ValueError("%s: an object" % where)
    extra = unknown.extra(t, TREE_KEYS, "tree %s" % (t.get("label") or t.get("name") or which))
    missing = [k for k in NEEDED if k not in t]
    if extra or missing:
        raise ValueError("%s: %s" % (where, ("unknown " + ", ".join(extra)) if extra else "needs " + ", ".join(missing)))
    v = dict(DEFAULTS, **t)
    if not isinstance(v["name"], str) or not NAME.match(v["name"]) or v["name"] in RESERVED or v["name"].endswith("_clear"):
        raise ValueError("%s: name is one short lower-case word, its own" % where)
    if v.get("label") is not None:
        try:
            v["label"] = plain_label(v["label"])
        except ValueError as e:
            raise ValueError("%s: %s" % (where, e))
    try:
        reach(v["host"])
    except ValueError:
        raise ValueError("%s: host is an IP address" % where)
    if v.get("id") is not None and (not isinstance(v["id"], str) or not re.match(r"^[0-9a-f]{6,64}$", v["id"])):
        raise ValueError("%s: id is what the string calls itself" % where)
    for k, lo, hi in (("leds", LEDS_MIN, LEDS_MAX), ("fps", 1, FPS), ("movie_frames", 1, 100000)):
        if isinstance(v[k], bool) or not isinstance(v[k], int) or not lo <= v[k] <= hi:
            raise ValueError("%s: %s is a whole number %d-%d" % (where, k, lo, hi))
    if v["layout"] is not None and (not isinstance(v["layout"], str) or os.path.basename(v["layout"]) != v["layout"]
                                    or not v["layout"].endswith(".json")):
        raise ValueError("%s: layout is the name of a bulb-map file in shapes/" % where)
    v["clear_entity"] = v["clear_entity"] or ""        # null: no built-in lights
    for k in ("device", "clear_entity", "note"):
        if k in v and not isinstance(v[k], str):
            raise ValueError("%s: %s is text" % (where, k))
    if v["clear_entity"] and not ENTITY.match(v["clear_entity"]):
        raise ValueError("%s: clear_entity is a light or a switch of Home Assistant, like light.tree" % where)
    v["clear_modes"] = _modes(v["clear_modes"], where)
    ft = v.get("height_ft")
    if ft is not None and (isinstance(ft, bool) or not isinstance(ft, (int, float)) or not 1 <= ft <= HEIGHT_FT_MAX):
        raise ValueError("%s: height_ft is the tree's height in feet, 1-%d" % (where, HEIGHT_FT_MAX))
    return TreeString(*(v.get(k) for k in TreeString._fields))


def _modes(v, where):
    """trees.json's clear_modes as TreeString has it: {mode: its name in Home Assistant} becomes pairs, false none."""
    if v is None or v is True:
        return v
    if v is False:
        return ()
    if not isinstance(v, dict) or set(v) - set(CLEAR_MODES) or not all(isinstance(n, str) and 0 < len(n) <= 200 for n in v.values()):
        raise ValueError("%s: clear_modes is true, false or {mode: its name in Home Assistant}, the modes being %s"
                         % (where, ", ".join(CLEAR_MODES)))
    return tuple((m, v[m]) for m in CLEAR_MODES if m in v)


def modes_of(tree):
    """The modes tree `tree`'s built-in lights have; () for lights that only turn on and off."""
    s = STRINGS.get(tree)
    if s is None or s.clear_modes is True:
        return CLEAR_MODES
    return tuple(m for m, _ in s.clear_modes or ())


def only_on_and_off(tree):
    """Whether the pairing rules treat tree `tree`'s built-in lights as a plug: they have no steady or twinkling mode."""
    return not set(modes_of(tree)) & set(PICK_OWN_LIGHTS)


def reach(host):
    """(HTTP address, (UDP host, UDP port)) of the string at `host`: an IP address, or address:port for one whose
    ports are all that one (strings/find.py). ValueError when it is neither."""
    ip, _, port = host.partition(":") if isinstance(host, str) else ("", "", "")
    ipaddress.IPv4Address(ip)
    if ":" in host and (not re.match(r"^[0-9]{1,5}$", port) or not 0 < int(port) < 65536):
        raise ValueError("a port is a number from 1 to 65535")
    return host, (ip, int(port or UDP_PORT))


def label(tree):
    """A tree's name as people read it: the user's own, else its short word with a capital."""
    s = STRINGS.get(tree) if isinstance(tree, str) else tree
    return s.label if s is not None and s.label else (tree if isinstance(tree, str) else s.name).replace("_", " ").title()


def called(tree):
    """A tree in a message: the name the user gave it, else its short word."""
    s = STRINGS.get(tree)
    return s.label if s is not None and s.label else tree


def named(words):
    """The short word of the tree a person means by its short word or its label, else None."""
    if words in STRINGS:
        return words
    if isinstance(words, str):
        want = " ".join(unicodedata.normalize("NFC", words).split()).casefold()
        for s in list(STRINGS.values()):
            if label(s).casefold() == want:
                return s.name
    return None


def has_lights(tree):
    """Whether tree `tree` (its name) has built-in lights. The pairing rules are for those only."""
    s = STRINGS.get(tree)
    return s is None or bool(s.clear_entity)


STRINGS = collections.OrderedDict()
MAPS = {"dir": None}       # the settings folder whose shapes/ holds the bulb maps
Read = collections.namedtuple("Read", "strings examples")      # {name: TreeString}; whether they are only the starter's examples
_READ = [Read({}, False)]  # the last reading, put here whole: STRINGS changes tree by tree, which another thread can see


def load_trees(folder=None):
    """Read the trees of a settings folder into STRINGS, in place (every module holds the same dict). True when
    they changed. A bad file in a user's folder is settings.read_file's to answer for; in a whole folder the
    trees read before stay (at the start the starter set's) and PROBLEM says why, so a bad edit never stops the
    lights. A folder with no trees.json leaves the trees as they are."""
    global PROBLEM
    from lamplighter.engine import settings
    folder, why, examples = folder or settings.default_dir(), None, _READ[0].examples
    try:
        doc, mine = settings.read_both(folder, settings.TREES_FILE)
        got = parse_trees(doc)
        examples = settings.is_layer(folder) and not mine.get("trees")
    except (OSError, ValueError) as e:
        if not isinstance(e, FileNotFoundError):
            why = "%s: %s (keeping the trees read before)" % (os.path.join(folder, settings.TREES_FILE), e)
        got = list(STRINGS.values()) or parse_trees(settings.read_file(settings.seed_dir(), settings.TREES_FILE))
    PROBLEM = why
    MAPS["dir"] = folder
    new = collections.OrderedDict((s.name, s) for s in got)
    _READ[0] = Read(new, examples)
    if list(new.items()) == list(STRINGS.items()):
        return False
    STRINGS.update(new)                    # never empty on the way: other threads read it
    for n in [n for n in STRINGS if n not in new]:
        del STRINGS[n]
    for n in new:
        STRINGS.move_to_end(n)
    return True


def last_read():
    """The trees as last read, and whether the user has none of their own (Read): the two always belong together."""
    return _READ[0]


def first_tree():
    """The name of the first tree, the one a tool uses when none is named."""
    return next(iter(STRINGS))


def save_step(s):
    """The frame step a movie is saved at on string `s`: FPS over the rate the string draws (1 for a
    string that draws 20 frames a second, 2 for one that draws 10)."""
    return max(1, FPS // s.fps)


def string_for(target):
    """The TreeString a name ("spruce") or a host ("192.0.2.12") means, or None."""
    if named(target):
        return STRINGS[named(target)]
    for s in STRINGS.values():
        if s.host == target:
            return s
    return None


def get_string(name):
    """The TreeString called `name`. KeyError names what exists."""
    s = STRINGS.get(named(name))
    if s is None:
        raise KeyError("unknown string %r; have: %s" % (name, ", ".join(STRINGS)))
    return s


def layout_path(tree):
    """The bulb-map file of string `tree` (a TreeString): in the settings folder's shapes/, or the absolute path
    with_layout gave it. None: the tree has no map."""
    if tree.layout is None:
        return None
    return os.path.join(MAPS["dir"] or "", "shapes", tree.layout)


def with_layout(tree, path):
    """String `tree` drawn with another bulb map (`path`); None or "" leaves it as it is."""
    return tree._replace(layout=os.path.abspath(path)) if path else tree


def load_layout(where):
    """The bulb map's coordinates: one {x, y, z} per bulb, wire order. y is 0 at the bottom.
    `where`: a TreeString (its bulb map) or a file path. A tree whose map is missing, damaged or for another
    number of bulbs is drawn as an invented cone."""
    if not isinstance(where, TreeString):
        return _read_map(where)
    path = layout_path(where)
    try:
        got = _read_map(path) if path else None
    except (OSError, ValueError, KeyError, TypeError):
        got = None
    good = got is not None and (len(got) == where.leds or os.path.isabs(where.layout))      # one given by path is the asker's
    return got if good else shape.made_up(where.name, where.leds)


def _read_map(path):
    with open(path, encoding="utf-8") as fh:
        got = json.load(fh)["coordinates"]
    if not isinstance(got, list) or not all(isinstance(p, dict) and all(
            isinstance(p.get(k), (int, float)) and math.isfinite(p[k]) for k in "xyz") for p in got):
        raise ValueError("%s: coordinates is a list of {x, y, z}" % os.path.basename(path))
    return got


def clamp(c):
    return bytes(max(0, min(255, int(v))) for v in c)


def top_down_path(tree):
    """Bulb indices of string `tree` from the top of the tree down the spiral, using its camera map.

    The wire is taken to be wound in three parts: it starts partway up and spirals DOWN the lower part,
    runs straight back up the side, then spirals UP the upper part to the top. Both spirals turn the same
    way, so top-down is the upper part from the last bulb backward, then a jump to the lower-part bulb
    nearest to where the upper part starts, and on down to the bottom. The straight run is skipped.

    A string wound another way (from the bottom up, from the top down, or in no order) has no such parts: its bulbs
    are taken in the order of their height."""
    c = load_layout(tree)
    N = tree.leds
    ys = [p["y"] for p in c]
    sm = [sum(ys[max(0, i - 5):i + 6]) / len(ys[max(0, i - 5):i + 6]) for i in range(N)]
    low = min(range(N // 4, 3 * N // 4), key=lambda i: sm[i])        # bottom of the tree along the wire
    # end of the straight run = first bulb after `low` back up at the height where the lower spiral starts
    top_end = next((i for i in range(low, N) if sm[i] >= max(sm[:40]) - 0.02), None)
    by_height = sorted(range(N), key=lambda i: -ys[i])
    if top_end is None:
        return by_height
    upper = list(range(N - 1, top_end - 1, -1))
    pt = lambda i: (c[i]["x"], c[i]["y"], c[i]["z"])
    join = min(range(0, low), key=lambda j: math.dist(pt(j), pt(top_end)))
    path = upper + list(range(join, low + 1))
    down = [sm[i] for i in path[::max(1, N // 40)]]
    climbs = sum(max(0.0, b - a) for a, b in zip(down, down[1:]))
    rough = sum(abs(ys[i] - sm[i]) for i in path) / len(path)      # neighbors on the wire hang at about one height
    return path if rough < 0.12 and climbs < 0.8 and down[0] > max(sm) - 0.15 and down[-1] < min(sm) + 0.15 else by_height


def tree_coords(tree):
    """(angle, height 0-1, x, y, z) per bulb of string `tree`, from its camera map."""
    c = load_layout(tree)
    N = tree.leds
    cx = sum(p["x"] for p in c) / N
    cz = sum(p["z"] for p in c) / N
    return [(math.atan2(p["z"] - cz, p["x"] - cx), p["y"], p["x"] - cx, p["y"], p["z"] - cz) for p in c]


load_trees()
