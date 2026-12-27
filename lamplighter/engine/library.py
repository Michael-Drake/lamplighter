"""The look library: every named look (LOOKS) and test card (TEST_CARDS), and finding one by name.

A STYLE is how the lights behave (Sparkle, Toggle, Glow, ...); its builder lives in a styles/ module
and drafts.STYLES names it. A LOOK is a style plus colors and settings ("Red Sparks Dark" = Sparkle
in red on dark, dense). THE LOOKS ARE SETTINGS: one entry each in settings/looks.json, loaded here.

An entry's status: "kept" means the user approved it (approved True); "tried" is in the library but not
approved; "test card" exists to check what a string renders; "draft" is a look on trial (drafts_of(),
never in LOOKS). clear_lights is what the tree's built-in lights should be doing under it: "on", "off",
"either", or one of clear_lights.CLEAR_MODES (on, in that built-in mode). Twinkly movie names are at most
15 characters (16+ gets HTTP 400); a streamed look is never a movie, so its name may be longer. A kept
look of the starter set never changes: its frames are frozen by digest in tests/frames.json, so a new idea
is a new entry, and a named color a kept look uses is not retuned lightly.

load() reads the folder into LOOKS and TEST_CARDS IN PLACE (every `from library import LOOKS` sees the
new list) and refresh() re-reads it when looks.json or colors.json changed, so the player lists a
kept look without a restart. A bad entry is left out and named in PROBLEMS; it never takes the others
down.
"""
import collections, threading

from lamplighter.engine import drafts, look_numbers, settings, streams, trees
from lamplighter.engine.drafts import Look  # noqa: F401

READS = (settings.LOOKS_FILE, settings.COLORS_FILE, settings.TREES_FILE)      # the files load() reads
LOOKS = []
TEST_CARDS = []
LOOK_TAGS = {}            # library look name -> the tags its entry names (the pairing rules, rules.py)
PROBLEMS = []             # "look <name>: <why>" for every entry left out, and a bad colors.json
UNDER = {}                # look name -> Look, what a chaser may go over: every look and draft but the layers
LEFT_OUT = set()          # the names of the kept, tried and test-card entries that did not load
DRAFTS = []               # the draft entries of the folder (raw), for drafts()
STATE = {"dir": None, "key": None, "version": 0, "unnumbered": False}
LOADING = threading.RLock()
LOOKS_MAX = 400           # the most entries read

NUMBERS = {}              # look name -> its number, every entry (kept, tried, test card, draft)
BY_NUMBER = {}            # number -> look name
DOC_KEYS = {"note", "looks", "next_number", "retired_numbers"}

Entries = collections.namedtuple("Entries", "looks test_cards tags drafts problems left_out", defaults=((),))


def parse_entries(doc, named=None, palettes=None, among=None):
    """looks.json -> Entries(looks, test_cards, {name: tags}, [draft entries], [problems]). Every problem
    names the entry. The named colors used are `named` / `palettes` (colors.json).
    A layer's look underneath is found in `among` (raw entries; default doc's own), a draft too."""
    problems = []
    if not isinstance(doc, dict) or set(doc) - DOC_KEYS or not isinstance(doc.get("looks"), list):
        return Entries([], [], {}, [], ['looks.json is {"note", "looks": [...], "next_number", "retired_numbers"}'])
    was = dict(drafts.NAMED_COLORS), dict(drafts.NAMED_PALETTES)
    if named is not None:
        _name_colors(named, palettes)
    looks, cards, tags, draft_entries, taken, left = [], [], {}, [], set(), []
    try:
        entries = doc["looks"]
        under = drafts.looks_under((entries if among is None else entries + among)[:2 * LOOKS_MAX])
        if len(entries) > LOOKS_MAX:
            problems.append("only the first %d looks are read" % LOOKS_MAX)
        for n, e in enumerate(entries[:LOOKS_MAX]):
            label = e.get("name") if isinstance(e, dict) and isinstance(e.get("name"), str) else "#%d" % (n + 1)
            if isinstance(e, dict) and e.get("status", "kept") == "draft":
                draft_entries.append(e)
                continue
            try:
                lk = drafts.entry_look(e, taken, library=True, under=under)
            except ValueError as err:
                problems.append('look "%s": %s' % (label, err))
                left.append(label)
                continue
            taken.add(lk.name)
            tags[lk.name] = list(drafts.DRAFT_TAGS[lk.name])   # its own, or a layer's look's
            (cards if e.get("status") == "test card" else looks).append(lk)
    finally:
        _name_colors(*was)        # parsing never changes the colors the running library uses
    return Entries(looks, cards, tags, draft_entries, problems, tuple(set(left) - taken))


def _name_colors(named, palettes):
    drafts.NAMED_COLORS.clear()
    drafts.NAMED_COLORS.update(named)
    drafts.NAMED_PALETTES.clear()
    drafts.NAMED_PALETTES.update(palettes or {})


def load(folder=None):
    """Read the settings folder's trees (trees.STRINGS), colors and looks into LOOKS / TEST_CARDS (in place). Returns PROBLEMS."""
    with LOADING:                         # one reading at a time: two would leave a mixture
        return _load(folder)


def _load(folder):
    folder = folder or STATE["dir"] or settings.default_dir()
    key = settings.key(folder, *READS)
    trees.load_trees(folder)
    problems = []
    try:
        named, palettes = settings.load_colors(folder)
    except ValueError as e:
        named, palettes = dict(drafts.NAMED_COLORS), dict(drafts.NAMED_PALETTES)
        problems.append("%s (keeping the colors read before)" % e)
    try:
        doc = settings.read_file(folder, settings.LOOKS_FILE)
    except FileNotFoundError:
        doc = None
        problems.append("%s: no looks.json" % folder)
    except ValueError as e:
        doc = None
        problems.append("%s (keeping the looks read before)" % e)
    if doc is not None:
        got = parse_entries(doc, named, palettes)
        LOOKS[:] = got.looks
        TEST_CARDS[:] = got.test_cards
        LEFT_OUT.clear()
        LEFT_OUT.update(got.left_out)
        LOOK_TAGS.clear()
        LOOK_TAGS.update(got.tags)
        DRAFTS[:] = got.drafts
        problems += ["looks.json: %s" % p for p in got.problems]
        by_name, by_number = look_numbers.maps(doc)
        STATE["unnumbered"] = look_numbers.numbered(doc) and any(
            "number" not in e for e in doc["looks"] if isinstance(e, dict))
        NUMBERS.clear()
        NUMBERS.update(by_name)
        BY_NUMBER.clear()
        BY_NUMBER.update(by_number)
        problems += ["looks.json: %s" % p for p in look_numbers.problems(doc)]
        _name_colors(named, palettes)
        UNDER.clear()
        UNDER.update(drafts._looks_by_name(doc["looks"][:LOOKS_MAX]) if isinstance(doc, dict)
                     and isinstance(doc.get("looks"), list) else {})
        streams.STREAM_ONLY.clear()
        streams.STREAM_ONLY.update(lk.name for lk in LOOKS + TEST_CARDS if _style_of(lk) in drafts.STREAM_STYLES)
    PROBLEMS[:] = problems
    STATE.update(dir=folder, key=key, version=STATE["version"] + 1)
    return PROBLEMS


def _style_of(lk):
    fn = getattr(lk.build, "func", lk.build)
    for k, v in drafts.STYLES.items():
        if v[1] is fn:
            return k
    return None


def refresh(folder=None):
    """Re-read the folder when looks.json, colors.json or trees.json changed (or `folder` is another). True if it did."""
    folder = folder or STATE["dir"] or settings.default_dir()
    if folder == STATE["dir"] and settings.key(folder, *READS) == STATE["key"]:
        return False
    with LOADING:                         # several threads may see the change: one reads it
        if folder == STATE["dir"] and settings.key(folder, *READS) == STATE["key"]:
            return False
        load(folder)
    return True


def drafts_of():
    """(looks, errors, {name: why}): the folder's draft entries, checked against the library. A draft
    named like a library look, or over 15 characters, is an error with its reason (why, by name)."""
    return drafts.parse_drafts(DRAFTS, set(lk.name for lk in LOOKS + TEST_CARDS))


def number_new(folder=None):
    """Give every look in a numbered looks.json that has no number (a draft written by hand) the next one,
    after a dated copy in history/. True if it wrote. Only the player calls this, so the file has one
    writer. A file with no next_number is left as it is."""
    folder = folder or STATE["dir"] or settings.default_dir()
    if not STATE["unnumbered"] and folder == STATE["dir"]:
        return False                    # as last read, every look has its number: nothing to read
    try:
        doc = settings.read_file(folder, settings.LOOKS_FILE)
    except (OSError, ValueError):
        return False
    if not look_numbers.numbered(doc) or all(
            "number" in e for e in doc.get("looks", []) if isinstance(e, dict)):
        return False
    settings.write(folder, settings.LOOKS_FILE, doc)
    return True


def name_of(v):
    """The look name `v` means: a look's number (14, "14", "#14") -> its name; anything else as it is.
    A look whose name is the text wins over a number."""
    n = look_numbers.as_number(v)
    if n is None or (isinstance(v, str) and v in NUMBERS):
        return v
    return BY_NUMBER.get(n, v)


def number_of(name):
    return NUMBERS.get(name)


def find(name):
    """The Look (or test card) called `name`, or numbered `name`. KeyError names what exists."""
    name = name_of(name)
    for lk in LOOKS + TEST_CARDS:
        if lk.name == name:
            return lk
    raise KeyError("unknown look %r; have: %s" % (name, ", ".join(lk.name for lk in LOOKS + TEST_CARDS)))


def approved():
    return [lk for lk in LOOKS if lk.approved]


load()
