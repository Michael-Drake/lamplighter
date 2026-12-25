"""A program file, parsed: the slots, each tree's Setting at each, the fallback and the brightness.

THE PROGRAM is data. A slot names each tree's look, or "off", or {"look": ..., "clear": ...}; "all" names
every tree at once. A slot's "brightness" sets the level at that slot. parse_program refuses a bad
document naming the first problem, so a bad file is skipped (programs.Programs) and never half-played.

Also here: what a Setting's clear means for one tree's built-in lights (clear_for, clear_want), and a
brightness level read from a program or from a request (brightness_level).
"""
import collections, os, re

from lamplighter.engine import looks, unknown

PROGRAM_MAX_BYTES = 64 * 1024       # the largest program file read
SLOTS_MAX = 96                      # the most slots in a day

OFF = "off"
Setting = collections.namedtuple("Setting", "look clear")   # look None = the tree is off
# clear: None (leave the built-in lights), "on", "off", or a mode of the built-in lights (= on, in that mode)
CLEAR_VALUES = ("on", "off") + looks.CLEAR_MODES


def _minutes(at):
    m = re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", at) if isinstance(at, str) else None
    if not m:
        raise ValueError("time %r is not HH:MM (24 hour)" % (at,))
    return int(m.group(1)) * 60 + int(m.group(2))


def settings_dir(root):
    """root/settings when the root has a settings folder, else None: programs/, rules.json and
    drafts.json are then read from the root itself."""
    d = os.path.join(root, "settings")
    return d if os.path.isdir(d) else None


def find_look(name, drafts=()):
    """The library look called (or numbered) `name`, else the draft of that name or
    number in `drafts` (Looks). KeyError."""
    from lamplighter.engine import library
    name = library.name_of(name)
    try:
        return looks.find(name)
    except KeyError:
        for d in drafts or ():
            if d.name == name:
                return d
        raise


def _setting(v, where, rulebook=None, drafts=(), check=True):
    """A program's or a request's value -> Setting. drafts: the drafts (pick and hold only; never a program).
    rulebook: the pairing rules a mode of the built-in lights is checked against (check False: not here, the
    caller checks it and collects what breaks)."""
    if v == OFF:
        return Setting(None, OFF)
    if isinstance(v, str) or (isinstance(v, int) and not isinstance(v, bool)):
        v = {"look": v}
    if not isinstance(v, dict):
        raise ValueError("%s: a tree is \"off\", a look name or number, or {\"look\": ..., \"clear\": ...}" % where)
    extra = unknown.extra(v, {"look", "clear"}, where)
    if extra:
        raise ValueError("%s: unknown key(s) %s" % (where, ", ".join(sorted(extra))))
    name = v.get("look")
    try:
        lk = find_look(name, drafts)
    except (KeyError, TypeError):
        from lamplighter.engine import look_numbers
        raise ValueError("%s: there is no look %s %r%s" % (
            where, "numbered" if look_numbers.as_number(name) is not None else "called", name,
            "" if drafts else " (a draft plays by pick or hold, never in a program)"))
    clear = v.get("clear")
    if clear is None and lk.clear_lights != "either":
        clear = lk.clear_lights
    if clear is None and rulebook is not None and rulebook.off_only(lk.name):
        clear = OFF   # an off_only rule (rules.py): leaving the built-in lights alone could leave them on
    if clear is not None and clear not in CLEAR_VALUES:
        raise ValueError("%s: clear is \"on\", \"off\" or a mode of the built-in lights (%s), not %r"
                         % (where, ", ".join(looks.CLEAR_MODES), clear))
    why = rulebook.check(lk.name, clear) if rulebook is not None and check else None
    if why:
        raise ValueError("%s: %s with clear %s breaks %s" % (where, lk.name, clear, why))
    return Setting(lk.name, clear)


def on_tree(tree, st):
    """A Setting as `tree` can play it: a tree with no built-in lights has nothing to say about them, and so no
    pairing rule to keep."""
    return st if st.look is None or looks.has_lights(tree) else st._replace(clear=None)


def clear_for(tree, clear):
    """What tree's built-in lights do for a Setting's clear: (clear, mode). clear is "on", "off" or
    None (leave them); mode is a CLEAR_MODES name only when a mode was asked for and this tree's
    built-in lights have it (trees.modes_of). Lights on a plain plug get plain "on"."""
    if clear in looks.CLEAR_MODES:
        return "on", (clear if tree in looks.STRINGS and clear in looks.trees.modes_of(tree) else None)
    return clear, None


def clear_want(clear, mode):
    """What a tree's built-in lights should do in one value (/state <tree>_clear): "off", "on" (on, mode
    untouched), "on:<mode>", or None (leave them)."""
    if clear == "on" and mode:
        return "on:" + mode
    return clear


def brightness_level(v, where, strict=True):
    """A brightness level 0-100 -> int. strict (a program): a JSON integer only. Not strict (HTTP;
    Home Assistant's number entity sends "40.0"): a whole number written as text or a float is taken too."""
    if not strict and isinstance(v, str):
        try:
            v = float(v.strip())
        except ValueError:
            raise ValueError("%s: brightness is a whole number 0-100, not %r" % (where, v))
    if not strict and isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError("%s: brightness is a whole number 0-100, not %r" % (where, v))
    if not 0 <= v <= 100:
        raise ValueError("%s: brightness is 0-100, not %d" % (where, v))
    return v


def _brightness(v, where, trees):
    """A program's "brightness" (a level for every tree, or {"all": N} or {tree: N, ...}) -> {tree: level}."""
    if isinstance(v, dict):
        bad = set(v) - set(trees) - {"all"}
        if bad:
            raise ValueError("%s: brightness for unknown tree(s) %s (have: all, %s)"
                             % (where, ", ".join(sorted(bad)), ", ".join(trees)))
        if "all" in v and len(v) > 1:
            raise ValueError("%s: brightness names \"all\" and a named tree" % where)
        if not v:
            raise ValueError("%s: brightness names no tree" % where)
        if "all" in v:
            return dict((t, brightness_level(v["all"], where)) for t in trees)
        return dict((t, brightness_level(n, "%s %s" % (where, t))) for t, n in v.items())
    n = brightness_level(v, where)
    return dict((t, n) for t in trees)


def _rule_failures(m, trees, rulebook, every):
    """What a parsed slot breaks of the pairing rules: ["<Look> on <tree> at HH:MM (clear <mode>): rule ..."]."""
    out = []
    for t, st in sorted(trees.items()):
        why = rulebook.check(st.look, st.clear) if st.look is not None and looks.has_lights(t) else None
        if why:
            out.append("%s on %s at %02d:%02d (clear %s): %s" % (st.look, "every tree" if every else looks.called(t),
                                                                 m // 60, m % 60, st.clear, why))
            if every:
                break
    return out


def parse_program(doc, trees=None, rulebook=None, failures=None):
    """A program document -> {"slots": [(minute, {tree: Setting})], "fallback": {tree: look}, "note": str,
    "brightness": [(minute, {tree: level})]}. A slot's "brightness" sets the level at that slot; the
    program's own "brightness" is the default, set at its first slot for each tree that slot leaves out.
    A slot that only sets brightness is in "brightness" and not in "slots" (it ends no pick).
    Raises ValueError naming the first problem (a broken pairing rule names the rule). With `failures`
    (a list), a broken pairing rule is added to it instead, every one, and the program still parses
    (so the schedule check can list them all)."""
    trees = trees or list(looks.STRINGS)
    if not isinstance(doc, dict):
        raise ValueError("a program is a JSON object")
    extra = unknown.extra(doc, {"note", "slots", "fallback", "brightness"})
    if extra:
        raise ValueError("unknown key(s) %s" % ", ".join(sorted(extra)))
    slots = doc.get("slots")
    if not isinstance(slots, list) or not slots:
        raise ValueError("\"slots\" is a non-empty list")
    if len(slots) > SLOTS_MAX:
        raise ValueError("%d slots; the most is %d" % (len(slots), SLOTS_MAX))
    out, bri, last = [], [], -1
    for i, s in enumerate(slots):
        where = "slot %d" % (i + 1)
        if not isinstance(s, dict) or "at" not in s:
            raise ValueError("%s: needs \"at\"" % where)
        m = _minutes(s["at"])
        where = "slot %s" % s["at"]
        if m <= last:
            raise ValueError("%s: slots must be in time order, each time once" % where)
        last = m
        keys = set(s) - {"at", "note", "brightness"}
        bad = keys - set(trees) - {"all"}
        if bad:
            raise ValueError("%s: unknown tree(s) %s (have: all, %s)" % (where, ", ".join(sorted(bad)), ", ".join(trees)))
        if "all" in keys and keys - {"all"}:
            raise ValueError("%s: \"all\" and a named tree in one slot" % where)
        if "brightness" in s:
            bri.append((m, _brightness(s["brightness"], where, trees)))
        if not keys:
            if "brightness" in s:
                continue
            raise ValueError("%s: says nothing about any tree" % where)
        collect = failures is not None and rulebook is not None
        if "all" in keys:
            st = _setting(s["all"], where, rulebook, check=not collect and any(looks.has_lights(t) for t in trees))
            out.append((m, dict((t, on_tree(t, st)) for t in trees)))
        else:
            out.append((m, dict((t, on_tree(t, _setting(s[t], "%s %s" % (where, t), rulebook,
                                                        check=not collect and looks.has_lights(t))))
                                for t in sorted(keys))))
        if collect:
            failures.extend(_rule_failures(m, out[-1][1], rulebook, "all" in keys))
    fb = doc.get("fallback", {})
    if not isinstance(fb, dict) or set(fb) - set(trees):
        raise ValueError("\"fallback\" maps a tree to the look saved on its string")
    for t, name in fb.items():
        lk = _setting(name, "fallback %s" % t)
        if lk.look in looks.STREAM_ONLY:
            raise ValueError("fallback %s: %s is a streamed look; a saved look is a movie" % (t, lk.look))
    note = doc.get("note", "")
    if not isinstance(note, str):
        raise ValueError("\"note\" is text")
    if not out:
        raise ValueError("\"slots\": no slot names a tree")
    if "brightness" in doc:
        default = _brightness(doc["brightness"], "program brightness", trees)
        first = _minutes(slots[0]["at"])
        if bri and bri[0][0] == first:
            default.update(bri[0][1])
            bri[0] = (first, default)
        else:
            bri.insert(0, (first, default))
    return {"slots": out, "fallback": dict(fb), "note": note, "brightness": bri}
