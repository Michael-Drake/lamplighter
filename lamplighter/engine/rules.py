"""The pairing-rules framework: which of the tree's built-in lights' modes may go with which look.

    python3 -m lamplighter.engine.rules [--file PATH]                 print the rules and every look's tags
    python3 -m lamplighter.engine.rules [--file PATH] "<Look>" MODE   is this pair allowed? (exit 1 if not, naming the rule)

This module holds NO rule, tag or mode list: everything is data in a rules file (settings/rules.json),
and this code only evaluates it. A new rule is an edit to the file, re-read without a restart.

THE FILE:
    {"note": "...",
     "tags": {"<tag>": {"said": "...", "looks": ["<Look>", ...], "color_count": [lo, hi]}, ...},
     "rules": [{"id": "...", "date": "YYYY-MM-DD", "said": "<the rule in words>", <one form>}, ...]}
A look has a tag when its own entry lists it ("tags" in settings/looks.json, a library look's or a
draft's), or when the tag names it in "looks", or (drafts only) when the draft's own colors number lo..hi
("color_count"): a draft that does not name a counted tag gets it from its colors. The rule forms:
    "never": [modes]                          these modes are never used
    "if_tag": [tags], "modes": [modes]        a look with any of these tags: the built-in lights only in these modes
    "if_mode": [modes], "tags": [tags]        the built-in lights in any of these modes: only a look with one of these tags
    "off_only": [tags]                        a look with any of these tags: the built-in lights only off (not
                                              "on", not any mode); a slot or pick that leaves the built-in lights
                                              alone turns them off instead (the player asks off_only())
    "keep_out": [looks], "tag": tag           these looks never have this tag: the file is refused if the tag
                                              lists one, and a draft of that name never gets it
    "note": "..."                             recorded, not checked (a rule that needs no check)
Apart from off_only, only a MODE of the built-in lights is checked: "on", "off" and leaving the built-in lights
alone are always allowed.
"""
import json, os, re, sys

from lamplighter.engine import looks, settings, unknown

RULES_MAX_BYTES = 64 * 1024   # the most of the file read
RULES_MAX = 64                # the most rules
TAGS_MAX = 32                 # the most tags
FORMS = ("never", "if_tag", "if_mode", "off_only", "keep_out", "note")
OFF = "off"


def _words(v, where, known=None, what="name"):
    if not isinstance(v, list) or not v or not all(isinstance(x, str) and x for x in v):
        raise ValueError("%s: a non-empty list of %ss" % (where, what))
    if known is not None:
        bad = [x for x in v if x not in known]
        if bad:
            raise ValueError("%s: unknown %s(s) %s (have: %s)" % (where, what, ", ".join(bad), ", ".join(known)))
    return list(v)


class Rules(object):
    """A parsed rules file. check(look, mode) -> None, or the broken rule's id and words."""

    def __init__(self, doc):
        if not isinstance(doc, dict) or unknown.extra(doc, {"note", "tags", "rules"}):
            raise ValueError('a rules file is {"note", "tags", "rules"}')
        tags = doc.get("tags", {})
        if not isinstance(tags, dict) or len(tags) > TAGS_MAX:
            raise ValueError('"tags" maps a tag to {"said", "looks", "color_count"} (at most %d)' % TAGS_MAX)
        self.tags = {}
        for t, d in tags.items():
            where = "tag %s" % t
            if not re.match(r"^[a-z][a-z0-9-]{0,19}$", t):
                raise ValueError("%s: a tag is a short lower-case word" % where)
            if not isinstance(d, dict) or unknown.extra(d, {"said", "looks", "color_count"}, where):
                raise ValueError('%s: {"said", "looks", "color_count"}' % where)
            lks = d.get("looks", [])
            if lks:
                _words(lks, where + " looks", what="look")
            cc = d.get("color_count")
            if cc is not None and not (isinstance(cc, list) and len(cc) == 2 and all(
                    isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 64 for x in cc) and cc[0] <= cc[1]):
                raise ValueError("%s: color_count is [low, high], whole numbers" % where)
            self.tags[t] = {"looks": set(lks), "color_count": tuple(cc) if cc else None, "said": d.get("said", "")}
        rules = doc.get("rules")
        if not isinstance(rules, list) or len(rules) > RULES_MAX:
            raise ValueError('"rules" is a list (at most %d)' % RULES_MAX)
        self.rules, ids = [], set()
        modes, tagnames = list(looks.CLEAR_MODES), sorted(self.tags)
        for i, r in enumerate(rules):
            where = "rule %d" % (i + 1)
            if not isinstance(r, dict):
                raise ValueError("%s: an object" % where)
            rid = r.get("id")
            if not isinstance(rid, str) or not rid or rid in ids:
                raise ValueError("%s: needs an id of its own" % where)
            ids.add(rid)
            where = "rule %s" % rid
            if not isinstance(r.get("said"), str) or not r["said"]:
                raise ValueError("%s: \"said\" is the rule in words" % where)
            if not isinstance(r.get("date"), str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", r["date"]):
                raise ValueError("%s: \"date\" is YYYY-MM-DD" % where)
            form = [f for f in FORMS if f in r]
            if len(form) != 1:
                raise ValueError("%s: exactly one of %s" % (where, ", ".join(FORMS)))
            form = form[0]
            allowed = {"never": {"never"}, "if_tag": {"if_tag", "modes"}, "if_mode": {"if_mode", "tags"},
                       "off_only": {"off_only"}, "keep_out": {"keep_out", "tag"},
                       "note": {"note"}}[form] | {"id", "date", "said"}
            if unknown.extra(r, allowed, where):
                raise ValueError("%s: %s takes %s" % (where, form, ", ".join(sorted(allowed))))
            rule = {"id": rid, "date": r["date"], "said": r["said"], "form": form}
            if form == "never":
                rule["modes"] = set(_words(r["never"], where + " never", modes, "mode"))
            elif form == "if_tag":
                rule["tags"] = set(_words(r["if_tag"], where + " if_tag", tagnames, "tag"))
                rule["modes"] = set(_words(r.get("modes"), where + " modes", modes, "mode"))
            elif form == "if_mode":
                rule["modes"] = set(_words(r["if_mode"], where + " if_mode", modes, "mode"))
                rule["tags"] = set(_words(r.get("tags"), where + " tags", tagnames, "tag"))
            elif form == "off_only":
                rule["tags"] = set(_words(r["off_only"], where + " off_only", tagnames, "tag"))
            elif form == "keep_out":
                rule["looks"] = set(_words(r["keep_out"], where + " keep_out", what="look"))
                tag = r.get("tag")
                rule["tag"] = _words([tag] if isinstance(tag, str) else tag, where + " tag", tagnames, "tag")[0]
                inside = sorted(rule["looks"] & self.tags[rule["tag"]]["looks"])
                if inside:
                    raise ValueError("%s: tag %s lists %s, which this rule keeps out of it"
                                     % (where, rule["tag"], ", ".join(inside)))
            elif not isinstance(r["note"], str):
                raise ValueError("%s: note is text" % where)
            self.rules.append(rule)
        self.note = doc.get("note", "")

    def tags_of(self, name):
        """The tags look (or draft) `name` has under this file. A library look is tagged by name only:
        a draft's own tags and colors count for a draft (a name that is not a library look)."""
        library = name in looks.LOOK_TAGS and name in set(lk.name for lk in looks.LOOKS + looks.TEST_CARDS)
        own = looks.LOOK_TAGS.get(name, ()) if library else looks.DRAFT_TAGS.get(name, ())
        out = set(t for t in own if t in self.tags)
        cols = None if library else looks.DRAFT_COLORS.get(name)
        for t, d in self.tags.items():
            if name in d["looks"]:
                out.add(t)
            elif cols is not None and d["color_count"] and d["color_count"][0] <= len(cols) <= d["color_count"][1]:
                out.add(t)
        for r in self.rules:
            if r["form"] == "keep_out" and name in r["looks"]:
                out.discard(r["tag"])
        return out

    def check_tags(self, tags_by_name):
        """Problems with the looks' own tags ({look: [tags]}): a tag this file does not define, or one a
        keep_out rule keeps that look out of. Each names the look."""
        out = []
        for name, tags in sorted(tags_by_name.items()):
            for t in tags:
                if t not in self.tags:
                    out.append('look "%s": tag %s is not a tag of rules.json (have: %s)' % (name, t, ", ".join(sorted(self.tags))))
            for r in self.rules:
                if r["form"] == "keep_out" and name in r["looks"] and r["tag"] in tags:
                    out.append('look "%s": tag %s, which rule %s keeps it out of' % (name, r["tag"], r["id"]))
        return out

    def off_only(self, name):
        """The first off_only rule `name` falls under, as 'rule <id> (<date>: "<said>")', or None."""
        tags = self.tags_of(name)
        for r in self.rules:
            if r["form"] == "off_only" and tags & r["tags"]:
                return 'rule %s (%s: "%s")' % (r["id"], r["date"], r["said"])
        return None

    def check(self, name, mode):
        """None if `name` may play over the built-in lights in `mode`; else "rule <id> (<date>: "<said>"):
        <what broke it>". "off" and None (leave them) always pass; "on" fails only an off_only rule."""
        if mode is None or mode == OFF:
            return None
        tags = self.tags_of(name)
        for r in self.rules:
            why = None
            if r["form"] == "off_only" and tags & r["tags"]:
                why = "%s is %s: the built-in lights only off, not %s" % (
                    name, "/".join(sorted(tags & r["tags"])), mode)
            elif mode not in looks.CLEAR_MODES:
                continue
            elif r["form"] == "never" and mode in r["modes"]:
                why = "the built-in lights' %s mode is never used" % mode
            elif r["form"] == "if_tag" and tags & r["tags"] and mode not in r["modes"]:
                why = "%s is %s: the built-in lights only in %s, not %s" % (
                    name, "/".join(sorted(tags & r["tags"])), ", ".join(sorted(r["modes"])), mode)
            elif r["form"] == "if_mode" and mode in r["modes"] and not tags & r["tags"]:
                why = "over the built-in lights' %s mode only a look tagged %s; %s is %s" % (
                    mode, " or ".join(sorted(r["tags"])), name, "/".join(sorted(tags)) or "untagged")
            if why:
                return 'rule %s (%s: "%s"): %s' % (r["id"], r["date"], r["said"], why)
        return None


def load_folder(folder):
    """The rules of a settings folder, the user's changes in them. ValueError (or OSError) says what is wrong."""
    return Rules(settings.read_file(folder, settings.RULES_FILE))


def load(path):
    """Rules from the file `path`. ValueError (or OSError) says what is wrong."""
    with open(path, "rb") as fh:
        raw = fh.read(RULES_MAX_BYTES + 1)
    if len(raw) > RULES_MAX_BYTES:
        raise ValueError("%s is over %d KB" % (path, RULES_MAX_BYTES // 1024))
    return Rules(json.loads(raw.decode("utf-8")))


def folder_for(root):
    """Where the rules live under a player root: root/settings, or the root itself when that has none."""
    d = os.path.join(root, "settings")
    return d if os.path.exists(os.path.join(d, settings.RULES_FILE)) or settings.is_layer(d) else root


class Rulebook(object):
    """The rules file under a root, re-read when it changes (mtime/size). A bad file keeps the last
    good rules and says why in problem; with no good file ever read, nothing is refused (and problem
    says so): the trees keep playing, the rules are advice, not a safety catch."""

    def __init__(self, root, folder=None):
        """`folder`: the settings folder to read rules.json from, wherever it is; without it, where
        folder_for(root) finds them."""
        self.root, self.folder = root, folder
        self.rules, self.problem, self.version = None, None, None
        self._key = None

    def get(self):
        folder = self.folder or folder_for(self.root)
        path = os.path.join(folder, settings.RULES_FILE)
        key = (path, settings.key(folder, settings.RULES_FILE))
        if key != self._key:
            self._key = key
            try:
                self.rules, self.problem = load_folder(folder), None
                self.version = key
            except (ValueError, OSError) as e:
                self.problem = "%s: %s (%s)" % (path, getattr(e, "strerror", None) or e,
                                                "keeping the last good rules" if self.rules else "no rules are checked")
        return self.rules

    def check(self, name, mode):
        r = self.get()
        return r.check(name, mode) if r is not None else None

    def off_only(self, name):
        r = self.get()
        return r.off_only(name) if r is not None else None


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--file", default=os.path.join(settings.default_dir(), settings.RULES_FILE))
    ap.add_argument("look", nargs="?")
    ap.add_argument("mode", nargs="?")
    a = ap.parse_args(argv)
    try:
        r = load(a.file)
    except (ValueError, OSError) as e:
        print("BAD RULES FILE %s: %s" % (a.file, e))
        return 2
    if a.look:
        why = r.check(a.look, a.mode)
        print(why or "ok: %s over %s (tags: %s)" % (a.look, a.mode, ", ".join(sorted(r.tags_of(a.look))) or "none"))
        return 1 if why else 0
    for rule in r.rules:
        print("%s  %s  %s" % (rule["id"], rule["date"], rule["said"]))
    for lk in looks.LOOKS:
        print("  %-16s %s" % (lk.name, ", ".join(sorted(r.tags_of(lk.name))) or "-"))
    bad = r.check_tags(looks.LOOK_TAGS)
    for b in bad:
        print("BAD", b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
