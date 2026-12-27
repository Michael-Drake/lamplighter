"""The settings: everything the user decides about the trees, as data, in two layers.

    trees.json        the strings: host, bulbs, bulb map, fps, movie memory, built-in lights, theme (trees.py)
    colors.json       the named colors ("candle", "classic gold", "red"), palettes and color families
    looks.json        every look: kept, tried, test card or draft, each with its number (look_numbers.py),
                      style, settings, built-in lights, tags and note
    rules.json        the pairing rules (rules.py); a look's tags are on the look
    seasons.json      the seasons, named date spans a look may be tagged with (schedule_check.py)
    days.json         the day maker: how each day's schedule is made (day_maker.py), and the time zone
    transitions.json  how a tree changes from one show to the next (transitions.py)
    example.json      an example of per-tree tastes, off until the user turns it on (example.py)
    book.json         the Light Book's words and order (pages/book.py)
    programs/         the programs, schedules written by hand (programs.py)

STARTER is the set that ships inside the program. Nothing writes there. A data folder's settings/ holds
the user's changes only (layer.py); read_file gives the two together, so nothing else needs to know. There
beside the changes: history/, a dated copy of a file before each write, and last-good/, the last version of
each file that could be read. A file that is damaged is not used: its last good version is, else the
starter's, and damaged() says so in plain words. A setting this version does not know (unknown.py) costs nothing but
itself: the file keeps it, the program goes without, and damaged() names it.

A folder without layer.MARK is a whole set by itself, read as it stands (the starter set, or a folder given
with --settings). Which folder a process reads when it is not told: LAMPLIGHTER_SETTINGS, else the starter set.
"""
import calendar, copy, datetime, hashlib, json, os, re, shutil, threading

from lamplighter.engine import layer, unknown
from lamplighter.engine.log import log

STARTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "starter")

TREES_FILE, COLORS_FILE, LOOKS_FILE, RULES_FILE = "trees.json", "colors.json", "looks.json", "rules.json"
SEASONS_FILE, DAYS_FILE, TRANSITIONS_FILE = "seasons.json", "days.json", "transitions.json"
EXAMPLE_FILE, BOOK_FILE = "example.json", "book.json"
PROGRAMS_DIR, HISTORY_DIR, GOOD_DIR, SHAPES_DIR = "programs", "history", "last-good", "shapes"
SEEN_FILE = "starter-set.json"         # in last-good/: the starter set the user's changes were last used with
ZONE_FILE = "found-zone.json"          # {"zone"}: the time zone the first setup found; no change of the user's
FILES = (TREES_FILE, COLORS_FILE, LOOKS_FILE, RULES_FILE)      # the files a whole set must have
LAYERED = FILES + (SEASONS_FILE, DAYS_FILE, TRANSITIONS_FILE, EXAMPLE_FILE, BOOK_FILE)
MAX_BYTES = {TREES_FILE: 512 * 1024, COLORS_FILE: 128 * 1024, LOOKS_FILE: 2048 * 1024, RULES_FILE: 256 * 1024,
             SEASONS_FILE: 64 * 1024, DAYS_FILE: 128 * 1024, TRANSITIONS_FILE: 64 * 1024, EXAMPLE_FILE: 64 * 1024,
             BOOK_FILE: 128 * 1024}      # the most read of each
HISTORY_KEEP = 200     # the most dated copies kept per settings file
NAMES_MAX = 64         # named colors, and named palettes, at most this many each
PALETTE_MAX = 16       # the most colors in a named palette

_READ = {}                       # (folder, name) -> (key, document, the user's changes): the last read of a file in two layers
_SAID = {}                       # (folder, name) -> what was last logged of those
_PROBLEMS = {}                   # (folder, name) -> why the user's file is not used
_UNKNOWN = {}                    # (folder, name) -> (the document with what this version does not know, [unknown.Found])
_ZONE = {}                       # folder -> (key, the zone found): the last read of ZONE_FILE
_LOCK = threading.RLock()


def default_dir():
    """The settings folder this process reads: LAMPLIGHTER_SETTINGS, else the starter set."""
    return os.environ.get("LAMPLIGHTER_SETTINGS") or STARTER


def seed_dir():
    """The starter set that ships with the program."""
    return STARTER


def is_layer(folder):
    """Whether `folder` holds the user's changes only, over the starter set."""
    return os.path.exists(os.path.join(folder, layer.MARK))


def read(path, max_bytes=512 * 1024):
    """A JSON settings file. ValueError names the file and what is wrong; FileNotFoundError passes."""
    with open(path, "rb") as fh:
        raw = fh.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("%s is over %d KB" % (os.path.basename(path), max_bytes // 1024))
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as e:
        raise ValueError("%s is not valid JSON: %s" % (os.path.basename(path), e))


def read_file(folder, name):
    """The settings document `name` as the program uses it: in a user's folder, the starter's with their
    changes over it. FileNotFoundError when there is none."""
    if not is_layer(folder):
        return read(os.path.join(folder, name), MAX_BYTES.get(name, 64 * 1024))
    return copy.deepcopy(_both(folder, name)[0])


def read_both(folder, name):
    """(read_file, changes) of settings file `name`, both from one reading of it."""
    if not is_layer(folder):
        return read_file(folder, name), {}
    return copy.deepcopy(_both(folder, name))


def changes(folder, name):
    """The user's own part of settings file `name`, as it is used (layer.py)."""
    return copy.deepcopy(_both(folder, name)[1]) if is_layer(folder) else {}


def starter(name):
    """The starter set's own document `name`, or None."""
    try:
        return read(os.path.join(STARTER, name), MAX_BYTES.get(name, 64 * 1024))
    except FileNotFoundError:
        return None


def _both(folder, name):
    """(document, the user's changes in it) for a user's folder, read again only when a file changed."""
    at, k = (os.path.abspath(folder), name), (STARTER, key(folder, name))
    with _LOCK:
        hit = _READ.get(at)
        if hit is not None and hit[0] == k:
            return hit[1], hit[2]
        base, why, got = starter(name), None, None
        _UNKNOWN.pop(at, None)
        for where, path in (("yours", os.path.join(folder, name)), ("good", os.path.join(folder, GOOD_DIR, name))):
            if why is None and where == "good":
                break                        # no file of the user's: the starter's as it is
            try:
                mine = read(path, MAX_BYTES.get(name, 64 * 1024))
                raw = copy.deepcopy(mine) if name in layer.WHOLE else layer.merge(name, base, mine)
                got = (_whole(name, base, mine), mine)
                _keep_unknown(at, name, raw)
                if name in layer.WHOLE and at in _UNKNOWN:
                    got = (got[0], _set_aside(name, mine)[0])
                break
            except FileNotFoundError:
                continue
            except (OSError, ValueError, TypeError, AttributeError, KeyError) as e:
                why = why or str(e) or type(e).__name__
        if why is None:
            _PROBLEMS.pop(at, None)
        else:
            said = "Your changes in %s cannot be read, so %s used until they are put right (%s)." % (
                name, "their last good version is" if got else
                "the example trees are" if name == TREES_FILE else "the starter set is", why)
            if _PROBLEMS.get(at) != said:
                log("settings:", said)
            _PROBLEMS[at] = said
        if got is None:
            if base is None:
                raise FileNotFoundError(os.path.join(folder, name))
            got = (_whole(name, base, {}) if name not in layer.WHOLE else base, {})
        _READ[at] = (k,) + got
        return got


def _whole(name, base, mine):
    """The document `mine` makes of the starter's, checked. ValueError says what is wrong with it."""
    if name in layer.WHOLE:
        if name == TREES_FILE and isinstance(mine, dict) and mine.get("trees") == [] and base is not None:
            validate(name, dict(mine, trees=base["trees"]))    # the last tree was removed: what those were is kept beside
            return base
        doc = _set_aside(name, mine)[0]
        validate(name, doc)
        return doc
    doc = _set_aside(name, layer.merge(name, base, mine))[0]
    validate(name, doc)
    return doc


def _set_aside(name, doc):
    """(a copy of `doc` without the settings this version does not know, [unknown.Found])."""
    doc = copy.deepcopy(doc)
    with unknown.set_aside(name) as found:
        for part in _parts(name, doc):
            try:
                part()
            except (ValueError, TypeError, AttributeError, KeyError):
                pass                         # validate() says what is wrong with it
    return doc, found


def _parts(name, doc):
    """The calls that between them look at every setting in document `name`."""
    from lamplighter.engine import day_maker, drafts, trees
    if not isinstance(doc, dict):
        return
    if name == TREES_FILE:
        yield lambda: unknown.extra(doc, trees.DOC_KEYS)
        for t in [t for k in ("trees", "removed") if isinstance(doc.get(k), list) for t in doc[k]]:
            yield lambda: trees.parse_tree(t)
            if isinstance(t, dict) and "theme" in t:
                yield lambda: parse_theme(t.get("label") or t.get("name"), t["theme"], None)
    elif name == LOOKS_FILE:
        for e in [e for e in doc.get("looks", []) if isinstance(e, dict)]:
            place = 'look "%s"' % e.get("name")
            yield lambda: unknown.extra(e, drafts.ENTRY_KEYS, place)
            if e.get("style") in drafts.STYLES and isinstance(e.get("settings"), dict):
                yield lambda: unknown.extra(e["settings"], drafts.STYLES[e["style"]][2], place)
    elif name == BOOK_FILE:
        have = starter(name)
        yield lambda: unknown.extra(doc, have)
        for k in ("day", "styles", "combine", "saved", "drafts"):         # the other parts are lists of words by name
            yield lambda: unknown.extra(doc[k], have[k], k)
    else:
        yield lambda: validate(name, doc)
        if name == DAYS_FILE and isinstance(doc.get("staples"), dict):
            yield lambda: day_maker.staples_of(doc["staples"], [t for t, v in doc["staples"].items() if isinstance(v, dict)])


def _keep_unknown(at, name, raw):
    found = _set_aside(name, raw)[1]
    if found:
        _UNKNOWN[at] = (raw, found)
        said = unknown.say(found)
        if _SAID.get(at) != said:
            for s in said:
                log("settings:", s)
        _SAID[at] = said
    else:
        _SAID.pop(at, None)


def with_unknown(folder, name, doc):
    """`doc`, about to be written in place of the user's document `name`, with the settings of it that this version
    does not know: nobody's change takes those away unasked."""
    if not is_layer(folder):
        return doc
    with _LOCK:
        clean = _both(folder, name)[0]
        raw = _UNKNOWN.get((os.path.abspath(folder), name))
        return doc if raw is None else unknown.put_back(copy.deepcopy(doc), clean, raw[0])


def validate(name, doc):
    """ValueError when the program could not use settings document `name`. A single bad look is not that: the
    library leaves it out and names it."""
    if name == TREES_FILE:
        from lamplighter.engine import trees
        trees.parse_trees(doc)
    elif name == COLORS_FILE:
        parse_colors(doc)
    elif name == RULES_FILE:
        from lamplighter.engine import rules
        rules.Rules(doc)
    elif name == SEASONS_FILE:
        parse_seasons(doc)
    elif name == DAYS_FILE:
        from lamplighter.engine import day_maker
        day_maker.parse(doc, [])
    elif name == TRANSITIONS_FILE:
        from lamplighter.engine import transitions
        transitions.parse(doc, is_look=lambda n: True)
    elif name == EXAMPLE_FILE:
        from lamplighter.engine import example
        example.parse(doc)


def damaged(folder):
    """What is wrong with the user's files, or not known to this version, in plain words ([] when every one is in use as
    it is)."""
    if not folder or not is_layer(folder):
        return []
    for name in LAYERED:
        _both(folder, name)
    at = os.path.abspath(folder)
    return [_PROBLEMS[(at, n)] for n in LAYERED if (at, n) in _PROBLEMS] + [
        s for n in LAYERED if (at, n) in _UNKNOWN for s in unknown.say(_UNKNOWN[(at, n)][1])] + [
        '%s the settings file "%s". It does nothing here.' % (unknown.WORDS, n) for n in _strangers(folder)]


def _strangers(folder):
    """The files among the user's settings that no part of this version reads."""
    from lamplighter.engine import together
    try:
        return sorted(n for n in os.listdir(folder) if n.endswith(".json") and n not in LAYERED + (ZONE_FILE, together.JOURNAL))
    except OSError:
        return []


def stamp(now=None):
    return (now or datetime.datetime.now()).strftime("%Y%m%d-%H%M%S")


def keep_history(folder, name, now=None):
    """Copy settings file `name` (as it is now) to history/<stem>.<stamp><ext>; prune to HISTORY_KEEP.
    Returns the copy's path, or None when there was nothing to copy."""
    src = os.path.join(folder, name)
    if not os.path.exists(src):
        return None
    hist = os.path.join(folder, HISTORY_DIR)
    os.makedirs(hist, exist_ok=True)
    stem, ext = os.path.splitext(name.replace("/", "-"))
    base = "%s.%s" % (stem, stamp(now))
    dest, n = os.path.join(hist, base + ext), 1
    while os.path.exists(dest):
        n += 1
        dest = os.path.join(hist, "%s-%d%s" % (base, n, ext))
    shutil.copy2(src, dest)
    mine = sorted(f for f in os.listdir(hist) if f.startswith(stem + ".") and f.endswith(ext))
    for old in mine[:-HISTORY_KEEP]:
        os.remove(os.path.join(hist, old))
    return dest


def write_whole(path, doc, sync=True):
    """Write a JSON file so that a crash leaves the old one or the new one, never a part. With `sync` a power cut
    does too; that can take a moment, so what is written while the trees' clock waits goes without."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
        if sync:
            fh.flush()
            os.fsync(fh.fileno())
    os.replace(tmp, path)
    return path


def write(folder, name, doc, now=None):
    """Write settings document `name`, after a dated copy of the old file in history/. In a user's folder only
    what differs from the starter's is stored. looks.json (numbered): a look that is gone has its number
    retired, a new look gets the next one (look_numbers.on_write)."""
    with _LOCK:
        if name == LOOKS_FILE:
            from lamplighter.engine import look_numbers
            try:
                old = read_file(folder, name)
            except (FileNotFoundError, ValueError):
                old = None
            look_numbers.on_write(old, doc)
        if is_layer(folder):
            doc = with_unknown(folder, name, doc)
            return write_changes(folder, name, doc if name in layer.WHOLE else
                                 layer.split(name, starter(name), changes(folder, name), doc), now)
        _not_the_starter(folder)
        keep_history(folder, name, now)
        return write_whole(os.path.join(folder, name), doc)


def write_changes(folder, name, mine, now=None):
    """Store the user's own part of `name`, when the program can use what it makes; ValueError says why not."""
    with _LOCK:
        _not_the_starter(folder)
        _whole(name, starter(name), mine)
        keep_history(folder, name, now)
        path = write_whole(os.path.join(folder, name), mine)
        write_whole(os.path.join(folder, GOOD_DIR, name), mine)
        _READ.pop((os.path.abspath(folder), name), None)
        return path


def _not_the_starter(folder):
    if os.path.realpath(folder) == os.path.realpath(STARTER):
        raise ValueError("the starter set is never changed: give a data folder")


def key(folder, *names):
    """A change key for settings files (mtime, size): unchanged key, unchanged files. In a user's folder the
    starter's files count too."""
    out = []
    for where in (folder, STARTER) if is_layer(folder) else (folder,):
        for n in names:
            try:
                st = os.stat(os.path.join(where, n))
                out.append((n, st.st_mtime, st.st_size))
            except OSError:
                out.append((n, None, None))
    return tuple(out)


def version(folder):
    """A short text that changes when anything a person can change in the folder does: a file saved from a page, the
    command line or by hand. Cheap: it looks at the files' times and sizes only."""
    out = []
    for where, names in ((folder, LAYERED), (os.path.join(folder, PROGRAMS_DIR), None)):
        try:
            with os.scandir(where) as found:
                for e in found:
                    if (names is None and e.name.endswith(".json")) or (names is not None and e.name in names):
                        st = e.stat()
                        out.append((where == folder, e.name, st.st_mtime_ns, st.st_size, st.st_ino))
        except OSError:
            pass
    return hashlib.sha256(repr(sorted(out)).encode()).hexdigest()[:12]


# ---------------------------------------------------------------- programs written by hand ----

def program_dirs(folder):
    """Where program files are looked for, the user's first."""
    return [os.path.join(d, PROGRAMS_DIR) for d in ([folder, STARTER] if is_layer(folder) else [folder])]


# ---------------------------------------------------------------- colors ----

def _rgb(v, where):
    if (not isinstance(v, list) or len(v) != 3
            or not all(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255 for c in v)):
        raise ValueError("%s: a color is three whole numbers 0-255, like [255, 28, 0]" % where)
    return tuple(v)


def _cname(n):
    return isinstance(n, str) and re.match(r"^[a-z][a-z0-9 -]{0,23}$", n) is not None


def parse_colors(doc):
    """colors.json -> ({name: (r, g, b)}, {palette: [(r, g, b), ...]}). ValueError names the entry."""
    if not isinstance(doc, dict) or unknown.extra(doc, {"note", "colors", "palettes", "families"}):
        raise ValueError('colors.json is {"note", "colors", "palettes", "families"}')
    if "families" in doc:      # the schedule check's color families
        parse_families(doc["families"])
    cols, pals = doc.get("colors", {}), doc.get("palettes", {})
    if not isinstance(cols, dict) or len(cols) > NAMES_MAX:
        raise ValueError('colors.json "colors": a name -> [r, g, b] map (at most %d)' % NAMES_MAX)
    if not isinstance(pals, dict) or len(pals) > NAMES_MAX:
        raise ValueError('colors.json "palettes": a name -> list of colors map (at most %d)' % NAMES_MAX)
    named = {}
    for n, v in cols.items():
        if not _cname(n):
            raise ValueError('colors.json color "%s": a name is lower-case words, up to 24 characters' % n)
        named[n] = _rgb(v, 'colors.json color "%s"' % n)
    palettes = {}
    for n, v in pals.items():
        where = 'colors.json palette "%s"' % n
        if not _cname(n) or n in named:
            raise ValueError("%s: a name is lower-case words, not also a color's name" % where)
        if not isinstance(v, list) or not 1 <= len(v) <= PALETTE_MAX:
            raise ValueError("%s: a list of 1-%d colors" % (where, PALETTE_MAX))
        out = []
        for c in v:
            if isinstance(c, str):
                if c not in named:
                    raise ValueError("%s: no color called %r" % (where, c))
                out.append(named[c])
            else:
                out.append(_rgb(c, where))
        palettes[n] = out
    return named, palettes


def load_colors(folder=None):
    """The named colors and palettes in `folder` (default_dir()). No file: ({}, {})."""
    try:
        return parse_colors(read_file(folder or default_dir(), COLORS_FILE))
    except FileNotFoundError:
        return {}, {}


# ---------------------------------------------------------------- the schedule check's settings ----
# (schedule_check.py measures and checks against them)

WEEKDAYS = [d.lower() for d in calendar.day_name]
MONTHS = [m[:3] for m in calendar.month_name]


def parse_families(v):
    """colors.json "families" -> {"lit_min": n, "families": [(name, [(lo, hi)] or None, (slo, shi))]}.
    ValueError names the entry."""
    where = 'colors.json "families"'
    if not isinstance(v, dict) or unknown.extra(v, {"note", "lit_min", "families"}, "families"):
        raise ValueError('%s: {"note", "lit_min", "families": [...]}' % where)
    lit = v.get("lit_min", 16)
    if isinstance(lit, bool) or not isinstance(lit, int) or not 1 <= lit <= 255:
        raise ValueError("%s: lit_min is a whole number 1-255" % where)
    fams = v.get("families")
    if not isinstance(fams, list) or not 1 <= len(fams) <= 16:
        raise ValueError("%s: families is a list of 1-16" % where)
    out, names = [], set()
    for f in fams:
        if not isinstance(f, dict) or unknown.extra(f, {"name", "hue", "sat"}, "family %s" % f.get("name")) \
                or not isinstance(f.get("name"), str):
            raise ValueError('%s: a family is {"name", "hue": [[lo, hi], ...], "sat": [lo, hi]}' % where)
        w = "%s %s" % (where, f["name"])
        if f["name"] in names or not 0 < len(f["name"]) <= 24:
            raise ValueError("%s: a short name of its own" % w)
        names.add(f["name"])
        hue = f.get("hue")
        if hue is not None:
            if not isinstance(hue, list) or not hue or not all(
                    isinstance(r, list) and len(r) == 2 and all(_num(x) and 0 <= x <= 360 for x in r) and r[0] < r[1]
                    for r in hue):
                raise ValueError("%s: hue is a list of [low, high) ranges in degrees 0-360" % w)
            hue = [tuple(r) for r in hue]
        sat = f.get("sat", [0, 1])
        if not (isinstance(sat, list) and len(sat) == 2 and all(_num(x) and 0 <= x <= 1 for x in sat) and sat[0] <= sat[1]):
            raise ValueError("%s: sat is [low, high], 0 to 1" % w)
        out.append((f["name"], hue, tuple(sat)))
    return {"lit_min": lit, "families": out}


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _shares(v, where, what, known):
    """A theme's forbid / trace / at_most (the same in the theme and in its prefer)."""
    forbid, at_most, trace = v.get("forbid", []), v.get("at_most", {}), v.get("trace", 0.02)
    if not isinstance(forbid, list) or not all(isinstance(x, str) for x in forbid):
        raise ValueError("%s: %sforbid is a list of color families" % (where, what))
    if not isinstance(at_most, dict) or not all(_num(x) and 0 <= x <= 1 for x in at_most.values()):
        raise ValueError("%s: %sat_most maps a color family to a share 0 to 1" % (where, what))
    if not (_num(trace) and 0 <= trace < 1):
        raise ValueError("%s: %strace is a share 0 to 1" % (where, what))
    mostly, share = v.get("mostly", []), v.get("mostly_share", 0.5)
    if not isinstance(mostly, list) or not all(isinstance(x, str) for x in mostly):
        raise ValueError("%s: %smostly is a list of color families" % (where, what))
    if not (_num(share) and 0 <= share <= 1):
        raise ValueError("%s: %smostly_share is a share 0 to 1" % (where, what))
    if known is not None:
        bad = [x for x in list(forbid) + list(at_most) + list(mostly) if x not in known]
        if bad:
            raise ValueError("%s: no color family %s (colors.json has: %s)" % (where, ", ".join(bad), ", ".join(known)))
    return {"forbid": set(forbid), "trace": trace, "at_most": dict(at_most), "mostly": list(mostly),
            "mostly_share": share}


def parse_theme(tree, v, families):
    """trees.json tree's "theme" -> {"forbid": set, "trace": x, "at_most": {family: x}, "said": str,
    "prefer": {forbid, trace, at_most, mostly, mostly_share} or None, "others_a_day": n or None,
    "always": [look]}. forbid/trace/at_most are refusals; prefer is what the tree
    mostly plays: a look outside it is an "other", and a day holds at most others_a_day of those slots;
    a look in always is never refused by the theme."""
    where = "trees.json tree %s theme" % tree
    keys = {"said", "forbid", "trace", "at_most", "prefer", "others_a_day", "others_said", "always", "always_said"}
    if not isinstance(v, dict) or unknown.extra(v, keys, "theme of %s" % tree):
        raise ValueError('%s: {"said", "forbid": [families], "trace": share, "at_most": {family: share}, '
                         '"prefer": {...}, "others_a_day": n, "always": [looks]}' % where)
    known = [f[0] for f in families] if families else None
    out = _shares(dict((k, v[k]) for k in ("forbid", "trace", "at_most") if k in v), where, "", known)
    out["said"] = v.get("said", "")
    pref = v.get("prefer")
    if pref is not None:
        if not isinstance(pref, dict) or unknown.extra(pref, {"said", "forbid", "trace", "at_most", "mostly", "mostly_share"},
                                                       "theme of %s, prefer" % tree):
            raise ValueError('%s: prefer is {"said", "mostly", "mostly_share", "forbid", "trace", "at_most"}' % where)
        pref = _shares(pref, where, "prefer ", known)
    out["prefer"] = pref
    others = v.get("others_a_day")
    if others is not None and (isinstance(others, bool) or not isinstance(others, int) or not 0 <= others <= 24):
        raise ValueError("%s: others_a_day is a whole number 0-24" % where)
    out["others_a_day"] = others
    always = v.get("always", [])
    if not isinstance(always, list) or not all(isinstance(x, str) for x in always):
        raise ValueError("%s: always is a list of look names" % where)
    out["always"] = list(always)
    return out


def _date_end(v, where):
    """A season's end: "MM-DD", or {"month", "weekday", "nth", "days_after"} (nth weekday of the month)."""
    if isinstance(v, str):
        try:
            m, d = (int(x) for x in v.split("-"))
            datetime.date(2000, m, d)
        except ValueError:
            raise ValueError('%s: a day is "MM-DD" or {"month", "weekday", "nth", "days_after"}' % where)
        return ("day", m, d)
    if (isinstance(v, dict) and not unknown.extra(v, {"month", "weekday", "nth", "days_after"}, where.partition(" ")[2])
            and v.get("weekday") in WEEKDAYS and isinstance(v.get("month"), int) and 1 <= v["month"] <= 12
            and isinstance(v.get("nth"), int) and 1 <= v["nth"] <= 5
            and isinstance(v.get("days_after", 0), int) and -31 <= v.get("days_after", 0) <= 31):
        return ("nth", v["month"], WEEKDAYS.index(v["weekday"]), v["nth"], v.get("days_after", 0))
    raise ValueError('%s: a day is "MM-DD" or {"month": 11, "weekday": "thursday", "nth": 4, "days_after": 0}' % where)


def _on(end, year):
    if end[0] == "day":         # February 29 is the 28th in a year without one
        return datetime.date(year, end[1], 28 if end[1:] == (2, 29) and not calendar.isleap(year) else end[2])
    _, month, wd, nth, after = end
    first = datetime.date(year, month, 1)
    day = first + datetime.timedelta(days=(wd - first.weekday()) % 7 + 7 * (nth - 1))
    return day + datetime.timedelta(days=after)


def parse_seasons(doc):
    """seasons.json -> {name: {"from": end, "to": end, "said": str}}. ValueError names the season."""
    if not isinstance(doc, dict) or unknown.extra(doc, {"note", "seasons"}) or not isinstance(doc.get("seasons"), dict):
        raise ValueError('seasons.json is {"note", "seasons": {name: {"from", "to", "said"}}}')
    if len(doc["seasons"]) > 16:
        raise ValueError("seasons.json: at most 16 seasons")
    out = {}
    for name, s in doc["seasons"].items():
        where = "seasons.json season %s" % name
        if not isinstance(s, dict) or unknown.extra(s, {"from", "to", "said"}, "season %s" % name) or "from" not in s or "to" not in s:
            raise ValueError('%s: {"from", "to", "said"}' % where)
        out[name] = {"from": _date_end(s["from"], where + " from"), "to": _date_end(s["to"], where + " to"),
                     "said": s.get("said", "")}
    return out


# ---------------------------------------------------------------- checking ----

def check(folder):
    """Every problem in the settings folder, each naming the file and the entry. [] when all is good.
    Reads the whole folder fresh; loads nothing into the running library."""
    from lamplighter.engine import example, library, rules, trees
    problems = damaged(folder)
    try:
        trees.parse_trees(read_file(folder, TREES_FILE))
    except FileNotFoundError:
        problems.append("trees.json: missing")
    except ValueError as e:
        problems.append(str(e) if str(e).startswith("trees.json") else "trees.json: %s" % e)
    try:
        named, palettes = parse_colors(read_file(folder, COLORS_FILE))
    except FileNotFoundError:
        named, palettes = {}, {}
        problems.append("colors.json: missing")
    except ValueError as e:
        named, palettes = {}, {}
        problems.append(str(e))
    try:
        doc = read_file(folder, LOOKS_FILE)
    except FileNotFoundError:
        doc = None
        problems.append("looks.json: missing")
    except ValueError as e:
        doc = None
        problems.append(str(e))
    entries = None
    if doc is not None:
        entries = library.parse_entries(doc, named, palettes)
        problems += ["looks.json: %s" % p for p in entries.problems]
        from lamplighter.engine import look_numbers
        problems += ["looks.json: %s" % p for p in look_numbers.problems(doc)]
    try:
        rb = rules.Rules(read_file(folder, RULES_FILE))
        if entries is not None:
            problems += ["looks.json: %s" % p for p in rb.check_tags(entries.tags)]
    except FileNotFoundError:
        problems.append("rules.json: missing")
    except (ValueError, OSError) as e:
        problems.append("rules.json: %s" % e)
    problems += _check_schedule_settings(folder, doc)
    try:
        example.parse(read_file(folder, EXAMPLE_FILE))
    except FileNotFoundError:
        pass
    except ValueError as e:
        problems.append(str(e))
    from lamplighter.engine import day_maker
    problems += day_maker.check_settings(folder)
    from lamplighter.engine import transitions
    names = set(e.get("name") for e in doc.get("looks", []) if isinstance(e, dict)) if isinstance(doc, dict) else set()
    problems += transitions.check(folder, named, names, palettes)
    if not any(n.endswith(".json") for d in program_dirs(folder) if os.path.isdir(d) for n in os.listdir(d)):
        problems.append("programs/: no program files")
    return problems


def _check_schedule_settings(folder, looks_doc):
    """The schedule check's settings: seasons.json, each tree's theme against the color
    families, and each look's season against seasons.json. All optional: absent is not a problem."""
    problems, seasons, fams = [], None, None
    try:
        seasons = parse_seasons(read_file(folder, SEASONS_FILE))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        problems.append(str(e))
    try:
        cdoc = read_file(folder, COLORS_FILE)
        if isinstance(cdoc, dict) and "families" in cdoc:
            fams = parse_families(cdoc["families"])["families"]
        for t in read_file(folder, TREES_FILE).get("trees", []):
            if isinstance(t, dict) and "theme" in t:
                if fams is None:
                    problems.append("trees.json tree %s: a theme, but colors.json has no families" % t.get("name"))
                else:
                    parse_theme(t.get("name"), t["theme"], fams)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError) as e:
        problems.append(str(e))
    for e in (looks_doc or {}).get("looks", []) if isinstance(looks_doc, dict) else []:
        if isinstance(e, dict) and "season" in e and (seasons is None or e["season"] not in seasons):
            problems.append('looks.json: look "%s": season %r is not a season of seasons.json (have: %s)'
                            % (e.get("name"), e["season"], ", ".join(sorted(seasons or {})) or "none"))
        for x in (e.get("skips") or []) if isinstance(e, dict) and isinstance(e.get("skips"), list) else []:
            if seasons is None or x not in seasons:
                problems.append('looks.json: look "%s": skips %r, which is not a season of seasons.json (have: %s)'
                                % (e.get("name"), x, ", ".join(sorted(seasons or {})) or "none"))
    return problems


# ---------------------------------------------------------------- the start ----

def begin(root):
    """Make a data folder ready at the program's start: settings/ for the user's changes when there is none, the
    last good copy of each file, and, after an update, whatever the new starter set dropped that something of
    the user's still names. The settings folder. A folder that is a whole set by itself is left alone."""
    folder = os.path.join(root, "settings")
    if os.path.exists(os.path.join(folder, LOOKS_FILE)) and not is_layer(folder):
        try:
            whole = "looks" in read(os.path.join(folder, LOOKS_FILE), MAX_BYTES[LOOKS_FILE])
        except (OSError, ValueError, TypeError):
            whole = False
        if whole:
            return folder
    os.makedirs(folder, exist_ok=True)
    if not is_layer(folder):
        with open(os.path.join(folder, layer.MARK), "w", encoding="utf-8") as fh:
            fh.write(layer.MARK_TEXT)
    from lamplighter.engine import together
    together.finish(folder)
    with _LOCK:
        _after_update(root, folder)
        bad = damaged(folder)
        for name in LAYERED:
            mine = changes(folder, name)
            good = os.path.join(folder, GOOD_DIR, name)
            if mine and (os.path.abspath(folder), name) not in _PROBLEMS and not _same(good, mine):
                write_whole(good, mine)
    for p in bad:
        if p not in sum(_SAID.values(), []):           # those are said when they are read
            log("settings:", p)
    return folder


def _same(path, doc):
    try:
        return read(path, 4096 * 1024) == doc
    except (OSError, ValueError):
        return False


def _after_update(root, folder):
    """Compare the starter set with the one last used here, and keep what the user's things still need of it."""
    path = os.path.join(folder, GOOD_DIR, SEEN_FILE)
    now = dict((n, starter(n)) for n in LAYERED if n not in layer.WHOLE and starter(n) is not None)
    try:
        seen = read(path, 4096 * 1024)
    except (OSError, ValueError):
        seen = None
    if seen == now:
        return
    if isinstance(seen, dict):
        mine, more = dict((n, changes(folder, n)) for n in now), []
        for d in (root, os.path.join(folder, PROGRAMS_DIR)):
            for n in sorted(os.listdir(d)) if os.path.isdir(d) else ():
                if n.endswith(".json") and n != "color-measure.json":
                    try:
                        more.append(read(os.path.join(d, n)))
                    except (OSError, ValueError):
                        pass
        try:
            kept = layer.rescue(seen, now, mine, more + [read_file(folder, TREES_FILE)])
            for name in sorted(set(k[0] for k in kept)):
                write_changes(folder, name, mine[name])
            for name, section, k in kept:
                log('settings: "%s" is no longer in the starter set; kept with your own, because something of yours uses it' % k)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            log("settings: could not compare with the starter set used before: %s" % e)
    write_whole(path, now)


# ---------------------------------------------------------------- the time zone ----

def now(folder=None):
    """The time where the trees are, without a zone: days.json "time_zone", else the computer's own, else the one found."""
    folder, zone = folder or default_dir(), None
    try:
        zone = zone_of(read_file(folder, DAYS_FILE).get("time_zone") or found_zone(folder))
    except (OSError, ValueError, AttributeError):
        pass
    return datetime.datetime.now(zone).replace(tzinfo=None) if zone else datetime.datetime.now()


def _computer_has_zone():
    return bool(os.environ.get("TZ") or os.path.exists("/etc/localtime"))


def found_zone(folder):
    """The time zone note_zone wrote down, or None: there is none, or the computer has its own."""
    if not is_layer(folder) or _computer_has_zone():
        return None
    at, k = os.path.abspath(folder), key(folder, ZONE_FILE)
    hit = _ZONE.get(at)
    if hit is None or hit[0] != k:
        try:
            zone = read(os.path.join(folder, ZONE_FILE)).get("zone")
            zone_of(zone)
        except (OSError, ValueError, AttributeError):
            zone = None
        hit = _ZONE[at] = (k, zone)
    return hit[1]


def note_zone(folder, zone):
    """Write down the time zone of the device that the first setup is done on, unless one is known. True when it was."""
    if not is_layer(folder):
        raise ValueError("%s is not a folder of changes" % folder)
    if not isinstance(zone, str) or not zone:
        raise ValueError("a time zone is a name like \"Europe/Paris\"")
    zone_of(zone)
    if zone_known(folder):
        return False
    write_whole(os.path.join(folder, ZONE_FILE), {"zone": zone})
    return True


def zone_known(folder=None):
    """Whether the time zone is known: set in days.json, by the computer, or found. Most containers have none, and would
    run by UTC."""
    if _computer_has_zone():
        return True
    folder = folder or default_dir()
    try:
        return bool(read_file(folder, DAYS_FILE).get("time_zone") or found_zone(folder))
    except (OSError, ValueError, TypeError):
        return True              # a damaged file: the pages say so, and nothing is set over it


def zone_of(name):
    """The time zone called `name` ("Europe/Paris"); None for None, the computer's. ValueError: not known."""
    if name is None:
        return None
    import zoneinfo
    try:
        return zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, TypeError, OSError):
        raise ValueError('days.json time_zone: %r is not a time zone this computer knows; use one like "Europe/Paris", '
                         'or null for the computer\'s own' % (name,))
