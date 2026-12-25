"""What the user asks of a tree (on, off, pick, hold, staples, program), the drafts, and the state.

DRAFTS: the draft entries of settings/looks.json are re-read on every pick or hold, so a new look plays
the minute it is written. A draft is playable by pick and hold, never in a program. A draft named like
a kept look, or with too long a name, is listed in the state's problems, and a pick or hold of that name
answers with why (it never quietly plays the kept look). A pick or hold that breaks a tree's theme or a
look's season still plays, with a warning: a person may try ideas the schedule would not.
"""
import datetime, re, time

from lamplighter.engine import library
from lamplighter.engine import looks
from lamplighter.engine import settings
from lamplighter.engine import transitions
from lamplighter.engine.day_maker import NO_STAPLES
from lamplighter.engine.log import log
from lamplighter.engine.program import _setting, clear_for, clear_want, find_look, on_tree
from lamplighter.engine.programs import can_play_staples, own_lights_for, program_brightness, program_state, schedule_look


class Actions(object):
    """The Player's answers to what is asked of it, and its state."""

    def drafts(self):
        """The drafts, read fresh: the draft entries of settings/looks.json (re-read when it changed),
        or root/drafts.json when the root has no settings folder. A bad entry is logged once, skipped,
        listed in the state's problems, and a pick or hold of its name answers with why (draft_why)."""
        if self.settings:
            library.refresh(self.settings)
            if library.number_new(self.settings):
                library.load(self.settings)     # a draft written by hand got its number
            out, errors, why = library.drafts_of()
        else:
            out, errors = looks.load_drafts(self.drafts_path)
            why = {}
            for e in errors:
                m = re.match(r"^draft (.+?): (.*)$", e)
                if m:
                    why.setdefault(m.group(1), m.group(2))
        self.draft_why, self.draft_problems = why, errors
        for e in errors:
            if e not in self._draft_errors:
                self._draft_errors.add(e)
                log("drafts:", e)
        return out

    # -- what a person asks --
    def act(self, tree, action, look=None, clear=None, transition=None):
        """on | off | pick (look) | hold [look] | staples | program; tree "all" takes staples and program.
        staples: only the tree's staples (days.json) for the rest of the day. clear (pick, hold): the
        tree's built-in lights with the look ("on", "off" or a mode of the built-in lights), checked by the
        pairing rules like a program slot; without it the look's own clear_lights when that names one
        mode or off, else the mode the schedule pairs the look with (own_lights_for). transition
        (pick): 1, 2 or 3, the transition it comes in with, whatever the settings say. Returns the
        tree's state."""
        if tree == "all" and action in ("staples", "program"):
            return self._act_all(action)
        tree = looks.named(tree) or tree          # the user's name for it means it too
        t, lights = self.trees.get(tree), looks.has_lights(tree)
        if t is not None and action == "staples" and not can_play_staples(self.programs, self.now().date(), tree):
            raise ValueError(NO_STAPLES % looks.called(tree))      # its looks are measured here, outside the lock
        look = library.name_of(look)      # a look's number means its name
        if t is not None and action in ("pick", "hold"):   # measured here, outside the lock: never on the clock
            name = look or t.look or t.last_look
            ck = self.programs.checker
            if isinstance(name, str) and ck.get() and tree in ck.themes:
                ck.makeups(tree, [name])
        if t is not None:                 # made here too when they are not yet, for the same reason
            for n in (0, 1):
                self.programs.for_day(self.now().date() + datetime.timedelta(days=n))
        with self.lock:
            if t is None:
                raise KeyError("no tree called %r (have: %s)" % (tree, ", ".join(map(looks.called, self.trees))))
            slot = self.slot             # none before the control loop's first pass, which would let go of the pick
            if slot is None:
                slot = program_state(self.programs, self.now())[1]
            held, stapled = (t.hold, t.hold_since), t.staples_since
            now = self.now().replace(microsecond=0)
            rb, drafts = self.programs.rulebook, self.drafts()
            look = library.name_of(look)  # again: drafts() may have just read a new look's number
            if clear is not None and action not in ("pick", "hold"):
                raise ValueError("clear goes with pick or hold, not %s" % action)
            if transition is not None and action != "pick":
                raise ValueError("transition goes with pick, not %s" % action)
            if look is not None and look in self.draft_why:   # never the kept look of that name
                raise ValueError("the draft %r is refused: %s" % (look, self.draft_why[look]))
            if look is not None:
                look = _setting(look, "look", rb, drafts, check=lights).look
            if action == "pick":
                if look is None:
                    raise ValueError("pick needs a look")
                st = on_tree(tree, _setting({"look": look, "clear": self._own_clear(tree, look, clear, rb, drafts, now)},
                                            "pick", rb, drafts, check=lights))
                if transition is not None:
                    kind = self._ask_transition(t, look, transition)
                    self._drop_cues([t.name])       # the same look already on its way comes in this way
                    t.ask = (look, kind)
                if t.hold is not None:
                    t.hold, t.hold_since, t.override = st, now, None   # the held look changes; the latest ask counts
                else:
                    t.override = (st, slot)
                t.manual = t.failed = None
                t.off = False
                self._warn(t, st)
            elif action == "hold":
                name = look or t.look or t.last_look
                if name is None:
                    raise ValueError("nothing is playing to hold; name a look")
                own = self._own_clear(tree, name, clear, rb, drafts, now)
                t.hold = on_tree(tree, _setting({"look": name, "clear": own}, "hold", rb, drafts, check=lights))
                t.override = t.manual = None
                t.hold_since = now        # until the next program day starts
                t.staples_since = None
                t.off = False
                self._warn(t, t.hold)
            elif action == "program":       # follow the program; an off by hand stays until it ends
                t.hold = t.hold_since = t.override = t.manual = t.failed = t.staples_since = None
            elif action == "staples":       # only its staples, from now until the next program day starts
                t.hold = t.hold_since = t.override = t.manual = t.failed = None
                # in step with a tree already asked (days.json staples in_step), else from now
                t.staples_step = min([u.staples_step for u in self.trees.values()
                                      if u is not t and u.staples_since is not None] or [now])
                t.staples_since, t.off = now, False
                t.link.taken = False
            elif action == "off":
                t.off = True                # until the next program day: the latest off's time counts
                t.off_since = self.now().replace(microsecond=0)
                t.override = t.manual = t.failed = None
                t.link.taken = False
            elif action == "on":
                self._turn_on(t, rb, drafts)
            else:
                raise ValueError("unknown action %r (on, off, pick, hold, staples, program)" % action)
            if (t.hold, t.hold_since) != held:
                self._save_holds()
            if t.staples_since != stapled:
                self._save_staples()
            self._save_offs()
        self.control()
        return self.state()["trees"][tree]

    def _act_all(self, action):
        """`action` on every tree; "staples" leaves a tree with none on its normal rotation (the state's
        notes say so). Returns every tree's state."""
        day = self.now().date()
        names = [n for n in list(self.trees) if action != "staples" or can_play_staples(self.programs, day, n)]
        if not names:
            raise ValueError("no tree has staples that can play (days.json staples)")
        for n in names:
            self.act(n, action)
        return self.state()["trees"]

    def _notes(self):
        """What the state says of staples only: the day's (days.json staples_only) and the asks'."""
        if not self.trees:
            return []
        day = self.now().date()
        prog, name, _ = self.programs.for_day(day)
        out = list(prog.get("notes", [])) if prog else []
        if any(t.staples_since is not None for t in self.trees.values()):
            for t in self.trees.values():
                if t.staples_since is not None:
                    out.append("%s plays only its staples since %s, until its next day starts or \"program\""
                               % (looks.called(t.name), t.staples_since.strftime("%H:%M")))
                elif not can_play_staples(self.programs, day, t.name) and NO_STAPLES % looks.called(t.name) not in out:
                    out.append(NO_STAPLES % looks.called(t.name))
        return out

    def _own_clear(self, tree, name, clear, rb, drafts, now):
        """The clear for a pick or hold of `name`: the ask's when it gave one; None (the look's own
        clear_lights, _setting) when that names one mode or off, or an off_only rule decides; else
        what the schedule pairs the look with on this tree (own_lights_for)."""
        if clear is not None or not looks.has_lights(tree):
            return clear
        try:
            own = find_look(name, drafts).clear_lights
        except (KeyError, TypeError):
            return None                    # _setting says why
        if own not in ("either", "on") or rb.off_only(name):
            return None
        return own_lights_for(self.programs, now, tree, name, never_off=(own == "on"))

    def _warn(self, t, st):
        """A pick or hold that breaks the tree's theme or a look's season still plays; what it breaks is
        kept with it for its answer and the state."""
        whys = self.programs.checker.check_slot(t.name, st.look, self.now().date())
        t.warning = (st, "%s on %s: %s (plays anyway: a pick or hold may try ideas)" % (
            st.look, looks.called(t.name), "; ".join(whys))) if whys else None

    def _turn_on(self, t, rb, drafts):
        """On: a tree that starts from off picks up the schedule unless a person asked for something
        else (a hold). A hold and "only the staples" outlast the off; a pick, a change in the Twinkly
        app and a failed render do not. When the slot says off, the tree plays the schedule's look for
        today (schedule_look), with that slot's built-in lights and brightness, until the next slot.
        Never the last look streamed."""
        t.off = False
        t.override = t.manual = t.failed = None
        t.link.taken = False
        if t.hold is not None:
            return
        now = self.now()
        prog, slot = program_state(self.programs, now)[:2]   # this moment's slot, not the last control tick's
        prog = self._with_staples(prog, now)
        st = prog.get(t.name)
        if st is not None and st.look is not None:
            return                          # the slot has a look: the program plays it
        st, m = schedule_look(self.programs, now, t.name)
        if st is None:
            kept = [lk.name for lk in looks.approved()]      # nothing scheduled: a plain look, or any there is
            if not kept:
                return
            st = on_tree(t.name, _setting("Classic 4" if "Classic 4" in kept else kept[0], "on", rb, drafts))
        t.override = (st, slot)
        if m is None:
            return
        at_m = datetime.datetime.combine(now.date(), datetime.time(m // 60, m % 60))
        level = program_brightness(self.programs, at_m).get(t.name, (None, None))[0]
        if level is not None and level != t.brightness:
            t.brightness = level            # until the next program slot that sets one
            t.bri_slot = program_brightness(self.programs, now).get(t.name, (None, t.bri_slot))[1]
            t.link.set_brightness(level)
            self._save_brightness()

    def all_problems(self):
        """What is wrong with the settings and the schedule, but for what is one tree's own. Waits for nothing."""
        return (self.problems + ([self.programs.rulebook.problem] if self.programs.rulebook.problem else [])
                + list(self.state_problems.values()) + settings.damaged(self.settings)
                + (["settings: " + p for p in library.PROBLEMS] if self.settings else [])
                + (["settings: " + looks.trees.PROBLEM] if looks.trees.PROBLEM else [])
                + ["drafts: " + e for e in self.draft_problems]
                + (["settings: " + self.transitions.problem] if self.transitions.problem else [])
                + self.programs.problems() + list(self.others_problems))

    def state(self):
        notes = [] if self.making else self._notes()      # outside the lock, and never waiting for a day to be made
        with self.lock:
            drafts = self.drafts()
            trees = {}
            for t in self.trees.values():
                d = t.desired
                if d is None:
                    look, clear, on = None, None, True
                elif d == "saved":
                    look, clear, on = t.link.fallback, None, True
                else:
                    look, clear, on = (t.look or d.look), self._own_now(t), d.look is not None
                clear, mode = clear_for(t.name, clear)
                trees[t.name] = {
                    "on": on, "look": look, "wanted": None if d in (None, "saved") else d.look,
                    "clear": clear, "clear_mode": mode, "clear_entity": t.string.clear_entity, "label": looks.label(t.string), "why": t.why,
                    "follow": t.hold is None and t.staples_since is None,
                    "string": t.link.state, "mode": t.link.mode, "streaming": t.feed is not None,
                    "transition": transitions.TYPES[t.wave.cfg.type] if t.wave is not None else None,
                    "underruns": t.feed.underruns if t.feed else 0, "frames_sent": t.sent,
                    "relogins": t.link.relogins, "problem": t.link.trouble(), "string_notes": t.link.notes(),
                    "brightness": t.brightness, "brightness_set": t.link.brightness_set,
                    "brightness_error": t.link.brightness_error,
                    "warning": (t.warning[1] if t.warning and d is not None and d != "saved"
                                and t.why in ("picked", "hold") and t.warning[0] == d else None),
                }
            parts = ["%s: %s (%s)" % (looks.called(n), (v["look"] or "off") if v["on"] else "off", v["why"]) for n, v in trees.items()]
            # one flat value per tree, for a program that follows its built-in lights
            want = dict(("%s_clear" % n, clear_want(v["clear"], v["clear_mode"])) for n, v in trees.items())
            return {"summary": " · ".join(parts)[:250], "trees": trees, "clear": want, "slot": self.slot, "program": self.source,
                    "problems": self.all_problems() + ["%s: %s" % (v["label"], v["problem"]) for v in trees.values() if v["problem"]]
                    + [v["warning"] for v in trees.values() if v["warning"]],
                    "notes": notes,
                    "looks": [lk.name for lk in looks.approved()],
                    # every look's number by name, so a look can be asked for by number
                    "look_numbers": dict(library.NUMBERS),
                    "drafts": [lk.name for lk in drafts],
                    "clock_age": round(time.monotonic() - self.tick_at, 3), "late_ticks": self.late}
