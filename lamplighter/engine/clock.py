"""The clock: one thread that sends every tree its frame, and the feeds it plays.

ONE CLOCK. A single thread ticks at looks.FPS (20). A tree's frame number is (tick - t0); a 20 fps string
is sent every tick, a slower one every save_step-th (every 2nd at 10 fps). Trees that start the same look
together share t0, so they are IN STEP: same frame time, each rendered for its own string. A new look is
switched in only once it is READY; until then the old one keeps playing, and then it comes in by a
transition (waves.py) or, with those off, at once. The program is read LEAD seconds ahead (player.py) and
the next slot's looks are rendered early (prefetch), so a slot starts on time.

THE CLOCK WAITS FOR NOBODY. The control loop holds the Player's lock while it starts render processes and writes
files, which on a busy computer takes longer than a frame lasts. A tick that cannot have the lock within LOCK_S sends
what plays; a look that is ready comes in on the next tick that can. The clock writes no line to the log either.
"""
import time

from lamplighter.engine.feeds import Feed, packets
from lamplighter.engine.log import log
from lamplighter.engine.programs import day_starts_after

LOCK_S = 0.005         # s: the longest a tick waits for the Player's lock, a tenth of a frame
FEEDS_MIN = 8          # render processes at once, all trees together: at least this many, however few the trees,


def feeds_max(trees):
    """and enough for every one of `trees` trees to change its look while the next slot's is made ready."""
    return max(FEEDS_MIN, 2 * trees + 2)


class Clock(object):
    """The Player's feeds, cues, prefetch and clock thread."""

    def _cued(self, tree, look):
        return any(c.look == look and tree in c.feeds for c in self.cues)

    def _drop_cues(self, trees):
        for c in list(self.cues):
            for name in list(c.feeds):
                if name in trees:
                    c.drop(name)
            if not c.feeds:
                self.cues.remove(c)

    def _stop_feed(self, t):
        self._drop_cues([t.name])
        if t.feed is not None:
            t.feed.close()
            t.feed, t.look = None, None
        t.recent.clear()
        if t.wave is not None:
            t.wave.close()
            t.wave = None

    def _renders(self, more=()):
        """How many render processes are held: `more` are ones not in a cue yet."""
        return (len(more) + len(self.warm) + sum(len(c.feeds) + len(c.bases) for c in self.cues)
                + sum(1 for t in self.trees.values() if t.feed)
                + sum(t.wave.feeds() for t in self.trees.values() if t.wave))

    def _spawn(self, tree, look, ahead=False, more=()):
        """A new Feed, under feeds_max. A look wanted now takes the processes the running transitions
        hold (their old side goes still); one made ahead does not."""
        n, most = self._renders(more), feeds_max(len(self.trees))
        if n >= most and not ahead:
            for t in self.trees.values():
                if t.wave is not None:
                    t.wave.freeze()
            n = self._renders(more)
        if n >= most:
            raise RuntimeError("too many render processes (%d)" % n)
        return Feed(tree, look, python=self.python, drafts_path=self.drafts_path, settings_path=self.settings)

    def _take_warm(self, tree, look, more=()):
        f = self.warm.pop((tree, look), None)
        return f if f is not None and not f.failed else self._spawn(tree, look, more=more)

    def _prefetch(self, ahead, ahead_slot, slot, ahead_at):
        """Render the next slot's looks early (only the program's: a pick is not ahead). A tree off by
        hand or held is rendered too when its off or hold ends by then, at the program day's start
        (render only: nothing reaches its string until the control loop switches it)."""
        keep = set()
        if ahead_slot != slot:
            for t in self.trees.values():
                st = ahead.get(t.name)
                ends = [day_starts_after(self.programs, since, t.name)
                        for on, since in ((t.off, t.off_since), (t.hold is not None, t.hold_since)) if on]
                if any(end is None or end > ahead_at for end in ends):
                    continue
                if st is not None and st.look and st.look != t.look:
                    keep.add((t.name, st.look))
                    if (t.name, st.look) not in self.warm and not self._cued(t.name, st.look):
                        try:
                            self.warm[(t.name, st.look)] = self._spawn(t.name, st.look, ahead=True)
                        except RuntimeError as e:
                            log("prefetch:", e)
        for k in list(self.warm):
            if k not in keep:
                self.warm.pop(k).close()

    # -- the clock --
    def clock_step(self):
        """One tick: switch in every ready cue, then send each tree's frame."""
        k = self.tick
        if self.lock.acquire(timeout=LOCK_S):
            try:
                self._switch(k)
            finally:
                self.lock.release()
        for t, feed, t0, wave in self.playing:
            f = k - t0
            if f % t.step or t.feed is not feed:        # stopped since
                continue
            fr = feed.frame(f)
            if wave is not None:
                fr = wave.draw(k, fr)
            if fr is not None:
                t.recent.append((k, fr))        # what the tree shows, whether its string is there or not
            with t.link.send_lock:      # held while sending: the link marks a move out of rt under it
                tok = t.link.token_b
                if tok is None or fr is None or t.link.mode != "rt":
                    continue
                for p in packets(fr, tok, *t.link.wire):
                    try:
                        self.sock.sendto(p, t.link.udp)
                    except OSError:
                        pass
                t.link.sent()
            t.sent += 1
        self.tick += 1

    def _switch(self, k):
        """End the transitions that are over, and bring in every cue that is ready. The lock is held."""
        self._end_waves(k)
        for c in self._ready_cues():
            self.cues.remove(c)
            for name, f in c.feeds.items():
                t = self.trees[name]
                old, old_t0 = t.feed, t.t0
                t.feed, t.look, t.last_look = f, c.look, c.look
                t.t0 = self._join(t, f, c.look, k)
                self._wave_in(t, c, old, old_t0, k)
        self.playing = [(t, t.feed, t.t0, t.wave) for t in self.trees.values() if t.feed is not None]

    def _join(self, tree, feed, look, k):
        """t0 for a tree starting `look` at tick k: a looped look already playing on another tree is
        joined in step (its t0, on this tree's frame grid); otherwise it starts now."""
        if feed.kind == "loop":
            for o in self.trees.values():
                if o is not tree and o.look == look and o.feed is not None and o.feed.kind == "loop":
                    return o.t0
        return k

    def run_clock(self):
        nxt = time.monotonic()
        while not self._stop.is_set():
            self.clock_step()
            self.tick_at = time.monotonic()
            nxt += self.period
            gap = nxt - time.monotonic()
            if gap < -1.0:                  # the machine stalled for over a second: start the grid again
                self.late += int(-gap / self.period)
                nxt = time.monotonic()
            elif gap > 0:
                time.sleep(gap)
