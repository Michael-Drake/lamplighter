"""Playing a transition on a tree: when a tree changes from one show to another, the change sweeps down
it (transitions.py draws it) instead of cutting over in one tick.

A WAVE holds what the tree was showing (Playing: the old feed, and any wave still running on it) for its
length only, and closes it when it ends. Both shows keep playing under it. A change that comes mid-wave
starts a new wave over the running one, two deep at most: under that, and for every wave when a new
look needs one of the render processes (clock.feeds_max), the old side goes still on its last frame and its
processes are closed.

THE BUILT-IN LIGHTS follow the new show when it reaches the middle of the tree. Such lights
are slow to switch, so type 3 shows its base_own_lights only when the base is at the middle for
OWN_DWELL_S (transitions.py) or more; a quicker one switches once, to the new show's.
"""
import time

from lamplighter.engine import transitions
from lamplighter.engine.log import log
from lamplighter.engine.program import Setting

GROUP_WAIT_S = 10.0        # the most a ready tree waits for the others that change with it


class Still(object):
    """A source that has stopped: one frame, no processes."""
    wave = None

    def __init__(self, frame):
        self.last = frame

    def frame(self, k):
        return self.last

    def feeds(self):
        return 0

    def close(self):
        pass


class Playing(object):
    """What a tree shows: a feed from its t0, under the wave (if any) that is bringing it in."""

    def __init__(self, feed, t0, wave=None):
        self.feed, self.t0, self.wave, self.last = feed, t0, wave, None

    def frame(self, k):
        fr = self.feed.frame(k - self.t0)
        w = self.wave
        if w is not None:
            fr = w.draw(k, fr)
        if fr is not None:
            self.last = fr
        return self.last

    def feeds(self):
        return 1 + (self.wave.feeds() if self.wave is not None else 0)

    def close(self):
        self.feed.close()
        if self.wave is not None:
            self.wave.close()


class Wave(object):
    """One transition running on one tree since tick k0. own_before: the built-in lights it started from."""

    def __init__(self, cfg, tree, old, k0, base=None, own_before=None):
        self.cfg, self.tree, self.old, self.k0, self.own_before = cfg, tree, old, k0, own_before
        self.base = Playing(base, k0) if base is not None else None
        self.length = transitions.ticks(cfg)
        # what they were before any base: a wave that comes while a base has them does not keep the base's
        under = old.wave
        self.back = (under.back if under is not None and under.based and own_before == under.cfg.base_own_lights
                     else own_before)
        self.base_at, self.new_at = transitions.own_steps(cfg)
        inner = old.wave
        if inner is not None and inner.old.wave is not None:      # two deep at most
            inner.old = _stilled(inner.old)

    def draw(self, k, new):
        old, base = self.old.frame(k), self.base.frame(k) if self.base is not None else None
        if new is None or old is None:
            return old if new is None else new
        return transitions.compose(self.cfg, self.tree, k - self.k0, old, new, base)

    def over(self, k):
        return k - self.k0 >= self.length

    def own(self, k, want):
        """The built-in lights now, when the new show's are `want` (None: it leaves them as they were)."""
        n = k - self.k0
        if n >= self.new_at:
            return self.settled(want)
        return self.cfg.base_own_lights if self.based and n >= self.base_at else self.own_before

    def settled(self, want):
        """The built-in lights once the new show has them: a look that leaves them alone (None) gets back
        what a base took away."""
        return self.back if want is None and (self.based or self.back != self.own_before) else want

    @property
    def based(self):
        """Whether the built-in lights show the base: long enough, and it is known what to bring back after."""
        return self.base_at is not None and self.own_before is not None

    def prune(self, k):
        """End the waves underneath that are over."""
        w = self.old.wave
        if w is not None:
            if w.over(k):
                w.close()
                self.old.wave = None
            else:
                w.prune(k)

    def feeds(self):
        return self.old.feeds() + (self.base.feeds() if self.base is not None else 0)

    def freeze(self):
        """Give back every render process this wave holds; what they showed stays, still."""
        self.old = _stilled(self.old)
        if self.base is not None:
            self.base = _stilled(self.base)

    def close(self):
        self.old.close()
        if self.base is not None:
            self.base.close()


def _stilled(src):
    out = Still(src.last)
    src.close()
    return out


class Waves(object):
    """The Player's transitions."""

    def _plan(self, t, look):
        """The Cfg tree `t` changes to `look` with, or None for a cut: a tree that is not playing (off,
        its saved look), the settings off, absent or bad. A type asked for with the pick plays anyway."""
        if t.feed is None:
            return None
        cfg = self.transitions.cfg
        if t.ask is not None and t.ask[0] == look:
            return (cfg or transitions.parse({}))._replace(type=t.ask[1])
        return cfg if cfg is not None and cfg.on else None

    def _ask_transition(self, t, look, kind):
        """Check a pick's own transition type before anything changes. Returns it, 1-3."""
        kind = transitions.type_of(kind)
        if self.transitions.problem:
            raise ValueError("no transition: %s" % self.transitions.problem)
        if t.feed is None:
            raise ValueError("no transition: the %s is not playing a look to change from" % t.name)
        if look == t.look:
            raise ValueError("no transition: %s is already on the %s; pick another look" % (look, t.name))
        return kind

    def _cue_waves(self, cue, group):
        """Give a new cue its trees' transitions, and the base looks they need."""
        for name in cue.feeds:
            t = self.trees[name]
            cfg = self._plan(t, cue.look)
            t.ask = None
            if cfg is None:
                continue
            cue.plans[name] = cfg
            cue.group = group
            if cfg.type == 3 and cfg.base_look:
                try:
                    cue.bases[name] = self._spawn(name, cfg.base_look)
                except RuntimeError as e:
                    log("%s: transition base %s: %s; its between_color instead" % (name, cfg.base_look, e))

    def _ready_cues(self):
        """The cues to switch in now. Trees that change together start their waves on one tick: a ready
        cue waits for the others of its group, up to GROUP_WAIT_S."""
        ready = [c for c in self.cues if c.ready()]
        late = set(c.group for c in self.cues if c not in ready and c.group is not None
                   and time.monotonic() - c.made < GROUP_WAIT_S)
        return [c for c in ready if c.group not in late]

    def _wave_in(self, t, cue, old, old_t0, k):
        """Tree `t` has just been given cue's feed at tick k: start its wave over `old`, or cut."""
        cfg, base = cue.plans.get(t.name), cue.bases.get(t.name)
        if base is not None and base.failed:
            base.close()
            base = None
        if old is None or cfg is None:
            for x in (old, t.wave, base):
                if x is not None:
                    x.close()
            t.wave = None
            return
        t.wave = Wave(cfg, t.string, Playing(old, old_t0, t.wave), k, base, t.own)
        self.news.append("%s: %s comes in by transition %d (%s)" % (t.name, cue.look, cfg.type, transitions.TYPES[cfg.type]))

    def _end_waves(self, k):
        for t in self.trees.values():
            if t.wave is None:
                continue
            if t.wave.over(k):
                if isinstance(t.desired, Setting) and t.desired.clear is None:
                    t.own_kept = (t.desired, t.wave.settled(None))
                t.wave.close()
                t.wave = None
            else:
                t.wave.prune(k)

    def _own_now(self, t):
        """The built-in lights' value to tell Home Assistant for tree `t` (a Setting's clear). It changes at
        once with the ask unless a transition is coming or running, which carries it."""
        d = t.desired
        if not isinstance(d, Setting):
            t.own = None
        elif d.look is None:
            t.own = d.clear
        elif t.look != d.look and any(c.look == d.look and t.name in c.plans for c in self.cues):
            pass                                   # the wave has not started: as they were
        elif t.wave is not None:
            t.own = t.wave.own(self.tick, d.clear)
        else:
            t.own = t.own_kept[1] if t.own_kept is not None and t.own_kept[0] == d else d.clear
        return t.own
