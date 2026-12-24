"""Where the settings name a look or a color, so that one that is renamed or removed is followed everywhere at once.

PLACES lists every place that names a look: a settings file (or the holds the player keeps) and the way to it, "*" for every
item of a list or a map. A look under a number in a hand-written program needs no following: numbers never change.

    documents(folder)                 {file: document} of every file that may name a look, the user's trees and programs too
    swap(docs, old, new)              every mention of the look `old` becomes `new`; None takes it out. Gives the files that changed
    naming(docs, name)                [(file, the way to it as a tuple of keys)] of every mention
    swap_color(docs, name, value)     every use of a named color becomes `value`
"""
import copy, os, re

from lamplighter.engine import drafts, settings

HOLDS = "../holds.json"                 # kept by the player, beside settings/
PROGRAM = settings.PROGRAMS_DIR + "/"
PLACES = [
    (settings.LOOKS_FILE, ("looks", "*", "settings", "over")),
    (settings.BOOK_FILE, ("saved", "groups", "*", "looks", "*")),
    (settings.BOOK_FILE, ("styles", "rows", "*", "look")),
    (settings.DAYS_FILE, ("ending", "look")),
    (settings.DAYS_FILE, ("staples", "*", "looks", "*")),
    (settings.DAYS_FILE, ("leave_out", "looks", "*")),
    (settings.DAYS_FILE, ("fallback", "*")),
    (settings.RULES_FILE, ("tags", "*", "looks", "*")),
    (settings.RULES_FILE, ("rules", "*", "keep_out", "*")),
    (settings.TREES_FILE, ("trees", "*", "theme", "always", "*")),
    (settings.TREES_FILE, ("removed", "*", "theme", "always", "*")),
    (settings.EXAMPLE_FILE, ("tastes", "*", "theme", "always", "*")),
    (settings.EXAMPLE_FILE, ("tastes", "*", "staples", "looks", "*")),
    (settings.TRANSITIONS_FILE, ("two_rings", "base_look")),
    (PROGRAM, ("fallback", "*")),
    (PROGRAM, ("slots", "*", "*")),
    (PROGRAM, ("slots", "*", "*", "look")),
    (HOLDS, ("*", "look")),
]
COLOR_KINDS = ("color", "colors", "pattern", "pair", "base", "head", "sky", "accent")


def documents(folder):
    """A file that is not there or cannot be read is left out: nothing in it is in use."""
    out = {}
    for name in dict.fromkeys(f for f, _ in PLACES if f not in (PROGRAM, HOLDS)):
        try:
            out[name] = settings.read_file(folder, name)
        except (OSError, ValueError):
            pass
    seen = set()
    for d in settings.program_dirs(folder):
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else ():
            if n.endswith(".json") and n not in seen:
                seen.add(n)
                _read(out, PROGRAM + n, os.path.join(d, n))
    _read(out, HOLDS, os.path.join(folder, HOLDS))
    return out


def _read(out, name, path):
    try:
        out[name] = settings.read(path)
    except (OSError, ValueError):
        pass


def _ways(node, way, at=()):
    """Every (container, key, the whole way there) that `way` leads to in `node`."""
    if not isinstance(node, (dict, list)):
        return
    keys = range(len(node)) if isinstance(node, list) else list(node)
    for k in keys if way[0] == "*" else [way[0]] if isinstance(node, dict) and way[0] in node else ():
        if len(way) == 1:
            yield node, k, at + (k,)
        else:
            yield from _ways(node[k], way[1:], at + (k,))


def _all(docs):
    for name, way in PLACES:
        for file in [f for f in docs if f == name or (name == PROGRAM and f.startswith(PROGRAM))]:
            yield file, way


def naming(docs, name):
    return [(file, at) for file, way in _all(docs) for node, k, at in _ways(docs[file], way)
            if node[k] == name and at[-1] != "at"]


def swap(docs, old, new, files=None):
    """Changes `docs` in place. Taken out of a list, a look leaves no gap; a list of staples left empty goes too."""
    changed = set()
    for file, way in _all(docs):
        if files is not None and file not in files:
            continue
        found = [(node, k) for node, k, at in _ways(docs[file], way) if node[k] == old and at[-1] != "at"]
        for node, k in reversed(found):
            changed.add(file)
            if new is not None:
                node[k] = new
            else:
                del node[k]
        if new is None and found:
            without_empty(docs[file])
    return changed


def without_empty(doc):
    """Take out a list of favorites, and a rule about certain looks, with nothing left in it."""
    if any(isinstance(r, dict) and r.get("keep_out") == [] for r in doc.get("rules") or ()):
        doc["rules"] = [r for r in doc["rules"] if r.get("keep_out") != []]
    for part in [doc.get("staples")] + (doc["tastes"] if isinstance(doc.get("tastes"), list) else []):
        if isinstance(part, dict):
            for k in [k for k, v in part.items() if isinstance(v, dict) and v.get("looks") == []]:
                del part[k]


def _recolor(v, name, value):
    if isinstance(v, str):
        return copy.deepcopy(value) if v.strip().lower() == name else v
    return [_recolor(x, name, value) for x in v] if isinstance(v, list) else v


def swap_color(docs, name, value):
    """Every use of the color or palette `name` in the looks, the palettes and the transition becomes `value`.
    Changes `docs` in place; ([look names], [palette names], whether the transition uses it)."""
    looks, palettes = [], []
    for e in docs[settings.LOOKS_FILE]["looks"]:
        kinds = drafts.STYLES[e["style"]][2] if e.get("style") in drafts.STYLES else {}
        for k, v in (e.get("settings") or {}).items():
            new = _recolor(v, name, value) if kinds.get(k) in COLOR_KINDS else v
            if new != v:
                e["settings"][k] = new
                looks.append(e["name"])
    for n, v in docs[settings.COLORS_FILE].get("palettes", {}).items():
        new = _recolor(v, name, value)
        if new != v:
            docs[settings.COLORS_FILE]["palettes"][n] = new
            palettes.append(n)
    t, uses = docs.get(settings.TRANSITIONS_FILE, {}), False
    for part, k in (("ring", "color"), ("two_rings", "between_color")):
        if isinstance(t.get(part), dict) and k in t[part]:
            new = _recolor(t[part][k], name, value)
            uses, t[part][k] = uses or new != t[part][k], new
    return list(dict.fromkeys(looks)), palettes, uses


def dated(file):
    """The day a hand-written program file is for ("YYYY-MM-DD"), or None."""
    m = re.match(r"^%s(\d{4}-\d\d-\d\d)\.json$" % re.escape(PROGRAM), file)
    return m.group(1) if m else None
