"""Each tree's state, and what is kept on disk so a restart keeps it: holds, offs by hand, staples only and
brightness (holds.json, offs.json, staples.json and brightness.json in the root).

A HOLD keeps a look across slots. An OFF BY HAND turns a tree off. STAPLES ONLY keeps a tree on its
staples (days.json). All three end at the start of the next program day (programs.day_starts_after): the
tree goes back to the schedule by itself. Each file keeps when its entry was made, so a restart keeps
it, and one whose end passed while the player was down ends on start. The user can end each sooner:
"program" ends a hold or staples only, and an on, a pick or a hold ends an off.

BRIGHTNESS: each tree has a level 0-100, set by the user or by a program slot; the latest wins. The
file keeps the program slot that last set it, so a restart neither loses the user's level nor
re-applies an older slot.

BEFORE (before.json) is what each string was doing when the Player took it over, until it is given back: after a
crash the string is on whatever it fell back to, and that is not what the user had on it.
"""
import collections, datetime, json, os

from lamplighter.engine import looks, settings
from lamplighter.engine.log import log
from lamplighter.engine.program import _setting, brightness_level, on_tree
from lamplighter.engine.programs import day_starts_after
from lamplighter.engine.standing import WAITING

RECENT_FRAMES = 2 * looks.FPS     # about 2 s of a tree that draws 20 a second
BRIGHTNESS_DEFAULT = 100   # a tree's level before anything has set one
BRIGHTNESS_FILE = "brightness.json"
HOLDS_FILE = "holds.json"
STAPLES_FILE = "staples.json"
OFFS_FILE = "offs.json"
BEFORE_FILE = "before.json"


class Tree(object):
    def __init__(self, name, link):
        self.name = name
        self.link = link
        self.string = looks.STRINGS[name]      # as the link and the feeds were made for it
        self.step = looks.save_step(self.string)
        self.feed = None          # what is playing (the clock's)
        self.t0 = 0
        self.look = None
        self.wave = None          # the transition bringing `look` in (waves.Wave), while it runs
        self.ask = None           # (look, type): the transition a pick asked for, until its cue is made
        self.own = None           # the built-in lights' value /state gives now (a Setting's clear)
        self.own_kept = None      # (Setting, value): what the built-in lights went back to after a base
        self.override = None      # (Setting, slot key): a person's pick or on, until the next slot
        self.off = False          # an off by hand: until the next program day
        self.off_since = None     # datetime the off was made (offs.json): its end is worked out from it
        self.hold = None          # Setting kept across slots ("hold this look"), until the next program day
        self.hold_since = None    # datetime the hold was made (holds.json): its end is worked out from it
        self.staples_since = None    # datetime "only the staples" was asked (staples.json), until the next program day
        self.staples_step = None     # datetime the trees in step started (the first tree's ask); staples.json
        self.manual = None        # slot key: a person picked in the Twinkly app; hands off until the next slot
        self.failed = None        # (look, slot key): its render failed; the saved look until the next slot
        self.warning = None       # (Setting, words): what a pick or hold breaks of the theme or season (it plays)
        self.last_look = None
        self.outdated = None      # the feed that plays a look as it was before it was changed (follow.py)
        self.desired = None
        self.why = "starting"
        self.standing = WAITING   # how it stands, in words (standing.py), and what that was worked out from
        self.stood = None
        self.recent = collections.deque(maxlen=RECENT_FRAMES)     # (tick, frame) as last drawn, for the pages
        self.sent = 0
        self.learned = None       # the link's `about` as last written down
        self.brightness = BRIGHTNESS_DEFAULT
        self.bri_slot = None      # the program slot key that last set the level (a newer one sets it again)


class StateStore(object):
    """The Player's holds, offs and brightness, loaded at start and saved on each change."""

    def _read_state(self, path, what, instead):
        """A state file's {tree: ...}. {} when there is none; one that is damaged is set aside as <name>.damaged,
        said in the log and in the state's problems, and the trees go on without it."""
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
            if not isinstance(doc, dict):
                raise ValueError("not a JSON object")
            return doc
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, RecursionError) as e:
            self.state_problems[what] = "The saved %s cannot be read (%s), so %s." % (what, e, instead)
            log("%s: %s unreadable; %s" % (what, path, instead))
            try:
                os.replace(path, path + ".damaged")
            except OSError:
                pass
            return {}

    def _write_state(self, path, what, doc):
        """Write a state file whole. An entry of a tree that is gone stays: the tree may come back. True if it did."""
        gone = self.kept_state.setdefault(what, {})
        stay = dict((n, v) for n, v in gone.items() if v is not None and n not in self.trees)
        try:
            settings.write_whole(path, dict(stay, **doc), sync=False)
            return True
        except OSError as e:
            log("%s: could not save %s: %s" % (what, path, e))
            return False

    def _keep_state(self, t):
        """Remember a tree that is going, so that it comes back as it was."""
        iso = "%Y-%m-%dT%H:%M:%S"
        self.kept_state["brightness"][t.name] = {"level": t.brightness, "slot": t.bri_slot}
        self.kept_state["holds"][t.name] = None if t.hold is None else {
            "look": t.hold.look, "clear": t.hold.clear, "since": t.hold_since.strftime(iso)}
        self.kept_state["staples"][t.name] = None if t.staples_since is None else {
            "since": t.staples_since.strftime(iso), "step": t.staples_step.strftime(iso)}
        self.kept_state["offs"][t.name] = {"since": t.off_since.strftime(iso)} if t.off else None

    # -- what each string did before --
    def _load_before(self):
        doc = self._read_state(self.before_path, "looks from before", "each string goes to its saved look when Lamplighter stops")
        self.before_kept = dict((n, v) for n, v in doc.items() if isinstance(v, dict) and isinstance(v.get("was"), dict)
                                and isinstance(v["was"].get("mode"), str))
        for t in self.trees.values():
            v = self.before_kept.get(t.name)
            if v and v.get("id") in (None, t.string.id):
                t.link.before = v["was"]

    def _save_before(self):
        """Write down what the links read, when it changed."""
        doc = dict((t.name, {"id": t.link.id, "was": t.link.before}) for t in list(self.trees.values())
                   if t.link.before)
        if doc != self.before_kept:
            try:
                settings.write_whole(self.before_path, doc, sync=False)
                self.before_kept = doc
            except OSError as e:
                log("before: could not save %s: %s" % (self.before_path, e))

    # -- holds: kept in root/holds.json with when each was made, so a restart keeps them --
    def _load_holds(self):
        doc = self.kept_state["holds"] = self._read_state(self.holds_path, "holds", "no tree is held on a look")
        for t in self.trees.values():
            self._load_hold(t, doc.get(t.name))
        if doc:
            self._save_holds()         # each entry is written again with its time, so it can end

    def _load_hold(self, t, v):
        if v is None:
            return
        rb, drafts, now, since = self.programs.rulebook, self.drafts(), self.now(), None
        if isinstance(v, dict) and "since" in v:
            v = dict(v)
            try:
                since = datetime.datetime.strptime(v.pop("since"), "%Y-%m-%dT%H:%M:%S")
            except (TypeError, ValueError):
                log("holds: %s: no good \"since\"; taken as made now" % t.name)
        try:
            t.hold = on_tree(t.name, _setting(v, "hold", rb, drafts, check=looks.has_lights(t.name)))
        except ValueError as e:
            log("holds: %s: %s; not held" % (t.name, e))
            return
        # an entry with no good time (a file edited by hand) is taken as made now
        t.hold_since = since or now.replace(microsecond=0)
        log("%s: holding %s since %s (kept across the restart)" % (t.name, t.hold.look, t.hold_since.isoformat(" ")))
        self._warn(t, t.hold)
        if t.warning:
            log("%s: %s" % (t.name, t.warning[1]))

    def _end_holds(self, now):
        """End each hold whose program day has started, as _end_offs does for an off: the tree goes
        back to the schedule on this same control pass. Also ends one whose time passed while the
        player was down."""
        ended = False
        for t in self.trees.values():
            if t.hold is None:
                continue
            end = day_starts_after(self.programs, t.hold_since, t.name)
            if end is not None and now >= end:
                t.hold, t.hold_since = None, None
                ended = True
                log("%s: hold ended, back on the schedule" % t.name)
        if ended:
            self._save_holds()

    def _save_holds(self):
        doc = dict((t.name, {"look": t.hold.look, "clear": t.hold.clear,
                             "since": t.hold_since.strftime("%Y-%m-%dT%H:%M:%S")})
                   for t in self.trees.values() if t.hold is not None)
        self._write_state(self.holds_path, "holds", doc)

    # -- "only the staples": kept in root/staples.json with when it was asked --
    def _load_staples(self):
        doc = self.kept_state["staples"] = self._read_state(self.staples_path, "staples only", "every tree is on its schedule")
        for t in self.trees.values():
            self._load_staple(t, doc.get(t.name))

    def _load_staple(self, t, v):
        if v is None:
            return
        try:
            since = datetime.datetime.strptime(v["since"], "%Y-%m-%dT%H:%M:%S")
            t.staples_step = datetime.datetime.strptime(v.get("step", v["since"]), "%Y-%m-%dT%H:%M:%S")
            t.staples_since = since
            log("%s: only its staples since %s (kept across the restart)" % (t.name, t.staples_since.isoformat(" ")))
        except (TypeError, KeyError, ValueError, AttributeError):
            log("staples: %s: no good \"since\"; on its schedule" % t.name)

    def _save_staples(self):
        doc = dict((t.name, {"since": t.staples_since.strftime("%Y-%m-%dT%H:%M:%S"),
                             "step": t.staples_step.strftime("%Y-%m-%dT%H:%M:%S")})
                   for t in self.trees.values() if t.staples_since is not None)
        self._write_state(self.staples_path, "staples", doc)

    def _end_staples(self, now):
        """End each "only the staples" whose next program day has started, as _end_holds does."""
        ended = False
        for t in self.trees.values():
            if t.staples_since is None:
                continue
            end = day_starts_after(self.programs, t.staples_since, t.name)
            if end is not None and now >= end:
                t.staples_since, ended = None, True
                log("%s: only its staples ended, back on the schedule" % t.name)
        if ended:
            self._save_staples()

    # -- an off by hand: kept in root/offs.json with when it was made, so a restart keeps it --
    def _load_offs(self):
        doc = self.kept_state["offs"] = self._read_state(self.offs_path, "offs", "no tree is kept off")
        for t in self.trees.values():
            self._load_off(t, doc.get(t.name))
        if doc:
            self._save_offs()          # each entry is written again with its time, so it can end

    def _load_off(self, t, v):
        if v is None or v is False:
            return
        since = None
        if isinstance(v, dict):
            try:
                since = datetime.datetime.strptime(v.get("since"), "%Y-%m-%dT%H:%M:%S")
            except (TypeError, ValueError):
                log("offs: %s: %r has no good \"since\"; taken as made now" % (t.name, v))
        # an entry with no good time (a file edited by hand) is taken as made now
        t.off, t.off_since = True, since or self.now().replace(microsecond=0)
        self.offs_kept[t.name] = v
        log("%s: off since %s (kept across the restart)" % (t.name, t.off_since.isoformat(" ")))

    def _offs(self):
        return dict((t.name, {"since": t.off_since.strftime("%Y-%m-%dT%H:%M:%S")})
                    for t in self.trees.values() if t.off)

    def _end_offs(self, now):
        """End each off by hand whose program day has started. Nothing is sent to the string here:
        the tree's want goes back to the program on this same control pass. Also ends one whose time
        passed while the player was down."""
        ended = False
        for t in self.trees.values():
            if not t.off:
                continue
            end = day_starts_after(self.programs, t.off_since, t.name)
            if end is not None and now >= end:
                t.off, t.off_since = False, None
                ended = True
                log("%s: off by hand ended, back on the schedule" % t.name)
        if ended:
            self._save_offs()

    def _save_offs(self):
        """Write the offs when they differ from the file. An off ends at the next program day
        (_end_offs), or sooner on an on, a pick or a hold."""
        doc = self._offs()
        if doc == self.offs_kept:
            return
        if self._write_state(self.offs_path, "offs", doc):
            self.offs_kept = doc

    # -- brightness: kept in root/brightness.json so a restart keeps it --
    def _load_brightness(self):
        doc = self.kept_state["brightness"] = self._read_state(self.bri_path, "brightness",
                                                               "every tree is at %d" % BRIGHTNESS_DEFAULT)
        for t in self.trees.values():
            self._load_level(t, doc.get(t.name))

    def _load_level(self, t, v):
        if isinstance(v, dict):
            try:
                t.brightness = brightness_level(v.get("level"), t.name)
                t.bri_slot = v.get("slot") if isinstance(v.get("slot"), str) else None
            except ValueError as e:
                log("brightness:", e)
        t.link.set_brightness(t.brightness)

    def _save_brightness(self):
        doc = dict((t.name, {"level": t.brightness, "slot": t.bri_slot}) for t in self.trees.values())
        self._write_state(self.bri_path, "brightness", doc)

    def set_brightness(self, tree, level):
        """The user sets a tree's level (tree "all": every tree). Wins until a program slot sets one."""
        level = brightness_level(level, "level", strict=False)
        with self.lock:
            tree = tree if tree == "all" else looks.named(tree) or tree
            if tree == "all":
                names = list(self.trees)
            elif tree in self.trees:
                names = [tree]
            else:
                raise KeyError("no tree called %r (have: all, %s)" % (tree, ", ".join(map(looks.called, self.trees))))
            for n in names:
                t = self.trees[n]
                t.brightness = level
                t.link.set_brightness(level)
            self._save_brightness()
            st = self.state()["trees"]
        return st if tree == "all" else st[tree]
