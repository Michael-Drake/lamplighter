"""Which program plays on a day, and what it says at a moment.

settings/programs/YYYY-MM-DD.json for a day, else the day the day maker makes from settings/days.json
(day_maker.py: "days.json YYYY-MM-DD", on and after its "from"), else the newest
programs/from-YYYY-MM-DD.json on or before the day, else programs/default.json. A bad file falls back to
the next one down and says so in the log and in the state. What plays at any minute is yesterday's
program played through, then today's up to that minute: a tree missing from a slot keeps what it had.

A PROGRAM DAY starts at a tree's first slot with a look (day_starts_after). An off by hand and a hold
both end there: the tree goes back to the schedule by itself.
"""
import datetime, hashlib, json, os, random, re, threading

from lamplighter.engine import day_maker
from lamplighter.engine import library
from lamplighter.engine import rules
from lamplighter.engine import schedule_check
from lamplighter.engine import settings, unknown
from lamplighter.engine.log import log
from lamplighter.engine.program import PROGRAM_MAX_BYTES, Setting, parse_program, settings_dir
from lamplighter.engine.trees import has_lights, modes_of, only_on_and_off

DAYS_AHEAD_MAX = 31    # how many days ahead an off or a hold looks for a program day; none there: it stays
CACHE_MAX = 64         # parsed programs kept; past it the made days are dropped (made again when asked)


def made_day(name):
    """The day of a made day's name ("days.json YYYY-MM-DD"), else None."""
    m = re.match(r"^%s (\d{4}-\d{2}-\d{2})$" % re.escape(day_maker.NAME), name or "")
    return datetime.date.fromisoformat(m.group(1)) if m else None


def candidates(dirs, day, made=False):
    """The program names for `day` in the folders `dirs`, in the order they are tried: the day's own file, the
    made day (`made`: days.json is there for this day), the newest from-file on or before it, default.json."""
    names = [day.isoformat() + ".json"] + (["%s %s" % (day_maker.NAME, day.isoformat())] if made else [])
    froms = set(n for d in dirs if os.path.isdir(d) for n in os.listdir(d)
                if re.match(r"^from-\d{4}-\d{2}-\d{2}\.json$", n) and n[5:15] <= day.isoformat())
    return names + sorted(froms, reverse=True) + ["default.json"]


class Programs(object):
    """Reads the programs folder. Files are re-read when they change (mtime/size).

    THE SCHEDULE CHECK: a program is refused when it breaks a pairing rule (the
    built-in lights' modes among them), a tree's color theme, or a look's season on that day (schedule_check.py);
    every failure is a problem naming the slot, tree, look and why. A refused file plays its last good
    version, if this process read one (an edit that fails changes nothing on the trees), else the next
    file down, as for a bad file."""

    def __init__(self, root, python=None):
        self.dirs = settings.program_dirs(settings_dir(root) or root)      # the user's own first
        self.rulebook = rules.Rulebook(root)
        self.checker = schedule_check.Checker(root, python=python)
        self.maker = day_maker.DayMaker(root, folder=settings_dir(root) or os.path.join(root, "settings"),
                                        checker=self.checker, rulebook=self.rulebook)
        self.lock = threading.RLock()
        self._cache = {}
        self._good = {}           # file name -> its last version that passed the check
        self._said = set()

    def _load(self, name):
        made = made_day(name)
        if made is not None:
            return self._load_made(name, made)
        for d in self.dirs:
            path = os.path.join(d, name)
            try:
                st = os.stat(path)
                break
            except OSError:
                continue
        else:
            return None, "absent"
        self.rulebook.get()
        library.refresh()
        # new rules, or a look kept or dropped: every program is read again
        key = (st.st_mtime, st.st_size, self.rulebook.version, library.STATE["version"])
        hit = self._cache.get(name)
        if hit and hit[0] == key:
            return hit[1], hit[2]
        try:
            if st.st_size > PROGRAM_MAX_BYTES:
                raise ValueError("%d bytes; the most is %d" % (st.st_size, PROGRAM_MAX_BYTES))
            with open(path) as fh:
                prog, err = self._parse(json.load(fh), name), None
        except (ValueError, OSError) as e:
            prog, err = None, str(e)
        self._cache[name] = (key, prog, err)
        return prog, err

    def _parse(self, doc, name=day_maker.NAME):
        fails = []
        with unknown.set_aside(name) as found:
            prog = parse_program(doc, rulebook=self.rulebook, failures=fails)
        prog["unknown"] = unknown.say(found)
        prog["refused"] = fails
        return prog

    def _load_made(self, name, day):
        """The day maker's day, parsed as any program file is."""
        library.refresh()
        if not self.maker.on(day):
            return None, self.maker.problem or "absent"
        key = ("made", self.maker._key)
        hit = self._cache.get(name)
        if hit and hit[0] == key:
            return hit[1], hit[2]
        try:
            prog, err = self._parse(self.maker.program(day)), None
            plan = self.maker.plan(day)
            prog["staple_problems"] = plan["problems"]    # the staples that cannot play
            # what schedule_check.check_program and the state read of the day
            prog["staples"], prog["notes"], prog["only"] = plan["staples"], plan["notes"], plan["only"]
            prog["ending"] = (plan["end"], self.maker.settings["ending"]["look"])
        except ValueError as e:
            prog, err = None, str(e)
        if len(self._cache) > CACHE_MAX:
            self._cache = dict((k, v) for k, v in self._cache.items() if made_day(k) is None)
        self._cache[name] = (key, prog, err)
        return prog, err

    def candidates(self, day):
        return candidates(self.dirs, day, self.maker.on(day) or self.maker.problem is not None)

    def for_day(self, day):
        """(program, file name, [problems]) for `day`. A bad file is skipped with its reason;
        program None when no file is good."""
        with self.lock:                   # one thread makes a day; the others wait for it
            return self._for_day(day)

    def _for_day(self, day):
        problems = []
        for name in self.candidates(day):
            prog, err = self._load(name)
            if prog is not None:
                fails = self.failures(prog, day)
                if not fails:
                    self._good[name] = prog
                    problems += prog["unknown"] + prog.get("staple_problems", []) + self._only_unplayed(name, day)
                    self._tell(problems, day)
                    return prog, name, problems
                problems += ["%s: refused: %s" % (name, f) for f in fails]
                good = self._good.get(name)
                if good is not None and good is not prog and not self.failures(good, day, rules_too=False):
                    problems.append("%s: playing its last good version until the file checks" % name)
                    self._tell(problems, day)
                    return good, name, problems
                continue
            if err != "absent" or name == "default.json":
                problems.append("%s: %s" % (name, err))
        self._tell(problems, day)
        return None, None, problems

    def _only_unplayed(self, name, day):
        """A staples_only day that a program file plays instead."""
        p = self.maker.get()
        if made_day(name) is not None or p is None or day not in p["staples_only"]:
            return []
        return ["days.json staples_only %s: %s plays that day instead, so it is not staples only" % (day, name)]

    def failures(self, prog, day, rules_too=True):
        """Every schedule-check failure of a parsed program on `day` (pairing rules, theme, season).
        Remembered per day and settings version, so the control loop's calls are cheap."""
        self.checker.get()
        memo = prog.setdefault("checked", {})
        k = (day, self.checker.version)
        if k not in memo:
            memo[k] = self.checker.check_program(prog, day)
        return (prog.get("refused", []) if rules_too else []) + memo[k]

    def problems(self):
        """The schedule check's own problems: a setting it could not read, a look it could not measure."""
        return ([self.checker.problem] if self.checker.problem else []) + list(self.checker.notes)

    def _tell(self, problems, day):
        for p in problems:
            if (day, p) not in self._said:
                self._said.add((day, p))
                played = ": refused: " in p or "last good version" in p or unknown.WORDS in p or p.startswith(
                    ("days.json staples", "days.json ending"))
                log("program:", p, "" if played else "(skipped; using the next file down)")


def program_state(programs, now):
    """What the program says right now: ({tree: Setting}, slot key, source, problems, fallback).
    Yesterday's slots are played through first, so the night carries over midnight."""
    today = now.date()
    minute = now.hour * 60 + now.minute
    state, key, problems = {}, None, []
    src, fallback = None, {}
    for day, upto in ((today - datetime.timedelta(days=1), 24 * 60), (today, minute)):
        prog, name, probs = programs.for_day(day)
        if day == today:
            problems, src = probs, name
            fallback = prog["fallback"] if prog else {}
        if prog is None:
            continue
        for m, trees in prog["slots"]:
            if m <= upto:
                state.update(trees)
                key = "%s %02d:%02d" % (day.isoformat(), m // 60, m % 60)
    return state, key, src, problems, fallback


def can_play_staples(programs, day, tree):
    """Whether `tree` has a staple that can play on `day` (days.json staples)."""
    p = programs.maker.get()
    return p is not None and bool(programs.maker.staples(day, tree)[0])


def staples_now(programs, now, tree, since, step_since=None):
    """What `tree` shows at `now` when it was asked at `since` to play only its staples: a
    Setting, else None (no staple can play, or the day already has it on only its staples: the program
    does).

    A staple at once, then another at each of the program's slots at least days.json slots "shortest" after
    the last, never the same twice running, the least played first; the evening's ending and the off play as
    the program has them. With staples in_step every tree steps from `step_since` (the first tree's ask) and
    shows the same position of its own list, so trees asked one after another still play together. The draw
    is seeded by that time (and, not in step, the tree), so a restart changes nothing."""
    maker = programs.maker
    p = maker.get()
    able = maker.staples(since.date(), tree)[0] if p is not None else []
    if not able:
        return None
    start = step_since or since
    group = [t for t in p["staples"] if maker.staples(start.date(), t)[0]]
    steps = maker.steps(start.date(), group)
    own = "" if steps else tree
    steps = steps or [{tree: c} for c in able]
    start = start if not own else since
    rng = random.Random(int(hashlib.sha256(("staples %s %s" % (own, start.isoformat())).encode()).hexdigest()[:16], 16))
    was = program_state(programs, start - datetime.timedelta(minutes=1))[0]
    rules = [lambda c: all(t not in was or was[t].look != lk for t, (lk, _) in c.items())]
    played = {}
    k, at, ended = day_maker.pick_step(steps, None, played, rng, rules), start, None
    for n in range(min((now.date() - start.date()).days, DAYS_AHEAD_MAX) + 1):
        day = start.date() + datetime.timedelta(days=n)
        prog = programs.for_day(day)[0]
        for m, trees in (prog["slots"] if prog else ()):
            when = datetime.datetime.combine(day, datetime.time(m // 60, m % 60))
            if not start < when <= now or (own and tree not in trees):
                continue
            if when > since and tree in trees:
                st = trees[tree]
                ended = st if st.look is None or (st.look == p["ending"]["look"] and m >= p["ending"]["from"]) else None
            if when - at >= datetime.timedelta(minutes=p["shortest"]) and any(st.look for st in trees.values()):
                k, at = day_maker.pick_step(steps, k, played, rng), when
        if prog and prog.get("only", {}).get(tree, 24 * 60) <= now.hour * 60 + now.minute and day == now.date():
            return None
    return ended if ended is not None else Setting(*steps[k][tree])


def schedule_look(programs, now, tree):
    """The schedule's look for `tree` when it is turned on in a slot that says off: (Setting, slot
    minute) of today's most recent slot that gives it a look, else today's next one; else
    (Setting of the program's fallback, None); else (None, None)."""
    prog = programs.for_day(now.date())[0]
    if prog is None:
        return None, None
    minute = now.hour * 60 + now.minute
    lit = [(m, trees[tree]) for m, trees in prog["slots"]
           if tree in trees and trees[tree].look is not None]
    before = [x for x in lit if x[0] <= minute]
    after = [x for x in lit if x[0] > minute]
    if before or after:
        m, st = (before[-1] if before else after[0])
        return st, m
    name = prog["fallback"].get(tree)
    return (Setting(name, None), None) if name else (None, None)


def own_lights_for(programs, now, tree, name, never_off=False):
    """The built-in lights' mode a pick or hold of `name` on `tree` takes when the ask names none and the
    look's own clear_lights names no one mode, so that the string and the tree's built-in lights change together.
    In order:
    1. the pairing today's program (a programs/ file or the made day) gives `name` on `tree`: the
       latest slot at or before now, else the next one;
    2. else the pairing it gives `name` on any tree, the same way;
    3. else the first of clear_lights.PICK_OWN_LIGHTS the pairing rules allow for `name` (and, when
       days.json is there, that is on the tree's own_lights list);
    4. else "off" ("on" for a look marked "on": `never_off`).
    A pairing is a mode of the built-in lights or "off" ("on" and "leave them" name no mode), and it must pass the
    pairing rules like any program slot."""
    from lamplighter.engine import clear_lights
    if not has_lights(tree):
        return None
    rb, plain = programs.rulebook, only_on_and_off(tree)

    def fits(c):
        has = c in clear_lights.CLEAR_MODES and (plain or c in modes_of(tree))
        return (has or (c == "off" and not never_off)) and rb.check(name, c) is None

    prog = programs.for_day(now.date())[0]
    if prog is not None:
        minute = now.hour * 60 + now.minute
        slots = prog["slots"]
        order = [x for x in slots if x[0] <= minute][::-1] + [x for x in slots if x[0] > minute]
        for here in (True, False):
            for _, trees in order:
                for t, st in sorted(trees.items()):
                    if (t == tree) == here and st.look == name and fits(st.clear):
                        return st.clear
    days = programs.maker.get()
    allowed = days["own_lights"].get(tree) if days else None
    for m in clear_lights.PICK_OWN_LIGHTS:
        if (allowed is None or m in allowed) and fits(m):
            return m
    return "on" if never_off else "off"


def first_look(programs, day, tree):
    """The minute of `tree`'s first slot with a look in `day`'s program, else None (no look that day)."""
    prog = programs.for_day(day)[0]
    for m, trees in (prog["slots"] if prog else ()):
        if tree in trees and trees[tree].look is not None:
            return m
    return None


def day_starts_after(programs, made, tree):
    """When an off by hand or a hold made at `made` ends: the start of the next program day, the
    tree's first slot with a look (the time comes from the program, never from the code). Made before
    today's: today's. Made at or after it: the next day that has one. None when no day in
    DAYS_AHEAD_MAX has a look (it lasts until the user ends it)."""
    for n in range(DAYS_AHEAD_MAX + 1):
        day = made.date() + datetime.timedelta(days=n)
        m = first_look(programs, day, tree)
        if m is None:
            continue
        end = datetime.datetime.combine(day, datetime.time(m // 60, m % 60))
        if end > made:
            return end
    return None


def next_change(programs, now):
    """When the schedule next changes: the first slot after `now` that names a tree's look, or None in the next days."""
    for n in range(DAYS_AHEAD_MAX + 1):
        day = now.date() + datetime.timedelta(days=n)
        prog = programs.for_day(day)[0]
        for m, _ in (prog["slots"] if prog else ()):
            at = datetime.datetime.combine(day, datetime.time(m // 60, m % 60))
            if at > now:
                return at
    return None


def program_brightness(programs, now):
    """The last brightness the program set for each tree, up to now: {tree: (level, slot key)}.
    Yesterday's slots are played through first, as program_state."""
    today = now.date()
    minute = now.hour * 60 + now.minute
    out = {}
    for day, upto in ((today - datetime.timedelta(days=1), 24 * 60), (today, minute)):
        prog = programs.for_day(day)[0]
        if prog is None:
            continue
        for m, levels in prog.get("brightness", ()):
            if m <= upto:
                key = "%s %02d:%02d" % (day.isoformat(), m // 60, m % 60)
                for t, n in levels.items():
                    out[t] = (n, key)
    return out
