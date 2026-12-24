"""A slow program or a busy computer: what the tests that time frames go by.

The clock (engine/clock.py) sleeps until its next frame is due. When it wakes later than it asked to, and this process has
not used the processor meanwhile, nobody gave it a turn: that part of a late frame is the computer's, and is taken off
(Turns). What the clock spends awake, waiting for anything at all, and what it waits for while the program computes, stays
the program's. On a computer with time to spare nothing is taken off.

The computer can hold the program up elsewhere too, which cannot be seen from inside. But a pause that the program makes
comes every time the same thing is done, and one that the computer makes comes now and then, anywhere. So a test marked
@steady that finds a frame late (Late) is done again from the start, up to TRIES times, and fails when a frame was late
every time in the same step of it. The limit itself never moves. A test's steps begin at the times in its `steps`, if it
keeps any; one that takes longer than STEP_S counts as several. A frame that is late across the end of a step is late in
both.

It is done again only when the computer was seen to be busy: more programs were waiting to run than it has cores, or a small
process beside the test, which does nothing but sleep for PACE_S and look at the time, was held up for BUSY_S. Else the
computer had time to spare, so the pause was the program's and the test fails at once.

    python3 -m tests.steady [--runs 20] [--pause 100] [--busy 20] [--at-once 4] [TEST ...]

runs tests that time frames (none named: the change of a slot) that many times. --pause puts a pause of so many ms into the
clock at each change of look: then every run has to fail. --busy keeps this computer busy meanwhile with so many processes:
one starts programs, which holds up others the most, and the rest compute. Exit 0: every run ended as it should.
"""
import argparse, concurrent.futures, functools, os, re, subprocess, sys, time, unittest
from unittest import mock

from lamplighter.engine import clock

TRIES = 8
STEP_S = 5.0
CALM_S = 5.0           # the longest a calmer moment is waited for before the next try
PACE_S, BUSY_S = 0.005, 0.01
TURNS = []             # (when the clock asked to wake, when it did, the processor time this process used in that sleep), in s
WITNESS = """import sys, threading, time
def end():
    sys.stdin.read()
    over.append(1)
over, worst = [], 0.0
threading.Thread(target=end, daemon=True).start()
print("here", flush=True)
while not over:
    at = time.monotonic()
    time.sleep(%r)
    worst = max(worst, time.monotonic() - at - %r)
print(worst)""" % (PACE_S, PACE_S)
SLOT = "tests.test_player.Live.test_a_slot_change_leaves_no_gap"
WORK = ("while True: pass", "import subprocess, sys\nwhile True: subprocess.run([sys.executable, '-c', 'import json, http.client'])")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Late(AssertionError):
    """Something took longer than it may."""


class Witness(object):
    """Beside a test, in a process of its own: `held_up`, once it is over, is the longest this computer let it wait, in s,
    and `load` how many programs wanted to run at a time."""

    def __enter__(self):
        self.held_up = self.load = None
        self.proc = subprocess.Popen([sys.executable, "-I", "-S", "-c", WITNESS], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.proc.stdout.readline()
        return self

    def __exit__(self, *_):
        self.held_up, self.load = float(self.proc.communicate()[0] or 0), os.getloadavg()[0]

    @property
    def busy(self):
        return self.held_up >= BUSY_S or self.load > (os.cpu_count() or 1)


class Turns(object):
    """The `time` that the clock gets during a test: as ever, but it notes in TURNS when a sleep lasted longer than asked."""

    def __getattr__(self, name):
        return getattr(time, name)

    @staticmethod
    def sleep(seconds):
        due, used = time.monotonic() + seconds, time.process_time()
        time.sleep(seconds)
        TURNS.append((due, time.monotonic(), time.process_time() - used))


def without_a_turn(a, b):
    """How long, of the time from `a` to `b`, the clock was due and this process was given no turn."""
    return sum(max(0.0, min(woke, b) - max(due, a) - used) for due, woke, used in TURNS if woke > a and due < b)


def steady(what):
    """Marks a test that times frames, or a class of them. The test raises Late, through in_time, for what came late."""
    if isinstance(what, type):
        for name in [n for n in vars(what) if n.startswith("test")]:
            setattr(what, name, steady(vars(what)[name]))
        return what

    @functools.wraps(what)
    def test(self):
        self.still_late = {}            # {name: the steps in which its frames were late in every try so far}
        for left in reversed(range(TRIES)):
            del TURNS[:]
            try:
                with mock.patch.object(clock, "time", Turns()), Witness() as w:
                    what(self)
                return
            except Late as e:
                print("%s: %s; the computer held others up for %.0f ms, load %.0f" % (what.__name__, e, 1000 * w.held_up, w.load),
                      file=sys.stderr)
                if not left or not w.busy:
                    raise
            self.tearDown()
            self.doCleanups()
            calmer()
            self.setUp()
    return test


def calmer():
    """Wait until nothing has held this process up for a second, but not for long."""
    end = quiet_since = time.monotonic()
    end += CALM_S
    while quiet_since + 1 > time.monotonic() < end:
        at = time.monotonic()
        time.sleep(PACE_S)
        if time.monotonic() - at - PACE_S >= BUSY_S:
            quiet_since = time.monotonic()


def in_time(took, limit, what):
    if took >= limit:
        raise Late("%s: %.0f ms, and %.0f is the most" % (what, 1000 * took, 1000 * limit))


def no_gap(test, strings, since, spared=0.0):
    """The program let no two frames in a row be `limit` s or more apart since `since`: `strings` is {name: (pretend string, limit)}.
    Of each string one gap may be longer, if it is under `spared`."""
    said, starts = [], [since] + [at for at in getattr(test, "steps", ()) if at > since]
    for name, (string, limit) in strings.items():
        with string.lock:
            came = [at for at, _ in string.frames if at >= since]
        if len(came) <= 21:
            raise AssertionError("%s: only %d frames came" % (name, len(came)))
        late = sorted((b - a - without_a_turn(a, b), a, b) for a, b in zip(came, came[1:]) if b - a >= limit)
        late = [x for x in late if x[0] >= limit]
        if late and late[-1][0] < spared:
            late.pop()
        steps = set()
        for _, a, b in late:
            for i, (start, end) in enumerate(zip(starts, starts[1:] + [float("inf")])):
                if a < end and b > start:
                    first, last = (int((max(start, min(at, end)) - start) / STEP_S) for at in (a, b))
                    steps |= set((i, part) for part in range(first, last + 1))
        test.still_late[name] = steps & test.still_late.get(name, steps)
        if test.still_late[name]:
            said.append("%s: a gap of %.0f ms, and %.0f is the most" % (name, 1000 * late[-1][0], 1000 * limit))
    if said:
        raise Late("; ".join(said))


def pause(seconds):
    """Put a pause into the program: its clock stands still this long whenever a look is brought in. Returns what ends it."""
    from lamplighter.engine.player import Player
    ready = Player._ready_cues

    def slow(self):
        got = ready(self)
        if got:
            time.sleep(seconds)
        return got
    Player._ready_cues = slow
    return lambda: setattr(Player, "_ready_cues", ready)


def once(names, ms):
    if ms:
        pause(ms / 1000.0)
    got = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromNames(names))
    late = [text for _, text in got.failures if "Late: " in text]
    return 0 if got.wasSuccessful() else 3 if len(late) == got.testsRun else 1


def main():
    ap = argparse.ArgumentParser(prog="python3 -m tests.steady", description="Tests that time frames, many times over.")
    ap.add_argument("test", nargs="*", default=[SLOT])
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--pause", type=float, default=0, help="ms")
    ap.add_argument("--busy", type=int, default=0, help="processes")
    ap.add_argument("--at-once", type=int, default=4)
    ap.add_argument("--once", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.once:
        return once(a.test, a.pause)
    began, load = time.monotonic(), [subprocess.Popen([sys.executable, "-c", WORK[i == 0]]) for i in range(a.busy)]

    def run(_):
        r = subprocess.run([sys.executable, "-B", "-m", "tests.steady", "--once", "--pause", str(a.pause)] + a.test, cwd=HERE,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        late = re.findall(r"^test\w+: .* held others up for .*$", r.stdout, re.M)
        print("%4.0f s, load %.0f: a run %s %s" % (time.monotonic() - began, os.getloadavg()[0],
              {0: "passed", 3: "found a pause"}.get(r.returncode, "FAILED"), "".join("\n    " + x for x in late)), flush=True)
        return r.returncode, len(late), r.stdout
    try:
        with concurrent.futures.ThreadPoolExecutor(a.at_once) as pool:
            runs = list(pool.map(run, range(a.runs)))
        busy = os.getloadavg()[0]
    finally:
        for p in load:
            p.kill()
            p.wait()
    good = [code == (3 if a.pause else 0) for code, _, _ in runs]
    for (_, _, said), ok in zip(runs, good):
        if not ok:
            print(said[-3000:])
    print("%d of %d runs %s, %d tries had a late frame; %d processes beside them, load %.0f, %.0f s" % (
        sum(good), a.runs, "found the pause of %.0f ms" % a.pause if a.pause else "passed", sum(n for _, n, _ in runs), a.busy, busy,
        time.monotonic() - began))
    return 0 if all(good) else 1


if __name__ == "__main__":
    sys.exit(main())
