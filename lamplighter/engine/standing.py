"""How each tree stands, in words for a person: on the schedule, picked, held, off, and until when.

The control loop works it out on each pass (Standing.stand), so that a page asking every two seconds, or twenty of
them, reads what is there and waits for nothing.

    schedule   what the day's schedule says, off included
    picked     a person's pick, until the schedule's next change
    held       a person's look, until the next day's schedule starts
    staples    only the tree's own few looks, until the next day's schedule starts
    off        turned off by a person, until the next day's schedule starts
    app        somebody chose something in the Twinkly app; left alone until the schedule's next change
    waiting    nothing to play yet: its first look is being made ready, or could not be drawn
"""
import collections

from lamplighter.engine.programs import can_play_staples, day_starts_after, next_change

Stand = collections.namedtuple("Stand", "state until said")
WAITING = Stand("waiting", None, "Getting ready")


def at_words(end, now):
    """A time as people say it, seen from `now`: "7:30 pm", "tomorrow at 8:00 am", "Friday at 8:00 am"."""
    t = "%d:%02d %s" % (end.hour % 12 or 12, end.minute, "am" if end.hour < 12 else "pm")
    days = (end.date() - now.date()).days
    return t if days <= 0 else "tomorrow at %s" % t if days == 1 else "%s at %s" % (
        end.strftime("%A") if days < 7 else "%s %d" % (end.strftime("%B"), end.day), t)


def stand(programs, t, now, on):
    """The Stand of tree `t` (store.Tree) at `now`; `on`: whether it has a look."""
    def until(said, end):
        words = at_words(end, now) if end is not None else None
        return words, "%s, until %s" % (said, words) if words else said
    if t.why == "turned off":
        return Stand("off", *until("Off", day_starts_after(programs, t.off_since, t.name)))
    if t.why == "manual":
        return Stand("app", *until("Chosen in the Twinkly app", next_change(programs, now)))
    if t.why == "render failed":
        return Stand("waiting", None, "On its own look: this one could not be drawn")
    if t.why == "no program":
        return Stand("waiting", None, "On its own look: there is no schedule")
    if t.why == "picked":
        return Stand("picked", *until("Picked", next_change(programs, now)))
    if t.why == "hold":
        return Stand("held", *until("Held", day_starts_after(programs, t.hold_since, t.name)))
    if t.why == "staples":
        return Stand("staples", *until("Only its favorites", day_starts_after(programs, t.staples_since, t.name)))
    if t.why == "program":
        return Stand("schedule", None, "On the schedule" if on else "Off, on the schedule")
    return WAITING


class Standing(object):
    """The Player's part: keeps each tree's `standing` up to date."""
    staple_trees, _staples_key = frozenset(), None      # the trees that have a favorite which can play today

    def _stand_all(self, now):
        minute = now.replace(second=0, microsecond=0)
        for t in list(self.trees.values()):
            d = t.desired
            on = d is None or d == "saved" or d.look is not None
            key = (t.why, on, minute, t.off_since, t.hold_since, t.staples_since, self.slot)
            if key != t.stood:
                t.standing, t.stood = stand(self.programs, t, now, on), key
        key = (now.date(), self.programs.maker._key, list(self.trees))
        if key != self._staples_key:
            self.staple_trees = set(n for n in key[2] if can_play_staples(self.programs, key[0], n))
            self._staples_key = key

    def notice(self, wait=0.5):
        """Something was changed on disk: have the control loop look at once, and wait a moment for it, so that who
        changed it sees it."""
        if not self.started:
            return
        with self.passed:
            until = self.begun + 1                  # one that begins now: one going on may have read the files already
            self.poke.set()
            self.passed.wait_for(lambda: self.passes >= until or self._stop.is_set(), timeout=wait)
