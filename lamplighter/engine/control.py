"""The control loop: what each tree should show, about four times a second.

WHO WINS
- What a person asks for (a pick, on or off, or a change in the Twinkly app) wins until the next
  program slot; an off lasts until the next program day starts.
- "Hold" keeps a look until the next program day starts, or until the program is followed again.
- "Staples" puts only the tree's staples in its program for the rest of the day; a pick still wins
  until the next slot. "program", a hold or the next program day ends it.
- When the player stops or a tree is removed, its string goes back to what it did before; one that is off stays off.

A STOP IS THE END. stop() waits a moment for the control pass that is under way, and one that takes longer finds the stop
at its next step: whatever starts something (a link, a renderer, giving back a string) does so with the lock held, and looks
first whether the player was stopped, which stop() says before it takes the lock. After stop() no link makes a call.
"""
import collections, datetime, threading, time

from lamplighter.engine import edits, library, looks
from lamplighter.engine.feeds import Cue
from lamplighter.engine.log import log
from lamplighter.engine.program import OFF, Setting
from lamplighter.engine.store import Tree
from lamplighter.engine.programs import day_starts_after, program_brightness, program_state, staples_now


MAKING_S = 0.7         # s: a control pass that takes longer is making a day
CALL_S = 0.25          # s: a stop that gives nothing back waits this long, all together, for calls to the strings to end


class Control(object):
    """The Player's control loop, start and stop."""

    # -- what each tree should show --
    def _want(self, tree, prog, slot):
        """(Setting or None for hands off, why)."""
        if tree.off:
            return Setting(None, OFF), "turned off"
        if tree.manual is not None and tree.manual == slot:
            return None, "manual"
        if tree.failed is not None and tree.failed[1] == slot:
            return "saved", "render failed"
        if tree.override is not None and tree.override[1] == slot:
            return tree.override[0], "picked"
        if tree.hold is not None:
            return tree.hold, "hold"
        st = prog.get(tree.name)
        why = "staples" if tree.staples_since is not None else "program"
        return (st, why) if st is not None else (Setting(None, OFF), why)

    def _wanted(self):
        """({name: TreeString} of the trees to play, whether the user has none yet). The starter's examples have made-up
        addresses, so nothing is played on them, unless this Player was told where to find them (hosts). Both come from one
        reading: a first tree may be added at any moment."""
        read = looks.last_read()
        none_yet = read.examples and bool(self.settings) and not self.hosts_given
        return collections.OrderedDict() if none_yet else collections.OrderedDict(read.strings), none_yet

    @property
    def making(self):
        """The day is being made: nothing has been worked out for these trees yet, or it takes a while just now."""
        began = self.began
        return self.started and bool(self.trees) and (
            self.ready_for != list(self.trees) or (began is not None and time.monotonic() - began > MAKING_S))

    def _sync_trees(self):
        """Follow trees.json while running: start a tree that was added, let go of one that was removed (its string
        goes back to what it did before), and connect again to one whose string changed. The others play on."""
        if self._stop.is_set():           # the settings are the whole process's: not read again for one that is over
            return
        if self.settings:
            library.refresh(self.settings)
            self._follow_looks()
        want, self.no_trees = self._wanted()
        if list(want.items()) == [(n, t.string) for n, t in list(self.trees.items())]:
            return
        let_go = []
        with self.lock:
            if self._stop.is_set():
                return
            for name in [n for n in self.trees if n not in want]:
                t = self.trees[name]
                self._keep_state(t)
                self._stop_feed(t)
                del self.trees[name]
                let_go.append((t, True))
                log("%s: no longer one of the trees" % name)
            for name, s in want.items():
                t = self.trees.get(name)
                if t is not None and t.string != s:
                    was, t.string, t.step = t.string, s, looks.save_step(s)
                    if s.id != was.id and s.id:
                        t.link.id = s.id
                    if s.host != was.host and s.host != t.link.host:
                        let_go.append((Tree(was, t.link), False))
                        t.link = self._tree(s).link
                        t.link.set_brightness(t.brightness)
                        if self.started:
                            t.link.start()
                    if any(getattr(s, k) != getattr(was, k) for k in ("leds", "layout", "fps")):
                        self._stop_feed(t)             # drawn for the string as it was
                elif t is None:
                    t = self.trees[name] = self._tree(s)
                    self._load_level(t, self.kept_state["brightness"].get(name))
                    self._load_hold(t, self.kept_state["holds"].get(name))
                    self._load_staple(t, self.kept_state["staples"].get(name))
                    self._load_off(t, self.kept_state["offs"].get(name))
                    if self.started:
                        t.link.start()
                    log("%s: a new tree, at %s" % (name, s.host))
            for name in want:
                self.trees.move_to_end(name)
            for k in [k for k in self.warm if k[0] not in want]:
                self.warm.pop(k).close()
            self.leaving = [(t, th) for t, th in self.leaving if th.is_alive()]
            for t, saved in let_go:
                t.link.stop()
                if saved and self.started and not self._is_off(t):
                    self.leaving.append((t, self._giving_back(t, 2.0)))

    def _learn(self):
        """Write down what the strings say of themselves: bulbs, frame rate and map into the user's trees (a remapped or
        changed string is then drawn anew), an address one has moved to, and what each did before."""
        for t in list(self.trees.values()):
            a, moved = t.link.about, t.link.moved
            if a is t.learned and moved is None:
                continue
            try:
                if self.settings and edits.note_string(self.settings, t.name, a if a is not t.learned else None, moved, t.string.host):
                    log("%s: %s" % (t.name, "its string is now at %s" % moved if moved else "written down what its string says"))
            except (OSError, ValueError) as e:
                log("%s: could not write down what its string says: %s" % (t.name, e))
            t.learned = a
            if moved is not None:
                self.hosts.pop(t.name, None)
                if t.link.moved == moved:
                    t.link.moved = None
        self._save_before()

    def _with_staples(self, prog, at):
        """The program's {tree: Setting} at `at`, with each tree asked to play only its staples on them."""
        for t in self.trees.values():
            since = t.staples_since
            if since is None or since > at:
                continue
            end = day_starts_after(self.programs, since, t.name)
            if end is not None and at >= end:
                continue
            st = staples_now(self.programs, at, t.name, since, t.staples_step)
            if st is not None:
                prog = dict(prog, **{t.name: st})
        return prog

    def control(self):
        """Work out what each tree should show and start feeds for it. Called about 4 times a second. Nothing once stopped."""
        began = self.began = time.monotonic()
        try:
            self._control()
            self.ready_for = list(self.trees)
        finally:
            if self.began == began:
                self.began = None

    def _control(self):
        if self._stop.is_set():
            return
        now = self.now()
        while self.news:
            log(self.news.popleft())
        self._learn()
        self._sync_trees()
        if self._stop.is_set():
            return
        self.transitions.refresh()
        if not self.trees:                # no day is made for nobody
            self.slot, self.source, self.problems = None, None, []
            return
        prog, slot, src, problems, fallback = program_state(self.programs, now)
        self.programs.for_day(now.date() + datetime.timedelta(days=1))      # made here, not where the lock below is held
        ahead, ahead_slot, _, _, _ = program_state(self.programs, now + datetime.timedelta(seconds=self.lead))
        if list(self._wanted()[0]) != list(self.trees):      # trees.json changed since _sync_trees above: a tree just removed is
            return                        # not in this program, which would turn it off. The next pass lets it go first
        with self.lock:
            if self._stop.is_set():
                return
            prog = self._with_staples(prog, now)
            ahead = self._with_staples(ahead, now + datetime.timedelta(seconds=self.lead))
            self.slot, self.source, self.problems = slot, src, problems
            if src is None:
                problems = problems + ["no good program file: the strings show their saved looks"]
                self.problems = problems
            if src is not None:
                self._end_offs(now)
                self._end_holds(now)
                self._end_staples(now)
            switching = collections.defaultdict(dict)
            for t in self.trees.values():
                t.link.fallback = fallback.get(t.name)
                if t.link.taken and t.manual != slot:
                    t.manual = slot
                    t.link.taken = False
                if src is not None:
                    want, why = self._want(t, prog, slot)
                elif t.off:
                    want, why = Setting(None, OFF), "turned off"     # no good program: an off stays off
                else:
                    want, why = "saved", "no program"
                t.desired, t.why = want, why
                if want is None:
                    t.link.want(None)
                    self._stop_feed(t)
                elif want == "saved":
                    t.link.want("movie")
                    self._stop_feed(t)
                elif want.look is None:
                    t.link.want("off")
                    self._stop_feed(t)
                else:
                    t.link.want("rt")
                    if t.look == want.look and not self._outdated(t):
                        self._drop_cues([t.name])     # a switch asked for and then taken back
                    elif not self._cued(t.name, want.look):
                        started = [f for d in switching.values() for f in d.values()]
                        try:
                            switching[want.look][t.name] = self._take_warm(t.name, want.look, started)
                        except RuntimeError as e:       # tried again on the next pass
                            log("%s: %s waits: %s" % (t.name, want.look, e))
            # the level after the want: a slot that turns a tree off and sets a level leaves the level
            # for its next on, never sent to it going off
            bri = program_brightness(self.programs, now) if src is not None else {}
            changed = False
            for t in self.trees.values():
                level, key = bri.get(t.name, (None, None))
                if key is not None and key != t.bri_slot:
                    t.brightness, t.bri_slot, changed = level, key, True
                    t.link.set_brightness(level)
            if changed:
                self._save_brightness()
            for feeds in switching.values():
                self._drop_cues(feeds)
            made = [Cue(look, feeds) for look, feeds in switching.items() if feeds]
            self.cues += made
            for c in made:
                self._cue_waves(c, group=made[0])
            for c in list(self.cues):
                if c.failed():
                    log("cue %s failed; %s show their saved looks until the next slot" % (c.look, ", ".join(c.feeds)))
                    for name in c.feeds:
                        self.trees[name].failed = (c.look, slot)
                    c.close()
                    self.cues.remove(c)
            for t in self.trees.values():
                self._own_now(t)
            self._prefetch(ahead, ahead_slot, slot, now + datetime.timedelta(seconds=self.lead))
        self._stand_all(now)

    def run_control(self):
        while not self._stop.is_set():
            self.poke.clear()
            with self.passed:
                self.begun += 1
            try:
                self.control()
            except Exception as e:  # noqa: BLE001 - control errors are logged, the clock keeps going
                log("control:", type(e).__name__, e)
            with self.passed:
                self.passes = self.begun
                self.passed.notify_all()
            self.poke.wait(0.25)

    def start(self, wait=True):
        """Start the threads. With `wait` the trees' first looks are chosen when this returns; without, soon after:
        making the first day can take a while."""
        self.started = True
        for t in self.trees.values():
            t.link.start()
        if wait:
            self.control()
        for fn, name in ((self.run_clock, "clock"), (self.run_control, "control")):
            self.threads.append(threading.Thread(target=fn, name=name, daemon=True))
            self.threads[-1].start()
        return self

    def _is_off(self, t):
        """The tree is off: a person's off, or the program's (its last control said off)."""
        return t.off or (isinstance(t.desired, Setting) and t.desired.look is None)

    def stop(self, saved=True, wait=2.0):
        """Stop streaming; with saved, put each string that is on back on what it did before. A tree
        that is off (a person's off or the program's) is left off: no call to its string.

        When this returns nothing of the player goes on. It takes 5 * `wait` at the most when strings are given back; else no
        longer than `wait` for a control pass that is making a day, and CALL_S for strings that do not answer."""
        began = time.monotonic()
        self._stop.set()
        self.poke.set()
        with self.lock:                  # from here on no control pass starts anything
            for c in self.cues:
                c.close()
            self.cues = []
            for f in self.warm.values():
                f.close()
            self.warm = {}
            for t in self.trees.values():
                if t.feed:
                    t.feed.close()
                    t.feed = None
                if t.wave:
                    t.wave.close()
                    t.wave = None
            trees, going = list(self.trees.values()), list(self.leaving)
            for t in trees:
                t.link.stop()
            if saved:                    # all at once: one that does not answer holds up none of the others
                for t in trees:
                    if self._is_off(t):
                        log("%s string: off; left off" % t.name)       # what it did before stays written down, for another time
                    else:
                        going.append((t, self._giving_back(t, wait)))
        self._wait_for(self.threads, began + wait)
        self.sock.close()
        self._save_before()
        if saved:
            self._wait_for([th for _, th in going], began + 5 * wait)
            self._save_before()
        else:
            self._wait_for([t.link.thread for t in trees], time.monotonic() + CALL_S)
        for t in trees + [t for t, _ in going]:
            t.link.end()

    @staticmethod
    def _wait_for(threads, until):
        """Wait for those of `threads` that run to end, until that time at the most."""
        for th in threads:
            if th.ident is not None and th is not threading.current_thread():
                th.join(max(0.0, until - time.monotonic()))

    def _giving_back(self, t, wait):
        """Give the string of `t` back on a thread of its own, which is returned: a string may take a while to answer."""
        th = threading.Thread(target=self._give_back, args=(t, wait), daemon=True)
        th.start()
        return th

    @staticmethod
    def _give_back(t, wait):
        try:
            log("%s string: %s" % (t.name, t.link.give_back(wait)))
        except Exception as e:  # noqa: BLE001
            log("%s string: could not give it back: %s" % (t.name, e))
