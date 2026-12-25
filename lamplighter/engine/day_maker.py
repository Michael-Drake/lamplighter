"""The day maker: a different day on the trees every day, made from settings/days.json.

Left to a fixed schedule, the trees would show the same looks at the same times day after day. The day
maker draws each day's looks and times anew. Every number and choice is in days.json; this code only
follows them:

- the trees come on at "on" and go off at "off", every day;
- the evening ends with "ending" (a look and its built-in lights' mode) on every tree, starting between its
  "from" and "to";
- between, slots of "shortest" to "longest" minutes on a "step" grid, drawn afresh each day;
- each tree's look in a slot is a kept look, in season on that day (seasons, skips), not left out,
  that its theme does not refuse, with the first built-in lights' mode in its "own_lights" list the pairing
  rules allow (the look's own clear_lights first when it names one). Never a draft or a tried look;
- a tree with a theme "prefer" plays preferred looks, except up to the theme's others_a_day slots;
- not the same look back to back on a tree ("repeats": "back_to_back"); not the look a tree played
  yesterday in a slot starting within "next_day_within" minutes; among what is left, the looks the tree
  has played least over the last "spread" days, the draw deciding ties; trees share a look in a slot
  in at most "shared" "most_a_day" slots (the ending is not counted);
- "staples" (optional): a tree's regulars. They are in its rotation with its other looks, each drawn
  "weight" times as often as one of those (_due), under the same rules;
- "staples_only" (optional): days (from a time on) when the named trees play nothing but their staples,
  until the ending (or until off, "ending": false). With staples "in_step" they step through their lists
  together, every tree on the same position of its own list, so the lists' order pairs the looks.

THE SAME DATE ALWAYS MAKES THE SAME DAY: the draw is seeded by the date alone, and a day is made after
the days before it, in a chain from days.json "from" that starts again every CHAIN_DAYS. So the book and
the viewer can show today and tomorrow ahead of time, and the player plays exactly what they show.
A changed setting makes every day again from the new settings (the same way each time).

The made day is a program document (the format of programs/*.json) that the player parses and the
schedule check checks like any file; a dated program file (programs/YYYY-MM-DD.json) still wins for its
day (programs.candidates).
"""
import datetime, hashlib, os, random, threading

from lamplighter.engine import example, settings, unknown
from lamplighter.engine.trees import called, has_lights

DAYS_FILE = settings.DAYS_FILE
NAME = "days.json"           # the made day's name in candidates and /state: "days.json YYYY-MM-DD"
STAPLE_WEIGHT = 1.5          # a staple's weight when its tree's entry gives none
ABLE_MAX = 512               # the most (day, tree) staple answers kept
NO_STAPLES = "%s has no staples that can play: it keeps its normal rotation"
WEIGHT_MAX = 5.0             # the heaviest a staple may be
ONLY_MAX = 100               # the most staples_only entries
CHAIN_DAYS = 28              # a day is made after at most this many before it (the chain restarts), so a change is quick to show
# what a tree's built-in lights may do when neither the tree nor "own_lights_default" says: lights with modes, and
# plain ones, which only turn on and off
OWN_LIGHTS_DEFAULT = {"modes": ["steady-multi", "steady-warm-white", "twinkle-warm-white", "off"],
                      "plain": ["steady-multi", "steady-warm-white", "off"]}
KEYS = ("own_lights_default", "time_zone", "note", "said", "from", "on", "off", "ending", "slots", "repeats", "spread", "shared", "staples",
        "staples_only", "own_lights", "leave_out", "fallback")


def _minutes(at, where):
    from lamplighter.engine import program
    try:
        return program._minutes(at)
    except ValueError as e:
        raise ValueError("days.json %s: %s" % (where, e))


def _whole(v, where, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError("days.json %s: a whole number %d-%d" % (where, lo, hi))
    return v


def _part(doc, key, keys):
    v = doc.get(key)
    if not isinstance(v, dict) or unknown.extra(v, ("said",) + tuple(keys), key):
        raise ValueError('days.json %s: {%s}' % (key, ", ".join('"%s"' % k for k in ("said",) + tuple(keys))))
    return v


def staples_of(v, trees):
    """The staples section -> {tree: {"looks": [names], "weight": n}}."""
    if not isinstance(v, dict):
        raise ValueError('days.json staples: {"said", "in_step", tree: {"looks", "weight", "said"}}')
    if not isinstance(v.get("in_step", False), bool):
        raise ValueError("days.json staples in_step: true or false")
    out = {}
    for t in trees:
        if t not in v:
            continue
        e = v[t]
        if not isinstance(e, dict) or unknown.extra(e, {"said", "looks", "weight"}, "staples of %s" % t):
            raise ValueError('days.json staples %s: {"said", "looks", "weight"}' % t)
        names = e.get("looks")
        if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names) \
                or len(set(names)) != len(names):
            raise ValueError("days.json staples %s looks: a list of look names, each once" % t)
        w = e.get("weight", STAPLE_WEIGHT)
        if isinstance(w, bool) or not isinstance(w, (int, float)) or not 1 <= w <= WEIGHT_MAX:
            raise ValueError("days.json staples %s weight: a number 1-%g (1.5: half again as often as another look)"
                             % (t, WEIGHT_MAX))
        out[t] = {"looks": list(names), "weight": float(w)}
    return out


def _staples_only(v, trees, on, off):
    """The staples_only section -> {day: {tree: (from minute, whether the ending still plays)}}; an entry
    that names no trees is for every tree."""
    if not isinstance(v, list) or len(v) > ONLY_MAX:
        raise ValueError("days.json staples_only: a list of at most %d days" % ONLY_MAX)
    out = {}
    for n, e in enumerate(v):
        where = "days.json staples_only entry %d" % (n + 1)
        if not isinstance(e, dict) or unknown.extra(e, {"said", "date", "from", "trees", "ending"},
                                                     "staples_only entry %d" % (n + 1)):
            raise ValueError('%s: {"date", "from", "trees", "ending", "said"}' % where)
        try:
            day = datetime.date.fromisoformat(e.get("date"))
        except (TypeError, ValueError):
            raise ValueError('%s date: "YYYY-MM-DD"' % where)
        at = _minutes(e["from"], "staples_only entry %d from" % (n + 1)) if "from" in e else on
        if not on <= at < off:
            raise ValueError("%s from: between the day's on and off" % where)
        names = e.get("trees", list(trees))
        if not isinstance(names, list) or not all(isinstance(t, str) for t in names) or ("trees" in e and not names):
            raise ValueError("%s trees: a list of trees" % where)
        if not isinstance(e.get("ending", True), bool):
            raise ValueError("%s ending: true or false" % where)
        for t in (t for t in names if t in trees):
            if t in out.setdefault(day, {}):
                raise ValueError("%s: %s is in two entries for %s" % (where, t, day.isoformat()))
            out[day][t] = (at, e.get("ending", True))
    return out


def parse(doc, trees):
    """days.json -> the day maker's settings (a dict of plain values) for `trees`. ValueError names the entry.
    What it says of a tree that is not one of them is left alone: the tree may come back."""
    if not isinstance(doc, dict) or unknown.extra(doc, KEYS):
        raise ValueError("days.json is {%s}" % ", ".join('"%s"' % k for k in KEYS))
    out = {}
    try:
        out["from"] = datetime.date.fromisoformat(doc.get("from"))
    except (TypeError, ValueError):
        raise ValueError('days.json from: the first day made, "YYYY-MM-DD"')
    out["on"] = _minutes(_part(doc, "on", ("at",)).get("at"), "on at")
    out["off"] = _minutes(_part(doc, "off", ("at",)).get("at"), "off at")
    e = _part(doc, "ending", ("look", "clear", "from", "to"))
    if not isinstance(e.get("look"), str):
        raise ValueError("days.json ending: look is a kept look's name")
    out["ending"] = {"look": e["look"], "clear": e.get("clear"), "from": _minutes(e.get("from"), "ending from"),
                     "to": _minutes(e.get("to"), "ending to")}
    s = _part(doc, "slots", ("shortest", "longest", "step"))
    out["step"] = _whole(s.get("step", 15), "slots step", 1, 240)
    out["shortest"] = _whole(s.get("shortest"), "slots shortest", out["step"], 24 * 60)
    out["longest"] = _whole(s.get("longest"), "slots longest", out["shortest"], 24 * 60)
    if not out["on"] < out["ending"]["from"] <= out["ending"]["to"] < out["off"]:
        raise ValueError("days.json: on, then ending from, ending to, then off, in that order")
    r = _part(doc, "repeats", ("back_to_back", "next_day_within"))
    if not isinstance(r.get("back_to_back", False), bool):
        raise ValueError("days.json repeats back_to_back: true or false")
    out["back_to_back"] = r.get("back_to_back", False)
    out["within"] = _whole(r.get("next_day_within", 120), "repeats next_day_within", 0, 24 * 60)
    out["spread"] = _whole(_part(doc, "spread", ("days",)).get("days", 7), "spread days", 1, 28)
    out["shared"] = _whole(_part(doc, "shared", ("most_a_day",)).get("most_a_day", 2), "shared most_a_day", 0, 96)
    out["staples"] = staples_of(doc.get("staples", {}), trees)
    out["in_step"] = doc.get("staples", {}).get("in_step", False)
    out["staples_only"] = _staples_only(doc.get("staples_only", []), trees, out["on"], out["off"])
    own = doc.get("own_lights", {})
    if not isinstance(own, dict):
        raise ValueError("days.json own_lights: {\"said\", tree: [modes in order]}")
    default = doc.get("own_lights_default", {})
    if not isinstance(default, dict) or unknown.extra(default, {"said", "modes", "plain"}, "own_lights_default"):
        raise ValueError('days.json own_lights_default: {"said", "modes": [modes in order], "plain": [modes in order]}')
    out["own_lights"] = {}
    from lamplighter.engine import program
    from lamplighter.engine import trees as trees_mod
    for t in trees:
        s = trees_mod.STRINGS.get(t)
        have = trees_mod.modes_of(t)
        kind = "plain" if s is not None and trees_mod.only_on_and_off(t) else "modes"
        modes = own.get(t, default.get(kind, OWN_LIGHTS_DEFAULT[kind]))
        if not isinstance(modes, list) or not modes or set(modes) - set(program.CLEAR_VALUES):
            raise ValueError("days.json own_lights %s: a list of built-in lights' modes (%s)"
                             % (t, ", ".join(program.CLEAR_VALUES)))
        if kind == "modes":                 # only what its lights have; none of the list: they are turned off or left out
            modes = [m for m in modes if m in have or m not in program.looks.CLEAR_MODES] or ["off"]
        out["own_lights"][t] = list(modes)
    lo = doc.get("leave_out", {"looks": []})
    if not isinstance(lo, dict) or unknown.extra(lo, {"said", "looks"}, "leave_out") or not isinstance(lo.get("looks", []), list):
        raise ValueError('days.json leave_out: {"said", "looks": [names]}')
    out["leave_out"] = set(lo.get("looks", []))
    fb = doc.get("fallback", {})
    if not isinstance(fb, dict):
        raise ValueError("days.json fallback: tree -> the look saved on its string")
    out["fallback"] = dict((t, n) for t, n in fb.items() if t in trees)
    settings.zone_of(doc.get("time_zone"))
    return out


def check_settings(folder):
    """days.json's problems, each naming the entry ([] when it is good or absent: absent, no day is made)."""
    try:
        names = [t["name"] for t in settings.read_file(folder, settings.TREES_FILE)["trees"]]
    except (OSError, ValueError, LookupError, TypeError):
        names = []                # settings.check says what is wrong with trees.json
    try:
        doc = example.over_days(folder, names, settings.read_file(folder, DAYS_FILE))
    except FileNotFoundError:
        return []
    except ValueError as e:
        return [str(e)]
    try:
        p = parse(doc, names)
    except ValueError as e:
        return [str(e)]
    problems = []
    try:
        entries = dict((e.get("name"), e) for e in settings.read_file(folder, settings.LOOKS_FILE).get("looks", [])
                       if isinstance(e, dict))
    except (OSError, ValueError, AttributeError):
        return problems
    names = [p["ending"]["look"]] + sorted(p["leave_out"]) + sorted(set(p["fallback"].values()))
    for n in names:
        if n not in entries:
            problems.append("days.json: there is no look called %r" % n)
    end = entries.get(p["ending"]["look"])
    if end is not None and end.get("status", "kept") != "kept":
        problems.append("days.json ending: %s is not a kept look" % p["ending"]["look"])
    for t, st in sorted(p["staples"].items()):
        for n in st["looks"]:
            why = _staple_entry_why(n, entries, p)
            if why:
                problems.append("days.json staples %s: %s" % (t, why))
    return problems


def _staple_entry_why(name, entries, p):
    """Why `name` can never be a staple, from its looks.json entry and the leave_out list, else None."""
    if name not in entries:
        return "there is no look called %r" % name
    if entries[name].get("status", "kept") != "kept":
        return "%s is not a kept look" % name
    if name in p["leave_out"]:
        return "%s is in leave_out too" % name
    return None


def _seed(day, what="day"):
    return int(hashlib.sha256((what + " " + day.isoformat()).encode()).hexdigest()[:16], 16)


def _fits(rest, lo, hi):
    """Whether `rest` minutes split into slots of lo to hi minutes."""
    return rest == 0 or any(k * lo <= rest <= k * hi for k in range(1, rest // lo + 1))


def slot_times(p, rng):
    """(slot starts before the ending, the ending's start) for one day, drawn with `rng`."""
    end = rng.choice(list(range(p["ending"]["from"], p["ending"]["to"] + 1, p["step"])))
    starts, t, rest = [], p["on"], end - p["on"]
    while rest > 0:
        lengths = [n for n in range(p["shortest"], p["longest"] + 1, p["step"])
                   if n <= rest and _fits(rest - n, p["shortest"], p["longest"])] or [rest]
        n = rng.choice(lengths)
        starts.append(t)
        t, rest = t + n, rest - n
    return starts, end


def pick_step(steps, now, played, rng, rules=()):
    """The next position (an index of `steps`) for trees in step: never the one they are on, the least played
    so far first, passing `rules` (the last dropped first when none does). played: {index: times}, counted here."""
    every = [k for k in range(len(steps)) if k != now] or [now]
    for n in range(len(rules), -1, -1):
        cands = [k for k in every if all(r(steps[k]) for r in rules[:n])]
        if cands:
            break
    least = min(played.get(k, 0) for k in cands)
    k = rng.choice([k for k in cands if played.get(k, 0) == least])
    played[k] = played.get(k, 0) + 1
    return k


class DayMaker(object):
    """Makes each day from the settings folder of a player root (or `folder`). checker: the schedule
    check (its seasons, themes and measured makeups); rulebook: the pairing rules."""

    def __init__(self, root, folder=None, checker=None, rulebook=None):
        from lamplighter.engine import rules, schedule_check
        self.root = root
        self.folder = folder or os.path.join(root, "settings")
        self.checker = checker or schedule_check.Checker(root, folder=folder)
        self.rulebook = rulebook or rules.Rulebook(root, folder=folder)
        self.lock = threading.RLock()
        self._key, self.settings, self.problem, self._made = None, None, None, {}
        self._pools, self._able, self._season, self._called = {}, {}, (None, []), None

    def get(self):
        """Re-read days.json when it or anything a day is made from changed. The settings, else None
        (absent or bad: `problem` says which, and no day is made)."""
        with self.lock:
            return self._get()

    def _get(self):
        from lamplighter.engine import library
        from lamplighter.engine import trees as trees_mod
        self.checker.get()
        self.rulebook.get()
        key = (settings.key(self.folder, DAYS_FILE), self.checker.version, self.rulebook.version,
               library.STATE.get("version"), tuple(trees_mod.STRINGS.values()))
        if key == self._key:
            return self.settings
        self._key, self._made, self._pools, self._able, self.problem = key, {}, {}, {}, None
        self._season = (None, [])
        self._called = dict((e.get("number"), e["name"]) for e in settings.starter(settings.LOOKS_FILE)["looks"]
                            ) if settings.is_layer(self.folder) else None       # what the starter set calls each number
        try:
            names = list(trees_mod.STRINGS)
            self.settings = parse(example.over_days(self.folder, names, settings.read_file(self.folder, DAYS_FILE)), names)
        except FileNotFoundError:
            self.settings = None
        except (OSError, ValueError) as e:
            self.settings, self.problem = None, str(e)
        return self.settings

    def on(self, day):
        """Whether a day is made for `day` (days.json is there and good, and `day` is on or after its from)."""
        p = self.get()
        return p is not None and day >= p["from"]

    def order(self, name):
        """Where a look stands when one is drawn: a starter look by its name there, the user's own after those by number,
        so that a look with a new name leaves the day as it is."""
        n = self.checker.entries.get(name, {}).get("number")
        if self._called is None or not isinstance(n, int):
            return (0, name, 0)
        return (0, self._called[n], 0) if n in self._called else (1, "", n)

    # -- what each tree may play --
    def fits(self, tree, entry):
        """(whether the look may play on `tree` as far as its built-in lights go, their mode). A tree without any
        plays every look, mode None: no pairing rule has a say."""
        if not has_lights(tree):
            return True, None
        m = self.mode(tree, entry)
        return m is not None, m

    def mode(self, tree, entry):
        """The built-in lights' mode a look plays with on `tree`: the look's own clear_lights when it names
        one this tree's list has, else the first of the tree's list the pairing rules allow ("on": not
        off). None: no mode fits (the look is not for this tree)."""
        modes = self.settings["own_lights"][tree]
        own = entry.get("clear_lights", "either")
        if own not in ("either", "on") and own in modes and self.rulebook.check(entry["name"], own) is None:
            return own
        for m in modes:
            if m == "off" and own == "on":
                continue
            if self.rulebook.check(entry["name"], m) is None:
                return m
        return None

    def _stands(self, entry):
        """False for a look that does not load: a chaser over one that is gone, a style or a value this version does not
        know. Drawing it would have the whole day refused. The library names it (library.PROBLEMS)."""
        from lamplighter.engine import library
        over = entry["settings"].get("over") if isinstance(entry.get("settings"), dict) else None
        return (over is None or over in self.checker.entries) and not (
            library.STATE["dir"] == self.folder and entry["name"] in library.LEFT_OUT)

    def pools(self, day, tree):
        """{"prefer": [(look, mode)], "other": [(look, mode)]} for `tree` on `day`, in order()."""
        p = self.settings
        if self._season[0] != day:
            self._season = (day, [e for e in self.checker.entries.values() if e.get("status", "kept") == "kept"
                                  and e["name"] not in p["leave_out"] and self._stands(e)
                                  and not self.checker.season_whys(e["name"], day)])
        entries = self._season[1]
        k = (tree, tuple(sorted(e["name"] for e in entries)))
        if k in self._pools:
            return self._pools[k]
        mks = self.checker.makeups(tree, sorted(e["name"] for e in entries)) if tree in self.checker.themes else {}
        out = {"prefer": [], "other": []}
        for e in sorted(entries, key=lambda e: self.order(e["name"])):
            good, m = self.fits(tree, e)
            if not good:
                continue
            if tree in self.checker.themes and (e["name"] not in mks or
                                                e["name"] in self.checker.themes[tree].get("always", ())):
                continue    # not measured (its theme cannot be checked), or in its always list (the ending's): not drawn
            verdict, _ = self.checker.theme_verdict(tree, e["name"], mks.get(e["name"]))
            if verdict in ("free", "prefer"):
                out["prefer"].append((e["name"], m))
            elif verdict == "other":
                out["other"].append((e["name"], m))
        self._pools[k] = out
        return out

    def staples(self, day, tree):
        """([(look, mode)], [problem]) for `tree`'s staples on `day`. A problem names a staple that cannot
        play and why; the day is made without it. A staple is one of the looks its tree prefers, so a
        theme's prefer never bars it; what the theme refuses, it refuses."""
        p = self.settings
        if (day, tree) in self._able:
            return self._able[(day, tree)]
        out, problems = [], []
        for n in p["staples"].get(tree, {}).get("looks", ()):
            why, mode = _staple_entry_why(n, self.checker.entries, p), None
            if why is None and not self._stands(self.checker.entries[n]):
                why = "%s cannot be drawn" % n
            if why is None:
                why = "; ".join(self.checker.season_whys(n, day)) or None
            if why is None and tree in self.checker.themes:
                mk = self.checker.makeups(tree, [n]).get(n)
                if mk is None:
                    why = "%s could not be measured, so %s's theme cannot be checked" % (n, called(tree))
                else:
                    verdict, whys = self.checker.theme_verdict(tree, n, mk)
                    if verdict == "refused":
                        why = "%s: %s" % (n, "; ".join(whys))
            if why is None:
                good, mode = self.fits(tree, self.checker.entries[n])
                if not good:
                    why = "%s: the pairing rules allow none of %s's own_lights" % (n, called(tree))
            if why is None:
                out.append((n, mode))
            else:
                problems.append("days.json staples %s: %s; the day is made without it" % (called(tree), why))
        if len(self._able) > ABLE_MAX:
            self._able = {}
        self._able[(day, tree)] = (out, problems)
        return out, problems

    def steps(self, day, trees):
        """[{tree: (look, mode)}]: the positions of the staples lists that every one of `trees` can play, for
        trees stepping through them together (staples in_step). [] when in_step is off or they share none."""
        if not self.settings["in_step"] or not trees:
            return []
        lists = dict((t, self.settings["staples"][t]["looks"]) for t in trees)
        able = dict((t, dict((c[0], c) for c in self.staples(day, t)[0])) for t in trees)
        return [dict((t, able[t][lists[t][k]]) for t in trees) for k in range(min(len(v) for v in lists.values()))
                if all(lists[t][k] in able[t] for t in trees)]

    # -- making a day --
    def plan(self, day):
        """The made day: {"day", "end": minute, "slots": [(minute, {tree: (look, mode)})], "ending": [the
        trees the ending plays on], "staples": {tree: [looks that can play]}, "only": {tree: minute its
        staples-only starts}, "problems": [a staple that cannot play, and why], "notes": [what /state says
        of a staples-only day], "credit": what _due carries to the next day}, else None."""
        p = self.get()
        if p is None or day < p["from"]:
            return None
        start = p["from"] + datetime.timedelta(days=(day - p["from"]).days // CHAIN_DAYS * CHAIN_DAYS)
        d = start
        while d <= day:
            if d not in self._made:
                self._made[d] = self._make(d, start)
            d += datetime.timedelta(days=1)
        return self._made[day]

    def _only(self, day, able):
        """({tree: (from minute, whether the ending plays)}, [note]) for `day`'s staples_only trees."""
        want = self.settings["staples_only"].get(day, {})
        only = dict((t, v) for t, v in want.items() if able.get(t))
        notes = ["%s plays only its staples from %02d:%02d on %s (days.json staples_only)"
                 % (called(t), v[0] // 60, v[0] % 60, day.isoformat()) for t, v in sorted(only.items())]
        notes += [NO_STAPLES % called(t) for t in sorted(want) if t not in only]
        return only, notes

    def _make(self, day, start):
        from lamplighter.engine import trees as trees_mod
        p = self.settings
        rng = random.Random(_seed(day))
        starts, end = slot_times(p, rng)
        names = list(trees_mod.STRINGS)
        before = [self._made[day - datetime.timedelta(days=n)] for n in range(1, p["spread"])
                  if day - datetime.timedelta(days=n) >= start]
        yesterday = self._made.get(day - datetime.timedelta(days=1)) if day > start else None
        used = dict((t, {}) for t in names)
        for b in before:
            for _, picks in b["slots"]:
                for t, (lk, _) in picks.items():
                    used.setdefault(t, {})[lk] = used.setdefault(t, {}).get(lk, 0) + 1
        pools = dict((t, self.pools(day, t)) for t in names)
        able, problems, credit, srng = {}, [], {}, {}
        for t in names:
            if t not in p["staples"]:
                continue
            able[t], whys = self.staples(day, t)
            problems += whys
            srng[t] = random.Random(_seed(day, "staples " + t))
            credit[t] = dict((yesterday or {"credit": {}})["credit"].get(t, {}))
            for lk, _ in able[t]:
                credit[t].setdefault(lk, (srng[t].random(), 1.0))
            mine = set(lk for lk, _ in able[t])
            rest = dict((k, [c for c in v if c[0] not in mine]) for k, v in pools[t].items())
            if rest["prefer"]:
                pools[t] = rest      # its staples are drawn by _due
            else:
                credit[t] = {}       # nothing but staples: they are the rotation, drawn as any look
        only, notes = self._only(day, able)
        other_slots = {}
        for t in names:
            most = (self.checker.themes.get(t) or {}).get("others_a_day") or 0
            if pools[t]["other"] and most:
                other_slots[t] = set(rng.sample(range(len(starts)), min(most, len(starts))))
        index = dict((s, i) for i, s in enumerate(starts))
        times = set(starts) | set(at for at, ending in only.values() if at < end or not ending)
        if not all(ending for _, ending in only.values()):
            times.add(end)
        slots, shared, last, played = [], 0, {}, {}
        steps = self.steps(day, sorted(only))        # in step: [{tree: (look, mode)}], else []
        step, step_at, step_rng, stepped = None, None, random.Random(_seed(day, "staples in step")), {}
        for s in sorted(times):
            i = index.get(s)
            order = list(names)
            if i is not None:
                rng.shuffle(order)
            picks, slot_shared = {}, False
            if steps:
                on = [t for t in sorted(only) if s >= only[t][0] and (s < end or not only[t][1])]
                if on and (step is None or ((i is not None or s == end) and s - step_at >= p["shortest"])):
                    k = pick_step(steps, step, stepped, step_rng, [
                        lambda c: all(c[t][0] != last.get(t) and (i is None or i + 1 < len(starts) or not only[t][1] or
                                                                  c[t][0] != p["ending"]["look"]) for t in on),
                        lambda c: not yesterday or not any(
                            abs(s2 - s) <= p["within"] and picks2.get(t, (None,))[0] == c[t][0]
                            for t in on for s2, picks2 in yesterday["slots"])])
                    if k != step:
                        step, step_at = k, s
                        picks = dict((t, steps[k][t]) for t in on)
                for t in on:
                    if step is not None and only[t][0] == s:
                        picks[t] = steps[step][t]        # it joins the step the others are on
                for t, (lk, _) in picks.items():
                    used[t][lk] = used[t].get(lk, 0) + 1
                    last[t] = lk
            for t in order:
                at, ending = only.get(t, (None, True))
                if at is not None and s >= at:
                    # staples only: from `at`, then at each slot at least "shortest" after it
                    if steps or (s >= end and ending) or 0 < s - at < p["shortest"] or (i is None and s not in (at, end)):
                        continue
                elif i is None or (at is not None and 0 < at - s < p["shortest"] and i > 0):
                    continue         # not this tree's slot, or too short before its staples start
                taken = set(lk for lk, _ in picks.values())
                before_end = i is not None and i + 1 == len(starts) and ending
                rules = [
                    lambda lk, m: p["back_to_back"] or (lk != last.get(t) and (not before_end or lk != p["ending"]["look"])),
                    lambda lk, m: not yesterday or not any(
                        abs(s2 - s) <= p["within"] and picks2.get(t, (None,))[0] == lk for s2, picks2 in yesterday["slots"]),
                    lambda lk, m: lk not in taken or slot_shared or shared < p["shared"],
                ]
                if at is not None and s >= at:
                    pick = self._only_pick(able[t], rules, played.setdefault(t, {}), srng[t])
                    if pick is None:
                        continue     # its one staple plays on
                else:
                    pick = None
                    if credit.get(t) and i not in other_slots.get(t, ()):
                        pick = self._due(t, able[t], credit[t], len(pools[t]["prefer"]), rules, srng[t])
                    if pick is None:
                        pool = pools[t]["other"] if i in other_slots.get(t, ()) else pools[t]["prefer"]
                        if not pool:
                            pool = pools[t]["prefer"]
                        if not pool:
                            continue
                        cands = []
                        for n in range(len(rules), -1, -1):      # every rule, then drop the last, ...
                            cands = [(lk, m) for lk, m in pool if all(r(lk, m) for r in rules[:n])]
                            if cands:
                                break
                        least = min(used[t].get(lk, 0) for lk, _ in cands)
                        pick = rng.choice(sorted((c for c in cands if used[t].get(c[0], 0) == least),
                                                 key=lambda c: self.order(c[0])))
                lk, m = pick
                if lk in taken:
                    slot_shared = True
                picks[t] = (lk, m)
                used[t][lk] = used[t].get(lk, 0) + 1
                last[t] = lk
            if slot_shared:
                shared += 1
            if picks:
                slots.append((s, picks))
        return {"day": day, "end": end, "slots": slots, "ending": [t for t in names if only.get(t, (0, True))[1]],
                "staples": dict((t, [lk for lk, _ in v]) for t, v in able.items()),
                "only": dict((t, v[0]) for t, v in only.items()),
                "problems": problems + ([self.no_ending()] if self.no_ending() else []), "notes": notes, "credit": credit}

    def _due(self, tree, able, credit, others, rules, rng):
        """The staple due in this slot, else None. Each slot a staple earns its share of the rotation:
        weight / (the tree's other looks + every staple's weight), so over time it plays weight times as
        often as another look does; it is due when it has earned about one slot (0.6 to 1.4, drawn anew
        after each play, so the staples keep no fixed order or pace), and waits for a slot every rule
        allows. credit: {look: (earned, due at)}, carried from day to day."""
        w = self.settings["staples"][tree]["weight"]
        for lk, _ in able:
            credit[lk] = (credit[lk][0] + w / (others + w * len(able)), credit[lk][1])
        due = [c for c in able if credit[c[0]][0] >= credit[c[0]][1] and all(r(*c) for r in rules)]
        if not due:
            return None
        pick = max(due, key=lambda c: (credit[c[0]][0] - credit[c[0]][1], self.order(c[0])))
        credit[pick[0]] = (credit[pick[0]][0] - 1.0, rng.uniform(0.6, 1.4))
        return pick

    def _only_pick(self, able, rules, played, rng):
        """The staple a staples-only slot plays: the least played so far in it, never back to back (None:
        its one staple plays on), and by the other rules while any staple passes them."""
        for n in range(len(rules), 0, -1):
            cands = [c for c in able if all(r(*c) for r in rules[:n])]
            if cands:
                least = min(played.get(lk, 0) for lk, _ in cands)
                pick = rng.choice(sorted((c for c in cands if played.get(c[0], 0) == least), key=lambda c: self.order(c[0])))
                played[pick[0]] = played.get(pick[0], 0) + 1
                return pick
        return None

    def no_ending(self):
        """Why the evening has no ending: its look is gone (the user may have hidden it), else None. The last look
        of the evening then plays until the trees go off."""
        why = _staple_entry_why(self.settings["ending"]["look"], self.checker.entries, dict(self.settings, leave_out=()))
        return "days.json ending: %s; the last look plays until the trees go off" % why if why else None

    def fallback(self):
        """{tree: the look saved on its string}, without the looks that are gone."""
        return dict((t, n) for t, n in self.settings["fallback"].items() if n in self.checker.entries)

    def program(self, day):
        """The made day as a program document (programs/*.json format), else None."""
        pl = self.plan(day)
        if pl is None:
            return None
        p = self.settings
        hm = lambda m: "%02d:%02d" % (m // 60, m % 60)   # noqa: E731
        slots = [dict([("at", hm(m))] + [(t, dict({"look": lk}, **({} if md is None else {"clear": md})))
                                         for t, (lk, md) in sorted(picks.items())]) for m, picks in pl["slots"]]
        if self.no_ending():
            slots.append({"at": hm(p["off"]), "all": "off"})
            return {"note": "Made by the day maker for %s from days.json." % day.isoformat(),
                    "fallback": self.fallback(), "slots": slots}
        ending = {"look": p["ending"]["look"]}
        if p["ending"]["clear"] is not None:
            ending["clear"] = p["ending"]["clear"]
        if not pl["only"] or set(pl["ending"]) >= set(pl["only"]):
            slots.append({"at": hm(pl["end"]), "all": ending})
        else:                        # a staples-only tree plays on through the ending
            at_end = next((x for x in slots if x["at"] == hm(pl["end"])), None)
            if at_end is None:
                at_end = {"at": hm(pl["end"])}
                slots = sorted(slots + [at_end], key=lambda x: x["at"])
            at_end.update((t, dict(ending)) for t in pl["ending"])
            slots = [x for x in slots if len(x) > 1]
        slots.append({"at": hm(p["off"]), "all": "off"})
        return {"note": "Made by the day maker for %s from days.json." % day.isoformat(),
                "fallback": self.fallback(), "slots": slots}


_MAKERS = {}


def maker_for(folder, root=None):
    """One DayMaker per settings folder in this process (the book's and the viewer's). The measured
    makeups are kept beside the folder (the starter set's in ~/.cache/lamplighter: the program's own folder is
    never written), or in LAMPLIGHTER_MEASURE_CACHE (a file: the makeups are keyed by a digest of what they
    are measured from, so any number of folders may share one)."""
    key = os.path.realpath(folder)
    if key not in _MAKERS:
        if root is None and key == os.path.realpath(settings.STARTER):
            root = os.path.expanduser("~/.cache/lamplighter")
            try:
                os.makedirs(root, exist_ok=True)
            except OSError:
                pass                    # nowhere to keep them: they are measured again next time
        _MAKERS[key] = DayMaker(root or os.path.dirname(key), folder=folder)
        shared = os.environ.get("LAMPLIGHTER_MEASURE_CACHE")
        if shared:
            _MAKERS[key].checker.cache_path = shared
    return _MAKERS[key]


def report(programs, first, n, out):
    """Print `n` days from `first` as the player plays them (a dated file wins), with each day's
    schedule-check result. Returns the number of days that fail."""
    from lamplighter.engine.program import clear_for, clear_want
    bad = 0
    for k in range(n):
        day = first + datetime.timedelta(days=k)
        prog, name, problems = programs.for_day(day)
        fails = [x for x in problems if ": refused: " in x]
        bad += 1 if fails or prog is None else 0
        out.write("%s %s  plays %s  check: %s\n" % (day.isoformat(), day.strftime("%a"), name or "nothing",
                                                    "FAILS" if fails or prog is None else "passes"))
        for x in problems:
            out.write("    %s\n" % x)
        for m, trees in (prog["slots"] if prog else ()):
            same = set((s.look, s.clear) for s in trees.values())
            if len(trees) > 1 and len(same) == 1:
                s = next(iter(trees.values()))
                what = "all=%s" % (s.look or "off") + ("" if s.look is None or s.clear is None else " (%s)" % s.clear)
            else:
                what = "  ".join("%s=%s%s" % (t, s.look or "off", "" if s.look is None or s.clear is None
                                              else " (%s)" % clear_want(*clear_for(t, s.clear)))
                                 for t, s in sorted(trees.items()))
            out.write("  %02d:%02d  %s\n" % (m // 60, m % 60, what))
    return bad
