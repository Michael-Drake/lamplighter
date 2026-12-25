"""Tests of the Player: the wire, program files, a string's link, and the player running against
pretend strings on 127.0.0.1.

Nothing here talks to a real string. soak.py is the long timed run (too long for a unit test);
test_a_slot_change_leaves_no_gap is its short form.
"""
import contextlib, datetime, io, json, os, queue, shutil, tempfile, threading, time, types, unittest
import urllib.error, urllib.request
from unittest import mock

from lamplighter import app
from lamplighter.engine import clear_lights
from lamplighter.engine import clock
from lamplighter.engine import log
from lamplighter.engine import looks
from lamplighter.engine import settings
from lamplighter.engine.programs import own_lights_for
from lamplighter.strings import link
from lamplighter.strings.pretend import PretendString
from tests import steady as steady_module
from tests.steady import no_gap, steady

DAY = datetime.date(2037, 11, 10)
SHIPPED = os.path.join(settings.STARTER, "programs")


def at(hhmm, day=DAY, sec=0):
    h, m = map(int, hhmm.split(":"))
    return datetime.datetime(day.year, day.month, day.day, h, m, sec)


def wait_for(cond, timeout=10.0, every=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(every)
    return False


class Wire(unittest.TestCase):
    """The packets a frame goes out in, and the frames a feed gives."""

    def test_realtime_packets_are_protocol_v3_two_fragments(self):
        frame = bytes(range(256)) * 4 + bytes(176)
        ps = app.packets(frame, b"ABCDEFGH")
        self.assertEqual(len(ps), 2)
        self.assertEqual(ps[0][:12], b"\x03ABCDEFGH\x00\x00\x00")
        self.assertEqual(ps[1][:12], b"\x03ABCDEFGH\x00\x00\x01")
        self.assertEqual(ps[0][12:] + ps[1][12:], frame)
        self.assertEqual(len(ps[0]) - 12, 900)

    def test_a_spruce_frame_is_two_fragments(self):
        ps = app.packets(bytes(1800), b"ABCDEFGH")
        self.assertEqual([len(p) - 12 for p in ps], [900, 900])
        self.assertEqual([p[11] for p in ps], [0, 1])

    def _feed(self, kind, frames=(), ended=False):
        f = app.Feed.__new__(app.Feed)
        f.kind, f.frames, f.last, f.ended, f.underruns = kind, list(frames), None, ended, 0
        f.q = queue.Queue()
        if kind == "stream":
            for fr in frames:
                f.q.put(fr)
        return f

    def test_a_looped_look_loops(self):
        f = self._feed("loop", [b"a", b"b"])
        self.assertEqual([f.frame(i) for i in range(5)], [b"a", b"b", b"a", b"b", b"a"])

    def test_a_stream_is_sent_as_made_and_a_finished_one_holds_its_last_frame(self):
        f = self._feed("stream", [b"a", b"b", b"c"], ended=True)
        self.assertEqual([f.frame(i) for i in range(6)], [b"a", b"b", b"c", b"c", b"c", b"c"])
        self.assertEqual(f.underruns, 0)


class ProgramFiles(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, "programs"))
        self.progs = app.Programs(self.root)

    def tearDown(self):
        shutil.rmtree(self.root)

    def write(self, name, doc):
        with open(os.path.join(self.root, "programs", name), "w") as fh:
            fh.write(doc if isinstance(doc, str) else json.dumps(doc))

    def test_a_good_program_parses_and_all_means_every_tree(self):
        p = app.parse_program({"slots": [
            {"at": "08:00", "all": {"look": "Harvest Glow", "clear": "off"}},
            {"at": "09:00", "fir": "Classic 4", "spruce": "off"},
            {"at": "22:30", "all": "Starry Night"}], "fallback": {"fir": "Harvest Glow"}})
        self.assertEqual(p["slots"][0], (480, {"fir": ("Harvest Glow", "off"), "spruce": ("Harvest Glow", "off"),
                                               "cedar": ("Harvest Glow", "off")}))
        self.assertEqual(p["slots"][1][1]["spruce"], app.Setting(None, "off"))
        # a look's own clear_lights is the default when the slot says none: Starry Night is "off"
        self.assertEqual(p["slots"][2][1]["fir"], ("Starry Night", "off"))
        # Classic 4 is "either": in a program slot the built-in lights are left as they are (a pick or
        # hold with no clear sets them: OwnLightsForAPick)
        self.assertEqual(p["slots"][1][1]["fir"], ("Classic 4", None))

    def test_bad_programs_are_refused_with_the_reason(self):
        bad = [
            ({"slots": []}, "non-empty"),
            ({"slots": [{"at": "8:00", "all": "Ember"}]}, "HH:MM"),
            ({"slots": [{"at": "09:00", "all": "Ember"}, {"at": "08:00", "all": "Ember"}]}, "time order"),
            ({"slots": [{"at": "09:00", "all": "No Such Look"}]}, "no look called"),
            ({"slots": [{"at": "09:00", "maple": "Ember"}]}, "unknown tree"),
            ({"slots": [{"at": "09:00", "all": "Ember", "fir": "off"}]}, "\"all\" and a named tree"),
            ({"slots": [{"at": "09:00", "all": {"look": "Ember", "clear": "dim"}}]}, "clear is"),
            # demo-x1 cycles everything: not a look, so not allowed; and the -x1 name is not the word
            ({"slots": [{"at": "09:00", "all": {"look": "Ember", "clear": "demo"}}]}, "mode of the built-in lights"),
            ({"slots": [{"at": "09:00", "all": {"look": "Ember", "clear": "twinkle-warm-white-x1"}}]}, "not 'twinkle"),
            ({"slots": [{"at": "09:00", "all": "Ember"}], "fallback": {"fir": "Snowdrift"}}, "streamed look"),
            ({"slots": [{"at": "09:00", "all": "Ember"}], "extra": 1}, "unknown key"),
        ]
        for doc, why in bad:
            with self.subTest(why=why):
                with self.assertRaises(ValueError) as cm:
                    app.parse_program(doc)
                self.assertIn(why, str(cm.exception))

    def test_a_day_file_wins_then_the_newest_from_file_then_the_default(self):
        self.write("default.json", {"slots": [{"at": "08:00", "all": "Classic 4"}]})
        self.write("from-2037-11-18.json", {"slots": [{"at": "08:00", "all": "Candy Twist"}]})
        self.write("from-2037-11-01.json", {"slots": [{"at": "08:00", "all": "Harvest Glow"}]})
        self.write("2037-11-15.json", {"slots": [{"at": "08:00", "all": "Harvest Twist"}]})
        name = lambda d: self.progs.for_day(d)[1]   # noqa: E731
        self.assertEqual(name(datetime.date(2037, 10, 31)), "default.json")
        self.assertEqual(name(DAY), "from-2037-11-01.json")
        self.assertEqual(name(datetime.date(2037, 11, 15)), "2037-11-15.json")
        self.assertEqual(name(datetime.date(2037, 11, 28)), "from-2037-11-18.json")

    def test_a_bad_day_file_falls_back_to_the_default_and_says_so(self):
        self.write("default.json", {"slots": [{"at": "08:00", "all": "Classic 4"}]})
        self.write("2037-11-10.json", "{not json")
        prog, name, problems = self.progs.for_day(DAY)
        self.assertEqual(name, "default.json")
        self.assertEqual(len(problems), 1)
        self.assertIn("2037-11-10.json", problems[0])

    def test_a_missing_default_is_a_problem_and_no_program(self):
        prog, name, problems = self.progs.for_day(DAY)
        self.assertIsNone(prog)
        self.assertIn("default.json: absent", problems)

    def test_the_night_carries_over_midnight_and_a_missing_tree_keeps_its_look(self):
        self.write("default.json", {"slots": [
            {"at": "08:00", "all": "Harvest Glow"},
            {"at": "09:00", "fir": "Classic 4"},
            {"at": "22:30", "all": "Starry Night"}]})
        st, key, src, _, _ = app.program_state(self.progs, at("00:15"))
        self.assertEqual((st["fir"].look, st["spruce"].look), ("Starry Night", "Starry Night"))
        self.assertEqual(key, "2037-11-09 22:30")
        st, key, _, _, _ = app.program_state(self.progs, at("10:00"))
        self.assertEqual((st["fir"].look, st["spruce"].look), ("Classic 4", "Harvest Glow"))
        self.assertEqual(key, "2037-11-10 09:00")

    def test_clear_may_name_a_built_in_mode_and_a_plug_tree_takes_it_as_on(self):
        p = app.parse_program({"slots": [
            {"at": "09:00", "all": {"look": "Classic 4", "clear": "twinkle-warm-white"}},
            {"at": "11:00", "fir": {"look": "Ember", "clear": "on"}, "spruce": {"look": "Ember", "clear": "slow-switch"}}]})
        self.assertEqual(p["slots"][0][1]["spruce"], ("Classic 4", "twinkle-warm-white"))
        # the Spruce's and the Cedar's built-in lights have modes; the Fir's are a plug
        self.assertTrue(looks.STRINGS["spruce"].clear_modes)
        self.assertTrue(looks.STRINGS["cedar"].clear_modes)
        self.assertEqual(app.clear_for("cedar", "twinkle-warm-white"), ("on", "twinkle-warm-white"))
        self.assertFalse(looks.STRINGS["fir"].clear_modes)
        self.assertEqual(app.clear_for("spruce", "twinkle-warm-white"), ("on", "twinkle-warm-white"))
        self.assertEqual(app.clear_for("fir", "twinkle-warm-white"), ("on", None))
        self.assertEqual(app.clear_for("spruce", "on"), ("on", None))      # on: no mode change
        self.assertEqual(app.clear_for("spruce", None), (None, None))
        self.assertEqual(app.clear_want("on", "slow-switch"), "on:slow-switch")
        self.assertEqual([app.clear_want(*app.clear_for(t, "slow-switch")) for t in ("fir", "spruce")],
                         ["on", "on:slow-switch"])
        self.assertEqual(app.clear_want("off", None), "off")
        self.assertIsNone(app.clear_want(None, None))

    def test_a_look_may_carry_a_default_mode(self):
        d = looks.draft_look({"name": "Mode Test", "style": "glow", "clear_lights": "steady-multi",
                              "settings": {}})
        self.assertEqual(d.clear_lights, "steady-multi")
        with self.assertRaises(ValueError):
            looks.draft_look({"name": "Mode Test", "style": "glow", "clear_lights": "demo",
                              "settings": {}})

    def shipped(self):
        """The starter set's program files: [(file name, document)]."""
        out = [(n, settings.read_file(SHIPPED, n)) for n in sorted(os.listdir(SHIPPED)) if n.endswith(".json")]
        self.assertIn("default.json", [n for n, _ in out])
        return out

    def test_the_shipped_programs_give_every_clear_on_a_mode(self):
        for name, doc in self.shipped():
            app.parse_program(doc)
            clears = [v["clear"] for s in doc["slots"] for k, v in s.items() if isinstance(v, dict) and "clear" in v]
            with self.subTest(program=name):
                self.assertNotIn("on", clears)
                self.assertTrue(any(c in looks.CLEAR_MODES for c in clears))

    def test_every_tree_is_in_the_shipped_programs(self):
        # the trees are the user's, so a program of the starter set says "all" and names no tree
        for name, doc in self.shipped():
            with self.subTest(program=name):
                self.assertEqual(doc["fallback"], {})
                for s in doc["slots"]:
                    self.assertEqual(set(s) - {"at", "note", "brightness"}, {"all"}, s["at"])

    # the pairing rules are data: settings/rules.json
    def shipped_rules(self):
        shutil.copy(os.path.join(settings.STARTER, "rules.json"), os.path.join(self.root, "rules.json"))
        return self.progs.rulebook

    def test_an_off_only_look_turns_the_tree_lights_off_and_refuses_on(self):
        # pair-6: red with white goes only over lights that are off
        book = self.shipped_rules()
        prog = app.parse_program({"slots": [{"at": "13:00", "all": "Candy Twist"}]}, rulebook=book)
        self.assertEqual(prog["slots"][0][1]["fir"].clear, "off")
        for clear in ("on", "steady-warm-white"):
            with self.assertRaises(ValueError) as cm:
                app.parse_program({"slots": [{"at": "13:00", "all": {"look": "Red White Swap", "clear": clear}}]},
                                        rulebook=book)
            self.assertIn("rule pair-6", str(cm.exception))
        prog = app.parse_program({"slots": [{"at": "13:00", "all": "Red Blue Swap"}]}, rulebook=book)
        self.assertIsNone(prog["slots"][0][1]["fir"].clear)   # no off_only rule: the lights are left alone

    def test_the_shipped_programs_obey_the_shipped_rules(self):
        book = self.shipped_rules()
        for _, doc in self.shipped():
            app.parse_program(doc, rulebook=book)
        self.assertIsNone(book.problem)

    def test_a_slot_that_breaks_a_rule_is_refused_naming_the_rule(self):
        book = self.shipped_rules()
        for look, clear, rid in (("Red Green Swap", "slow-switch", "pair-"), ("Classic 6 Alt", "slow-fade-multi", "pair-3"),
                                 ("Starry Night", "steady-multi", "pair-1"), ("Red Steady Mix", "steady-multi", "pair-1")):
            with self.subTest(look=look, clear=clear):
                with self.assertRaises(ValueError) as cm:
                    app.parse_program({"slots": [{"at": "13:00", "all": {"look": look, "clear": clear}}]},
                                            rulebook=book)
                self.assertIn("slot 13:00", str(cm.exception))
                self.assertIn("rule " + rid, str(cm.exception))

    def test_a_rules_edit_is_read_again_without_a_restart(self):
        self.write("default.json", {"slots": [{"at": "09:00", "all": {"look": "Classic 4", "clear": "steady-multi"}}]})
        self.assertEqual(self.progs.for_day(DAY)[1], "default.json")
        with open(os.path.join(self.root, "rules.json"), "w") as fh:
            json.dump({"tags": {}, "rules": [{"id": "later", "date": "2037-11-10", "said": "no multi",
                                              "never": ["steady-multi"]}]}, fh)
        # a file that stops passing the check keeps playing its last good version, and says why
        prog, name, problems = self.progs.for_day(DAY)
        self.assertEqual(name, "default.json")
        self.assertIn("rule later", problems[0])
        self.assertIn("last good version", problems[-1])
        # a fresh read (a restart) has no good version: no program
        prog, name, problems = app.Programs(self.root).for_day(DAY)
        self.assertIsNone(prog)
        self.assertIn("rule later", problems[0])

    def test_the_fills_and_warm_shuffle_pass_check_and_warm_shuffle_is_never_a_fallback(self):
        # The three fills over steady warm white and Warm Shuffle over steady multi pass `check`; Warm
        # Shuffle is streamed, so a fallback naming it is refused.
        self.shipped_rules()
        slots = [{"at": "09:00", "all": {"look": "Red Green Fill", "clear": "steady-warm-white"}},
                 {"at": "10:00", "fir": {"look": "Red Blue Fill", "clear": "steady-warm-white"},
                  "spruce": {"look": "Red Dark Fill", "clear": "steady-warm-white"},
                  "cedar": {"look": "Warm Shuffle", "clear": "steady-multi"}},
                 {"at": "11:00", "all": {"look": "Warm Shuffle", "clear": "steady-multi"}}]
        self.write("default.json", {"slots": slots, "fallback": {"fir": "Red Green Fill"}})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(app.main(["check", "--root", self.root, "2037-12-04"]), 0, out.getvalue())
        for name in ("Red Green Fill", "Red Blue Fill", "Red Dark Fill", "Warm Shuffle"):
            self.assertIn(name, out.getvalue())
        self.write("default.json", {"slots": slots, "fallback": {"cedar": "Warm Shuffle"}})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(app.main(["check", "--root", self.root, "2037-12-04"]), 1)
        self.assertIn("fallback cedar: Warm Shuffle is a streamed look", out.getvalue())

    def test_a_draft_is_never_in_a_program(self):
        with open(os.path.join(self.root, "drafts.json"), "w") as fh:
            json.dump({"drafts": [{"name": "Test Draft", "style": "repeat", "settings": {"colors": [[255, 0, 0]]}}]}, fh)
        with self.assertRaises(ValueError) as cm:
            app.parse_program({"slots": [{"at": "09:00", "all": "Test Draft"}]})
        self.assertIn("never in a program", str(cm.exception))

    # brightness in a program
    def test_a_slot_may_set_brightness_and_the_program_a_default(self):
        p = app.parse_program({"brightness": 80, "slots": [
            {"at": "08:00", "all": "Gold Glow", "brightness": {"fir": 50}},
            {"at": "09:00", "fir": "Classic 4"},
            {"at": "10:00", "brightness": {"all": 30}},
            {"at": "11:00", "spruce": "Ember", "brightness": 0}]})
        # the default fills what the first slot leaves out; the slot's own level wins
        self.assertEqual(p["brightness"], [(480, {"fir": 50, "spruce": 80, "cedar": 80}),
                                           (600, {"fir": 30, "spruce": 30, "cedar": 30}),
                                           (660, {"fir": 0, "spruce": 0, "cedar": 0})])
        # a brightness-only slot is not a look slot (it ends no pick)
        self.assertEqual([m for m, _ in p["slots"]], [480, 540, 660])
        # no brightness anywhere: none
        self.assertEqual(app.parse_program({"slots": [{"at": "08:00", "all": "Ember"}]})["brightness"], [])

    def test_a_bad_brightness_is_refused(self):
        bad = [(101, "0-100"), (-1, "0-100"), ("40", "whole number"), (40.5, "whole number"),
               (True, "whole number"), (None, "whole number"), ({"maple": 10}, "unknown tree"),
               ({"all": 10, "fir": 20}, "\"all\" and a named tree"), ({}, "names no tree"),
               ({"fir": 200}, "0-100")]
        for v, why in bad:
            for doc in ({"slots": [{"at": "08:00", "all": "Ember", "brightness": v}]},
                        {"brightness": v, "slots": [{"at": "08:00", "all": "Ember"}]}):
                with self.subTest(v=v, doc=list(doc)):
                    with self.assertRaises(ValueError) as cm:
                        app.parse_program(doc)
                    self.assertIn(why, str(cm.exception))
        with self.assertRaises(ValueError) as cm:      # brightness alone is not a program
            app.parse_program({"slots": [{"at": "08:00", "brightness": 50}]})
        self.assertIn("no slot names a tree", str(cm.exception))

    def test_check_refuses_a_bad_brightness_and_shows_a_good_one(self):
        self.write("default.json", {"slots": [{"at": "08:00", "all": "Ember", "brightness": 140}]})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(app.main(["check", "--root", self.root, "2037-11-10"]), 1)
        self.assertIn("brightness is 0-100, not 140", out.getvalue())
        self.write("default.json", {"slots": [{"at": "08:00", "all": "Ember", "brightness": {"cedar": 25}}]})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(app.main(["check", "--root", self.root, "2037-11-10"]), 0)
        self.assertIn("08:00  brightness cedar=25", out.getvalue())

    def test_the_program_brightness_is_the_last_slot_that_set_one_over_midnight(self):
        self.write("default.json", {"slots": [{"at": "08:00", "all": "Ember", "brightness": 60},
                                              {"at": "22:00", "all": "Ember", "brightness": {"fir": 10}}]})
        b = app.program_brightness(self.progs, at("06:00"))
        self.assertEqual(b["fir"], (10, "2037-11-09 22:00"))     # yesterday's night carries over
        self.assertEqual(b["spruce"], (60, "2037-11-09 08:00"))
        self.assertEqual(app.program_brightness(self.progs, at("08:00"))["fir"], (60, "2037-11-10 08:00"))

    def test_the_shipped_default_program_is_valid(self):
        p = app.parse_program(settings.read_file(SHIPPED, "default.json"))
        last = p["slots"][-2][1]
        self.assertEqual({s.look for s in last.values()}, {"Classic Strings"})     # the last look of the evening
        self.assertTrue(all(s.look is None for s in p["slots"][-1][1].values()))
        for t, name in p["fallback"].items():
            self.assertNotIn(name, looks.STREAM_ONLY)


class StubTw(object):
    """A string's HTTP side, in memory: mode() reads it, set_mode() records the call. sticky makes
    the string read that mode instead of the one set (for `sticky_for` sets, or always when None)."""

    host = "127.0.0.1:1"

    def __init__(self, mode="movie"):
        self.token, self.now, self.sets, self.sticky, self.down = "dG9rZW4h", mode, [], None, False
        self.sticky_for = None
        self.bris = []

    def login(self):
        self.token = "dG9rZW4h"

    def mode(self):
        if self.down:
            raise OSError("timed out")
        return self.now

    def set_mode(self, m):
        self.sets.append(m)
        if self.sticky and (self.sticky_for is None or self.sticky_for > 0):
            self.now = self.sticky
            if self.sticky_for is not None:
                self.sticky_for -= 1
        else:
            self.now = m

    def movies(self):
        return []

    def gestalt(self):
        """It does not say what it is, so the link plays on it as trees.json describes it."""
        raise urllib.error.HTTPError("", 404, "", None, None)

    def snapshot(self):
        return {"mode": self.now}

    def set_brightness(self, level):
        """As firmware 2.9.1 does: a brightness write to an off string lights it."""
        self.bris.append(level)
        if self.now == "off":
            self.now = "movie"


class SetOnceAndConfirmed(unittest.TestCase):
    """A change of want is set, read back and set again, 3 tries at most. After that an off is not
    watched: a string that lights itself is left alone."""

    def setUp(self):
        self.lines = []
        log.SINK = lambda *a: self.lines.append(" ".join(str(x) for x in a))
        self.link = app.StringLink("fir", "127.0.0.1:1", ("127.0.0.1", 1))
        self.link.confirm_waits = (0, 0, 0)
        self.tw = self.link.tw = StubTw()

    def tearDown(self):
        log.SINK = None

    def would_not(self):
        return [ln for ln in self.lines if "would not go" in ln]

    def test_a_string_that_lights_itself_while_off_is_left(self):
        self.link.want("off")
        self.link.check()
        self.assertEqual((self.tw.now, self.tw.sets), ("off", ["off"]))
        self.tw.now = "movie"                         # the string goes to its saved look by itself
        for _ in range(5):
            self.link.check()
        self.assertEqual((self.tw.now, self.tw.sets), ("movie", ["off"]))

    def test_an_off_already_done_is_not_applied_again_after_a_lost_link(self):
        self.link.want("off")
        self.link.check()
        self.tw.down = True
        self.link.check()
        self.assertEqual(self.link.state, "lost")
        self.tw.down, self.tw.now = False, "movie"
        self.link.check()
        self.assertEqual((self.link.state, self.tw.now, self.tw.sets), ("ok", "movie", ["off"]))

    def test_off_is_set_again_until_it_reads_off(self):
        self.tw.sticky, self.tw.sticky_for = "movie", 1     # the first set-off does not take
        self.link.want("off")
        self.link.check()
        self.assertEqual((self.tw.now, self.tw.sets), ("off", ["off", "off"]))
        self.assertEqual(self.would_not(), [])

    def test_a_string_that_never_goes_off_gets_three_tries_and_one_line(self):
        self.tw.sticky = "movie"
        self.link.want("off")
        self.link.check()
        self.assertEqual(self.tw.sets, ["off"] * 3)
        self.assertEqual(self.would_not(), ["fir string: would not go off (mode movie)"])
        for _ in range(5):                            # and nothing more
            self.link.check()
        self.assertEqual((self.tw.sets, len(self.would_not())), (["off"] * 3, 1))

    def test_on_is_set_again_until_it_reads_rt_or_movie(self):
        for want, m in (("rt", "rt"), ("movie", "movie")):
            with self.subTest(want=want):
                self.tw.now, self.tw.sets, self.lines[:] = "off", [], []
                self.tw.sticky, self.tw.sticky_for = "off", 2
                self.link.want(want)
                self.link.check()
                self.assertEqual((self.tw.now, self.tw.sets, self.would_not()), (m, [m] * 3, []))
                self.link.want("off")
                self.link.check()
                self.tw.sticky, self.tw.sticky_for, self.tw.sets = "off", None, []
                self.link.want(want)
                self.link.check()
                self.assertEqual(self.tw.sets, [m] * 3)
                self.assertEqual(self.would_not(), ["fir string: would not go %s (mode off)" % m])
                self.tw.sticky = None
                self.link.want("off")
                self.link.check()

    def test_rt_taken_by_someone_else_is_still_left_to_them(self):
        self.link.want("rt")
        self.link.check()
        self.assertEqual((self.tw.now, self.link.taken), ("rt", False))
        self.tw.now = "movie"                         # a person picks in the Twinkly app
        for _ in range(3):
            self.link.check()
        self.assertTrue(self.link.taken)
        self.assertEqual((self.tw.now, self.tw.sets), ("movie", ["rt"]))

    def test_hands_off_never_touches_the_mode(self):
        self.link.want(None)
        for m in ("movie", "off", "rt", "color"):
            self.tw.now = m
            self.link.check()
            self.assertEqual(self.tw.now, m)
        self.assertEqual(self.tw.sets, [])


class OffStringGetsNoBrightness(unittest.TestCase):
    """On firmware 2.9.1 a brightness write wakes an off string, so an off string gets none, at a start
    or on a reconnect: the level waits for the next on, sent after the mode."""

    def setUp(self):
        log.SINK = lambda *a: None
        self.link = app.StringLink("fir", "127.0.0.1:1", ("127.0.0.1", 1))
        self.link.confirm_waits = (0, 0, 0)
        self.tw = self.link.tw = StubTw()
        self.calls = []
        for name in ("set_mode", "set_brightness"):
            real = getattr(self.tw, name)
            setattr(self.tw, name, (lambda name, real: lambda v: (self.calls.append((name, v)), real(v))[1])(name, real))

    def tearDown(self):
        log.SINK = None

    def test_a_link_with_no_want_yet_sends_nothing(self):
        self.tw.now = "off"
        self.link.set_brightness(100)                 # brightness.json, read before the first control
        for _ in range(3):
            self.link.check()
        self.assertEqual((self.calls, self.tw.now), ([], "off"))

    def test_a_reconnect_while_off_sends_no_brightness_and_no_mode(self):
        self.link.set_brightness(100)
        self.link.want("off")
        self.link.check()
        self.assertEqual((self.tw.now, self.calls), ("off", [("set_mode", "off")]))
        self.tw.down = True                           # the link is lost
        self.link.check()
        self.assertEqual(self.link.state, "lost")
        self.tw.down = False                          # and comes back
        for _ in range(3):
            self.link.check()
        self.assertEqual((self.link.state, self.tw.now, self.calls), ("ok", "off", [("set_mode", "off")]))
        self.link.set_brightness(40)                  # a level set while off: kept, not sent
        self.link.check()
        self.assertEqual((self.tw.now, self.calls[1:], self.link.brightness_set), ("off", [], None))

    def test_hands_off_and_a_string_that_reads_off_gets_no_brightness(self):
        self.tw.now = "off"                           # a person turned it off in the Twinkly app
        self.link.want(None)
        self.link.set_brightness(70)
        self.link.check()
        self.assertEqual((self.tw.now, self.calls), ("off", []))

    def test_on_sets_the_mode_then_the_kept_level(self):
        self.link.set_brightness(100)
        self.link.want("off")
        self.link.check()
        self.link.set_brightness(35)
        self.link.check()
        self.link.want("rt")
        self.link.check()
        self.assertEqual(self.calls, [("set_mode", "off"), ("set_mode", "rt"), ("set_brightness", 35)])
        self.assertEqual((self.tw.now, self.link.brightness_set), ("rt", 35))


class OwnLightsForAPick(unittest.TestCase):
    """own_lights_for: the built-in lights' mode a pick or hold takes when nothing names one."""

    class Rules(object):
        def __init__(self, refused=()):
            self.refused = set(refused)

        def check(self, name, mode):
            return "rule x" if (name, mode) in self.refused or (None, mode) in self.refused else None

    class Progs(object):
        def __init__(self, slots, rules, days=None):
            self.prog = {"slots": slots} if slots is not None else None
            self.rulebook = rules
            self.maker = types.SimpleNamespace(get=lambda: days)

        def for_day(self, day):
            return self.prog, "test", []

    def pick(self, slots, tree, name, refused=(), days=None, never_off=False, now="10:00"):
        return own_lights_for(self.Progs(slots, self.Rules(refused), days), at(now), tree, name, never_off)

    def test_the_order_this_tree_then_any_tree_then_the_first_the_rules_allow_then_off(self):
        S = app.Setting
        slots = [(420, {"spruce": S("A", "twinkle-warm-white"), "cedar": S("B", "steady-multi")}),
                 (540, {"spruce": S("A", "steady-multi")}),
                 (960, {"spruce": S("A", "steady-warm-white"), "fir": S("C", None), "cedar": S("C", "on")})]
        self.assertEqual(self.pick(slots, "spruce", "A"), "steady-multi")           # this tree, latest before now
        self.assertEqual(self.pick(slots, "spruce", "A", now="08:00"), "twinkle-warm-white")
        self.assertEqual(self.pick(slots, "spruce", "A", now="06:00"), "twinkle-warm-white")  # the next one
        self.assertEqual(self.pick(slots, "cedar", "A"), "steady-multi")             # any tree
        self.assertEqual(self.pick(slots, "spruce", "B"), "steady-multi")
        # a slot that pairs none (leave them, or plain on) is no pairing: the first the rules allow
        self.assertEqual(self.pick(slots, "fir", "C"), "steady-warm-white")
        self.assertEqual(self.pick(None, "fir", "C"), "steady-warm-white")        # no program today
        # a pairing the rules now refuse is passed over
        self.assertEqual(self.pick(slots, "spruce", "A", refused=[("A", "steady-multi")]), "twinkle-warm-white")
        self.assertEqual(self.pick(slots, "fir", "D", refused=[("D", "steady-warm-white")]), "steady-multi")
        self.assertEqual(self.pick(slots, "fir", "D", refused=[(None, "steady-warm-white"), (None, "steady-multi")]),
                         "twinkle-warm-white")
        every = [(None, m) for m in looks.CLEAR_MODES]
        self.assertEqual(self.pick(slots, "fir", "D", refused=every), "off")

    def test_the_trees_own_lights_list_and_a_look_marked_on(self):
        days = {"own_lights": {"cedar": ["steady-warm-white", "twinkle-warm-white"], "spruce": ["steady-multi", "off"]}}
        S = app.Setting
        slots = [(420, {"spruce": S("A", "steady-multi"), "fir": S("Z", "off")})]
        self.assertEqual(self.pick(slots, "cedar", "A", days=days), "steady-multi")      # paired on another tree: the list is not asked
        self.assertEqual(self.pick(slots, "cedar", "E", days=days, refused=[("E", "steady-warm-white")]),
                         "twinkle-warm-white")
        self.assertEqual(self.pick(slots, "spruce", "E", days=days), "steady-multi")    # only what the list has
        # a schedule's "off" is a pairing; a look marked "on" never takes off, and ends at plain on
        self.assertEqual(self.pick(slots, "spruce", "Z"), "off")
        self.assertEqual(self.pick(slots, "spruce", "Z", never_off=True), "steady-warm-white")
        self.assertEqual(self.pick(slots, "fir", "D", refused=[(None, m) for m in looks.CLEAR_MODES],
                                   never_off=True), "on")

    def test_the_order_is_data_beside_the_modes(self):
        self.assertEqual(clear_lights.PICK_OWN_LIGHTS, ("steady-warm-white", "steady-multi", "twinkle-warm-white"))
        self.assertTrue(set(clear_lights.PICK_OWN_LIGHTS) <= set(clear_lights.CLEAR_MODES))


class Live(unittest.TestCase):
    """The player running against pretend strings with a clock the test moves."""

    PROGRAM = {"slots": [
        {"at": "08:00", "all": {"look": "Gold Glow", "clear": "twinkle-warm-white"}},
        {"at": "09:00", "fir": "Classic 6 Blink", "spruce": "Leaf Drift Plum"},
        {"at": "11:00", "all": "Red Strings"},
        {"at": "13:00", "all": "off"}],
        "fallback": {"fir": "Harvest Glow", "spruce": "Harvest Glow"}}

    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, "programs"))
        with open(os.path.join(self.root, "programs", "default.json"), "w") as fh:
            json.dump(self.PROGRAM, fh)
        self.fakes = dict((n, PretendString(s.leds)) for n, s in looks.STRINGS.items())
        self.clock = [at("08:00")]
        self._every = link.CHECK_EVERY
        link.CHECK_EVERY = 0.1
        self.player = self.new_player()

    def new_player(self):
        return app.Player(self.root, app.StringLink, hosts=dict((n, f.addr) for n, f in self.fakes.items()),
                          now=lambda: self.clock[0]).start()

    def tearDown(self):
        self.player.stop(saved=False)
        link.CHECK_EVERY = self._every
        for f in self.fakes.values():
            f.close()
        shutil.rmtree(self.root)

    def tree(self, name):
        return self.player.state()["trees"][name]

    def playing(self, fir, spruce, timeout=15):
        ok = wait_for(lambda: self.tree("fir")["look"] == fir and self.tree("spruce")["look"] == spruce
                      and self.tree("fir")["streaming"] == (fir is not None), timeout)
        self.assertTrue(ok, self.player.state()["summary"])

    def no_gap(self, since):
        """No frame went missing: none came later than one and a half times the string's own pace."""
        no_gap(self, dict((n, (f, 1.5 / looks.STRINGS[n].fps)) for n, f in self.fakes.items()), since)

    def test_same_look_on_both_trees_is_in_step(self):
        self.playing("Gold Glow", "Gold Glow")
        self.assertTrue(wait_for(lambda: len(self.fakes["spruce"].frames) > 10))
        fir_tree, spruce_tree = self.player.trees["fir"], self.player.trees["spruce"]
        self.assertEqual(fir_tree.t0, spruce_tree.t0)
        # what arrived is the look built for each string; the Spruce only ever gets even frames
        spruce = looks.find("Gold Glow").build(looks.get_string("spruce"))
        fir = looks.find("Gold Glow").build(looks.get_string("fir"))
        got = [fr for _, fr in self.fakes["spruce"].frames[-10:]]
        idx = [spruce.index(fr) for fr in got]
        self.assertTrue(all(i % 2 == 0 for i in idx), idx)
        self.assertTrue(all(fr in fir for _, fr in self.fakes["fir"].frames[-10:]))
        self.assertEqual((self.fakes["fir"].mode, self.fakes["spruce"].mode), ("rt", "rt"))

    @steady
    def test_a_slot_change_leaves_no_gap(self):
        self.playing("Gold Glow", "Gold Glow")
        t = time.monotonic()
        self.clock[0] = at("08:59", sec=45)        # inside LEAD: the next looks render early
        time.sleep(2)
        self.clock[0] = at("09:00")
        self.playing("Classic 6 Blink", "Leaf Drift Plum")
        time.sleep(2)
        self.no_gap(t)

    @steady
    def test_the_frames_go_on_while_the_control_loop_is_busy(self):
        """It holds the Player's lock while it starts processes and writes files, however long that takes."""
        self.playing("Gold Glow", "Gold Glow")
        t = time.monotonic()
        for _ in range(4):
            with self.player.lock:
                time.sleep(0.6)
            time.sleep(0.1)
        self.no_gap(t)

    def test_a_pause_in_the_program_is_found_on_a_busy_computer_too(self):
        """steady.py lets a late frame pass only when the same thing done again has none."""
        inner, result = Live("test_a_slot_change_leaves_no_gap"), unittest.TestResult()
        self.addCleanup(steady_module.pause(0.1))
        with mock.patch.multiple(steady_module, TRIES=2, BUSY_S=0), mock.patch("sys.stderr", io.StringIO()) as said:
            inner.run(result)
        self.assertEqual((len(result.failures), len(result.errors), said.getvalue().count("held others up")), (1, 0, 2))
        self.assertIn("Late: ", result.failures[0][1])

    def test_only_the_time_this_process_had_no_turn_is_taken_off(self):
        """The clock asked to wake at 10 and at 20 s. The first time it was 0.2 s late while the program computed for 0.15 s."""
        with mock.patch.object(steady_module, "TURNS", [(10.0, 10.2, 0.15), (20.0, 20.2, 0.0)]):
            self.assertAlmostEqual(steady_module.without_a_turn(9.95, 10.21), 0.05)
            self.assertAlmostEqual(steady_module.without_a_turn(19.95, 20.21), 0.2)
            self.assertAlmostEqual(steady_module.without_a_turn(20.1, 20.21), 0.1)
            self.assertEqual(steady_module.without_a_turn(11.0, 19.9), 0)

    def test_a_pick_from_home_assistant_wins_until_the_next_slot(self):
        self.playing("Gold Glow", "Gold Glow")
        self.player.act("fir", "pick", "Ember")
        self.playing("Ember", "Gold Glow")
        self.assertEqual(self.tree("fir")["clear"], "off")      # Ember's built-in lights
        self.clock[0] = at("09:00")
        self.playing("Classic 6 Blink", "Leaf Drift Plum")

    def test_hold_keeps_a_look_across_slots_until_the_program_is_followed(self):
        self.playing("Gold Glow", "Gold Glow")
        self.player.act("spruce", "hold")
        self.assertFalse(self.tree("spruce")["follow"])
        self.clock[0] = at("09:00")
        self.playing("Classic 6 Blink", "Gold Glow")
        self.player.act("spruce", "pick", "Candy Twist")             # a pick while holding changes the hold
        self.clock[0] = at("11:00")
        self.playing("Red Strings", "Candy Twist")
        self.player.act("spruce", "program")
        self.playing("Red Strings", "Red Strings")

    def test_a_hold_survives_a_restart_and_a_gone_look_is_dropped(self):
        """A hold outlasts a restart of the player."""
        self.playing("Gold Glow", "Gold Glow")
        self.player.act("spruce", "hold", "Candy Twist")
        self.player.stop(saved=False)
        with open(os.path.join(self.root, "holds.json")) as fh:
            kept = json.load(fh)
        self.assertEqual(list(kept), ["spruce"])
        self.player = self.new_player()
        self.playing("Gold Glow", "Candy Twist")
        self.assertFalse(self.tree("spruce")["follow"])
        self.player.act("spruce", "program")                       # following again: nothing kept
        with open(os.path.join(self.root, "holds.json")) as fh:
            self.assertEqual(json.load(fh), {})
        self.player.stop(saved=False)
        with open(os.path.join(self.root, "holds.json"), "w") as fh:
            json.dump({"fir": {"look": "No Such Look", "clear": None}}, fh)
        self.player = self.new_player()
        self.assertIsNone(self.player.trees["fir"].hold)

    def restart(self):
        self.player.stop(saved=False)
        self.player = self.new_player()

    # an off by hand ends the next morning
    NIGHT = {"slots": [{"at": "08:00", "all": {"look": "Gold Glow", "clear": "twinkle-warm-white"}, "brightness": 70},
                       {"at": "11:00", "all": "off"}, {"at": "14:00", "all": "Red Strings"},
                       {"at": "15:00", "all": "Ember"}, {"at": "19:00", "all": "Classic Strings"},
                       {"at": "23:00", "all": "off", "brightness": 20}],
             "fallback": {"fir": "Harvest Glow", "spruce": "Harvest Glow", "cedar": "Harvest Glow"}}
    NEXT = DAY + datetime.timedelta(days=1)

    def night_program(self):
        with open(os.path.join(self.root, "programs", "default.json"), "w") as fh:
            json.dump(self.NIGHT, fh)

    def offs(self):
        with open(os.path.join(self.root, "offs.json")) as fh:
            return json.load(fh)

    def start_at(self, when):
        self.clock[0] = when
        self.player = self.new_player()

    def all_three(self, look, why):
        ok = wait_for(lambda: all(self.tree(n)["look"] == look and self.tree(n)["why"] == why
                                  for n in ("fir", "spruce", "cedar")))
        self.assertTrue(ok, self.player.state()["summary"])

    def test_an_off_at_night_ends_at_the_next_mornings_first_look(self):
        """Trees turned off by hand go back to their schedule the next day by themselves."""
        self.night_program()
        self.clock[0] = at("22:10", sec=30)
        self.all_three("Classic Strings", "program")
        for n in ("fir", "spruce", "cedar"):
            self.player.act(n, "off")
        self.all_three(None, "turned off")
        self.assertEqual(self.offs(), dict((n, {"since": "2037-11-10T22:10:30"}) for n in ("fir", "spruce", "cedar")))
        self.clock[0] = at("23:00")
        time.sleep(0.4)
        self.all_three(None, "turned off")
        self.clock[0] = at("07:59", day=self.NEXT, sec=59)
        time.sleep(0.4)
        self.all_three(None, "turned off")
        self.clock[0] = at("08:00", day=self.NEXT)
        self.all_three("Gold Glow", "program")
        for n, mode in (("fir", None), ("spruce", "twinkle-warm-white"), ("cedar", "twinkle-warm-white")):
            # that slot's built-in lights and brightness, as any morning (the Fir's are a plug: plain on)
            self.assertEqual((self.tree(n)["on"], self.tree(n)["clear"], self.tree(n)["clear_mode"],
                              self.tree(n)["brightness"]), (True, "on", mode, 70))
        self.assertTrue(wait_for(lambda: all(f.mode == "rt" for f in self.fakes.values())))
        self.assertEqual(self.offs(), {})

    def test_an_off_in_the_afternoon_lasts_through_the_days_slots_and_a_restart_to_the_next_morning(self):
        self.night_program()
        self.clock[0] = at("14:30")
        self.playing("Red Strings", "Red Strings")
        self.player.act("fir", "off")
        self.assertTrue(wait_for(lambda: self.fakes["fir"].mode == "off"))
        for hhmm, spruce in (("15:00", "Ember"), ("19:00", "Classic Strings")):
            self.clock[0] = at(hhmm)
            self.playing(None, spruce)
            self.assertEqual(self.tree("fir")["why"], "turned off")
        self.clock[0] = at("20:00")
        self.player.act("fir", "program")                         # following the program does not end it
        self.restart()                                           # outlasts a restart
        self.assertEqual((self.tree("fir")["why"], self.fakes["fir"].mode), ("turned off", "off"))
        self.assertEqual(self.offs(), {"fir": {"since": "2037-11-10T14:30:00"}})
        self.clock[0] = at("23:00")
        self.playing(None, None)
        self.clock[0] = at("07:30", day=self.NEXT)
        time.sleep(0.4)
        self.assertEqual(self.tree("fir")["why"], "turned off")
        self.clock[0] = at("08:00", day=self.NEXT)
        self.playing("Gold Glow", "Gold Glow")
        self.assertEqual((self.tree("fir")["why"], self.offs()), ("program", {}))

    def test_an_off_before_the_first_look_ends_at_that_same_mornings_first_look(self):
        self.night_program()
        self.clock[0] = at("00:30", day=self.NEXT)
        self.player.act("fir", "off")
        self.clock[0] = at("07:50", day=self.NEXT)
        self.player.act("spruce", "off")
        self.assertEqual(self.offs(), {"fir": {"since": "2037-11-11T00:30:00"},
                                       "spruce": {"since": "2037-11-11T07:50:00"}})
        time.sleep(0.4)
        self.assertEqual((self.tree("fir")["why"], self.tree("spruce")["why"]), ("turned off", "turned off"))
        self.clock[0] = at("08:00", day=self.NEXT)
        self.playing("Gold Glow", "Gold Glow")
        self.assertEqual(self.offs(), {})

    def test_an_off_whose_morning_passed_while_stopped_ends_on_start(self):
        self.night_program()
        self.clock[0] = at("23:00")
        self.player.act("fir", "off")
        self.player.stop(saved=True)                               # stop leaves it off
        self.assertEqual(self.offs(), {"fir": {"since": "2037-11-10T23:00:00"}})
        self.start_at(at("08:15", day=self.NEXT))
        self.assertEqual((self.tree("fir")["why"], self.on_wants("fir")), ("program", (True, "Gold Glow")))
        self.assertEqual(self.offs(), {})
        self.playing("Gold Glow", "Gold Glow")

    def test_an_off_still_before_its_morning_at_start_stays_off_until_the_first_look(self):
        self.night_program()
        self.clock[0] = at("23:00")
        self.player.act("fir", "off")
        self.player.stop(saved=True)
        self.start_at(at("03:00", day=self.NEXT))
        self.assertEqual(self.tree("fir")["why"], "turned off")
        self.assertEqual(self.offs(), {"fir": {"since": "2037-11-10T23:00:00"}})
        self.clock[0] = at("08:00", day=self.NEXT)
        self.playing("Gold Glow", "Gold Glow")
        self.assertEqual(self.offs(), {})

    def test_a_day_with_no_look_does_not_end_an_off(self):
        self.night_program()
        with open(os.path.join(self.root, "programs", self.NEXT.isoformat() + ".json"), "w") as fh:
            json.dump({"slots": [{"at": "08:00", "all": "off"}]}, fh)
        self.clock[0] = at("22:00")
        self.player.act("fir", "off")
        later = DAY + datetime.timedelta(days=2)
        self.assertEqual(app.day_starts_after(self.player.programs, at("22:00"), "fir"), at("08:00", day=later))
        self.clock[0] = at("12:00", day=self.NEXT)
        time.sleep(0.4)
        self.assertEqual(self.tree("fir")["why"], "turned off")
        self.clock[0] = at("08:00", day=later)
        self.playing("Gold Glow", "Gold Glow")

    # a hold ends like an off, at the next program day's first slot
    def holds(self):
        with open(os.path.join(self.root, "holds.json")) as fh:
            return json.load(fh)

    def test_a_hold_at_22_00_is_still_held_at_06_59_and_ends_at_the_next_days_first_slot(self):
        self.night_program()
        self.clock[0] = at("22:00")
        self.all_three("Classic Strings", "program")
        for n in ("fir", "spruce", "cedar"):
            self.player.act(n, "hold", "Candy Twist")
        self.all_three("Candy Twist", "hold")
        self.assertEqual(dict((n, v["since"]) for n, v in self.holds().items()),
                         dict((n, "2037-11-10T22:00:00") for n in ("fir", "spruce", "cedar")))
        self.clock[0] = at("23:00")                              # the program's off slot: the hold outlasts it
        time.sleep(0.4)
        self.all_three("Candy Twist", "hold")
        self.clock[0] = at("07:59", day=self.NEXT, sec=59)
        time.sleep(0.4)
        self.all_three("Candy Twist", "hold")
        self.assertFalse(any(self.tree(n)["follow"] for n in ("fir", "spruce", "cedar")))
        self.clock[0] = at("08:00", day=self.NEXT)
        self.all_three("Gold Glow", "program")                   # today's program, its first slot
        self.assertTrue(all(self.tree(n)["follow"] for n in ("fir", "spruce", "cedar")))
        self.assertEqual(self.holds(), {})

    def test_a_holds_end_is_the_programs_first_slot_never_a_fixed_time(self):
        self.night_program()
        with open(os.path.join(self.root, "programs", self.NEXT.isoformat() + ".json"), "w") as fh:
            json.dump({"slots": [{"at": "08:30", "all": "Ember"}, {"at": "23:00", "all": "off"}]}, fh)
        self.clock[0] = at("21:00")
        self.player.act("fir", "hold", "Candy Twist")
        self.assertEqual(app.day_starts_after(self.player.programs, at("21:00"), "fir"),
                         at("08:30", day=self.NEXT))
        for hhmm in ("08:00", "08:29"):
            self.clock[0] = at(hhmm, day=self.NEXT)
            time.sleep(0.4)
            self.assertEqual(self.tree("fir")["why"], "hold")
        self.clock[0] = at("08:30", day=self.NEXT)
        self.playing("Ember", "Ember")
        self.assertEqual((self.tree("fir")["why"], self.holds()), ("program", {}))

    def test_a_hold_before_the_first_slot_ends_at_that_same_mornings_first_slot(self):
        self.night_program()
        self.clock[0] = at("06:00", day=self.NEXT)
        self.player.act("fir", "hold", "Candy Twist")
        time.sleep(0.4)
        self.assertEqual(self.tree("fir")["why"], "hold")
        self.clock[0] = at("08:00", day=self.NEXT)
        self.playing("Gold Glow", "Gold Glow")
        self.assertEqual(self.holds(), {})

    def test_a_hold_survives_a_restart_with_its_time_and_one_whose_morning_passed_ends_on_start(self):
        self.night_program()
        self.clock[0] = at("22:00")
        self.player.act("fir", "hold", "Candy Twist")
        self.restart()                                           # outlasts a restart
        self.assertTrue(wait_for(lambda: self.tree("fir")["why"] == "hold"))
        self.assertEqual(self.holds()["fir"]["since"], "2037-11-10T22:00:00")   # not reset by the restart
        self.player.stop(saved=False)
        self.start_at(at("08:15", day=self.NEXT))
        self.assertEqual(self.holds(), {})
        self.playing("Gold Glow", "Gold Glow")
        self.assertEqual(self.tree("fir")["why"], "program")

    def test_a_holds_entry_with_no_time_is_taken_as_made_now(self):
        self.night_program()
        self.player.stop(saved=False)
        with open(os.path.join(self.root, "holds.json"), "w") as fh:
            json.dump({"fir": {"look": "Candy Twist", "clear": None}}, fh)
        self.start_at(at("06:00", day=self.NEXT))
        self.assertEqual(self.holds()["fir"]["since"], "2037-11-11T06:00:00")
        self.assertEqual(self.tree("fir")["why"], "hold")
        self.clock[0] = at("08:00", day=self.NEXT)
        self.playing("Gold Glow", "Gold Glow")
        self.assertEqual(self.holds(), {})

    def test_an_off_ends_on_an_on_a_pick_a_hold_or_the_next_morning(self):
        """An off outlasts slots and a restart, ends at once on an on, a pick or a hold, and never lasts
        past the next morning's first look."""
        with open(os.path.join(self.root, "programs", "default.json"), "w") as fh:
            json.dump({"slots": [{"at": "08:00", "all": "Gold Glow"}, {"at": "14:00", "all": "Red Strings"},
                                 {"at": "15:00", "all": "Ember"}, {"at": "23:00", "all": "off"}]}, fh)
        self.clock[0] = at("14:30")
        self.playing("Red Strings", "Red Strings")
        self.player.act("fir", "off")
        self.assertTrue(wait_for(lambda: self.fakes["fir"].mode == "off"))
        self.assertEqual(self.offs(), {"fir": {"since": "2037-11-10T14:30:00"}})
        self.clock[0] = at("15:00")                              # the next slot: still off
        self.playing(None, "Ember")
        self.restart()                                           # outlasts a restart
        self.playing(None, "Ember")
        self.assertEqual((self.tree("fir")["on"], self.tree("fir")["why"], self.fakes["fir"].mode),
                         (False, "turned off", "off"))
        self.player.act("fir", "on")                              # a person, sooner: the schedule plays
        self.playing("Ember", "Ember")
        self.assertEqual(self.offs(), {})
        self.player.act("spruce", "off")                            # a pick ends an off too
        self.player.act("spruce", "pick", "Gold Glow")
        self.assertEqual(self.tree("spruce")["wanted"], "Gold Glow")
        self.player.act("cedar", "off")                              # and a hold
        self.player.act("cedar", "hold", "Candy Twist")
        self.assertEqual((self.tree("cedar")["wanted"], self.offs()), ("Candy Twist", {}))
        self.clock[0] = at("07:59", day=self.NEXT)               # the hold outlasts the night
        time.sleep(0.4)
        self.assertEqual(self.tree("cedar")["why"], "hold")
        self.clock[0] = at("08:00", day=self.NEXT)               # and ends at the next morning's first slot
        self.assertTrue(wait_for(lambda: self.tree("cedar")["why"] == "program"), self.player.state()["summary"])

    def test_an_offs_entry_with_no_time_is_taken_as_made_now(self):
        self.player.stop(saved=False)
        with open(os.path.join(self.root, "offs.json"), "w") as fh:
            json.dump({"fir": True, "spruce": "last night"}, fh)
        self.start_at(at("10:00"))
        self.playing(None, None)
        self.assertEqual(self.tree("fir")["why"], "turned off")
        self.assertEqual(self.offs(), {"fir": {"since": "2037-11-10T10:00:00"},
                                       "spruce": {"since": "2037-11-10T10:00:00"}})
        self.clock[0] = at("08:00", day=self.NEXT)
        self.playing("Gold Glow", "Gold Glow")
        self.assertEqual(self.offs(), {})

    # on picks up the schedule; stop leaves off trees off
    def on_wants(self, tree):
        st = self.tree(tree)
        return st["on"], st["wanted"]

    def test_on_in_a_slot_with_a_look_plays_it(self):
        self.player.trees["fir"].last_look = "Ember"
        self.player.act("fir", "off")
        self.player.act("fir", "on")
        self.assertEqual(self.on_wants("fir"), (True, "Gold Glow"))
        self.assertEqual(self.tree("fir")["why"], "program")

    def test_on_in_an_off_slot_plays_the_schedule_never_the_last_look(self):
        for t in self.player.trees.values():
            t.last_look = "Ember"
        self.clock[0] = at("13:30")                              # after the day's last look (11:00)
        self.player.act("fir", "off")
        self.player.act("fir", "on")
        self.assertEqual(self.on_wants("fir"), (True, "Red Strings"))
        self.clock[0] = at("06:00")                              # before the first look (08:00)
        self.player.act("spruce", "on")
        self.assertEqual(self.on_wants("spruce"), (True, "Gold Glow"))
        self.assertEqual(self.tree("spruce")["clear"], "on")      # the 08:00 slot's built-in lights
        self.assertEqual(self.tree("spruce")["clear_mode"], "twinkle-warm-white")
        with open(os.path.join(self.root, "programs", "2037-11-10.json"), "w") as fh:   # a day with no look
            json.dump({"slots": [{"at": "08:00", "all": "off"}],
                       "fallback": {"fir": "Harvest Glow", "spruce": "Harvest Glow"}}, fh)
        self.clock[0] = at("12:00")
        self.player.act("fir", "on")
        self.assertEqual(self.on_wants("fir"), (True, "Harvest Glow"))

    def test_on_in_an_off_slot_takes_that_slots_brightness(self):
        with open(os.path.join(self.root, "programs", "default.json"), "w") as fh:
            json.dump({"slots": [{"at": "08:00", "all": "Gold Glow", "brightness": 60},
                                 {"at": "20:00", "all": "off", "brightness": 10}]}, fh)
        self.clock[0] = at("21:00")
        self.assertTrue(wait_for(lambda: self.tree("fir")["brightness"] == 10))
        self.player.act("fir", "on")
        self.assertEqual((self.on_wants("fir"), self.tree("fir")["brightness"]), ((True, "Gold Glow"), 60))
        time.sleep(0.5)                                          # the program does not set it back
        self.assertEqual(self.tree("fir")["brightness"], 60)

    # an off string gets no brightness, at start or on a reconnect
    def test_a_start_with_the_fir_kept_off_sends_the_fir_nothing(self):
        self.playing("Gold Glow", "Gold Glow")
        self.player.stop(saved=False)
        for t in self.player.trees.values():
            t.link.thread.join(5)                     # the old links are done before the fakes are reset
        fir = self.fakes["fir"]
        fir.mode, fir.last_on = "off", "rt"         # off by hand; it was streaming before
        with open(os.path.join(self.root, "offs.json"), "w") as fh:
            json.dump({"fir": True}, fh)
        for f in self.fakes.values():
            f.calls, f.brightness_sets, f.frames = [], [], []
        self.restart()
        self.playing(None, "Gold Glow")
        self.assertTrue(wait_for(lambda: all(self.fakes[n].brightness_sets[-1:] == [100] for n in ("spruce", "cedar"))))
        time.sleep(1.0)                               # several link checks and clock ticks
        self.assertEqual((fir.calls, fir.brightness_sets, fir.frames, fir.mode), ([], [], [], "off"))
        self.assertEqual((self.tree("fir")["why"], self.tree("fir")["brightness_set"]), ("turned off", None))

    def test_on_after_an_off_sets_the_level_with_the_on(self):
        with open(os.path.join(self.root, "programs", "default.json"), "w") as fh:
            json.dump({"slots": [{"at": "08:00", "all": "Gold Glow", "brightness": 60},
                                 {"at": "20:00", "all": "off", "brightness": 10}]}, fh)
        fir = self.fakes["fir"]
        self.assertTrue(wait_for(lambda: fir.brightness == 60 and fir.mode == "rt"))
        self.player.act("fir", "off")
        self.assertTrue(wait_for(lambda: fir.mode == "off"))
        self.player.set_brightness("fir", 30)          # a level set while off: kept, not sent
        time.sleep(0.5)
        self.assertEqual((fir.mode, fir.brightness), ("off", 60))
        fir.calls = []
        self.player.act("fir", "on")
        self.assertTrue(wait_for(lambda: fir.mode == "rt" and fir.brightness == 30))
        paths = [(p, b.get("value", b.get("mode"))) for p, b in fir.calls]
        self.assertEqual(paths, [("/led/mode", "rt"), ("/led/out/brightness", 30)])
        with open(os.path.join(self.root, "brightness.json")) as fh:
            self.assertEqual(json.load(fh)["fir"]["level"], 30)
        self.clock[0] = at("21:00")                   # the program's off, then its level, kept
        self.assertTrue(wait_for(lambda: fir.mode == "off" and self.tree("fir")["brightness"] == 10))
        time.sleep(0.5)
        self.assertEqual((fir.mode, fir.brightness), ("off", 30))
        fir.calls = []
        self.player.act("fir", "on")                   # the schedule's look and that slot's level
        self.assertTrue(wait_for(lambda: fir.mode == "rt" and fir.brightness == 60))
        self.assertEqual([p for p, _ in fir.calls], ["/led/mode", "/led/out/brightness"])
        with open(os.path.join(self.root, "brightness.json")) as fh:
            self.assertEqual(json.load(fh)["fir"]["level"], 60)

    def test_a_hold_survives_off_and_on_and_a_pick_before_the_off_does_not(self):
        self.player.act("spruce", "hold", "Candy Twist")
        self.player.act("spruce", "off")
        self.assertEqual(self.on_wants("spruce"), (False, None))
        self.player.act("spruce", "on")
        self.assertEqual(self.on_wants("spruce"), (True, "Candy Twist"))
        self.player.act("fir", "pick", "Ember")                   # 08:00, a Gold Glow slot
        self.player.act("fir", "off")
        self.player.act("fir", "on")
        self.assertEqual(self.on_wants("fir"), (True, "Gold Glow"))
        self.clock[0] = at("14:00")                              # an off slot: the schedule, not the pick
        self.player.act("fir", "pick", "Ember")
        self.player.act("fir", "off")
        self.player.trees["fir"].manual = self.player.slot          # and nothing from the Twinkly app
        self.player.act("fir", "on")
        self.assertEqual(self.on_wants("fir"), (True, "Red Strings"))
        self.player.act("fir", "pick", "Ember")                   # a pick after the on wins
        self.assertEqual(self.on_wants("fir"), (True, "Ember"))

    def test_stop_leaves_an_off_tree_off(self):
        self.playing("Gold Glow", "Gold Glow")
        self.player.act("fir", "off")
        self.assertTrue(wait_for(lambda: self.fakes["fir"].mode == "off"))
        calls = []
        for n, t in self.player.trees.items():
            real = t.link.tw.set_mode
            t.link.tw.set_mode = (lambda n, real: lambda m: (calls.append((n, m)), real(m))[1])(n, real)
        self.player.stop(saved=True)
        self.assertEqual(sorted(calls), [("cedar", "movie"), ("spruce", "movie")])
        self.assertEqual(self.fakes["fir"].mode, "off")

    def test_no_good_program_leaves_an_off_tree_off(self):
        self.playing("Gold Glow", "Gold Glow")
        self.player.act("fir", "off")
        with open(os.path.join(self.root, "programs", "default.json"), "w") as fh:
            fh.write("{broken")
        self.assertTrue(wait_for(lambda: self.fakes["spruce"].mode == "movie"))
        time.sleep(0.3)
        self.assertEqual((self.fakes["fir"].mode, self.tree("fir")["on"]), ("off", False))

    # drafts, read on every pick or hold (drafts.json in a root with no settings folder)
    def write_drafts(self, *entries):
        with open(os.path.join(self.root, "drafts.json"), "w") as fh:
            json.dump({"drafts": list(entries)}, fh)

    def test_a_draft_plays_by_hold_the_minute_it_is_written(self):
        self.playing("Gold Glow", "Gold Glow")
        with self.assertRaises(ValueError):
            self.player.act("fir", "hold", "Draft Red")
        self.write_drafts({"name": "Draft Red", "style": "blink", "clear_lights": "on",
                           "settings": {"colors": [[255, 0, 0]], "share": 0.1}})
        self.player.act("fir", "hold", "Draft Red")
        self.playing("Draft Red", "Gold Glow")
        self.assertIn("Draft Red", self.player.state()["drafts"])
        self.clock[0] = at("09:00")                                # a hold outlasts the slot
        self.playing("Draft Red", "Leaf Drift Plum")
        want = looks.classic6_blink(looks.get_string("fir"), colors=[looks.RED], share=0.1)
        self.assertTrue(all(fr in want for _, fr in self.fakes["fir"].frames[-5:]))

    def test_a_draft_pick_obeys_the_rules(self):
        shutil.copy(os.path.join(settings.STARTER, "rules.json"), os.path.join(self.root, "rules.json"))
        self.write_drafts({"name": "Flip Red", "style": "repeat", "clear_lights": "slow-switch",
                           "settings": {"colors": [[255, 0, 0]]}})
        with self.assertRaises(ValueError) as cm:
            self.player.act("spruce", "pick", "Flip Red")
        self.assertIn("rule pair-", str(cm.exception))

    def test_off_and_on(self):
        self.playing("Gold Glow", "Gold Glow")
        self.player.act("fir", "off")
        self.assertTrue(wait_for(lambda: self.fakes["fir"].mode == "off"))
        st = self.tree("fir")
        self.assertEqual((st["on"], st["clear"], st["streaming"]), (False, "off", False))
        self.player.act("fir", "on")
        self.playing("Gold Glow", "Gold Glow")
        self.clock[0] = at("13:00")                              # the program turns both off
        self.assertTrue(wait_for(lambda: self.fakes["spruce"].mode == "off"))
        self.player.act("spruce", "on")                             # on when the program says off
        self.assertTrue(wait_for(lambda: self.tree("spruce")["look"] == "Red Strings"))   # 11:00's look
        self.assertTrue(self.tree("spruce")["on"])

    def test_no_frame_is_sent_after_the_string_is_set_off(self):
        events, lock = [], threading.Lock()
        link = self.player.trees["fir"].link
        real_sock, real_set = self.player.sock, link.tw.set_mode

        class Sock(object):
            def sendto(self, b, addr):
                if addr == link.udp:
                    with lock:
                        events.append("frame")
                return real_sock.sendto(b, addr)

            def close(self):
                real_sock.close()

        def set_mode(m):
            with lock:
                events.append("mode " + m)
            return real_set(m)

        self.playing("Gold Glow", "Gold Glow")
        self.player.sock, link.tw.set_mode = Sock(), set_mode
        self.assertTrue(wait_for(lambda: events.count("frame") > 20))
        self.player.act("fir", "off")
        self.assertTrue(wait_for(lambda: self.fakes["fir"].mode == "off"))
        time.sleep(0.5)
        with lock:
            seen = list(events)
        self.assertIn("mode off", seen)
        self.assertNotIn("frame", seen[seen.index("mode off"):])

    def test_a_person_in_the_twinkly_app_wins_until_the_next_slot(self):
        self.playing("Gold Glow", "Gold Glow")
        # rt is read back once after it is set (0.5 s); a pick inside that is set rt again
        self.assertTrue(wait_for(lambda: self.player.trees["spruce"].link._ours))
        self.fakes["spruce"].person_picks("movie")
        self.assertTrue(wait_for(lambda: self.tree("spruce")["why"] == "manual"))
        time.sleep(0.5)
        self.assertEqual(self.fakes["spruce"].mode, "movie")      # left alone
        self.assertFalse(self.tree("spruce")["streaming"])
        self.clock[0] = at("09:00")
        self.playing("Classic 6 Blink", "Leaf Drift Plum")
        self.assertTrue(wait_for(lambda: self.fakes["spruce"].mode == "rt"))

    def test_a_second_login_is_survived(self):
        """Another client logs in to the string: the player logs in again and streams on. (It costs up
        to a check interval of frames, so nothing else should log in to the strings.)"""
        self.playing("Gold Glow", "Gold Glow")
        self.fakes["fir"].intrude()
        n = len(self.fakes["fir"].frames)
        self.assertTrue(wait_for(lambda: len(self.fakes["fir"].frames) > n + 20))
        self.assertEqual(self.tree("fir")["why"], "program")

    def test_stop_puts_each_string_back_on_what_it_did(self):
        self.playing("Gold Glow", "Gold Glow")
        self.player.stop(saved=True)
        for f in self.fakes.values():
            self.assertEqual((f.mode, f.current), ("movie", 0))    # as it was when it was found

    def test_a_look_that_fails_to_render_shows_the_saved_look(self):
        self.playing("Gold Glow", "Gold Glow")
        real = clock.Feed

        class Broken(real):
            def __init__(self, string, look, python=None, drafts_path=None, settings_path=None):
                real.__init__(self, string, look, python="/usr/bin/false")   # a renderer that dies at once
        clock.Feed = Broken
        try:
            self.player.act("fir", "pick", "Ember")
            self.assertTrue(wait_for(lambda: self.fakes["fir"].mode == "movie"))
            self.assertEqual(self.tree("fir")["why"], "render failed")
            self.assertEqual(self.fakes["fir"].current, 0)           # the fallback, never black
            self.assertEqual(self.fakes["spruce"].mode, "rt")           # the other tree plays on
        finally:
            clock.Feed = real
        self.clock[0] = at("09:00")                                    # the next slot tries again
        self.playing("Classic 6 Blink", "Leaf Drift Plum")

    def test_no_good_program_puts_the_strings_on_their_saved_looks(self):
        self.playing("Gold Glow", "Gold Glow")
        with open(os.path.join(self.root, "programs", "default.json"), "w") as fh:
            fh.write("{broken")
        self.assertTrue(wait_for(lambda: all(f.mode == "movie" for f in self.fakes.values())))
        self.assertTrue(any("default.json" in p for p in self.player.state()["problems"]))

    # brightness, and a clear setting on hold and pick
    def post(self, base, path, body=None):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else b"",
                                     headers={"Content-Type": "application/json"}, method="POST")
        return json.load(urllib.request.urlopen(req))

    @steady
    def test_brightness_on_a_streaming_tree_needs_no_login_and_leaves_no_gap(self):
        srv = app.serve_http(self.player, 0)
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        try:
            self.playing("Gold Glow", "Gold Glow")
            self.assertTrue(wait_for(lambda: all(f.brightness_sets == [100] for f in self.fakes.values())))
            time.sleep(0.5)
            logins = dict((n, f.logins) for n, f in self.fakes.items())
            relogins = dict((n, self.tree(n)["relogins"]) for n in self.fakes)
            t = time.monotonic()
            st = self.post(base, "/tree/fir/brightness?level=40")
            self.assertEqual(st["brightness"], 40)
            self.assertTrue(wait_for(lambda: self.fakes["fir"].brightness == 40, 3))
            self.post(base, "/tree/all/brightness", {"level": "25.0"})   # Home Assistant's number entity sends a float
            self.assertTrue(wait_for(lambda: all(f.brightness == 25 for f in self.fakes.values()), 3))
            time.sleep(3)
            for n, f in self.fakes.items():
                self.assertEqual(f.logins, logins[n], "%s: a new login" % n)
                self.assertEqual(self.tree(n)["relogins"], relogins[n])
                self.assertEqual(self.tree(n)["underruns"], 0)
                self.assertEqual((self.tree(n)["brightness"], self.tree(n)["brightness_set"]), (25, 25))
            self.no_gap(t)
            st = json.load(urllib.request.urlopen(base + "/state"))
            self.assertEqual(st["spruce"]["brightness"], 25)
            for path in ("/tree/fir/brightness?level=101", "/tree/fir/brightness?level=x",
                         "/tree/fir/brightness", "/tree/maple/brightness?level=5"):
                with self.subTest(path=path):
                    with self.assertRaises(urllib.error.HTTPError) as cm:
                        self.post(base, path)
                    self.assertEqual(cm.exception.code, 400)
            self.assertEqual(self.fakes["fir"].brightness, 25)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_a_slot_sets_brightness_a_slot_without_leaves_it_and_a_restart_keeps_it(self):
        self.playing("Gold Glow", "Gold Glow")
        prog = json.loads(json.dumps(self.PROGRAM))
        prog["slots"][0]["brightness"] = 60
        prog["slots"].insert(2, {"at": "10:00", "brightness": {"spruce": 30}})
        with open(os.path.join(self.root, "programs", "default.json"), "w") as fh:
            json.dump(prog, fh)
        self.assertTrue(wait_for(lambda: all(f.brightness == 60 for f in self.fakes.values())))
        self.player.set_brightness("fir", 20)                     # the user's level wins until a slot sets one
        self.assertTrue(wait_for(lambda: self.fakes["fir"].brightness == 20, 3))
        self.clock[0] = at("09:00")                             # a slot without brightness: left alone
        self.playing("Classic 6 Blink", "Leaf Drift Plum")
        self.assertEqual((self.fakes["fir"].brightness, self.fakes["spruce"].brightness), (20, 60))
        self.clock[0] = at("10:00")                             # a brightness-only slot: the Spruce only
        self.assertTrue(wait_for(lambda: self.fakes["spruce"].brightness == 30, 3))
        self.assertEqual(self.tree("spruce")["look"], "Leaf Drift Plum")
        self.assertEqual(self.fakes["fir"].brightness, 20)
        # a restart: the same levels, and the 08:00 slot is not applied over the user's level again
        self.player.stop(saved=False)
        sets = len(self.fakes["fir"].brightness_sets)
        self.player = self.new_player()
        self.assertEqual((self.tree("fir")["brightness"], self.tree("spruce")["brightness"],
                          self.tree("cedar")["brightness"]), (20, 30, 60))
        self.assertTrue(wait_for(lambda: self.tree("fir")["brightness_set"] == 20))
        time.sleep(0.5)
        self.assertEqual([f.brightness for f in (self.fakes["fir"], self.fakes["spruce"], self.fakes["cedar"])],
                         [20, 30, 60])
        self.assertEqual(self.fakes["fir"].brightness_sets[sets:], [20])

    def test_hold_and_pick_take_a_clear_setting_checked_by_the_rules(self):
        shutil.copy(os.path.join(settings.STARTER, "rules.json"), os.path.join(self.root, "rules.json"))
        srv = app.serve_http(self.player, 0)
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        try:
            self.playing("Gold Glow", "Gold Glow")
            st = self.post(base, "/tree/spruce/hold", {"look": "Gold Busy Blink", "clear": "steady-warm-white"})
            self.assertEqual((st["wanted"], st["clear"], st["clear_mode"], st["follow"]),
                             ("Gold Busy Blink", "on", "steady-warm-white", False))
            state = json.load(urllib.request.urlopen(base + "/state"))
            self.assertEqual(state["spruce_clear"], "on:" + "steady-warm-white")
            self.playing("Gold Glow", "Gold Busy Blink")
            self.clock[0] = at("09:00")                         # the hold, clear and all, outlasts the slot
            self.playing("Classic 6 Blink", "Gold Busy Blink")
            self.assertEqual(self.tree("spruce")["clear_mode"], "steady-warm-white")
            # a rules-refused pair is refused with the rule's reason, and nothing changes
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.post(base, "/tree/spruce/hold?look=Gold%20Busy%20Blink&clear=slow-switch")
            self.assertEqual(cm.exception.code, 400)
            self.assertIn("rule pair-3", json.load(cm.exception)["error"])
            self.assertEqual(self.tree("spruce")["clear_mode"], "steady-warm-white")
            # pick takes it too (query form); the Fir's plug takes a mode as plain on
            st = self.post(base, "/tree/fir/pick?look=Gold%20Blink&clear=twinkle-warm-white")
            self.assertEqual((st["wanted"], st["clear"], st["clear_mode"]), ("Gold Blink", "on", None))
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.post(base, "/tree/fir/off?clear=on")
            self.assertIn("clear goes with pick or hold", json.load(cm.exception)["error"])
            # a hold with no clear: Classic Flip is "either", so the Cedar's built-in lights take the mode the
            # schedule pairs it with
            self._program(self.PROGRAM["slots"] + [
                {"at": "15:00", "all": {"look": "Classic Flip", "clear": "twinkle-warm-white"}}])
            self.player.act("cedar", "hold", "Classic Flip")
            self.assertEqual((self.tree("cedar")["clear"], self.tree("cedar")["clear_mode"]), ("on", "twinkle-warm-white"))
        finally:
            srv.shutdown()
            srv.server_close()

    def _program(self, slots):
        with open(os.path.join(self.root, "programs", "default.json"), "w") as fh:
            json.dump({"slots": slots, "fallback": self.PROGRAM["fallback"]}, fh)

    def test_a_pick_or_hold_with_no_clear_sets_the_trees_own_lights_too(self):
        """A pick changes the string and the tree's built-in lights together. Classic 4 is "either"; the
        schedule pairs it."""
        shutil.copy(os.path.join(settings.STARTER, "rules.json"), os.path.join(self.root, "rules.json"))
        self._program([
            {"at": "08:00", "all": {"look": "Gold Glow", "clear": "twinkle-warm-white"}},
            {"at": "12:00", "fir": {"look": "Classic 4", "clear": "steady-multi"}},
            {"at": "16:00", "spruce": {"look": "Classic 4", "clear": "steady-warm-white"}},
            {"at": "22:00", "all": "off"}])
        self.playing("Gold Glow", "Gold Glow")
        srv = app.serve_http(self.player, 0)
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        try:
            # no clear in the ask: the Spruce's own 16:00 pairing (not the Fir's 12:00 one)
            st = self.post(base, "/tree/spruce/pick?look=Classic%204")
            self.assertEqual((st["wanted"], st["clear"], st["clear_mode"]), ("Classic 4", "on", "steady-warm-white"))
            state = json.load(urllib.request.urlopen(base + "/state"))
            self.assertEqual(state["spruce_clear"], "on:" + "steady-warm-white")
            # no slot pairs it on the Cedar: the pairing on any tree (the Fir's at 12:00)
            st = self.post(base, "/tree/cedar/pick?look=Classic%204")
            self.assertEqual((st["clear"], st["clear_mode"]), ("on", "steady-multi"))
            # a look the schedule never pairs: the first mode the rules accept
            st = self.post(base, "/tree/spruce/pick?look=Ice%20Blue")
            self.assertEqual((st["clear"], st["clear_mode"]), ("on", "steady-warm-white"))
            # a clear in the ask still wins
            st = self.post(base, "/tree/spruce/pick?look=Classic%204&clear=off")
            self.assertEqual((st["clear"], st["clear_mode"]), ("off", None))
            self.assertEqual(json.load(urllib.request.urlopen(base + "/state"))["spruce_clear"], "off")
            # hold, the same three
            st = self.post(base, "/tree/spruce/hold?look=Classic%204")
            self.assertEqual((st["clear"], st["clear_mode"], st["follow"]), ("on", "steady-warm-white", False))
            st = self.post(base, "/tree/spruce/hold?look=Ice%20Blue")
            self.assertEqual((st["clear"], st["clear_mode"]), ("on", "steady-warm-white"))
            st = self.post(base, "/tree/spruce/hold?look=Classic%204&clear=off")
            self.assertEqual((st["clear"], st["clear_mode"]), ("off", None))
            # a hold naming no look holds what plays, with the schedule's pairing for it
            self.player.act("fir", "pick", "Classic 4")
            self.playing("Classic 4", "Classic 4")
            self.player.act("fir", "hold")
            self.assertEqual((self.tree("fir")["wanted"], self.tree("fir")["clear"]), ("Classic 4", "on"))
            # a look whose own clear_lights names its mode or off is unchanged: Ember is "off"
            self.assertEqual(self.post(base, "/tree/spruce/pick?look=Ember")["clear"], "off")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_the_http_api(self):
        srv = app.serve_http(self.player, 0)
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        try:
            self.playing("Gold Glow", "Gold Glow")
            st = json.load(urllib.request.urlopen(base + "/state"))
            self.assertEqual(st["fir"]["look"], "Gold Glow")
            self.assertIn("Starry Night", st["looks"])
            self.assertIn("fir: Gold Glow (program)", st["summary"])
            # the built-in lights: a mode on the Spruce, plain on for the Fir's plug, one flat value each
            self.assertEqual((st["spruce"]["clear"], st["spruce"]["clear_mode"]), ("on", "twinkle-warm-white"))
            self.assertEqual((st["fir"]["clear"], st["fir"]["clear_mode"]), ("on", None))
            self.assertEqual((st["fir_clear"], st["spruce_clear"]), ("on", "on:twinkle-warm-white"))
            self.assertEqual((st["fir"]["clear_entity"], st["spruce"]["clear_entity"]),
                             ("switch.fir_lights", "light.spruce_lights"))
            req = urllib.request.Request(base + "/tree/spruce/pick", data=b'{"look": "Ember"}',
                                         headers={"Content-Type": "application/json"}, method="POST")
            self.assertEqual(json.load(urllib.request.urlopen(req))["wanted"], "Ember")
            st = json.load(urllib.request.urlopen(base + "/state"))
            self.assertEqual(st["spruce_clear"], "off")          # Ember's built-in lights
            req = urllib.request.Request(base + "/tree/spruce/pick?look=Nope", data=b"", method="POST")
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(req)
            self.assertEqual(cm.exception.code, 400)
            self.assertEqual(urllib.request.urlopen(base + "/health").status, 200)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
