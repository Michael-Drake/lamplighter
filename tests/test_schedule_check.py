"""The schedule check (schedule_check.py): each tree's color theme by measurement, the seasons and the
built-in lights' modes rule, and where they bite (`lamplighter check`, the player's program, a pick or hold).

Nothing here talks to a real string.
"""
import contextlib, datetime, io, json, os, shutil, tempfile, unittest

from lamplighter import app
from lamplighter.engine import library
from lamplighter.engine import looks
from lamplighter.engine import rules
from lamplighter.engine import schedule_check
from lamplighter.engine import settings

STARTER = settings.STARTER
A_DAY = datetime.date(2037, 12, 10)
RED_DAY = ("Candle Strings", "Red Steady Mix", "Red Blinkers", "Red Gold", "Red Sparks Long", "Candle Blink",
           "Red Yellow Wink", "Red Dark Fill", "Red Strings", "Red Toggle")


def read(path):
    with open(path) as fh:
        return json.load(fh)


def write(path, doc):
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=1)


def mostly_red_cedar(folder):
    """Give the Cedar in settings `folder` a strict red theme: caps on green, blue and pink, red and candle
    looks preferred, and one other a day."""
    path = os.path.join(folder, "trees.json")
    doc = read(path)
    next(t for t in doc["trees"] if t["name"] == "cedar")["theme"] = {
        "at_most": {"green": 0.2, "blue": 0.25, "purple/pink": 0.25},
        "prefer": {"mostly": ["red", "candle/warm white"], "mostly_share": 0.5,
                   "forbid": ["green", "blue", "purple/pink"], "at_most": {"gold/yellow": 0.5}},
        "others_a_day": 1, "always": ["Classic Strings"]}
    write(path, doc)


def make_root():
    """A player root whose settings are the starter set, with a strict red theme on the Cedar and no made days:
    the program files play."""
    root = tempfile.mkdtemp()
    folder = os.path.join(root, "settings")
    shutil.copytree(STARTER, folder)
    os.remove(os.path.join(folder, "days.json"))
    mostly_red_cedar(folder)
    return root


def program(*slots):
    return {"slots": [dict(s) for s in slots], "fallback": {"cedar": "Red Steady Mix"}}


class Root(unittest.TestCase):
    def setUp(self):
        self.root = make_root()
        self.folder = os.path.join(self.root, "settings")
        self.progs_dir = os.path.join(self.folder, "programs")

    def tearDown(self):
        shutil.rmtree(self.root)
        library.load(STARTER)

    def only(self, name, doc):
        """The programs folder holds just this file (and a plain default)."""
        for f in os.listdir(self.progs_dir):
            os.remove(os.path.join(self.progs_dir, f))
        write(os.path.join(self.progs_dir, "default.json"), {"slots": [{"at": "08:00", "fir": "Classic 4"}]})
        write(os.path.join(self.progs_dir, name), doc)

    def check_cli(self, day):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = app.main(["check", "--root", self.root, day])
        return code, out.getvalue()


class Measuring(Root):
    def test_red_sparkles_measures_green_and_red_or_candle_looks_measure_so(self):
        ck = schedule_check.Checker(self.root)
        mk = ck.makeups("cedar", ["Red Sparkles", "Red Sparks Long", "Red Gold", "Candle Strings", "Ember"])
        self.assertGreater(mk["Red Sparkles"]["green"], 0.5)          # a green tree with red sparkles
        self.assertGreater(mk["Red Sparks Long"]["red"], 0.95)
        self.assertAlmostEqual(mk["Red Gold"]["gold/yellow"], 0.5, places=2)
        self.assertGreater(mk["Candle Strings"]["candle/warm white"], 0.95)
        self.assertGreater(mk["Ember"].get("red", 0) + mk["Ember"].get("orange", 0), 0.95)

    def test_a_makeup_is_cached_per_look_settings_and_tree_and_a_retuned_family_measures_again(self):
        ck = schedule_check.Checker(self.root)
        first = ck.makeups("cedar", ["Red Gold"])["Red Gold"]
        self.assertTrue(os.path.exists(os.path.join(self.root, schedule_check.CACHE_FILE)))
        ck2 = schedule_check.Checker(self.root, python="/usr/bin/false")   # cannot measure: the cache must answer
        self.assertEqual(ck2.makeups("cedar", ["Red Gold"])["Red Gold"], first)
        self.assertEqual(ck2.makeups("fir", ["Red Gold"]), {})              # another tree is another key
        self.assertTrue(any("not measured" in n for n in ck2.notes))
        c = read(os.path.join(self.folder, "colors.json"))                   # gold counted as red
        c["families"]["families"] = [f for f in c["families"]["families"] if f["name"] != "gold/yellow"]
        c["families"]["families"][2]["hue"] = [[352, 360], [0, 70]]
        write(os.path.join(self.folder, "colors.json"), c)
        ck3 = schedule_check.Checker(self.root)
        self.assertEqual(ck3.makeups("cedar", ["Red Gold"])["Red Gold"], {"red": 1.0})

    def test_a_color_falls_in_the_first_family_that_fits(self):
        fams = schedule_check.parse_families(read(os.path.join(STARTER, "colors.json"))["families"])
        named = settings.load_colors(STARTER)[0]
        want = {"red": "red", "green": "green", "blue": "blue", "orange": "orange", "gold": "gold/yellow",
                "classic gold": "gold/yellow", "yellow": "gold/yellow", "candle": "candle/warm white",
                "white": "candle/warm white", "pure white": "white", "pink": "purple/pink", "purple": "purple/pink"}
        for name, fam in want.items():
            self.assertEqual(schedule_check.family_of(named[name], fams), fam, name)
        self.assertIsNone(schedule_check.family_of((10, 0, 0), fams))         # under lit_min: not lit


class Theme(Root):
    def test_a_green_look_with_red_in_its_name_fails_on_a_red_tree_and_a_red_one_passes(self):
        self.only("from-2037-11-27.json", program(
            {"at": "13:00", "cedar": {"look": "Red Gold", "clear": "steady-warm-white"}},
            {"at": "14:30", "cedar": {"look": "Red Sparkles", "clear": "twinkle-warm-white"}}))
        code, out = self.check_cli("2037-12-10")
        self.assertEqual(code, 1)
        fails = [ln for ln in out.splitlines() if ln.startswith("FAILS")]
        self.assertEqual(len(fails), 1, out)
        self.assertRegex(fails[0], r"Red Sparkles on cedar at 14:30: 9\d% green; cedar allows at most 20%$")
        self.only("from-2037-11-27.json", program(
            {"at": "13:00", "cedar": {"look": "Red Gold", "clear": "steady-warm-white"}},
            {"at": "14:30", "cedar": {"look": "Red Sparks Long", "clear": "twinkle-warm-white"}}))
        code, out = self.check_cli("2037-12-10")
        self.assertEqual(code, 0, out)

    def test_a_whole_red_day_passes_and_every_look_was_measured(self):
        self.only("from-2037-11-27.json", program(*[
            {"at": "%02d:00" % (7 + n), "cedar": {"look": lk, "clear": "steady-warm-white"}} for n, lk in enumerate(RED_DAY)]))
        code, out = self.check_cli("2037-12-10")
        self.assertEqual(code, 0, out)
        self.assertNotIn("FAILS", out)
        self.assertIn("plays from-2037-11-27.json", out)
        progs = app.Programs(self.root)
        prog, name, problems = progs.for_day(A_DAY)
        self.assertEqual((name, problems), ("from-2037-11-27.json", []))
        mk = progs.checker.makeups("cedar", list(RED_DAY))
        self.assertEqual(sorted(mk), sorted(RED_DAY))

    def test_the_theme_is_a_setting_re_read_without_a_restart(self):
        ck = schedule_check.Checker(self.root)
        self.assertEqual(ck.check_slot("cedar", "Red Gold", A_DAY), [])
        t = read(os.path.join(self.folder, "trees.json"))
        next(x for x in t["trees"] if x["name"] == "cedar")["theme"]["at_most"]["gold/yellow"] = 0.3
        write(os.path.join(self.folder, "trees.json"), t)
        os.utime(os.path.join(self.folder, "trees.json"), (1, 1))          # a change the key sees for sure
        self.assertEqual(ck.check_slot("cedar", "Red Gold", A_DAY), ["50% gold/yellow; cedar allows at most 30%"])
        self.assertEqual(ck.check_slot("fir", "Red Sparkles", A_DAY), [])  # the Fir has no theme

    def test_a_bad_theme_is_a_settings_problem(self):
        t = read(os.path.join(self.folder, "trees.json"))
        next(x for x in t["trees"] if x["name"] == "cedar")["theme"]["forbid"] = ["teal"]
        write(os.path.join(self.folder, "trees.json"), t)
        self.assertTrue(any("no color family teal" in p for p in settings.check(self.folder)))


class Seasons(Root):
    def seasons(self):
        return schedule_check.parse_seasons(read(os.path.join(STARTER, "seasons.json")))

    def test_fall_runs_to_thanksgiving_and_christmas_from_the_day_after_to_jan_6(self):
        s = self.seasons()
        d = datetime.date
        self.assertEqual(schedule_check.span(s["fall"], d(2037, 10, 1)), (d(2037, 9, 15), d(2037, 11, 26)))
        self.assertEqual(schedule_check.span(s["christmas"], d(2037, 12, 10)), (d(2037, 11, 27), d(2038, 1, 6)))
        self.assertEqual(schedule_check.span(s["christmas"], d(2038, 1, 3)), (d(2037, 11, 27), d(2038, 1, 6)))
        self.assertEqual(schedule_check.span(s["fall"], d(2038, 11, 25)), (d(2038, 9, 15), d(2038, 11, 25)))
        self.assertTrue(schedule_check.in_season(s["fall"], d(2037, 11, 26)))     # Thanksgiving itself
        self.assertFalse(schedule_check.in_season(s["fall"], d(2037, 11, 27)))
        self.assertFalse(schedule_check.in_season(s["fall"], d(2037, 9, 14)))
        self.assertFalse(schedule_check.in_season(s["christmas"], d(2038, 1, 7)))

    def test_the_fall_looks_carry_the_fall_tag(self):
        doc = read(os.path.join(STARTER, "looks.json"))
        fall = sorted(e["name"] for e in doc["looks"] if e.get("season") == "fall")
        self.assertEqual(fall, sorted(["Ember", "Harvest Glow", "Harvest Twist", "Falling Leaves", "Leaf Drift Pine",
                                       "Leaf Drift Plum", "Leaf Drift Dark"]))

    def test_a_fall_look_fails_after_thanksgiving_and_an_untagged_look_plays_any_season(self):
        self.only("from-2037-09-01.json", program(
            {"at": "21:00", "fir": {"look": "Harvest Glow", "clear": "off"}},
            {"at": "22:30", "cedar": {"look": "Ember", "clear": "off"}, "fir": "Classic 4"}))
        code, out = self.check_cli("2037-11-01")
        self.assertEqual(code, 0, out)
        code, out = self.check_cli("2037-12-10")
        self.assertEqual(code, 1)
        fails = [ln for ln in out.splitlines() if ln.startswith("FAILS")]
        self.assertEqual(len(fails), 2, out)
        self.assertIn("Harvest Glow on fir at 21:00: a fall look, and 2037-12-10 is not in fall (Sep 15 to Nov 26)",
                      fails[0])
        self.assertIn("Ember on cedar at 22:30: a fall look", fails[1])

    def test_a_season_no_season_file_names_is_a_settings_problem(self):
        doc = read(os.path.join(self.folder, "looks.json"))
        next(e for e in doc["looks"] if e["name"] == "Ember")["season"] = "winter"
        write(os.path.join(self.folder, "looks.json"), doc)
        self.assertTrue(any("season 'winter'" in p for p in settings.check(self.folder)))


class OwnLights(Root):
    def test_only_steady_multi_steady_warm_white_twinkle_warm_white_on_and_off(self):
        rb = rules.load(os.path.join(STARTER, "rules.json"))
        rule = next(r for r in rb.rules if r["id"] == "own-1")
        self.assertTrue(rule["said"])
        for mode in looks.CLEAR_MODES:
            why = rb.check("Classic 4", mode) or ""
            if mode in ("steady-multi", "steady-warm-white", "twinkle-warm-white"):
                self.assertNotIn("rule own-1", why, mode)
            else:
                self.assertTrue(why.startswith("rule own-1") or why.startswith("rule pair-3"), (mode, why))
        self.assertIn("rule own-1", rb.check("Gold Glow", "slow-fade-warm-white"))
        for v in ("on", "off", None):
            self.assertIsNone(rb.check("Classic 4", v))

    def test_check_lists_every_failure_rules_theme_and_season(self):
        self.only("from-2037-11-27.json", program(
            {"at": "09:00", "fir": {"look": "Gold Glow", "clear": "slow-fade-warm-white"}},
            {"at": "14:30", "cedar": {"look": "Red Sparkles", "clear": "twinkle-warm-white"}},
            {"at": "22:30", "cedar": {"look": "Ember", "clear": "off"}}))
        code, out = self.check_cli("2037-12-10")
        self.assertEqual(code, 1)
        fails = [ln for ln in out.splitlines() if ln.startswith("FAILS")]
        self.assertEqual(len(fails), 3, out)
        self.assertIn("Gold Glow on fir at 09:00 (clear slow-fade-warm-white): rule own-1", fails[0])
        self.assertIn("Red Sparkles on cedar at 14:30", fails[1])
        self.assertIn("Ember on cedar at 22:30", fails[2])


class WhereItBites(Root):
    def hosts(self):
        return dict((n, ("127.0.0.1:9", ("127.0.0.1", 9))) for n in looks.STRINGS)

    def test_an_edit_that_fails_keeps_the_last_good_program_and_says_why(self):
        good = program({"at": "08:00", "cedar": {"look": "Red Gold", "clear": "steady-warm-white"}})
        self.only("from-2037-11-27.json", good)
        progs = app.Programs(self.root)
        prog, name, problems = progs.for_day(A_DAY)
        self.assertEqual((name, problems), ("from-2037-11-27.json", []))
        path = os.path.join(self.progs_dir, "from-2037-11-27.json")
        write(path, program({"at": "08:00", "cedar": {"look": "Red Sparkles", "clear": "twinkle-warm-white"}}))
        os.utime(path, (2, 2))
        prog2, name2, problems2 = progs.for_day(A_DAY)
        self.assertIs(prog2, prog)                                       # the trees keep the last good one
        self.assertEqual(name2, "from-2037-11-27.json")
        self.assertTrue(any("refused: Red Sparkles on cedar at 08:00" in p and "green" in p for p in problems2), problems2)
        self.assertTrue(any("last good version" in p for p in problems2))

    def test_the_player_will_not_play_a_failing_program_and_state_says_why(self):
        self.only("from-2037-11-27.json", program({"at": "08:00", "cedar": {"look": "Red Sparkles", "clear": "twinkle-warm-white"}}))
        player = app.Player(self.root, app.StringLink, hosts=self.hosts(), now=lambda: datetime.datetime(2037, 12, 10, 15, 0))
        player.control()
        st = player.state()
        self.assertEqual(st["program"], "default.json")                  # never the failing file (no good one yet)
        self.assertTrue(any("Red Sparkles on cedar at 08:00" in p for p in st["problems"]), st["problems"])
        for f in list(player.cues):
            for feed in f.feeds.values():
                feed.close()

    def test_a_pick_or_hold_that_breaks_the_theme_or_season_plays_with_a_warning(self):
        self.only("from-2037-11-27.json", program({"at": "08:00", "all": {"look": "Red Gold", "clear": "steady-warm-white"}}))
        player = app.Player(self.root, app.StringLink, hosts=self.hosts(), now=lambda: datetime.datetime(2037, 12, 10, 15, 0))
        try:
            player.control()
            got = player.act("cedar", "pick", "Red Sparkles")
            self.assertEqual(got["wanted"], "Red Sparkles")
            self.assertIn("Red Sparkles on cedar:", got["warning"])
            self.assertIn("green; cedar allows at most 20%", got["warning"])
            self.assertTrue(any("Red Sparkles on cedar:" in p for p in player.state()["problems"]))
            got = player.act("cedar", "hold", "Ember", clear="off")
            self.assertEqual(got["wanted"], "Ember")
            self.assertIn("a fall look", got["warning"])
            got = player.act("cedar", "hold", "Red Sparks Long")
            self.assertIsNone(got["warning"])
            self.assertFalse(any("on cedar:" in p for p in player.state()["problems"]))
            got = player.act("fir", "pick", "Red Sparkles")                # no theme on the Fir
            self.assertIsNone(got["warning"])
        finally:
            for c in list(player.cues):
                for feed in c.feeds.values():
                    feed.close()


if __name__ == "__main__":
    unittest.main()
