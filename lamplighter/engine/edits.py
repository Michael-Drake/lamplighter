"""What a person changes: the calls behind the pages. Each works on a data folder's settings/ and is picked up
by a running player within a second.

    listing(folder)                         everything the user changed, added or hid, beside the starter's own
    save(folder, kind, name, value)         a look, color, ... of theirs, new or in place of the starter's
    hide(folder, kind, name)                a starter item goes away and stays away; one of their own is deleted
    original(folder, kind, name)            the starter's item under a change
    back(folder, kind, name)                back to the original, for one item
    save_look(folder, name, value, was)     a look from the editor: new, or changed since `was`, under a new name or not
    rename_look, remove_look, remove_color  and everything that names it follows
    back_all(folder)                        back to the original, for everything but the trees
    trees_of, add_tree, change_tree, rename_tree, remove_tree     the trees
    set_example(folder, on)                 the example of per-tree tastes, on or off

KINDS names what may be changed. A change the program could not play is refused with a ValueError that says why,
and nothing is written. Every write keeps a dated copy of the old file in history/.
"""
import hashlib, json, os, re, threading, unicodedata

from lamplighter.engine import drafts, example, layer, library, look_numbers, mentions, settings, together, trees

TOP = layer.TOP
# kind: (file, section). The last four are a file's own top-level keys: "slots" of days.json, "ring" of transitions.json
KINDS = {"look": (settings.LOOKS_FILE, "looks"), "color": (settings.COLORS_FILE, "colors"),
         "palette": (settings.COLORS_FILE, "palettes"), "rule": (settings.RULES_FILE, "rules"),
         "tag": (settings.RULES_FILE, "tags"), "season": (settings.SEASONS_FILE, "seasons"),
         "families": (settings.COLORS_FILE, TOP), "day": (settings.DAYS_FILE, TOP),
         "transition": (settings.TRANSITIONS_FILE, TOP), "example": (settings.EXAMPLE_FILE, TOP),
         "book": (settings.BOOK_FILE, TOP)}
CHANGING = threading.Lock()    # a change reads a file, then writes it: one at a time, so none is lost
REMOVED_MAX = 100             # the most trees that are gone and remembered
TREE_FIELDS = tuple(k for k in trees.TREE_KEYS if k not in ("name", "label"))


def _where(kind):
    if kind not in KINDS:
        raise ValueError("there is no kind of setting called %r (have: %s)" % (kind, ", ".join(KINDS)))
    return KINDS[kind]


def _yours(folder):
    if not settings.is_layer(folder):
        raise ValueError("%s is not a folder of changes: start Lamplighter with it as its data folder first" % folder)


def _items(name, section, doc):
    return layer.items(name, doc if doc is not None else {})[section]


def listing(folder):
    """[{"kind", "name", "state": "added" | "changed" | "hidden", "mine", "original", "original_changed"}]:
    original is the starter's item now (None: it has none), original_changed that it is not the one the change was
    made from. mine is None for a hidden item."""
    out = []
    for kind, (name, section) in KINDS.items():
        mine = settings.changes(folder, name).get("changes", {}).get(section, {})
        have = _items(name, section, settings.starter(name)) if mine else {}
        for k, e in mine.items():
            if section == TOP and kind == "families" and k != "families":
                continue
            state, moved = layer.state_of(e, have.get(k), k in have)
            out.append({"kind": kind, "name": k, "state": state, "mine": e.get("value"), "original": have.get(k),
                        "original_changed": moved})
    return out


def original(folder, kind, name):
    """The starter set's own item, whatever the user made of it. ValueError when it has none."""
    file, section = _where(kind)
    have = _items(file, section, settings.starter(file))
    if name not in have:
        raise ValueError('the starter set has no %s called "%s"' % (kind, name))
    return have[name]


def _with(doc, file, section, name, value):
    """`doc` with one item set (value None: without it), in place."""
    by = layer.SECTIONS.get(file, {}).get(section)
    if section == TOP or by is None:
        part = doc if section == TOP else doc.setdefault(section, {})
        if value is None:
            part.pop(name, None)
        else:
            part[name] = value
        return doc
    part = doc.setdefault(section, [])
    at = next((i for i, e in enumerate(part) if e[by] == name), None)
    if value is None:
        doc[section] = [e for e in part if e[by] != name]
    elif at is None:
        part.append(value)
    else:
        part[at] = value
    return doc


def save(folder, kind, name, value):
    """Set the item `name`. A look keeps its number; a new one gets the next of the user's own."""
    _yours(folder)
    file, section = _where(kind)
    by = layer.SECTIONS.get(file, {}).get(section)
    if not isinstance(name, str) or not name.strip():
        raise ValueError("a %s needs a name" % kind)
    if value is None and (section != TOP or name != "time_zone"):
        raise ValueError("nothing to save; to remove it, hide it")
    if section == TOP and name not in _items(file, section, settings.starter(file)):
        raise ValueError("there is no %s setting called %r" % (kind, name))
    doc = settings.read_file(folder, file)
    if by is not None:
        if not isinstance(value, dict) or value.get(by, name) != name:
            raise ValueError('a %s is an entry whose %s is "%s"' % (kind, by, name))
        value = dict(value, **{by: name})
    if kind == "look":
        value.pop("number", None)
        was = next((e for e in doc["looks"] if e["name"] == name), None)
        if was is not None and "number" in was:
            value = dict({"number": was["number"]}, **value)
        if len(doc["looks"]) >= library.LOOKS_MAX and was is None:
            raise ValueError("there are %d looks already, the most there can be" % library.LOOKS_MAX)
        value.setdefault("status", "kept")
    if value is None:
        doc[name] = None
    else:
        _with(doc, file, section, name, value)
    return _write(folder, file, doc)


def _bad_looks(folder, changed):
    """What the look library finds wrong with the looks when the documents `changed` {file: doc} are in place."""
    colors = changed.get(settings.COLORS_FILE) or settings.read_file(folder, settings.COLORS_FILE)
    doc = changed.get(settings.LOOKS_FILE) or settings.read_file(folder, settings.LOOKS_FILE)
    named, palettes = settings.parse_colors(colors)
    as_kept = [dict(e, status="kept") if e.get("status") == "draft" else e for e in doc["looks"]]
    return set(library.parse_entries(dict(doc, looks=as_kept), named, palettes).problems)


def _write(folder, file, doc):
    """Store `doc` when nothing breaks by it: the file itself, and the looks that lean on it."""
    settings.validate(file, doc)
    if file == settings.DAYS_FILE:       # what it says of the trees there are, too: a bad line would leave them without a day
        from lamplighter.engine import day_maker
        day_maker.parse(doc, [t["name"] for t in settings.read_file(folder, settings.TREES_FILE)["trees"]])
    if file in (settings.LOOKS_FILE, settings.COLORS_FILE):
        new = _bad_looks(folder, {file: doc}) - _bad_looks(folder, {})
        if new:
            raise ValueError("; ".join(sorted(new)))
    return settings.write(folder, file, doc)


def hide(folder, kind, name):
    """Remove the item: a starter item is hidden, and stays so after an update; the user's own is deleted."""
    _yours(folder)
    file, section = _where(kind)
    if section == TOP:
        raise ValueError("a %s setting can be changed or put back, not removed" % kind)
    doc = settings.read_file(folder, file)
    if name not in _items(file, section, doc):
        raise ValueError('there is no %s called "%s"' % (kind, name))
    return _write(folder, file, _with(doc, file, section, name, None))


def back(folder, kind, name):
    """The starter's own item again. ValueError when the starter set has none (hide deletes one of the user's)."""
    _yours(folder)
    file, section = _where(kind)
    value, doc = original(folder, kind, name), settings.read_file(folder, file)
    if kind == "look" and any(e.get("number") == value.get("number") and e["name"] != name for e in doc["looks"]):
        value.pop("number")         # the look the user made of it has it now: this one gets another
        return _write(folder, file, _with(doc, file, section, name, value))
    _write(folder, file, _with(doc, file, section, name, value))
    mine = settings.changes(folder, file)
    if mine.get("changes", {}).get(section, {}).pop(name, None) is not None:     # the same as the starter's, but still held
        settings.write_changes(folder, file, mine)


def back_all(folder):
    """Every setting back to the starter set's: the user's looks, colors, rules, seasons, day settings, programs
    and the rest of their changes go (a dated copy of each stays in history/). The trees stay, and what each is
    doing now. Returns how many changes went."""
    _yours(folder)
    gone = len(listing(folder))
    for file in settings.LAYERED:
        if file in layer.WHOLE or not os.path.exists(os.path.join(folder, file)):
            continue
        mine = {"changes": {}}
        if file == settings.LOOKS_FILE:       # a number is never used again
            doc = settings.starter(file)
            old = settings.read_file(folder, file)
            doc.update(next_number=old["next_number"], retired_numbers=old["retired_numbers"])
            look_numbers.on_write(old, doc)
            mine = layer.split(file, settings.starter(file), {}, doc)
        settings.write_changes(folder, file, mine)
    own = os.path.join(folder, settings.PROGRAMS_DIR)
    for n in sorted(os.listdir(own)) if os.path.isdir(own) else ():
        if n.endswith(".json"):
            settings.keep_history(folder, "%s/%s" % (settings.PROGRAMS_DIR, n))
            os.remove(os.path.join(own, n))
            gone += 1
    return gone


# ---------------------------------------------------------------- looks, from the editor ----

def look_name(name, style, others=()):
    """A name for a look as it is kept: one line, no spaces around it. ValueError says, for the person who typed it, why
    it cannot be used. `others`: the names there are already."""
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not name:
        raise ValueError("Give the look a name.")
    if any(unicodedata.category(c) in ("Cc", "Cs", "Co", "Cn") for c in name):
        raise ValueError("That name has a character in it that cannot be shown.")
    most = drafts.name_limit(style)
    if len(name) > most:
        raise ValueError("That name has %d characters. A look in this style can have %d at most%s." % (
            len(name), most, ", which is what a string can keep" if most == drafts.NAME_MAX else ""))
    if look_numbers.as_number(name) is not None:
        raise ValueError("A name of digits alone would be taken for a look's number. Add a word.")
    if name.startswith("-"):
        raise ValueError("A name cannot start with a dash.")
    if name.casefold() == "off":
        raise ValueError('A look cannot be called "%s".' % name)
    twin = next((o for o in others if o.casefold() == name.casefold()), None)
    if twin is not None:
        raise ValueError('There is already a look called "%s". Choose another name.' % twin)
    return name


def _entry(doc, name):
    got = next((e for e in doc["looks"] if e["name"] == name), None)
    if got is None:
        raise ValueError('There is no look called "%s" any more.' % (name,))
    return got


def _bare(entry):
    return dict((k, v) for k, v in entry.items() if k not in ("number", "mine"))


def _step(folder, docs):
    """Write the changed `docs` in one step, unless a look breaks by it."""
    changed = dict((k, v) for k, v in docs.items() if k in (settings.LOOKS_FILE, settings.COLORS_FILE))
    new = _bad_looks(folder, changed) - _bad_looks(folder, {})
    if new:
        raise ValueError("; ".join(sorted(new)))
    together.write(folder, docs)


def _renamed(folder, docs, name, new):
    """Rename the look in `docs` ({file: document} of everything), in place. The files that changed."""
    _entry(docs[settings.LOOKS_FILE], name)["name"] = new
    changed = mentions.swap(docs, name, new) | {settings.LOOKS_FILE}
    return changed - ({settings.TREES_FILE} if _own_trees(folder) is None else set())


def rename_look(folder, name, label):
    """Call the look `name` something else. It keeps its number, and everything that names it follows, in one step: the
    book, the day, the rules, the trees, programs, holds, and the looks built on it. A starter look becomes the user's
    own, and the starter's is hidden. The look's entry."""
    _yours(folder)
    docs = mentions.documents(folder)
    entry = _entry(docs[settings.LOOKS_FILE], name)
    new = look_name(label, entry["style"], [e["name"] for e in docs[settings.LOOKS_FILE]["looks"] if e is not entry])
    if new != name:
        changed = _renamed(folder, docs, name, new)
        _step(folder, dict((f, docs[f]) for f in changed))
    return entry


def save_look(folder, name, value, was=None):
    """What the look editor saves. `name`: the look as it was opened, None for a new one; its new name is in `value`.
    `was`: its entry when it was opened; if it is no longer that, somebody changed it meanwhile and nothing is
    written. The look's entry."""
    _yours(folder)
    if not isinstance(value, dict):
        raise ValueError("a look is an entry with a name, a style and settings")
    docs = mentions.documents(folder)
    doc, value, changed = docs[settings.LOOKS_FILE], _bare(value), {settings.LOOKS_FILE}
    old = _entry(doc, name) if name is not None else None
    if old is not None and was is not None and _bare(was) != _bare(old):
        raise ValueError('Somebody changed "%s" while you had it open. Nothing was saved.' % name)
    if value.get("style") not in drafts.STYLES:
        raise ValueError("Choose a style.")
    new = value["name"] = look_name(value.get("name"), value["style"], [e["name"] for e in doc["looks"] if e is not old])
    value.setdefault("status", "draft")
    if old is None:
        if len(doc["looks"]) >= library.LOOKS_MAX:
            raise ValueError("There are %d looks already, the most there can be." % library.LOOKS_MAX)
        doc["looks"].append(value)
        entry = value
    else:
        if value["status"] != "kept" and old.get("status", "kept") == "kept":
            _not_the_ending(docs, name, "stay in the schedule")
            changed |= _out_of_staples(docs, name)
        if new != name:
            changed |= _renamed(folder, docs, name, new)
        entry, number = _entry(doc, new), old.get("number")
        entry.clear()
        entry.update(value if number is None else dict({"number": number}, **value))
    _step(folder, dict((f, docs[f]) for f in changed))
    return entry


def _not_the_ending(docs, name, must):
    if docs.get(settings.DAYS_FILE, {}).get("ending", {}).get("look") == name:
        raise ValueError('"%s" ends every evening, so it has to %s. Choose another look for the end of the evening first '
                         '(Settings, The day).' % (name, must))


def _out_of_staples(docs, name):
    """Take the look out of the trees' favorites, the example's too. The files that changed."""
    changed = set()
    for file in {settings.DAYS_FILE, settings.EXAMPLE_FILE} & set(docs):
        for part in [docs[file].get("staples")] + docs[file].get("tastes", []):
            for v in part.values() if isinstance(part, dict) else ():
                if isinstance(v, dict) and name in v.get("looks", ()):
                    v["looks"].remove(name)
                    changed.add(file)
        mentions.without_empty(docs[file])
    return changed


def _listed(names):
    names = ['"%s"' % n for n in names]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def remove_look(folder, name):
    """Delete a look of the user's, or hide one of the starter set's, so that nothing is left asking for it. What only
    lists it lets it go: favorites, and for the user's own also the book's groups, the looks left out, tags and
    rules (a hidden one may come back, and finds those as they were). What cannot do without it is a reason not to:
    the evening's ending, a chaser over it, a transition that shows it, a program written by hand for a day to come."""
    _yours(folder)
    docs = mentions.documents(folder)
    doc = docs[settings.LOOKS_FILE]
    entry = _entry(doc, name)
    _not_the_ending(docs, name, "stay")
    over = [e["name"] for e in doc["looks"] if isinstance(e.get("settings"), dict) and e["settings"].get("over") == name]
    if over:
        raise ValueError('%s %s built on "%s". Change or delete %s first.' % (
            _listed(over), "are" if len(over) > 1 else "is", name, "those" if len(over) > 1 else "that"))
    if (docs.get(settings.TRANSITIONS_FILE, {}).get("two_rings") or {}).get("base_look") == name:
        raise ValueError('"%s" shows between the two rings of a transition. Choose another there first (Settings, '
                         'Transitions).' % name)
    today, default = settings.now(folder).date().isoformat(), mentions.PROGRAM + "default.json"
    yours = name not in _items(settings.LOOKS_FILE, "looks", settings.starter(settings.LOOKS_FILE))
    asked = sorted(set(f for f, _ in mentions.naming(docs, name) if f.startswith(mentions.PROGRAM) and f != default
                       and (mentions.dated(f) or today) >= today))
    if asked:
        raise ValueError('The program file %s plays "%s". Change the file first.' % (
            _listed([f[len(mentions.PROGRAM):] for f in asked]), name))
    doc["looks"].remove(entry)
    changed = {settings.LOOKS_FILE} | _out_of_staples(docs, name)
    if yours:
        if default in docs:                     # the program for when there is no other: the evening's look instead
            changed |= mentions.swap(docs, name, docs[settings.DAYS_FILE]["ending"]["look"], {default})
        lists = set(f for f in docs if f not in (settings.LOOKS_FILE, mentions.HOLDS) and not f.startswith(mentions.PROGRAM))
        changed |= mentions.swap(docs, name, None, lists - ({settings.TREES_FILE} if _own_trees(folder) is None else set()))
    _step(folder, dict((f, docs[f]) for f in changed))


def remove_color(folder, name):
    """Remove a named color or palette, or hide the starter's. Everything drawn in it keeps its colors as they are now:
    they take the name's place. {"looks", "palettes"}: the names of those."""
    _yours(folder)
    docs = dict((f, settings.read_file(folder, f)) for f in (settings.LOOKS_FILE, settings.COLORS_FILE, settings.TRANSITIONS_FILE))
    part = next((p for p in ("colors", "palettes") if name in docs[settings.COLORS_FILE][p]), None)
    if part is None:
        raise ValueError('There is no color called "%s" any more.' % (name,))
    looks, palettes, ring = mentions.swap_color(docs, name, docs[settings.COLORS_FILE][part].pop(name))
    changed = {settings.COLORS_FILE} | ({settings.LOOKS_FILE} if looks else set()) | ({settings.TRANSITIONS_FILE} if ring else set())
    _step(folder, dict((f, docs[f]) for f in changed))
    return {"looks": looks, "palettes": palettes}


def set_example(folder, on):
    """Turn the example of per-tree tastes on or off."""
    if not isinstance(on, bool):
        raise ValueError("on is true or false")
    return save(folder, "example", "on", on)


# ---------------------------------------------------------------- the trees ----

def _own_trees(folder):
    """The user's own trees.json, or None before there was a tree. Its "trees" is empty once the last is removed: the
    examples are there again then, and the user's removed ones are remembered."""
    return settings.changes(folder, settings.TREES_FILE) or None


def no_trees(folder):
    """Whether the user has no tree of their own: what is there are the starter set's examples."""
    return settings.is_layer(folder) and not (_own_trees(folder) or {}).get("trees")


def trees_of(folder):
    """{"trees": [entry with its label], "example": whether they are the starter set's example trees}."""
    doc = settings.read_file(folder, settings.TREES_FILE)
    return {"trees": [dict(t, label=_label(t)) for t in doc["trees"]], "example": no_trees(folder)}


def _fields(more):
    bad = sorted(set(more) - set(TREE_FIELDS))
    if bad:
        raise ValueError("a tree has no %s (have: %s)" % (", ".join(bad), ", ".join(TREE_FIELDS)))
    return dict((k, v) for k, v in more.items() if v is not None)


def add_tree(folder, label, **more):
    """A new tree called `label`: at least its host and leds. A tree of that name that was removed comes back with
    its settings, `more` over them. The first tree added takes the place of the examples. Its entry."""
    _yours(folder)
    label = trees.plain_label(label)
    doc = _own_trees(folder) or {"trees": [], "removed": []}
    removed = [r for r in doc.get("removed", []) if isinstance(r, dict) and isinstance(r.get("name"), str)]
    was = next((r for r in removed if _called(r, label)), None)
    if was is not None:
        entry = dict(was, label=label, **_fields(more))
        if entry.get("clear_entity") != was.get("clear_entity") and more.get("clear_modes") is None:
            entry.pop("clear_modes", None)       # those of other lights
        removed.remove(was)
    else:
        taken = set(t["name"] for t in doc["trees"] + removed)
        entry = dict({"name": trees.new_name(label, taken), "label": label}, **_fields(more))
    doc["trees"].append(entry)
    doc["removed"] = removed
    _write_trees(folder, doc)
    return entry


def _label(entry):
    """The name people read for an entry of trees.json."""
    return entry.get("label") or entry["name"].replace("_", " ").title()


def _called(entry, label):
    return _label(entry).casefold() == label.casefold()


def _find(folder, tree):
    """(trees.json, the entry of the tree a person means by its short name or its label)."""
    _yours(folder)
    doc = settings.read_file(folder, settings.TREES_FILE)
    got = next((t for t in doc["trees"] if t["name"] == tree), None) or next(
        (t for t in doc["trees"] if isinstance(tree, str) and _called(t, " ".join(tree.split()))), None)
    if got is None:
        raise ValueError("there is no tree called %r" % (tree,))
    return doc, got


def rename_tree(folder, tree, label):
    """Another name for a tree. Everything about it stays: its settings, its schedule, what it is doing now."""
    doc, entry = _find(folder, tree)
    entry["label"] = trees.plain_label(label)
    _write_trees(folder, doc)
    return entry


def change_tree(folder, tree, **more):
    """Change what is said of a tree (TREE_FIELDS); None takes a field away."""
    doc, entry = _find(folder, tree)
    if "host" in more and more["host"] != entry["host"]:
        entry.pop("id", None)                # it may be another string: it says so itself when it is met
    if "clear_entity" in more and more["clear_entity"] != entry.get("clear_entity"):
        entry.pop("clear_modes", None)       # those of other lights
    entry.update(_fields(more))
    for k in [k for k, v in more.items() if v is None]:
        entry.pop(k, None)
    _write_trees(folder, doc)
    return entry


def remove_tree(folder, tree):
    """Let a tree go. Its settings are remembered, for when a tree of that name is added again. After the last one there
    are no trees, as at the start."""
    doc, entry = _find(folder, tree)
    if no_trees(folder):
        raise ValueError("%s is an example; it goes away when you add a tree of your own" % _label(entry))
    doc["trees"].remove(entry)
    doc["removed"] = (doc.get("removed", []) + [entry])[-REMOVED_MAX:]
    _write_trees(folder, doc)
    return entry


def note_string(folder, tree, about=None, host=None, at=None):
    """Write down what tree `tree`'s string says of itself (`about`, a strings/about.py About) and the address it has
    moved to. Its bulb map is kept in shapes/ under a name that changes with it. The starter's example trees have no
    string to say anything. What comes late, from a string the user has since changed for another, is not written: its
    id is not the tree's, or the tree is no longer `at` the address it was met at. Called while the trees play, so a
    change that would alter nothing writes nothing. True when something changed."""
    with CHANGING:
        return _note_string(folder, tree, about, host, at)


def _note_string(folder, tree, about, host, at):
    if not settings.is_layer(folder) or no_trees(folder):
        return False
    doc = settings.read_file(folder, settings.TREES_FILE)
    entry = next((t for t in doc["trees"] if t["name"] == tree), None)
    if entry is None or (at is not None and entry["host"] != at):
        return False
    if about is not None and None not in (about.id, entry.get("id")) and about.id != entry["id"]:
        about = None
    was, ours = dict(entry), re.compile(r"^%s-[0-9a-f]{10}\.json$" % re.escape(tree))
    shapes = os.path.join(folder, settings.SHAPES_DIR)
    if host is not None:
        entry["host"] = host
    if about is not None:
        for k, v in (("id", about.id), ("leds", about.leds), ("fps", about.fps), ("movie_frames", about.movie_frames)):
            if v:
                entry[k] = v
        if not entry.get("device") or (about.model and entry["device"].startswith(about.model)):     # not the user's own words
            entry["device"] = about.device
        if isinstance(about.map, list):
            text = json.dumps({"coordinates": about.map}).encode()
            entry["layout"] = "%s-%s.json" % (tree, hashlib.sha256(text).hexdigest()[:10])
            path = os.path.join(shapes, entry["layout"])
            if not os.path.exists(path):
                os.makedirs(shapes, exist_ok=True)
                settings.write_whole(path, {"coordinates": about.map})
        elif about.map is None and ours.match(entry.get("layout") or ""):
            del entry["layout"]                  # it had one, and has none now
    if entry == was:
        return False
    _write_trees(folder, doc)
    for n in os.listdir(shapes) if os.path.isdir(shapes) else ():
        if ours.match(n) and n != entry.get("layout"):
            os.remove(os.path.join(shapes, n))
    return True


def _write_trees(folder, doc):
    doc = dict((k, v) for k, v in doc.items() if k != "note" and not (k == "removed" and not v))
    if doc["trees"]:
        settings.validate(settings.TREES_FILE, doc)
    families = settings.parse_families(settings.read_file(folder, settings.COLORS_FILE)["families"])["families"]
    for t in doc["trees"]:
        if "theme" in t:
            settings.parse_theme(t["name"], t["theme"], families)
    settings.write(folder, settings.TREES_FILE, doc)


# ---------------------------------------------------------------- the calls by name, for the pages ----

def overview(folder):
    """What the settings pages show: the changes, the trees, the example and what is wrong with the user's files."""
    return {"changes": listing(folder), "trees": trees_of(folder), "example": example.state(folder),
            "problems": settings.damaged(folder)}


def call(folder, what, ask):
    """One change asked for by a page: `what` is a name in CALLS, `ask` its values. ValueError says what is wrong."""
    if what not in CALLS:
        raise ValueError("there is no change called %r (have: %s)" % (what, ", ".join(sorted(CALLS))))
    fn, needs = CALLS[what]
    if not isinstance(ask, dict):
        raise ValueError("%s takes an object of values" % what)
    missing = [k for k in needs if k not in ask]
    if missing:
        raise ValueError("%s needs %s" % (what, ", ".join(missing)))
    extra = sorted(set(ask) - set(needs)) if fn not in (add_tree, change_tree, save_look) else []
    if extra:
        raise ValueError("%s takes no %s" % (what, ", ".join(extra)))
    json.dumps(ask)
    return fn(folder, *[ask[k] for k in needs], **dict((k, v) for k, v in ask.items() if k not in needs))


CALLS = {"save": (save, ("kind", "name", "value")), "hide": (hide, ("kind", "name")), "back": (back, ("kind", "name")),
         "back-all": (back_all, ()), "example": (set_example, ("on",)), "tree-add": (add_tree, ("label",)),
         "tree-change": (change_tree, ("tree",)), "tree-rename": (rename_tree, ("tree", "label")),
         "tree-remove": (remove_tree, ("tree",)), "look-save": (save_look, ("name", "value")),
         "look-rename": (rename_look, ("name", "label")), "look-remove": (remove_look, ("name",)),
         "color-remove": (remove_color, ("name",)), "zone-found": (settings.note_zone, ("zone",))}
