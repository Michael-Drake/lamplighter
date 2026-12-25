"""Tests of the ring transitions between shows: transitions.py (the settings and the drawing), waves.py (a
transition playing on a tree) and the on-screen trees' /transition.

The player here is the real one with its real render processes, but no thread runs it: a test steps
its control and its clock by hand and reads every frame it would have sent. No string is contacted.
"""
import datetime, json, os, shutil, tempfile, time, unittest, urllib.error, urllib.request

from lamplighter import app
from lamplighter.engine import clock
from lamplighter.engine import library
from lamplighter.engine import looks
from lamplighter.engine import settings
from lamplighter.engine import transitions
from lamplighter.engine import waves

FIR, SPRUCE = looks.get_string("fir"), looks.get_string("spruce")
SHOW = {"look": "Gold Glow", "clear": "off"}


def dump(folder, name, doc):
    with open(os.path.join(folder, name), "w") as fh:
        fh.write(doc if isinstance(doc, str) else json.dumps(doc))


def changed(**changes):
    """The starter's transitions.json with some settings changed."""
    doc = settings.read_file(settings.STARTER, "transitions.json")
    for k, v in changes.items():
        doc[k] = dict(doc[k], **v) if isinstance(v, dict) else v
    return doc


def change(folder, **changes):
    dump(folder, "transitions.json", changed(**changes))


def cfg_of(**changes):
    return transitions.parse(changed(**changes))


def settings_folder(parent, program=None, **changes):
    """parent/settings: the starter set with one all-day program, no made days, and transitions.json changed."""
    folder = os.path.join(parent, "settings")
    shutil.copytree(settings.STARTER, folder, ignore=shutil.ignore_patterns("history", "programs", "days.json"))
    os.makedirs(os.path.join(folder, "programs"))
    dump(folder, "programs/default.json", program or {"slots": [{"at": "00:00", "all": SHOW}]})
    change(folder, **changes)
    return folder


def px(frame, i):
    return tuple(frame[3 * i:3 * i + 3])


class Wire(object):
    def sendto(self, data, addr):
        pass

    def close(self):
        pass


class Stepped(unittest.TestCase):
    """A player stepped by hand. sent[tree] is [(tick, frame)] of every frame it drew for a string."""
    CHANGES = {}
    PROGRAM = None

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.folder = settings_folder(self.root, self.PROGRAM, **self.CHANGES)
        self.now = datetime.datetime(2037, 12, 3, 12, 0)
        self.player = app.Player(self.root, app.StringLink, now=lambda: self.now)
        self.player.sock.close()
        self.player.sock = Wire()
        for t in self.player.trees.values():
            t.link.token_b, t.link.mode = b"ABCDEFGH", "rt"
        self.sent, self.drawn = {}, []
        self._packets = clock.packets
        clock.packets = lambda fr, tok, *wire: self.drawn.append(fr) or []

    def tearDown(self):
        clock.packets = self._packets
        self.player.stop(saved=False)
        shutil.rmtree(self.root, ignore_errors=True)
        library.load(settings.STARTER)

    def again(self):
        self.tearDown()
        self.setUp()

    def step(self, n=1):
        """n ticks of the clock; the frames of each go to sent[tree]. The cap holds on every one."""
        for _ in range(n):
            k, before = self.player.tick, dict((t.name, t.sent) for t in self.player.trees.values())
            self.drawn = []
            self.player.clock_step()
            went = [t.name for t in self.player.trees.values() if t.sent != before[t.name]]
            self.assertEqual(len(went), len(self.drawn))
            for name, fr in zip(went, self.drawn):
                self.sent.setdefault(name, []).append((k, fr))
            self.assertLessEqual(self.player._renders(), app.feeds_max(3))

    def ready(self):
        """Wait for every render process asked for."""
        end = time.monotonic() + 60
        while not all(c.ready() for c in self.player.cues):
            self.assertLess(time.monotonic(), end, "a look never got ready")
            time.sleep(0.02)

    def gone(self, feeds):
        """Every one of these is let go, renderer and pipe. Its own thread does the last of it, a moment later."""
        end = time.monotonic() + 10
        while not all(f.closed and f.proc.stdout.closed and f.proc.poll() is not None for f in feeds):
            self.assertLess(time.monotonic(), end, [f.look for f in feeds])
            time.sleep(0.01)

    def settle(self):
        """The looks wanted now, playing."""
        self.player.control()
        self.ready()
        self.step()

    def pick(self, tree, look, **kw):
        self.player.act(tree, "pick", look, **kw)
        self.ready()

    def frames(self, look, tree):
        return looks.find(look).build(looks.get_string(tree))


class Settings(unittest.TestCase):
    def test_the_starter_file_says_the_defaults(self):
        c = transitions.parse(settings.read_file(settings.STARTER, "transitions.json"))
        self.assertEqual((c.on, c.type, c.seconds, c.rings, c.brightness, c.thickness), (True, 2, 4, 40, 100, 4))
        self.assertEqual(c.color, (255, 200, 140))
        self.assertEqual((c.between, c.base_look, c.base_own_lights, c.gap), (((255, 110, 16),), None, "steady-warm-white", 13))
        self.assertEqual(c, transitions.parse({}))
        self.assertEqual(transitions.check(settings.STARTER), [])

    def test_a_bad_setting_is_named(self):
        for doc, why in (({"seconds": 0}, "seconds"), ({"seconds": "4"}, "seconds"), ({"rings": 2}, "rings"),
                         ({"rings": 4.5}, "rings"), ({"type": 4}, "type"), ({"on": "yes"}, "on: true or false"),
                         ({"speed": 3}, '"seconds"'), ({"ring": {"color": "mauve"}}, "mauve"),
                         ({"ring": {"brightness": 101}}, "brightness"), ({"ring": {"thickness": 0}}, "thickness"),
                         ({"two_rings": {"between_color": "mauve"}}, "between_color"),
                         ({"two_rings": {"between_color": [300, 0, 0]}}, "between_color"),
                         ({"two_rings": {"base_look": "No Such"}}, "No Such"),
                         ({"two_rings": {"base_own_lights": "dim"}}, "base_own_lights"),
                         ({"two_rings": {"ring_one": "wavy"}}, "ring_one"),
                         ({"seconds": 60, "rings": 4, "ring": {"thickness": 200}}, "the most is 120 s"),
                         ([], "transitions.json is")):
            with self.subTest(why=why):
                with self.assertRaises(ValueError) as cm:
                    transitions.parse(doc)
                self.assertIn("transitions.json", str(cm.exception))
                self.assertIn(why, str(cm.exception))

    def test_check_covers_the_file_and_a_folder_without_one_is_good(self):
        root = tempfile.mkdtemp()
        try:
            folder = settings_folder(root)
            self.assertEqual([p for p in settings.check(folder) if "transitions" in p], [])
            change(folder, seconds=-1)
            self.assertEqual(len([p for p in settings.check(folder) if p.startswith("transitions.json seconds")]), 1)
            os.remove(os.path.join(folder, "transitions.json"))
            self.assertEqual(transitions.check(folder), [])
        finally:
            shutil.rmtree(root)
            library.load(settings.STARTER)


class Drawing(unittest.TestCase):
    """What each ring shows, on the bulb maps, for every tick of a transition."""

    def rows(self, tree, cfg):
        """{ring: [bulbs]} worked out here from the bulb map, not by the code under test."""
        ys = [p["y"] for p in looks.load_layout(tree)]
        hi, lo = max(ys), min(ys)
        out = {}
        for i, y in enumerate(ys):
            out.setdefault(min(cfg.rings - 1, int((hi - y) / (hi - lo) * cfg.rings)), []).append(i)
        return out

    def check_all(self, cfg, order, between=((255, 110, 16),)):
        """`order`: [(what, rings deep)] behind the front; past them all, the new show."""
        for tree in (FIR, SPRUCE):
            old = bytes((i * 7) % 251 for i in range(3 * tree.leds))
            new = bytes((i * 5 + 3) % 241 for i in range(3 * tree.leds))
            base = b"".join(bytes(between[i % len(between)]) for i in range(tree.leds))
            lit = bytes(int(round(c * cfg.brightness / 100.0)) for c in cfg.color) * tree.leds
            src = {"old": old, "new": new, "base": base, "ring": lit}
            rows, seen = self.rows(tree, cfg), set()
            self.assertEqual(sum(len(v) for v in rows.values()), tree.leds)
            for tick in range(transitions.ticks(cfg) + 1):
                fr = transitions.compose(cfg, tree, tick, old, new)
                front = int(tick * cfg.rings / (cfg.seconds * 20.0) + 1e-9)
                for r, bulbs in rows.items():
                    past, what = front - 1 - r, "new"
                    if past < 0:
                        what = "old"
                    else:
                        for name, deep in order:
                            if past < deep:
                                what = name
                                break
                            past -= deep
                    seen.add(what)
                    for i in bulbs:
                        if px(fr, i) != px(src[what], i):
                            self.fail("%s tick %d ring %d bulb %d is not the %s's" % (tree.name, tick, r, i, what))
            self.assertEqual(fr, new)
            self.assertEqual(transitions.compose(cfg, tree, 0, old, new), old)
            self.assertEqual(seen, {"old", "new"} | set(n for n, _ in order))

    def test_the_wave(self):
        self.check_all(cfg_of(type=1), [])

    def test_the_ring_is_four_rings_thick_and_takes_its_color_and_brightness(self):
        self.check_all(cfg_of(type=2), [("ring", 4)])
        self.check_all(cfg_of(type=2, ring={"color": "red", "brightness": 50, "thickness": 7}), [("ring", 7)])
        c = cfg_of(type=2)
        self.assertEqual([transitions.shown(c, 40, r) for r in range(40)].count("ring"), 4)

    def test_two_rings_show_the_between_color_between_them(self):
        self.check_all(cfg_of(type=3), [("base", 13)])                                  # candle
        self.check_all(cfg_of(type=3, two_rings={"between_color": "blue"}), [("base", 13)], ((0, 0, 255),))
        self.check_all(cfg_of(type=3, two_rings={"between_color": "classic 6"}), [("base", 13)], looks.CLASSIC6)
        self.check_all(cfg_of(type=3, two_rings={"ring_one": "ring", "ring_two": "ring", "gap": 9}),
                       [("ring", 4), ("base", 9), ("ring", 4)])
        c = cfg_of(type=3)
        self.assertEqual([transitions.shown(c, 60, r) for r in range(40)].count("base"), 13)      # a third of the tree

    def test_seconds_and_rings_change_the_frames(self):
        old, new = bytes(1200), bytes([200]) * 1200

        def frame(c, k):
            return transitions.compose(c, FIR, k, old, new)
        four, eight, coarse = cfg_of(type=1), cfg_of(type=1, seconds=8), cfg_of(type=1, rings=8)
        self.assertEqual((transitions.ticks(four), transitions.ticks(eight)), (80, 160))
        for k in (20, 40, 60):
            self.assertEqual(frame(four, k), frame(eight, 2 * k))
            self.assertGreater(frame(four, k).count(200), frame(eight, k).count(200))
        self.assertEqual(len(set(frame(coarse, k) for k in range(81))), 9)
        self.assertGreater(len(set(frame(four, k) for k in range(81))), 30)


class TheCut(Stepped):
    CHANGES = {"on": False}

    def test_with_on_false_every_frame_at_a_switch_is_the_cut(self):
        """The old look, then from one tick on the new one's own from its frame 0: with on false, and with
        no transitions.json at all."""
        for there in (True, False):
            with self.subTest(file=there):
                if not there:
                    self.again()
                    os.remove(os.path.join(self.folder, "transitions.json"))
                self.settle()
                self.step(9)
                self.pick("fir", "Holly Gold Wink", clear="on")
                self.assertEqual(self.player.state()["trees"]["fir"]["clear"], "on")      # at once
                old_feed, k = self.player.trees["fir"].feed, self.player.tick
                self.step(100)
                old, new = self.frames("Gold Glow", "fir"), self.frames("Holly Gold Wink", "fir")
                self.assertEqual([f for _, f in self.sent["fir"]],
                                 [old[i % len(old)] for i in range(k)] + [new[i % len(new)] for i in range(100)])
                self.gone([old_feed])
                self.assertIsNone(self.player.trees["fir"].wave)


class OnATree(Stepped):
    def test_both_shows_keep_moving_under_each_type_on_the_fir_and_the_spruce(self):
        """Through the player: Gold Glow old, Holly Gold Wink new."""
        for kind in (1, 2, 3):
            for tree in ("fir", "spruce"):
                with self.subTest(type=kind, tree=tree):
                    if self.player.tick:
                        self.again()
                    self.settle()
                    self.step(7)
                    self.pick(tree, "Holly Gold Wink", transition=kind)
                    k0, cfg = self.player.tick, cfg_of(type=kind)
                    n, st = transitions.ticks(cfg), looks.get_string(tree)
                    self.step(n + 6)
                    old, new = self.frames("Gold Glow", tree), self.frames("Holly Gold Wink", tree)
                    got = [(k, fr) for k, fr in self.sent[tree] if k >= k0]
                    self.assertEqual(len(got), len(range(0, n + 6, 20 // st.fps)))
                    for k, fr in got:
                        want = transitions.compose(cfg, st, k - k0, old[k % len(old)], new[(k - k0) % len(new)])
                        self.assertEqual(fr, want, k - k0)
                    # and it moves: the rings still showing the old look change from frame to frame
                    low = transitions.bands(st, 40)[-1] + transitions.bands(st, 40)[-2]
                    self.assertGreater(len(set(tuple(px(fr, i) for i in low) for k, fr in got[:20])), 5)
                    self.assertIsNone(self.player.trees[tree].wave)
                    self.assertEqual(self.player._renders(), 3)

    def test_the_old_look_is_closed_when_its_wave_ends(self):
        self.settle()
        t = self.player.trees["fir"]
        old, closed = t.feed, []
        real = old.close
        old.close = lambda: (closed.append(self.player.tick), real())
        self.pick("fir", "Holly Gold Red")
        k0, n = self.player.tick, transitions.ticks(cfg_of())
        self.step(n)
        self.assertEqual((closed, self.player.state()["trees"]["fir"]["transition"]), ([], "ring"))
        self.step()
        self.assertEqual((closed, t.wave), ([k0 + n], None))
        self.assertIsNone(self.player.state()["trees"]["fir"]["transition"])

    def test_a_change_mid_wave_starts_a_new_wave_over_what_the_tree_shows(self):
        self.settle()
        self.pick("fir", "Holly Gold Wink", transition=1)
        k1 = self.player.tick
        self.step(40)
        self.pick("fir", "Red Blue", transition=1)
        k2, cfg = self.player.tick, cfg_of(type=1)
        self.step(transitions.ticks(cfg) + 1)
        a, b, c = (self.frames(n, "fir") for n in ("Gold Glow", "Holly Gold Wink", "Red Blue"))
        for k, fr in self.sent["fir"]:
            if k >= k2:
                under = transitions.compose(cfg, FIR, k - k1, a[k % len(a)], b[(k - k1) % len(b)])
                self.assertEqual(fr, transitions.compose(cfg, FIR, k - k2, under, c[(k - k2) % len(c)]), k - k2)
        self.assertEqual((self.player.trees["fir"].wave, self.player._renders()), (None, 3))

    def test_changes_piled_up_on_every_tree_never_pass_the_cap(self):
        """step() asserts the count on every tick; here each tree is changed again and again mid-wave."""
        self.settle()
        feeds, real = [t.feed for t in self.player.trees.values()], clock.Feed

        def made(*a, **kw):
            feeds.append(real(*a, **kw))
            return feeds[-1]
        clock.Feed = made
        try:
            for look in ("Holly Gold Wink", "Red Blue", "Holly Gold Red", "Classic 4", "Gold Solid"):
                for tree in ("fir", "spruce", "cedar"):
                    self.player.act(tree, "pick", look, transition=2)
                    self.assertLessEqual(self.player._renders(), app.feeds_max(3))
                self.player.control()
                self.ready()
                self.step(20)
                self.assertEqual([t.look for t in self.player.trees.values()], [look] * 3)
            self.step(transitions.ticks(cfg_of()) + 1)
        finally:
            clock.Feed = real
        self.assertEqual(self.player._renders(), 3)
        playing = [t.feed for t in self.player.trees.values()]
        self.gone([f for f in feeds if f not in playing])

    def test_a_base_look_wins_over_the_between_color_and_is_closed(self):
        change(self.folder, type=3, two_rings={"base_look": "Holly Gold Wink", "between_color": "blue"})
        self.settle()
        self.pick("fir", "Red Blue")
        k0, cfg = self.player.tick, self.player.transitions.cfg
        self.assertEqual(cfg.base_look, "Holly Gold Wink")
        self.step(transitions.ticks(cfg) + 1)
        a, b, c = (self.frames(n, "fir") for n in ("Gold Glow", "Holly Gold Wink", "Red Blue"))
        for k, fr in self.sent["fir"]:
            if k >= k0:
                self.assertEqual(fr, transitions.compose(cfg, FIR, k - k0, a[k % len(a)], c[(k - k0) % len(c)],
                                                         b[(k - k0) % len(b)]), k - k0)
        self.assertEqual(self.player._renders(), 3)

    def test_on_and_off_are_not_transitions(self):
        self.settle()
        t = self.player.trees["fir"]
        self.player.act("fir", "off")
        self.assertIsNone(t.feed)
        self.player.act("fir", "on")
        self.ready()
        self.step()
        self.assertEqual((t.look, t.wave), ("Gold Glow", None))
        self.pick("fir", "Red Blue")
        self.step(10)
        self.assertIsNotNone(t.wave)
        self.player.act("fir", "off")                      # off mid-wave: at once, nothing left running
        self.assertEqual((t.wave, self.player._renders()), (None, 2))

    def test_a_bad_file_is_a_problem_and_a_cut_and_a_good_one_works_again(self):
        self.settle()
        t = self.player.trees["fir"]
        for bad, look in (("{not json", "Red Blue"), ({"seconds": "slow"}, "Classic 4")):
            dump(self.folder, "transitions.json", bad)
            self.player.control()
            self.assertEqual(len([p for p in self.player.state()["problems"] if "transitions.json" in p]), 1)
            self.pick("fir", look)
            self.step()
            self.assertEqual((t.look, t.wave), (look, None))
        with self.assertRaises(ValueError) as cm:
            self.player.act("fir", "pick", "Gold Solid", transition=1)
        self.assertIn("transitions.json", str(cm.exception))
        change(self.folder, type=1)
        self.player.control()
        self.assertEqual([p for p in self.player.state()["problems"] if "transitions" in p], [])
        self.pick("fir", "Gold Solid")
        self.step()
        self.assertEqual(self.player.state()["trees"]["fir"]["transition"], "wave")

    def test_a_transition_asked_for_over_http(self):
        srv = app.serve_http(self.player, 0)
        base = "http://127.0.0.1:%d/tree/fir/pick?look=" % srv.server_address[1]

        def post(q):
            return json.load(urllib.request.urlopen(urllib.request.Request(base + q, data=b"", method="POST")))

        def refused(q, why):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                post(q)
            self.assertEqual(cm.exception.code, 400)
            self.assertIn(why, json.loads(cm.exception.read())["error"])
        try:
            refused("Red%20Blue&transition=3", "not playing")
            self.settle()
            refused("Red%20Blue&transition=9", "type is 1 (wave)")
            refused("Gold%20Glow&transition=1", "already on")
            self.assertEqual(self.player.trees["fir"].why, "program")     # a refused ask changes nothing
            change(self.folder, on=False)                                # asked for, it plays with them off too
            self.assertEqual(post("Red%20Blue&transition=3")["wanted"], "Red Blue")
            self.ready()
            self.step()
            self.assertEqual(self.player.state()["trees"]["fir"]["transition"], "two rings")
        finally:
            srv.shutdown()
            srv.server_close()


class ASlot(Stepped):
    PROGRAM = {"slots": [{"at": "00:00", "all": SHOW},
                         {"at": "13:00", "fir": "Red Blue", "spruce": "Classic 4", "cedar": "Red Gold"}]}

    def at_one(self):
        self.settle()
        self.now = datetime.datetime(2037, 12, 3, 13, 0)
        self.player.control()
        self.assertEqual(len(self.player.cues), 3)
        self.ready()

    def test_trees_that_change_at_one_slot_start_on_one_tick(self):
        self.at_one()
        slow = self.player.cues[1]
        slow.ready = lambda: False
        self.step(3)
        self.assertEqual([t.wave for t in self.player.trees.values()], [None] * 3)      # the ready two wait for it
        del slow.ready
        k = self.player.tick
        self.step()
        self.assertEqual([t.wave.k0 for t in self.player.trees.values()], [k] * 3)

    def test_a_tree_that_never_gets_ready_holds_the_others_only_so_long(self):
        self.at_one()
        self.player.cues[1].ready = lambda: False
        for c in self.player.cues:
            c.made -= waves.GROUP_WAIT_S
        self.step()
        self.assertEqual(sum(1 for t in self.player.trees.values() if t.wave), 2)


class OwnLights(Stepped):
    """The tree's built-in lights, as the state gives them to Home Assistant."""

    def follow(self, ticks):
        """[(tick from here, the Fir's clear value)] at each change."""
        out = [(0, self.player.state()["clear"]["fir_clear"])]
        for n in range(1, ticks + 1):
            self.step()
            v = self.player.state()["clear"]["fir_clear"]
            if v != out[-1][1]:
                out.append((n, v))
        return out

    def test_they_switch_once_when_the_new_show_reaches_the_middle(self):
        for kind in (1, 2, 3):
            with self.subTest(type=kind):
                if self.player.tick:
                    self.again()
                self.settle()
                self.pick("fir", "Holly Gold Red", clear="on", transition=kind)
                cfg = cfg_of(type=kind)
                got = self.follow(transitions.ticks(cfg) + 5)
                self.assertEqual([v for _, v in got], ["off", "on"])
                n = got[1][0] - 1                       # step() has moved the clock on one tick past it
                self.assertIn(transitions.middle(cfg, "new") - n, (0, 1))

    def test_type_3_slow_enough_for_home_assistant_gets_both_changes(self):
        change(self.folder, type=3, seconds=20)                      # the base is at the middle for 6.5 s
        self.settle()
        self.pick("fir", "Red Blue", clear="off")
        got = self.follow(transitions.ticks(self.player.transitions.cfg) + 5)
        self.assertEqual([v for _, v in got], ["off", "on", "off"])
        self.assertGreaterEqual(got[2][0] - got[1][0], transitions.OWN_DWELL_S * looks.FPS)

    def test_a_look_that_leaves_them_alone_gets_back_what_the_base_took(self):
        change(self.folder, type=3, seconds=20)
        self.settle()
        dump(self.folder, "programs/default.json", {"slots": [
            {"at": "00:00", "fir": "Red Blue", "spruce": "Gold Glow", "cedar": "Red Gold"}]})     # no clear: leave them
        self.player.control()
        self.ready()
        self.assertIsNone(self.player.trees["fir"].desired.clear)
        got = self.follow(transitions.ticks(self.player.transitions.cfg) + 5)
        self.assertEqual([v for _, v in got], ["off", "on", "off"])


class Preview(unittest.TestCase):
    def setUp(self):
        from tests import test_viewer
        self.dir = tempfile.mkdtemp()
        self.folder = settings_folder(self.dir)
        self.srv = test_viewer.Server(self.folder)

    def tearDown(self):
        self.srv.close()
        shutil.rmtree(self.dir, ignore_errors=True)
        library.load(settings.STARTER)

    def test_it_is_the_players_drawing_with_any_setting_tried(self):
        q = "/transition?from=Classic%206%20Blink&to=Holly%20Gold%20Wink"
        for tree in (FIR, SPRUCE):
            for kind in (1, 2, 3):
                r = self.srv.get("%s&tree=%s&type=%d&seconds=2&color=red&between_color=blue&base_look=" % (q, tree.name, kind))
                blob = r.read()
                cfg = cfg_of(type=kind, seconds=2, ring={"color": "red"}, two_rings={"between_color": "blue"})
                old, new = looks.find("Classic 6 Blink").build(tree), looks.find("Holly Gold Wink").build(tree)
                n, size = transitions.ticks(cfg), 3 * tree.leds
                self.assertEqual(len(blob), (30 + n + 40) * size)
                for k in range(0, n, 7):
                    self.assertEqual(blob[(30 + k) * size:(31 + k) * size],
                                     transitions.compose(cfg, tree, k, old[(30 + k) % len(old)], new[k % len(new)]))
                self.assertEqual(json.loads(r.headers["X-Transition-Own"]),
                                 [[0, "either"], [30 + transitions.middle(cfg, "new"), "steady-warm-white"]])
                self.assertEqual(r.headers["X-Transition-Type"], transitions.TYPES[kind])

    def test_bad_asks_are_refused_in_words(self):
        for q, code, why in (("from=Gold%20Glow", 400, "Pick a look"), ("from=Nope&to=Ember", 404, "no look called Nope"),
                             ("from=Ember&to=Gold%20Glow&rings=1", 400, "rings"), ("from=Ember&to=Gold%20Glow&gap=x", 400, "gap"),
                             ("from=Ember&to=Gold%20Glow&tree=maple", 400, "maple")):
            with self.subTest(q=q):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    self.srv.get("/transition?" + q)
                self.assertEqual(cm.exception.code, code)
                self.assertIn(why, json.loads(cm.exception.read())["error"])

    def test_the_settings_shown_are_the_folders_then_the_starters(self):
        change(self.folder, type=3)
        d = json.load(self.srv.get("/transitions"))
        self.assertEqual((d["settings"]["type"], d["problem"], [t[1] for t in d["types"]]), (3, None, ["wave", "ring", "two rings"]))
        self.assertIn("candle", d["colors"])
        self.assertIn("warm mix", d["palettes"])
        dump(self.folder, "transitions.json", {"type": 7})
        self.assertIn("type is", json.load(self.srv.get("/transitions"))["problem"])
        os.remove(os.path.join(self.folder, "transitions.json"))
        self.assertEqual(json.load(self.srv.get("/transitions"))["settings"]["type"], 2)


if __name__ == "__main__":
    unittest.main()
