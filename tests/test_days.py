"""The day maker (day_maker.py): a different day on the trees every day, and playing only the staples.

Every number is a setting (days.json, trees.json, seasons.json, looks.json): the Settings class changes
each in a temp folder and the made days follow. Nothing here talks to a real string.
"""
import contextlib, datetime, hashlib, io, json, os, shutil, tempfile, unittest, urllib.request

from lamplighter import app
from lamplighter.engine import day_maker
from lamplighter.engine import library
from lamplighter.engine import looks
from lamplighter.engine import schedule_check
from lamplighter.engine import settings
from lamplighter.pages import book, site
from tests import tastes
from tests.test_schedule_check import mostly_red_cedar, read

FIRST_DAY = datetime.date(2037, 12, 11)
WEEK = [FIRST_DAY + datetime.timedelta(days=n) for n in range(7)]
TREES = list(looks.STRINGS)
WARM = {}           # the measured makeups, made once for the module (keyed by what they measure)


def write(path, doc):
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=1)
    os.utime(path, (1, 1))         # a change the settings key sees for sure


def make_settings(root):
    """The starter set in root/settings, with what these tests count on: days made from FIRST_DAY on (a
    from-file plays before that), only staples on one evening, and a Cedar with a strict red theme."""
    folder = os.path.join(root, "settings")
    shutil.copytree(settings.STARTER, folder)
    days = read(os.path.join(folder, "days.json"))
    days.update({"from": "2037-12-11", "staples_only": [{"date": "2037-12-19", "from": "17:00"}]})
    days["own_lights"]["cedar"] = ["steady-warm-white", "twinkle-warm-white"]
    write(os.path.join(folder, "days.json"), days)
    write(os.path.join(folder, "programs", "from-2037-11-27.json"),
          {"slots": [{"at": "08:00", "all": "Red Gold"}, {"at": "23:00", "all": "off"}]})
    tastes.give(folder)
    mostly_red_cedar(folder)


def setUpModule():
    root = tempfile.mkdtemp()
    make_settings(root)
    library.load(os.path.join(root, "settings"))
    app.Programs(root).maker.plan(FIRST_DAY)               # measures every look on the Cedar once
    WARM["dir"] = root
    WARM["cache"] = os.path.join(root, schedule_check.CACHE_FILE)


def tearDownModule():
    shutil.rmtree(WARM["dir"], ignore_errors=True)
    library.load(settings.STARTER)


def make_root():
    root = tempfile.mkdtemp()
    make_settings(root)
    shutil.copy(WARM["cache"], os.path.join(root, schedule_check.CACHE_FILE))
    return root


def hm(m):
    return "%02d:%02d" % (m // 60, m % 60)


class Root(unittest.TestCase):
    def setUp(self):
        self.root = make_root()
        self.folder = os.path.join(self.root, "settings")
        library.load(self.folder)

    def tearDown(self):
        shutil.rmtree(self.root)
        library.load(settings.STARTER)

    def days_doc(self):
        return read(os.path.join(self.folder, "days.json"))

    def set_days(self, change):
        d = self.days_doc()
        change(d)
        write(os.path.join(self.folder, "days.json"), d)

    def edit(self, name, change):
        d = read(os.path.join(self.folder, name))
        change(d)
        write(os.path.join(self.folder, name), d)

    def week(self, days=WEEK):
        """{day: (name, [(minute, {tree: Setting})])} as the player plays them."""
        progs = app.Programs(self.root)
        out = {}
        for d in days:
            prog, name, problems = progs.for_day(d)
            self.assertEqual([p for p in problems if "refused" in p], [], (d, problems))
            out[d] = (name, prog["slots"])
        return out

    @staticmethod
    def regular(slots):
        """The slots before the ending (the last two: the ending, then off)."""
        return slots[:-2]


class AChaserWithNothingUnderIt(Root):
    def test_it_is_left_out_of_the_day_and_the_day_is_still_made(self):
        # a hand edit that loses the look underneath must cost the chaser, never the day
        under = {"name": "Under It", "style": "repeat", "status": "draft", "settings": {"colors": ["red", "gold"]}}
        self.edit("looks.json", lambda l: l["looks"].extend([under, {
            "name": "Chaser Over It", "style": "chaser over", "status": "kept", "settings": {"over": "Under It", "count": 2}}]))

        def in_the_pool():
            maker = app.Programs(self.root).maker
            maker.get()
            return "Chaser Over It" in [n for n, _ in maker.pools(FIRST_DAY, "fir")["prefer"]]
        self.assertTrue(in_the_pool())
        self.edit("looks.json", lambda l: l.update(looks=[e for e in l["looks"] if e["name"] != "Under It"]))
        self.assertFalse(in_the_pool())
        for e in self.week().values():
            self.assertTrue(e[0].startswith("days.json"), e[0])
            self.assertNotIn("Chaser Over It", [s.look for _, t in e[1] for s in t.values()])


class AWeek(Root):
    def test_seven_days_print_and_each_passes(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = app.main(["days", "--root", self.root, "--from", "2037-12-11", "-n", "7"])
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(out.getvalue().count("check: passes"), 7, out.getvalue())
        self.assertEqual(out.getvalue().count("all=Classic Strings (off)"), 7)

    def test_no_tree_has_the_same_look_at_the_same_time_two_days_running(self):
        w = self.week()
        for a, b in zip(WEEK, WEEK[1:]):
            for m, trees in self.regular(w[b][1]):
                for t, st in trees.items():
                    near = [m2 for m2, t2 in self.regular(w[a][1]) if t in t2 and t2[t].look == st.look]
                    self.assertFalse([m2 for m2 in near if abs(m2 - m) <= 120],
                                     "%s on %s at %s on %s, and near it on %s" % (st.look, t, hm(m), b, a))

    def test_slot_times_differ_day_to_day(self):
        w = self.week()
        starts = [tuple(m for m, _ in w[d][1]) for d in WEEK]
        for a, b in zip(starts, starts[1:]):
            self.assertNotEqual(a, b)
        self.assertGreater(len(set(len(s) for s in starts)), 1, "how many slots varies too")
        for d in WEEK:
            reg = [m for m, _ in self.regular(w[d][1])]
            end = w[d][1][-2][0]
            self.assertEqual(reg[0], 8 * 60)                     # on at 08:00
            for x, y in zip(reg, reg[1:] + [end]):
                self.assertTrue(45 <= y - x <= 150, (d, hm(x), hm(y)))

    def test_every_day_ends_with_the_ending_on_every_tree_until_off(self):
        w = self.week()
        for d in WEEK:
            name, slots = w[d]
            self.assertEqual(name, "days.json %s" % d.isoformat())
            (m_end, end), (m_off, off) = slots[-2], slots[-1]
            self.assertTrue(22 * 60 <= m_end <= 22 * 60 + 30, hm(m_end))
            self.assertEqual(dict((t, (s.look, s.clear)) for t, s in end.items()),
                             dict((t, ("Classic Strings", "off")) for t in TREES))
            self.assertEqual(m_off, 23 * 60)
            self.assertTrue(all(s.look is None for s in off.values()))

    def test_no_look_back_to_back_a_wide_share_of_the_looks_and_few_shared_slots(self):
        self.set_days(lambda d: d.update(staples_only=[]))       # in step, two trees share looks on purpose
        w = self.week()
        progs = app.Programs(self.root)
        for t in TREES:
            seen, slots = set(), 0
            for d in WEEK:
                prev = None
                for m, trees in w[d][1][:-1]:              # the ending included: its look is not just before it
                    lk = trees[t].look
                    self.assertNotEqual(lk, prev, "%s back to back on %s at %s on %s" % (lk, t, hm(m), d))
                    prev = lk
                for m, trees in self.regular(w[d][1]):
                    seen.add(trees[t].look)
                    slots += 1
            pool = progs.maker.pools(FIRST_DAY, t)
            size = len(pool["prefer"]) + (len(pool["other"]) if t != "cedar" else 0)
            want = min(size, slots) * 0.75
            self.assertGreaterEqual(len(seen), want, "%s played %d of %d looks in %d slots" % (t, len(seen), size, slots))
        for d in WEEK:
            shared = [m for m, trees in self.regular(w[d][1])
                      if len(set(s.look for s in trees.values())) < len(trees)]
            self.assertLessEqual(len(shared), 2, (d, [hm(m) for m in shared]))


class Cedar(Root):
    def test_red_and_candle_fill_most_of_the_day_at_most_one_other_never_green_heavy(self):
        w = self.week()
        ck = schedule_check.Checker(self.root)
        for d in WEEK:
            looks_ = [trees["cedar"].look for m, trees in self.regular(w[d][1])
                      if trees["cedar"].look not in Staples.LISTS["cedar"]]      # a staple plays whatever the theme prefers
            verdicts = [ck.theme_verdict("cedar", lk)[0] for lk in looks_]
            self.assertLessEqual(verdicts.count("other"), 1, (d, looks_))
            self.assertEqual(verdicts.count("prefer"), len(looks_) - verdicts.count("other"), (d, looks_))
            self.assertNotIn("Classic Strings", looks_)          # always: for the ending, not drawn into the day
            mks = ck.makeups("cedar", looks_)
            for lk in looks_:
                self.assertLessEqual(mks[lk].get("green", 0), 0.2, lk)
                red = mks[lk].get("red", 0) + mks[lk].get("candle/warm white", 0)
                if ck.theme_verdict("cedar", lk)[0] == "prefer":
                    self.assertGreaterEqual(red, 0.5, lk)
            for m, trees in self.regular(w[d][1]):
                self.assertIn(trees["cedar"].clear, ("steady-warm-white", "twinkle-warm-white"))

    def test_a_day_with_two_others_fails_the_check(self):
        progs = app.Programs(self.root)
        prog = app.parse_program({"slots": [
            {"at": "08:00", "cedar": {"look": "Gold Blink", "clear": "steady-warm-white"}},
            {"at": "09:00", "cedar": {"look": "Gold Toggle", "clear": "steady-warm-white"}},
            {"at": "11:00", "cedar": {"look": "Red Gold", "clear": "steady-warm-white"}},
            {"at": "22:30", "all": {"look": "Classic Strings", "clear": "off"}}]})
        fails = progs.failures(prog, FIRST_DAY)
        self.assertEqual(len(fails), 1, fails)
        self.assertIn("Gold Toggle on cedar at 09:00: not a look cedar prefers", fails[0])


class StarryNight(Root):
    def test_it_sits_out_the_days_before_christmas_and_is_back_the_day_after(self):
        days = [FIRST_DAY + datetime.timedelta(days=n) for n in range(8)]
        w = self.week(days)
        for d in days:
            for m, trees in w[d][1]:
                self.assertNotIn("Starry Night", [s.look for s in trees.values()], d)
        ck = schedule_check.Checker(self.root)
        self.assertIn("sits out before-christmas", ck.season_whys("Starry Night", datetime.date(2037, 12, 25))[0])
        self.assertEqual(ck.season_whys("Starry Night", datetime.date(2037, 12, 26)), [])
        self.assertEqual(ck.season_whys("Starry Night", datetime.date(2037, 10, 15)), [])
        maker = app.Programs(self.root).maker
        maker.get()
        self.assertIn("Starry Night", [n for n, _ in maker.pools(datetime.date(2037, 12, 26), "fir")["prefer"]])
        self.assertNotIn("Starry Night", [n for n, _ in maker.pools(datetime.date(2037, 12, 25), "fir")["prefer"]])

    def test_a_fall_look_is_not_drawn_after_thanksgiving(self):
        ck = schedule_check.Checker(self.root)
        self.assertIn("a fall look", ck.season_whys("Ember", datetime.date(2037, 12, 13))[0])
        maker = app.Programs(self.root).maker
        maker.get()
        for t in TREES:
            self.assertNotIn("Ember", [n for n, _ in maker.pools(datetime.date(2037, 12, 13), t)["prefer"]])


class SameDay(Root):
    def test_the_same_date_always_makes_the_same_day(self):
        a = app.Programs(self.root).maker.program(datetime.date(2037, 12, 16))
        fresh = app.Programs(self.root).maker
        for d in WEEK:                                  # made in another order, by another maker
            fresh.plan(d)
        self.assertEqual(fresh.program(datetime.date(2037, 12, 16)), a)
        self.assertNotEqual(fresh.program(datetime.date(2037, 12, 15)), a)

    def test_a_dated_program_file_still_wins(self):
        write(os.path.join(self.folder, "programs", "2037-12-13.json"),
              {"slots": [{"at": "08:00", "all": "Red Gold"}, {"at": "23:00", "all": "off"}]})
        progs = app.Programs(self.root)
        self.assertEqual(progs.for_day(datetime.date(2037, 12, 13))[1], "2037-12-13.json")
        self.assertEqual(progs.for_day(datetime.date(2037, 12, 14))[1], "days.json 2037-12-14")
        self.assertEqual(progs.for_day(datetime.date(2037, 12, 10))[1], "from-2037-11-27.json")   # before from

    def test_the_schedule_check_passes_the_next_14_days(self):
        progs = app.Programs(self.root)
        self.assertEqual(day_maker.report(progs, FIRST_DAY, 14, io.StringIO()), 0)

    def test_so_it_does_with_the_starter_set_as_it_comes(self):
        for name in ("trees.json", "days.json"):
            doc = read(os.path.join(settings.STARTER, name))
            if name == "days.json":
                doc["from"] = "2037-12-11"
            write(os.path.join(self.folder, name), doc)
        self.assertEqual(day_maker.report(app.Programs(self.root), FIRST_DAY, 14, io.StringIO()), 0)

    def test_holds_and_offs_end_at_the_made_days_first_slot(self):
        progs = app.Programs(self.root)
        made = datetime.datetime(2037, 12, 12, 21, 0)
        self.assertEqual(app.day_starts_after(progs, made, "cedar"), datetime.datetime(2037, 12, 13, 8, 0))

    def test_a_bad_days_json_falls_to_the_files_and_says_why(self):
        self.set_days(lambda d: d["slots"].update(shortest=500))
        prog, name, problems = app.Programs(self.root).for_day(FIRST_DAY)
        self.assertEqual(name, "from-2037-11-27.json")
        self.assertTrue(any(p.startswith("days.json 2037-12-11: days.json slots longest") for p in problems), problems)
        self.assertTrue(any("slots longest" in p for p in settings.check(self.folder)))


BOOK_WORDS = {"today": "Today", "tomorrow": "Tomorrow", "staples": "Often on the {tree}: {looks}.",
              "staples_only": "Nothing else on the {tree} from {time}."}


class TheBook(Root):
    def setUp(self):
        super(TheBook, self).setUp()
        self.edit("book.json", lambda b: b["day"].update(BOOK_WORDS))

    def test_the_book_shows_today_and_tomorrow_from_the_day_maker(self):
        old = os.environ.get("LAMPLIGHTER_MEASURE_CACHE")
        os.environ["LAMPLIGHTER_MEASURE_CACHE"] = os.path.join(self.root, schedule_check.CACHE_FILE)
        try:
            d = book.doc(self.folder, drafts=[], day=datetime.date(2037, 12, 12))
        finally:
            if old is None:
                os.environ.pop("LAMPLIGHTER_MEASURE_CACHE")
            else:
                os.environ["LAMPLIGHTER_MEASURE_CACHE"] = old
        days = d["day"]["days"]
        self.assertEqual([x["file"] for x in days], ["days.json 2037-12-12", "days.json 2037-12-13"])
        self.assertTrue(days[0]["title"].startswith("Today, Saturday December 12"), days[0]["title"])
        self.assertTrue(days[1]["title"].startswith("Tomorrow, Sunday December 13"), days[1]["title"])
        progs = app.Programs(self.root)
        for x, day in zip(days, (datetime.date(2037, 12, 12), datetime.date(2037, 12, 13))):
            slots = progs.for_day(day)[0]["slots"]
            self.assertEqual(len(x["slots"]), len(slots))
            self.assertEqual(x["slots"][-2]["trees"][0]["look"], "Classic Strings")
            self.assertEqual(x["slots"][0]["trees"][0]["look"], slots[0][1][x["slots"][0]["trees"][0]["tree"]].look)


class Settings(Root):
    """Each setting changed in the settings folder, and the made days follow."""

    def test_on_and_off(self):
        self.set_days(lambda d: (d["on"].update(at="08:15"), d["off"].update(at="23:45")))
        for d, (_, slots) in self.week(WEEK[:3]).items():
            self.assertEqual(slots[0][0], 8 * 60 + 15)
            self.assertEqual(slots[-1][0], 23 * 60 + 45)

    def test_the_ending_look_mode_and_window(self):
        self.edit("trees.json", lambda t: next(x for x in t["trees"] if x["name"] == "cedar")["theme"].update(
            always=["Alt Strings"]))
        self.set_days(lambda d: d["ending"].update({"look": "Alt Strings", "from": "21:00", "to": "21:00"}))
        for d, (_, slots) in self.week(WEEK[:3]).items():
            m, end = slots[-2]
            self.assertEqual(m, 21 * 60)
            self.assertEqual(set(s.look for s in end.values()), {"Alt Strings"})
        self.set_days(lambda d: d["ending"].update({"look": "Classic 4", "clear": "steady-multi"}))
        self.edit("trees.json", lambda t: next(x for x in t["trees"] if x["name"] == "cedar")["theme"].update(
            always=["Classic 4"]))
        _, slots = self.week(WEEK[:1])[FIRST_DAY]
        self.assertEqual(set((s.look, s.clear) for s in slots[-2][1].values()), {("Classic 4", "steady-multi")})

    def test_slot_lengths(self):
        self.set_days(lambda d: (d["slots"].update(shortest=60, longest=60, step=60),
                                 d["ending"].update({"from": "22:00", "to": "22:00"})))
        for d, (_, slots) in self.week(WEEK[:3]).items():
            starts = [m for m, _ in slots[:-1]]
            self.assertEqual(starts, list(range(8 * 60, 22 * 60 + 1, 60)))

    def test_the_next_day_window(self):
        self.set_days(lambda d: d["repeats"].update(next_day_within=24 * 60))
        w = self.week(WEEK[:3])
        for a, b in zip(WEEK[:2], WEEK[1:3]):
            for t in ("fir", "spruce"):        # their pools are far bigger than two days' slots
                had = set(tr[t].look for m, tr in self.regular(w[a][1]))
                got = set(tr[t].look for m, tr in self.regular(w[b][1]))
                self.assertEqual(had & got, set(), (t, b))

    def test_back_to_back(self):
        keep = ["Red Gold", "Red Toggle"]
        names = [e["name"] for e in read(os.path.join(self.folder, "looks.json"))["looks"]]
        self.set_days(lambda d: d["leave_out"].update(looks=[n for n in names if n not in keep + ["Classic Strings"]]))
        _, slots = self.week(WEEK[:1])[FIRST_DAY]
        for t in TREES:
            seq = [tr[t].look for m, tr in self.regular(slots)]
            self.assertTrue(all(x != y for x, y in zip(seq, seq[1:])), (t, seq))
        self.set_days(lambda d: d["repeats"].update(back_to_back=True))
        seqs = [[tr[t].look for m, tr in self.regular(self.week(WEEK[:1])[FIRST_DAY][1])] for t in TREES]
        self.assertTrue(any(x == y for seq in seqs for x, y in zip(seq, seq[1:])), seqs)

    def test_the_spread_over_a_week(self):
        seven = self.week()
        for t in ("fir", "spruce"):
            n = {}
            for d in WEEK:
                for m, tr in self.regular(seven[d][1]):
                    if tr[t].look not in Staples.LISTS[t]:      # a staple plays more often
                        n[tr[t].look] = n.get(tr[t].look, 0) + 1
            self.assertLessEqual(max(n.values()) - min(n.values()), 2, (t, n))
        self.set_days(lambda d: d["spread"].update(days=1))
        self.assertNotEqual(self.week(), seven)

    def test_shared_slots(self):
        self.set_days(lambda d: d["shared"].update(most_a_day=0))
        self.set_days(lambda d: d.update(staples_only=[]))       # in step, two trees share looks on purpose
        for d, (_, slots) in self.week().items():
            for m, tr in self.regular(slots):
                self.assertEqual(len(set(s.look for s in tr.values())), len(tr), (d, hm(m)))

    def test_a_themes_others_a_day_and_prefer(self):
        ck = schedule_check.Checker(self.root)
        self.set_days(lambda d: d["staples"].pop("cedar"))     # a staple plays whatever the theme prefers
        self.edit("trees.json", lambda t: next(x for x in t["trees"] if x["name"] == "cedar")["theme"].update(
            others_a_day=0))
        for d, (_, slots) in self.week(WEEK[:3]).items():
            self.assertEqual([tr["cedar"].look for m, tr in self.regular(slots)
                              if ck.theme_verdict("cedar", tr["cedar"].look)[0] == "other"], [], d)
        self.edit("trees.json", lambda t: next(x for x in t["trees"] if x["name"] == "cedar")["theme"].update(
            others_a_day=2))
        ck = schedule_check.Checker(self.root)
        for d, (_, slots) in self.week(WEEK[:3]).items():
            self.assertEqual(len([1 for m, tr in self.regular(slots)
                                  if ck.theme_verdict("cedar", tr["cedar"].look)[0] == "other"]), 2, d)
        self.edit("trees.json", lambda t: next(x for x in t["trees"] if x["name"] == "cedar")["theme"]["prefer"].update(
            mostly=["candle/warm white"], mostly_share=0.9))
        for d, (_, slots) in self.week(WEEK[:2]).items():
            cedar = [tr["cedar"].look for m, tr in self.regular(slots)]
            self.assertGreaterEqual(sum(1 for lk in cedar if lk.startswith("Candle") or lk == "Classic Candle"),
                                    len(cedar) - 2, cedar)

    def test_a_looks_season_skips(self):
        self.edit("looks.json", lambda l: next(e for e in l["looks"] if e["name"] == "Starry Night").pop("skips"))
        maker = app.Programs(self.root).maker
        maker.get()
        self.assertIn("Starry Night", [n for n, _ in maker.pools(datetime.date(2037, 12, 13), "fir")["prefer"]])
        self.assertIn("Gold Glow", [n for n, _ in maker.pools(datetime.date(2037, 12, 13), "fir")["prefer"]])
        self.edit("looks.json", lambda l: next(e for e in l["looks"] if e["name"] == "Gold Glow").update(
            skips=["before-christmas"]))
        maker.get()
        self.assertNotIn("Gold Glow", [n for n, _ in maker.pools(datetime.date(2037, 12, 13), "fir")["prefer"]])

    def test_own_lights_and_leave_out_and_from(self):
        self.set_days(lambda d: (d["own_lights"].update(cedar=["twinkle-warm-white"]),
                                 d["leave_out"]["looks"].append("Red Gold"), d.update({"from": "2037-12-13"})))
        w = self.week(WEEK[:4])
        self.assertEqual(w[WEEK[1]][0], "from-2037-11-27.json")
        for d in WEEK[2:4]:
            for m, tr in self.regular(w[d][1]):
                self.assertEqual(tr["cedar"].clear, "twinkle-warm-white")
                self.assertNotIn("Red Gold", [s.look for s in tr.values()])


class Staples(Root):
    """A tree's regulars: in its rotation with its other looks but more often, and on some days all it plays."""
    RED = ["Holly Wink Red", "Holly Gold Red2", "Red Gold Blink2", "White Gold Red", "Warm Pop Red"]
    LISTS = {"fir": ["Classic 4", "Candy Twist", "Warm Mix Blink", "Gold Sparkle", "Red Gold"], "cedar": RED,
             "spruce": ["Holly Gold Wink", "Holly Gold Red", "Red Gold Blink", "White On Gold", "Warm Pop"]}
    DAYS = [FIRST_DAY + datetime.timedelta(days=n) for n in range(28)]
    PARTY = datetime.date(2037, 12, 19)

    def staple(self, **trees):
        self.set_days(lambda d: d.update(staples=trees))

    def only(self, *entries):
        self.set_days(lambda d: d.update(staples_only=list(entries)))

    def test_the_examples_staples(self):
        d = self.days_doc()
        self.assertEqual(dict((t, d["staples"][t]["looks"]) for t in TREES), self.LISTS)
        self.assertIs(d["staples"]["in_step"], True)
        self.assertEqual(settings.check(self.folder), [])

    def test_the_draw_is_the_same_from_one_version_to_the_next(self):
        # the made days are drawn from the date, so a digest of them changes only when the draw does (or the
        # looks it draws from: a look added to the starter set later is left out here)
        self.edit("looks.json", lambda l: l.update(looks=[e for e in l["looks"] if e["number"] <= 91]))
        self.set_days(lambda d: (d.pop("staples"), d.pop("staples_only")))
        want = "1e972d54b1d89cbc720749f88a6a0cf50fbe20ddf6c6e8ee0889a4015853feb4"
        self.assertEqual(self.digest(), want)
        self.set_days(lambda d: d.update(staples={}, staples_only=[]))           # empty is the same as absent
        self.assertEqual(self.digest(), want)

    def digest(self):
        maker = app.Programs(self.root).maker
        docs = [maker.program(d) for d in self.DAYS]
        return hashlib.sha256(json.dumps([d["slots"] for d in docs], sort_keys=True).encode()).hexdigest()

    def counts(self, w, tree):
        n = {}
        for _, slots in w.values():
            for m, tr in self.regular(slots):
                n[tr[tree].look] = n.get(tr[tree].look, 0) + 1
        return n

    def test_each_staple_plays_more_often_than_the_average_other_look(self):
        self.only()                                      # the weight alone
        w = self.week(self.DAYS)
        maker = app.Programs(self.root).maker
        maker.get()
        for t in TREES:
            n, pool = self.counts(w, t), maker.pools(FIRST_DAY, t)
            # the looks in its rotation (a look outside the Cedar's prefer has one slot a day between them all)
            others = [lk for lk, _ in pool["prefer"] if lk not in self.LISTS[t]]
            average = sum(n.get(lk, 0) for lk in others) / float(len(others))
            for lk in self.LISTS[t]:
                self.assertGreater(n.get(lk, 0), average, (t, lk, n))
            share = sum(n[lk] for lk in self.LISTS[t]) / float(len(self.LISTS[t])) / average
            self.assertTrue(1.2 < share < 2.2, (t, share))

    def test_a_heavier_weight_plays_more(self):
        self.only()
        st = self.days_doc()["staples"]
        sums = []
        for weight in (1, 3):
            st["spruce"]["weight"] = weight
            self.staple(**st)
            n = self.counts(self.week(self.DAYS), "spruce")
            sums.append(sum(n.get(lk, 0) for lk in self.LISTS["spruce"]))
        self.assertGreater(sums[1], sums[0] * 2)

    def test_the_other_rules_hold_on_all_28_days(self):
        w = self.week(self.DAYS)
        for a, b in zip([None] + self.DAYS, self.DAYS):
            slots = w[b][1]
            for t in TREES:
                seq = [(m, tr[t].look) for m, tr in slots[:-1] if t in tr]
                self.assertTrue(all(x[1] != y[1] for x, y in zip(seq, seq[1:])), (b, t, seq))
                for m, lk in seq[:-1] if a else ():
                    self.assertEqual([hm(m2) for m2, tr2 in self.regular(w[a][1]) if t in tr2 and
                                      tr2[t].look == lk and abs(m2 - m) <= 120], [], (b, t, hm(m), lk))
            # trees in step on that evening may show the same looks on purpose
            shared = [m for m, tr in self.regular(slots) if len(set(s.look for s in tr.values())) < len(tr)
                      and not (b == self.PARTY and m >= 17 * 60)]
            self.assertLessEqual(len(shared), 2, b)
            self.assertEqual(set(s.look for s in slots[-2][1].values()), {"Classic Strings"})

    def test_a_staples_only_day_from_17_00_is_only_staples_then_the_ending(self):
        prog, name, problems = app.Programs(self.root).for_day(self.PARTY)
        self.assertEqual((name, problems), ("days.json 2037-12-19", []))
        for t in TREES:
            seq = [(m, tr[t].look) for m, tr in prog["slots"] if t in tr]
            late = [(m, lk) for m, lk in seq if m >= 17 * 60]
            self.assertEqual(late[0][0], 17 * 60)
            self.assertEqual([lk for _, lk in late[-2:]], ["Classic Strings", None])
            self.assertLessEqual(set(lk for _, lk in late[:-2]), set(self.LISTS[t]))
            self.assertGreaterEqual(len(set(lk for _, lk in late[:-2])), 2)
            self.assertGreater(len(set(lk for m, lk in seq if m < 17 * 60) - set(self.LISTS[t])), 2, "a normal day before")
        self.assertEqual(len([n for n in prog["notes"] if "only its staples from 17:00" in n]), 3)

    def test_in_step_every_tree_is_on_the_same_place_of_its_own_list(self):
        prog = app.Programs(self.root).for_day(self.PARTY)[0]
        late = [tr for m, tr in self.regular(prog["slots"]) if m >= 17 * 60]
        self.assertGreaterEqual(len(late), 4)
        for tr in late:
            k = self.LISTS["spruce"].index(tr["spruce"].look)
            self.assertEqual([tr[t].look for t in ("cedar", "fir")], [self.LISTS[t][k] for t in ("cedar", "fir")])
        self.set_days(lambda d: d["staples"].update(in_step=False))       # each tree draws its own
        prog = app.Programs(self.root).for_day(self.PARTY)[0]
        late = [tr for m, tr in self.regular(prog["slots"]) if m >= 17 * 60]
        self.assertTrue(any(self.RED[self.LISTS["spruce"].index(tr["spruce"].look)] != tr["cedar"].look for tr in late))

    def test_a_tree_that_joins_later_joins_the_step(self):
        self.only({"date": "2037-12-19", "from": "15:00", "trees": ["spruce", "cedar"]},
                  {"date": "2037-12-19", "from": "18:01", "trees": ["fir"]})
        prog, _, problems = app.Programs(self.root).for_day(self.PARTY)
        self.assertEqual(problems, [])
        now = {}
        for m, tr in self.regular(prog["slots"]):
            now.update((t, st.look) for t, st in tr.items())
            if m >= 18 * 60 + 1:
                k = self.LISTS["spruce"].index(now["spruce"])
                self.assertEqual((now["cedar"], now["fir"]), (self.LISTS["cedar"][k], self.LISTS["fir"][k]), hm(m))
        self.assertIn(18 * 60 + 1, [m for m, _ in prog["slots"]])

    def test_a_staple_one_tree_cannot_play_drops_its_place_from_the_steps(self):
        self.set_days(lambda d: d["leave_out"]["looks"].append("White Gold Red"))
        prog = app.Programs(self.root).for_day(self.PARTY)[0]
        late = [tr for m, tr in self.regular(prog["slots"]) if m >= 17 * 60]
        self.assertNotIn("White On Gold", [tr["spruce"].look for tr in late])
        for tr in late:
            self.assertEqual(self.RED[self.LISTS["spruce"].index(tr["spruce"].look)], tr["cedar"].look)

    def test_ending_false_plays_staples_until_off_and_no_from_is_the_whole_day(self):
        self.only({"date": "2037-12-13", "trees": ["spruce"], "ending": False})
        prog, _, problems = app.Programs(self.root).for_day(datetime.date(2037, 12, 13))
        self.assertEqual(problems, [])
        spruce = [tr["spruce"].look for _, tr in prog["slots"] if "spruce" in tr]
        self.assertLessEqual(set(spruce[:-1]), set(self.LISTS["spruce"]))
        self.assertIsNone(spruce[-1])
        self.assertEqual(prog["slots"][0][0], 8 * 60)
        self.assertTrue(all(x != y for x, y in zip(spruce, spruce[1:])), spruce)
        for t in ("fir", "cedar"):
            self.assertEqual([tr[t].look for _, tr in prog["slots"] if t in tr][-2:], ["Classic Strings", None])

    def test_a_tree_with_no_staples_keeps_its_rotation_and_a_note_says_so(self):
        st = self.days_doc()["staples"]
        st.pop("fir")
        self.staple(**st)
        prog, _, problems = app.Programs(self.root).for_day(self.PARTY)
        self.assertEqual(problems, [])
        self.assertIn("fir has no staples that can play: it keeps its normal rotation", prog["notes"])
        self.assertGreater(len(set(tr["fir"].look for m, tr in self.regular(prog["slots"])
                                   if m > 17 * 60 and "fir" in tr) - set(self.LISTS["fir"])), 0)

    def test_a_program_file_on_a_staples_only_day_is_a_problem(self):
        write(os.path.join(self.folder, "programs", "2037-12-19.json"),
              {"slots": [{"at": "08:00", "all": "Red Gold"}, {"at": "23:00", "all": "off"}]})
        self.assertEqual(app.Programs(self.root).for_day(self.PARTY)[2],
                         ["days.json staples_only 2037-12-19: 2037-12-19.json plays that day instead, so it is not staples only"])

    def test_one_staple_alone_plays_on(self):
        self.staple(spruce={"looks": ["Holly Gold Red"]})
        prog, _, problems = app.Programs(self.root).for_day(self.PARTY)
        self.assertEqual(problems, [])
        self.assertEqual([tr["spruce"].look for m, tr in prog["slots"] if m >= 17 * 60 and "spruce" in tr],
                         ["Holly Gold Red", "Classic Strings", None])

    def test_a_missing_staple_is_a_problem_and_the_day_is_made_without_it(self):
        self.staple(spruce={"looks": ["No Such Look", "Holly Gold Red"]})
        progs = app.Programs(self.root)
        prog, name, problems = progs.for_day(FIRST_DAY)
        self.assertEqual((name, problems), ("days.json 2037-12-11", [
            "days.json staples spruce: there is no look called 'No Such Look'; the day is made without it"]))
        self.assertIn("days.json staples spruce: there is no look called 'No Such Look'", settings.check(self.folder))
        self.assertTrue(all("spruce" in tr for _, tr in prog["slots"]))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(app.main(["check", "--root", self.root, "2037-12-11"]), 1)
        self.assertIn("there is no look called 'No Such Look'", out.getvalue())

    def test_not_kept_out_of_season_refused_and_left_out_staples(self):
        self.staple(spruce={"looks": ["On Trial", "Ember", "Orange Solid"]}, cedar={"looks": ["Red Sparkles"]})
        self.edit("looks.json", lambda l: l["looks"].append({"name": "On Trial", "style": "repeat", "status": "draft",
                                                             "settings": {"colors": ["orange"]}}))
        prog, name, problems = app.Programs(self.root).for_day(FIRST_DAY)
        self.assertEqual((name, len(problems)), ("days.json 2037-12-11", 4), problems)
        for want in ("On Trial is not a kept look", "a fall look", "Orange Solid is in leave_out too",
                     "staples cedar: Red Sparkles"):
            self.assertTrue(any(want in p for p in problems), (want, problems))

    def test_a_staple_outside_the_themes_prefer_is_one_of_its_looks(self):
        self.staple(cedar={"looks": ["Holly Gold Red", "Gold Toggle"], "weight": 5})
        self.only({"date": "2037-12-11", "from": "12:00", "trees": ["cedar"]})
        self.week(self.DAYS[:7])                         # week() fails on any refused slot (others_a_day)

    def test_a_bad_section_names_its_entry(self):
        look = ["Holly Gold Red"]
        for bad, want in (({"spruce": {"looks": []}}, "staples spruce looks"),
                          ({"spruce": {"looks": look * 2}}, "staples spruce looks"),
                          ({"spruce": {"looks": look, "slots": 1}}, "staples spruce"),
                          ({"spruce": {"looks": look, "weight": 0.5}}, "staples spruce weight"),
                          ({"spruce": {"looks": look, "weight": True}}, "staples spruce weight"), ({"in_step": "yes"}, "staples in_step")):
            self.staple(**bad)
            self.assertTrue(any("days.json " + want in p for p in settings.check(self.folder)), bad)
        self.staple()
        day = {"date": "2037-12-19"}
        for bad, want in (({}, "entry 1 date"), ({"date": "12-24"}, "entry 1 date"), (dict(day, **{"from": "4pm"}), "entry 1 from"),
                          (dict(day, **{"from": "23:45"}), "entry 1 from"), (dict(day, trees="cedar"), "entry 1 trees"),
                          (dict(day, trees=[]), "entry 1 trees"), (dict(day, ending="no"), "entry 1 ending"),
                          (dict(day, until="22:00"), "entry 1")):
            self.only(bad)
            self.assertTrue(any("days.json staples_only " + want in p for p in settings.check(self.folder)),
                            (bad, settings.check(self.folder)))
        self.only(day, dict(day, trees=["cedar"]))
        self.assertTrue(any("cedar is in two entries" in p for p in settings.check(self.folder)))

    def test_the_book_says_which_looks_are_staples_and_when_only_they_play(self):
        self.edit("book.json", lambda b: b["day"].update(BOOK_WORDS))
        maker = day_maker.maker_for(self.folder)
        maker.checker.cache_path = os.path.join(self.root, schedule_check.CACHE_FILE)
        about = lambda day: book.doc(self.folder, drafts=[], day=day)["day"]["days"][0]["about"]   # noqa: E731
        self.assertIn("Often on the Fir: %s." % ", ".join(self.LISTS["fir"]), about(FIRST_DAY))
        self.assertNotIn("Nothing else", about(FIRST_DAY))
        self.assertIn("Nothing else on the Spruce from 5:00 pm.", about(self.PARTY))
        self.assertNotIn("Often on", about(datetime.date(2037, 12, 3)))        # a program file's day
        self.set_days(lambda d: (d.pop("staples"), d.pop("staples_only")))
        self.assertNotIn("Often on", about(FIRST_DAY))


class PlayTheStaples(Root):
    """POST /tree/<tree|all>/staples: only the tree's staples for the rest of the day. The real player's control
    pass on a clock the test moves; no string is reached."""

    def setUp(self):
        super(PlayTheStaples, self).setUp()
        self.set_days(lambda d: d.update(staples_only=[]))
        self.clock = [datetime.datetime(2037, 12, 12, 14, 0)]
        self.player = self.make()

    def make(self):
        c = app.Player(self.root, app.StringLink, hosts=dict((t, ("127.0.0.1:1", ("127.0.0.1", 9))) for t in TREES),
                       now=lambda: self.clock[0])
        c._spawn = lambda tree, look, **kw: FakeFeed()         # nothing renders
        c.control()
        return c

    def tearDown(self):
        self.player.stop(saved=False)
        super(PlayTheStaples, self).tearDown()

    def day(self, tree, until=(23, 45), step=15):
        """[(HH:MM, wanted, why)] from now, every `step` minutes."""
        out = []
        end = self.clock[0].replace(hour=until[0], minute=until[1])
        while self.clock[0] <= end:
            self.player.control()
            t = self.player.trees[tree]
            out.append((self.clock[0].strftime("%H:%M"), t.desired.look, t.why))
            self.clock[0] += datetime.timedelta(minutes=step)
        return out

    def test_the_rest_of_the_day_is_only_staples_then_the_ending_then_the_schedule(self):
        got = self.player.act("spruce", "staples")
        self.assertEqual((got["why"], got["follow"]), ("staples", False))
        self.assertIn(got["wanted"], Staples.LISTS["spruce"])
        seen = self.day("spruce")
        self.assertEqual(set(w for _, _, w in seen), {"staples"})
        looks_ = [lk for _, lk, _ in seen]
        self.assertLessEqual(set(looks_), set(Staples.LISTS["spruce"]) | {"Classic Strings", None})
        self.assertGreaterEqual(len(set(looks_) & set(Staples.LISTS["spruce"])), 3)
        self.assertEqual((looks_[-1], looks_[-6]), (None, "Classic Strings"))         # off, and before it the ending
        self.assertEqual(self.player.trees["cedar"].why, "program")
        self.assertTrue(any("spruce plays only its staples since 14:00" in n for n in self.player.state()["notes"]))
        self.clock[0] = datetime.datetime(2037, 12, 13, 7, 59)
        self.player.control()
        self.assertEqual(self.player.trees["spruce"].why, "staples")
        self.clock[0] = datetime.datetime(2037, 12, 13, 8, 0)                          # the next morning's first slot
        self.player.control()
        self.assertEqual(self.player.trees["spruce"].why, "program")
        self.assertEqual(self.player.state()["notes"], [])

    def test_program_undoes_it(self):
        before = self.player.trees["spruce"].desired
        self.player.act("spruce", "staples")
        got = self.player.act("spruce", "program")
        self.assertEqual((got["why"], got["follow"], got["wanted"]), ("program", True, before.look))

    def test_all_and_a_tree_with_none(self):
        self.set_days(lambda d: d["staples"].pop("fir"))
        got = self.player.act("all", "staples")
        self.assertEqual(dict((t, got[t]["why"]) for t in TREES), {"fir": "program", "spruce": "staples", "cedar": "staples"})
        self.assertIn("fir has no staples that can play: it keeps its normal rotation", self.player.state()["notes"])
        with self.assertRaises(ValueError):
            self.player.act("fir", "staples")
        got = self.player.act("all", "program")
        self.assertEqual(set(got[t]["why"] for t in TREES), {"program"})

    def test_trees_asked_one_after_another_play_in_step(self):
        self.player.act("spruce", "staples")
        self.clock[0] += datetime.timedelta(minutes=1)
        self.player.act("cedar", "staples")
        self.clock[0] += datetime.timedelta(minutes=90)
        self.player.act("fir", "staples")
        while self.clock[0].hour < 22:
            self.player.control()
            spruce, cedar, fir = (self.player.trees[t].desired.look for t in ("spruce", "cedar", "fir"))
            self.assertEqual([Staples.LISTS[t].index(lk) for t, lk in (("cedar", cedar), ("fir", fir))],
                             [Staples.LISTS["spruce"].index(spruce)] * 2, self.clock[0])
            self.clock[0] += datetime.timedelta(minutes=10)

    def test_asked_on_a_staples_only_day_it_stays_with_the_day(self):
        self.set_days(lambda d: d.update(staples_only=[{"date": "2037-12-12", "from": "17:00"}]))
        self.player.act("spruce", "staples")
        self.clock[0] = datetime.datetime(2037, 12, 12, 20, 0)
        self.player.control()
        spruce, cedar = (self.player.trees[t].desired.look for t in ("spruce", "cedar"))
        self.assertEqual(cedar, Staples.RED[Staples.LISTS["spruce"].index(spruce)])

    def test_a_pick_wins_until_the_next_slot_and_a_hold_ends_it(self):
        self.player.act("spruce", "staples")
        self.assertEqual(self.player.act("spruce", "pick", "Candy Twist")["wanted"], "Candy Twist")
        self.assertEqual(self.day("spruce")[-8][2], "staples")
        self.player.act("spruce", "hold", "Candy Twist")
        self.assertIsNone(self.player.trees["spruce"].staples_since)

    def test_it_survives_a_restart_and_an_off_and_on(self):
        want = self.player.act("spruce", "staples")["wanted"]
        self.player.stop(saved=False)
        self.player = self.make()
        t = self.player.trees["spruce"]
        self.assertEqual((t.desired.look, t.why), (want, "staples"))
        self.player.act("spruce", "off")
        self.assertEqual(self.player.act("spruce", "on")["why"], "staples")

    def test_it_turns_an_off_tree_on_and_plays_at_night(self):
        self.player.act("cedar", "off")
        self.assertIn(self.player.act("cedar", "staples")["wanted"], Staples.LISTS["cedar"])
        self.clock[0] = datetime.datetime(2037, 12, 12, 23, 30)       # after the program's off
        self.player.control()
        self.assertIn(self.player.act("cedar", "staples")["wanted"], Staples.LISTS["cedar"])

    def test_over_http(self):
        srv = site.serve_http(self.player, 0)
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        post = lambda path: json.loads(urllib.request.urlopen(   # noqa: E731
            urllib.request.Request(base + path, data=b"", method="POST"), timeout=10).read())
        try:
            self.assertEqual(post("/tree/all/staples?look=&clear=")["cedar"]["why"], "staples")   # as Home Assistant sends it
            self.assertEqual(post("/tree/spruce/program")["why"], "program")
            self.assertEqual(len(json.loads(urllib.request.urlopen(base + "/state", timeout=10).read())["notes"]), 2)
        finally:
            srv.shutdown()
            srv.server_close()


class FakeFeed(object):
    """A feed with nothing to show: it is never ready."""
    underruns, ended, failed = 0, False, False

    def __init__(self):
        self.closed = False

    def ready(self, *a):
        return False

    def close(self):
        self.closed = True


if __name__ == "__main__":
    unittest.main()
