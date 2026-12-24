"""The user's changes, kept apart from the starter set: how a settings file in two layers is read and written.

A data folder's settings/ holds only what the user changed or added, never a copy of the starter set. The
file MARK in it says so. Reading a file there gives the starter's document with the user's changes over it;
writing one stores only how it differs from the starter's. So a new version of the starter set reaches every
user, and nothing in it can overwrite what a user did.

A file is a set of ITEMS: each look, color, palette, tag, rule and season by its name (SECTIONS), and every
other top-level key by its own ("settings"). An item in the user's file is

    {"value": ..., "was": ...}      changed or added; "was" is the starter's item it was made from, null for one
                                    of the user's own
    {"hidden": true, "was": ...}    a starter item the user removed: it stays away, whatever an update brings

An item both sides changed is the user's; state_of says so and original() gives the starter's.

    {"changes": {section: {name: item}}, "next_number": n, "retired_numbers": [...]}     the numbers: looks.json only

The user's own looks are numbered from OWN_NUMBERS up, so a new starter look never meets one.
trees.json is the user's whole (WHOLE): the starter's trees are examples, there until the user has a tree.
"""
import copy

MARK = "only-your-changes.txt"
MARK_TEXT = """This folder holds only what you changed or added in Lamplighter. Everything else comes from the starter
set inside the program. Use the pages to change things; to undo a change, use "Back to the original" there.
"""
OWN_NUMBERS = 1000            # the number of the first look a user adds; the starter set's are below it
TOP = "settings"              # the section of a file's other top-level keys
WHOLE = ("trees.json",)
# file: {section: the key its entries are listed under their name by, None for a map of names}
SECTIONS = {"looks.json": {"looks": "name"}, "colors.json": {"colors": None, "palettes": None},
            "rules.json": {"tags": None, "rules": "id"}, "seasons.json": {"seasons": None}}
NUMBERS = ("next_number", "retired_numbers")
MINE_KEYS = {"changes"} | set(NUMBERS)


def items(name, doc):
    """A whole document -> {section: {item name: value}}, in the document's order. ValueError: not that shape."""
    out, kinds = {}, SECTIONS.get(name, {})
    if not isinstance(doc, dict):
        raise ValueError("%s: a JSON object" % name)
    for section, by in kinds.items():
        got = doc.get(section, {} if by is None else [])
        if by is None:
            if not isinstance(got, dict):
                raise ValueError("%s: %s maps a name to its value" % (name, section))
            out[section] = dict(got)
        else:
            if not isinstance(got, list) or not all(isinstance(e, dict) and isinstance(e.get(by), str) for e in got):
                raise ValueError("%s: %s is a list of entries, each with its %s" % (name, section, by))
            out[section] = {}
            for e in got:
                if e[by] in out[section]:
                    raise ValueError('%s: two of the %s are called "%s"' % (name, section, e[by]))
                out[section][e[by]] = e
    skip = set(kinds) | (set(NUMBERS) if name == "looks.json" else set())
    out[TOP] = dict((k, v) for k, v in doc.items() if k not in skip)
    return out


def check(name, mine):
    """ValueError when `mine` is not a file of changes."""
    if not isinstance(mine, dict) or set(mine) - MINE_KEYS or not isinstance(mine.get("changes", {}), dict):
        raise ValueError('%s: a file of your changes is {"changes": {...}}' % name)
    known = set(SECTIONS.get(name, {})) | {TOP}
    for section, entries in mine.get("changes", {}).items():
        if section not in known or not isinstance(entries, dict):
            raise ValueError("%s: changes has no part called %r" % (name, section))
        for k, e in entries.items():
            if not isinstance(e, dict) or set(e) - {"value", "was", "hidden"} or ("value" in e) == bool(e.get("hidden")):
                raise ValueError('%s: the change to "%s" cannot be read' % (name, k))


def merge(name, starter, mine):
    """The document the program reads: the starter's (None: it has no such file) under the user's changes."""
    check(name, mine)
    base = items(name, starter if starter is not None else {})
    for section, entries in mine.get("changes", {}).items():
        have = base[section]
        for k, e in entries.items():
            if e.get("hidden"):
                have.pop(k, None)
            else:
                have[k] = e["value"]           # in the starter's place, or after the starter's when it is the user's own
    out = dict(base[TOP])
    for section, by in SECTIONS.get(name, {}).items():
        if base[section] or section in (starter or {}):
            out[section] = base[section] if by is None else list(base[section].values())
    if name == "looks.json" and starter is not None and "next_number" in starter:
        _merge_numbers(out, starter, mine)
    return copy.deepcopy(out)


def _merge_numbers(out, starter, mine):
    used, gone = set(e.get("number") for e in out["looks"]), {}
    for r in list(starter.get("retired_numbers", [])) + [
            {"number": e.get("number"), "name": e["name"]} for e in starter["looks"]] + list(mine.get("retired_numbers", [])):
        if r.get("number") not in used:        # a look an update took away may live on as the user's, number and all
            gone[r.get("number")] = r
    out["retired_numbers"] = [gone[n] for n in sorted(gone)]
    out["next_number"] = max(OWN_NUMBERS, starter["next_number"], mine.get("next_number", 0))


def split(name, starter, mine, doc):
    """The file of changes that makes `doc` of the starter's document. `mine`: the changes so far; one this
    write does not touch keeps its "was", so it still counts as the user's when an update catches up with it."""
    base, new, old = items(name, starter if starter is not None else {}), items(name, doc), mine.get("changes", {})
    changes = {}
    for section, have in new.items():
        was = base[section]
        kept = changes.setdefault(section, {})
        for k, v in have.items():
            before = old.get(section, {}).get(k)
            if before is not None and "value" in before and before["value"] == v:
                kept[k] = before
            elif k not in was or was[k] != v:
                kept[k] = {"value": v, "was": was.get(k)}
        for k, v in was.items():
            if k not in have:
                before = old.get(section, {}).get(k)
                kept[k] = before if before is not None and before.get("hidden") else {"hidden": True, "was": v}
        for k, e in old.get(section, {}).items():      # hidden, and an update took the starter's away: still hidden
            if e.get("hidden") and k not in have and k not in kept:
                kept[k] = e
    out = {"changes": dict((s, e) for s, e in changes.items() if e)}
    if name == "looks.json" and "next_number" in doc:
        # a number below OWN_NUMBERS is the starter's to give and retire
        out["next_number"] = max(OWN_NUMBERS, doc["next_number"], mine.get("next_number", 0))
        out["retired_numbers"] = [r for r in doc.get("retired_numbers", []) if r.get("number", 0) >= OWN_NUMBERS]
    return copy.deepcopy(out)


def state_of(entry, starter_value, there):
    """(state, whether the starter's item changed since the user's did). State: "added", "changed" or "hidden".
    `there`: the starter set has the item now."""
    state = "hidden" if entry.get("hidden") else "changed" if there else "added"
    return state, there and entry.get("was") != starter_value


def words_in(v):
    """Every piece of text in a document, keys too: the names it could mean."""
    if isinstance(v, str):
        return {v}
    if isinstance(v, dict):
        return set(v).union(*[words_in(x) for x in v.values()]) if v else set()
    return set().union(*[words_in(x) for x in v]) if isinstance(v, list) and v else set()


def rescue(seen, starter, mine, more=()):
    """After an update: what the new starter set dropped and something of the user's still names (a color in
    their look, a look under their chaser or on a tree) stays, as the user's own. seen, starter, mine: {file:
    document}; `more`: other documents of the user's. Changes `mine`; returns [(file, section, name)]."""
    out, again = [], True
    while again:
        again = False
        words = set().union(*[words_in([e.get("value") for part in m.get("changes", {}).values() for e in part.values()])
                              for m in mine.values()], *[words_in(d) for d in more])
        for name, was in seen.items():
            if name not in SECTIONS:
                continue
            before, now = items(name, was), items(name, starter.get(name, {}))
            for section in SECTIONS[name]:
                for k in set(before[section]) - set(now[section]):
                    part = mine.setdefault(name, {"changes": {}}).setdefault("changes", {}).setdefault(section, {})
                    if k in words and k not in part:
                        part[k] = {"value": before[section][k], "was": before[section][k]}
                        out.append((name, section, k))
                        again = True
    return out
