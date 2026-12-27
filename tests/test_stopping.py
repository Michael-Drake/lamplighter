"""A stopped player has stopped, and one without a tree plays on nobody's: each test holds a control pass at the worst moment.

The links here only note what they are told, except in Calls: no string is called at an address that is not this computer's."""
import shutil, tempfile, threading, time, unittest
from unittest import mock

from lamplighter import app
from lamplighter.engine import clock, control, edits, library, settings
from lamplighter.strings import find, link
from lamplighter.strings.pretend import PretendString
from tests.home import at_hour

HOLD_S = 30            # s: the most a test waits for something that is about to happen
BUSY_S = 1             # s: more than it may take, on a busy computer


class Noted(link.StringLink):
    """A link that calls nobody. `started` lists the addresses of every link of this kind that was started."""
    started, stuck = [], None

    def start(self):
        self.started.append(self.host)
        return self

    def give_back(self, wait=2.0):
        if self.stuck is not None:
            self.stuck.wait(HOLD_S)
        return "given back"


class Case(unittest.TestCase):
    TREES = ("Fir", "Maple")

    def setUp(self):
        self.addCleanup(at_hour())
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(library.load, settings.STARTER)
        self.folder = settings.begin(self.root)
        for i, label in enumerate(self.TREES):
            self.add(label, i)
        Noted.started = []
        self.held, self.go_on = threading.Event(), threading.Event()
        self.addCleanup(self.go_on.set)

    def add(self, label, i=5):
        return edits.add_tree(self.folder, label, host="127.0.0.1:%d" % (i + 1), leds=50)

    def player(self, link=Noted, **more):
        p = app.Player(self.root, link, **more)
        self.addCleanup(p.stop, saved=False)
        return p

    def hold(self, where, name):
        """The control loop's next call of `name` in `where` waits until go_on is set, and then goes on as ever."""
        real = getattr(where, name)

        def held(*args, **more):
            if threading.current_thread().name == "control" and not self.held.is_set():
                self.held.set()
                self.go_on.wait(HOLD_S)
            return real(*args, **more)
        p = mock.patch.object(where, name, held)
        p.start()
        self.addCleanup(p.stop)

    def let_go(self):
        """Nothing holds the control loop any more. It has to end."""
        self.go_on.set()
        end = time.monotonic() + HOLD_S
        while [t for t in threading.enumerate() if t.name == "control"] and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual([t.name for t in threading.enumerate() if t.name == "control"], [])


class TheFirstTree(Case):
    TREES = ()

    def in_the_middle(self, change, before=False):
        """A player's control pass; `change` happens just after the settings were read in it, or just before."""
        real, done = library.refresh, []

        def refresh(*args):
            if before and not done:
                done.append(change())
            got = real(*args)
            if not done:
                done.append(change())
            return got
        with mock.patch.object(library, "refresh", refresh):
            self.p.control()

    def begin(self):
        self.p = self.player()
        self.p.started = True             # as start() says, without its threads
        self.p.control()
        Noted.started = []

    def test_the_examples_are_not_played_on_when_it_comes_in_the_middle_of_a_pass(self):
        self.begin()
        self.assertEqual((list(self.p.trees), self.p.no_trees), ([], True))
        self.in_the_middle(lambda: self.add("Window tree"))
        self.assertEqual(Noted.started, [])
        self.p.control()
        self.assertEqual((list(self.p.trees), self.p.no_trees, Noted.started), (["window_tree"], False, ["127.0.0.1:6"]))

    def test_nor_when_the_last_one_goes(self):
        for before in (False, True):
            with self.subTest(before=before):
                self.add("Window tree")
                self.begin()
                self.in_the_middle(lambda: edits.remove_tree(self.folder, "window_tree"), before)
                self.p.control()
                self.assertEqual((list(self.p.trees), self.p.no_trees, Noted.started), ([], True, []))


class Stopped(Case):
    """stop() comes while a control pass is under way, and the starter set is loaded right after."""

    def stopped_in(self, where, name, saved=False):
        p = self.player().start()
        self.hold(where, name)
        p.poke.set()
        self.assertTrue(self.held.wait(HOLD_S))
        Noted.started = []
        with mock.patch.object(clock, "Feed", side_effect=RuntimeError("a renderer")) as feeds:
            began = time.monotonic()
            p.stop(saved=saved, wait=0.3)
            self.assertLess(time.monotonic() - began, 5 * 0.3 + BUSY_S)
            library.load(settings.STARTER)
            version = library.STATE["version"]
            self.let_go()
        self.assertEqual((Noted.started, feeds.call_count), ([], 0))
        self.assertEqual((library.STATE["dir"], library.STATE["version"]), (settings.STARTER, version))       # nor read again

    def test_before_the_trees_are_read(self):
        self.stopped_in(app.Player, "_sync_trees")

    def test_after_the_trees_are_read(self):
        self.stopped_in(app.Player, "_follow_looks")

    def test_before_the_day_is_looked_at(self):
        self.stopped_in(control, "program_state")

    def test_with_the_strings_given_back(self):
        self.stopped_in(app.Player, "_sync_trees", saved=True)

    def test_its_threads_are_over_and_a_late_click_starts_nothing(self):
        p = self.player().start()
        p.stop(saved=False)
        self.assertEqual([t.name for t in threading.enumerate() if t.name in ("control", "clock")], [])
        Noted.started = []
        library.load(settings.STARTER)
        p.control()                                   # as a page's answer that is still under way does
        self.assertEqual(Noted.started, [])

    def test_strings_that_never_answer_do_not_hold_it_up(self):
        """Five times `wait` at the most for all of them together, and less when none is given back."""
        for saved, most in ((True, 5 * 0.3), (False, 0.3 + control.CALL_S)):
            with self.subTest(saved=saved), mock.patch.object(Noted, "stuck", self.go_on):
                p = self.player().start()
                began = time.monotonic()
                p.stop(saved=saved, wait=0.3)
                self.assertLess(time.monotonic() - began, most + BUSY_S)


class Calls(Case):
    """Real links to pretend strings."""

    def setUp(self):
        super().setUp()
        self.strings = [PretendString(50), PretendString(50)]
        for s in self.strings:
            self.addCleanup(s.close)
        hosts = dict((n, s.addr) for n, s in zip(("fir", "maple"), self.strings))
        self.p = self.player(app.StringLink, hosts=hosts).start()
        self.until(lambda: all(t.link._ours for t in self.p.trees.values()))

    def until(self, so):
        end = time.monotonic() + HOLD_S
        while not so() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(so())

    def test_a_check_that_is_under_way_makes_no_further_call(self):
        lk, asked = self.p.trees["fir"].link, []

        def step():
            self.held.set()
            self.go_on.wait(HOLD_S)
            asked.append(True)
            lk.tw.mode()
        with mock.patch.object(lk, "step", step):
            lk._poke.set()
            self.assertTrue(self.held.wait(HOLD_S))
            self.p.stop(saved=False)
            had = [len(s.calls) for s in self.strings]
            self.go_on.set()
            lk.thread.join(HOLD_S)
        self.assertEqual((asked, lk.thread.is_alive()), ([True], False))
        self.assertEqual([len(s.calls) for s in self.strings], had)
        with self.assertRaisesRegex(Exception, "has stopped"):       # nor does anybody else
            lk.tw.mode()

    def test_a_search_that_is_under_way_asks_nobody_else(self):
        finder, over = find.Finder(wait=0.5), []
        with mock.patch.object(finder, "ask", lambda _: over.append(True) or [s.host for s in self.strings]), \
                mock.patch.object(find.about, "who", side_effect=AssertionError("it was asked")) as asked:
            self.assertIsNone(finder.where("02aabbccddee", self.strings[0].host, lambda: bool(over)))
        self.assertEqual((over, asked.call_count), ([True], 0))

    def test_strings_that_take_a_call_and_never_answer(self):
        """With the wait that the program has when it stops."""
        for s in self.strings:
            s.silent = True
        began = time.monotonic()
        self.p.stop()
        self.assertLess(time.monotonic() - began, 5 * 2.0 + BUSY_S)

    def test_a_tree_removed_just_before_is_still_given_back(self):
        self.assertEqual([s.mode for s in self.strings], ["rt", "rt"])
        edits.remove_tree(self.folder, "maple")
        self.p.control()
        self.p.stop()
        self.assertEqual([s.mode for s in self.strings], ["movie", "movie"])


if __name__ == "__main__":
    unittest.main()
