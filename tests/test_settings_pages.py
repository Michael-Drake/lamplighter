"""What the settings page's controls send (pages/static/settings-day.js, -seasons, -transitions, -rules, -tastes): every
value shape, at both ends of each control's range, is taken by edits.call on a fresh data folder, and the day is still made
from it. What is refused is refused in a sentence, and nothing changes.

The shapes here are the modules' own: a control that sends another shape gets a line here."""
import copy, datetime, shutil, tempfile, unittest

from lamplighter.engine import clear_lights, edits, library, looks, settings, transitions
from lamplighter.engine.programs import Programs
from lamplighter.pages import viewer

DAY = datetime.date(2037, 12, 16)
TODAY = DAY.isoformat()
MODES = list(clear_lights.CLEAR_MODES)


class Page(unittest.TestCase):
    """A fresh data folder with three trees, whose built-in lights Lamplighter controls."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(library.load, settings.STARTER)
        self.folder = settings.begin(self.root)
        for i, n in enumerate(("Fir", "Spruce", "Cedar")):
            self.ask("tree-add", label=n, host="192.0.2.%d" % (20 + i), leds=30, clear_entity="light.pretend_%d" % i, clear_modes=i > 0)
        library.load(self.folder)
        self.trees = list(looks.STRINGS)
        self.programs = Programs(self.root)

    def ask(self, what, **values):
        return edits.call(self.folder, what, values)

    def save(self, kind, name, value):
        self.ask("save", kind=kind, name=name, value=value)

    def value(self, file, key):
        return settings.read_file(self.folder, file)[key]

    def part(self, name, **more):
        """A part of the day's settings with some of its values changed, as a control sends it: the whole part."""
        self.save("day", name, dict(self.value("days.json", name), **more))

    def day(self, date=DAY):
        """The day the trees play: its slots, once it is made from the settings without a problem."""
        prog, name, problems = self.programs.for_day(date)
        self.assertEqual((name, problems), ("days.json " + date.isoformat(), []))
        self.assertTrue(prog["slots"])
        return prog["slots"]

    def plays(self, tree, date=DAY):
        return [p[tree].look for _, p in self.day(date) if tree in p and p[tree].look]

    def refused(self, kind, name, value):
        was = settings.read_file(self.folder, edits.KINDS[kind][0])
        with self.assertRaises(ValueError) as e:
            self.save(kind, name, value)
        self.assertGreater(len(str(e.exception).split()), 4)
        self.assertEqual(settings.read_file(self.folder, edits.KINDS[kind][0]), was)


class TheDay(Page):
    def test_on_and_off(self):
        for on, off in (("00:00", "23:59"), ("21:59", "22:31")):       # the ending is 22:00 to 22:30
            self.part("on", at=on)
            self.part("off", at=off)
            self.day()
        self.refused("day", "on", {"at": "22:00"})
        self.refused("day", "off", {"at": "22:30"})
        self.refused("day", "on", {"at": ""})
        self.ask("back", kind="day", name="on")
        self.ask("back", kind="day", name="off")
        self.assertEqual(edits.listing(self.folder), [])

    def test_the_end_of_the_evening(self):
        self.part("ending", **{"from": "08:01"})
        self.day()
        self.part("ending", to="22:59")
        self.day()
        self.refused("day", "ending", dict(self.value("days.json", "ending"), **{"from": "22:59", "to": "08:01"}))

    def test_every_look_offered_may_end_the_evening_on_any_night_and_beside_the_example(self):
        offered = [e["name"] for e in self.value("looks.json", "looks") if e.get("status", "kept") == "kept"
                   and not e.get("season") and not e.get("skips")]
        self.assertGreater(len(offered), 50)
        self.ask("example", on=True)                    # a tree with a theme ends its evening as the others do
        for name in (offered[0], "Green Gold", offered[-1]):
            self.part("ending", look=name)
            for date in (DAY, datetime.date(2037, 7, 4)):
                self.assertEqual([self.day(date)[-2][1][t].look for t in self.trees], [name] * 3)

    def test_how_long_a_look_plays(self):
        for shortest, longest in ((15, 15), (15, 1440), (1440, 1440), (45, 45)):
            self.part("slots", shortest=shortest, longest=longest)
            self.day()
        self.refused("day", "slots", {"shortest": 60, "longest": 45, "step": 15})
        self.refused("day", "slots", {"shortest": 0, "longest": 45, "step": 15})

    def test_repeats_and_sharing(self):
        for v in (True, False):
            self.part("repeats", back_to_back=v)
            self.day()
        for n in (0, 1, 24, 96):
            self.part("shared", most_a_day=n)
            self.day()
        self.refused("day", "shared", {"most_a_day": 97})

    def test_favorites(self):
        for weight in (1, 1.5, 2, 3, 4, 5):
            v = self.value("days.json", "staples")
            v["fir"] = {"looks": ["All Red", "Classic 4"], "weight": weight}
            self.save("day", "staples", v)
            self.day()
        often = sum(self.plays("fir", DAY - datetime.timedelta(days=n)).count("All Red") for n in range(7))
        self.assertGreater(often, 1)
        left = self.value("days.json", "leave_out")["looks"]
        v["spruce"] = {"weight": 1.5, "looks": [e["name"] for e in self.value("looks.json", "looks") if not e.get("season")
                                                and not e.get("skips") and e["name"] not in left]}
        self.save("day", "staples", v)                  # every look a favorite
        self.day()
        for bad in ({"looks": [], "weight": 1.5}, {"looks": ["All Red"], "weight": 5.5}, {"looks": ["All Red"], "weight": 0.5},
                    {"looks": ["All Red", "All Red"]}):
            self.refused("day", "staples", dict(v, fir=bad))
        del v["fir"], v["spruce"]
        self.save("day", "staples", v)                  # none again is the original
        self.assertEqual(edits.listing(self.folder), [])

    def test_days_when_only_favorites_play(self):
        v = self.value("days.json", "staples")
        v["fir"] = {"weight": 1.5, "looks": ["All Red", "Classic 4"]}
        for step in (True, False):
            self.save("day", "staples", dict(v, in_step=step))
            self.save("day", "staples_only", [{"date": TODAY}])
            self.assertLessEqual(set(self.plays("fir")[:-1]), {"All Red", "Classic 4"})
        many = [{"date": (DAY + datetime.timedelta(days=n)).isoformat()} for n in range(100)]
        self.save("day", "staples_only", many)
        self.day()
        self.refused("day", "staples_only", many + [{"date": "2027-12-25"}])
        self.refused("day", "staples_only", [{"date": TODAY}, {"date": TODAY}])
        self.refused("day", "staples_only", [{"date": ""}])
        self.save("day", "staples_only", [])
        self.day()

    def test_looks_left_out(self):
        self.part("leave_out", looks=[])
        self.day()
        every = [e["name"] for e in self.value("looks.json", "looks")]
        self.part("leave_out", looks=[n for n in every if n not in ("Classic 4", "Red Gold")])
        self.assertLessEqual(set(self.plays("fir")), {"Classic 4", "Red Gold", "Classic Strings"})
        self.part("leave_out", looks=every)             # nothing left but the evening's last look
        self.assertEqual(set(self.plays("fir")), {"Classic Strings"})

    def test_the_time_zone(self):
        for zone in ("Europe/Paris", "America/Argentina/Buenos_Aires", "Asia/Kathmandu", "Pacific/Kiritimati", None):
            self.save("day", "time_zone", zone)
            self.day()
        self.refused("day", "time_zone", "Nowhere/At All")

    def test_what_the_built_in_lights_do(self):
        for modes in (["off"], MODES + ["off"], ["twinkle-warm-white", "off"]):
            for plain in (["off"], ["steady-warm-white", "off"], ["steady-multi", "off"], ["steady-multi", "steady-warm-white", "off"]):
                self.part("own_lights_default", modes=modes, plain=plain)
                self.day()
        self.refused("day", "own_lights_default", {"modes": [], "plain": ["off"]})
        self.refused("day", "own_lights_default", {"modes": ["disco"], "plain": ["off"]})


class Seasons(Page):
    def test_a_season_of_either_shape(self):
        nth = {"month": 11, "weekday": "thursday", "nth": 4}
        ends = ("01-01", "12-31", "02-28", nth, dict(nth, days_after=31), dict(nth, days_after=-31),
                {"month": 1, "weekday": "monday", "nth": 1, "days_after": -31},
                {"month": 12, "weekday": "sunday", "nth": 5, "days_after": 31})
        for i, a in enumerate(ends):
            for b in (ends[i - 1], a):
                self.save("season", "fall", {"from": a, "to": b, "said": ""})
                for date in (DAY, datetime.date(2027, 3, 1), datetime.date(2028, 2, 29)):
                    self.day(date)
        self.ask("back", kind="season", name="fall")
        for bad in ("13-01", "02-30", "", dict(nth, nth=6), dict(nth, nth=0), dict(nth, days_after=32), dict(nth, weekday="friyay")):
            self.refused("season", "fall", {"from": bad, "to": "12-31", "said": ""})

    def test_february_29_is_the_28th_in_other_years(self):
        self.save("season", "fall", {"from": "02-29", "to": "02-29"})       # not offered, but a file may say it
        for date in (datetime.date(2027, 2, 28), datetime.date(2027, 3, 1), datetime.date(2028, 2, 29)):
            self.day(date)

    def test_add_remove_and_bring_back(self):
        self.save("season", "Midsummer", {"from": "06-20", "to": "06-26", "said": "Long evenings."})
        self.day(datetime.date(2037, 6, 23))
        for n in range(16 - len(self.value("seasons.json", "seasons"))):
            self.save("season", "More %d" % n, {"from": "06-01", "to": "06-07", "said": ""})
        self.refused("season", "One too many", {"from": "06-01", "to": "06-07", "said": ""})
        self.ask("hide", kind="season", name="Midsummer")
        self.ask("hide", kind="season", name="fall")
        self.assertNotIn("fall", self.value("seasons.json", "seasons"))
        self.day()                                       # its looks play all year now
        self.ask("back", kind="season", name="fall")
        self.assertIn("fall", self.value("seasons.json", "seasons"))


class Transitions(Page):
    def good(self):
        reader = transitions.Reader(self.folder)
        cfg = reader.refresh()
        self.assertIsNone(reader.problem)
        self.assertLessEqual(transitions.ticks(cfg) / transitions.FPS, transitions.TOTAL_MAX_S)

    def test_each_value_at_both_ends(self):
        plain = settings.starter("transitions.json")
        shapes = [(k, v) for k, vs in (("on", (True, False)), ("type", (1, 2, 3)), ("seconds", (0.5, 4, 60)),
                                                 ("rings", (4, 200))) for v in vs]
        shapes += [("ring", dict(plain["ring"], **{k: v})) for k, vs in (
            ("color", ("red", [0, 0, 0], [255, 255, 255])), ("brightness", (0, 100)), ("thickness", (1, 200))) for v in vs]
        shapes += [("two_rings", dict(plain["two_rings"], **{k: v})) for k, vs in (
            ("between_color", ("candle", [1, 2, 3], sorted(self.value("colors.json", "palettes"))[0])), ("base_look", (None, "Ember")),
            ("base_own_lights", ["clear", "on", "off"] + MODES), ("gap", (1, 200)), ("ring_one", ("plain", "ring")),
            ("ring_two", ("plain", "ring"))) for v in vs]
        for name, value in shapes:
            with self.subTest(name=name, value=value):
                self.save("transition", name, value)
                self.good()
                self.ask("back", kind="transition", name=name)
        for name, value in (("type", 4), ("seconds", 0), ("seconds", 61), ("rings", 3), ("rings", 201), ("on", "yes"),
                            ("ring", dict(plain["ring"], thickness=0)), ("ring", dict(plain["ring"], brightness=101)),
                            ("ring", dict(plain["ring"], color=[0, 0, 256])), ("two_rings", dict(plain["two_rings"], gap=201))):
            self.refused("transition", name, value)

    def test_a_change_longer_than_two_minutes_is_refused_as_the_page_counts_it(self):
        for seconds, rings, thickness, gap in ((60, 40, 40, 1), (60, 40, 41, 1), (0.5, 4, 200, 200),
                                               (20, 200, 200, 200), (59.5, 199, 200, 13)):
            doc = settings.starter("transitions.json")
            doc.update(seconds=seconds, rings=rings, ring=dict(doc["ring"], thickness=thickness), two_rings=dict(doc["two_rings"], gap=gap))
            total = max(rings, rings + thickness, rings + gap) * seconds / rings         # settings-transitions.js takes()
            self.assertEqual(self.parses(doc), total <= 120, (seconds, rings, thickness, gap))

    def parses(self, doc):
        try:
            transitions.parse(doc, is_look=lambda n: True)
            return True
        except ValueError as e:
            self.assertIn("the most is 120 s", str(e))
            return False

    def test_the_picture_takes_a_color_of_ones_own(self):
        doc = viewer.tried_doc(settings.starter("transitions.json"), {
            "color": "[1,2,3]", "between_color": "[[1,2,3],[4,5,6]]", "base_look": ""})
        cfg = transitions.parse(doc)
        self.assertEqual((cfg.color, cfg.between, cfg.base_look), ((1, 2, 3), ((1, 2, 3), (4, 5, 6)), None))
        for bad in ("[1,2", "[1,2,999]", "nothing"):
            with self.assertRaises(ValueError):
                transitions.parse(viewer.tried_doc(settings.starter("transitions.json"), {"color": bad}))


class BuiltInLights(Page):
    def rules(self):
        return [r["id"] for r in self.value("rules.json", "rules")]

    def test_a_rule_of_each_form(self):
        tags = list(self.value("rules.json", "tags"))
        for n, form in enumerate((
                {"never": MODES[:1]}, {"never": MODES}, {"if_tag": tags[:1], "modes": MODES[:1]}, {"if_tag": tags, "modes": MODES},
                {"if_mode": MODES[:1], "tags": tags[:1]}, {"if_mode": MODES, "tags": tags}, {"off_only": tags[:1]},
                {"off_only": tags}, {"keep_out": ["Classic 4"], "tag": "multi"})):
            with self.subTest(form=form):
                name = "mine-%d" % (n + 1)
                self.save("rule", name, dict({"id": name, "date": TODAY, "said": "Because."}, **form))
                self.day()
                self.ask("hide", kind="rule", name=name)
        self.assertEqual(edits.listing(self.folder), [])
        for form in ({"never": []}, {"if_tag": tags, "modes": []}, {"off_only": ["nothing"]},
                     {"keep_out": ["All Red"], "tag": "red-on-multi"}, {}):
            self.refused("rule", "mine-1", dict({"id": "mine-1", "date": TODAY, "said": "Because."}, **form))
        self.refused("rule", "mine-1", {"id": "mine-1", "date": TODAY, "said": "", "never": MODES[:1]})

    def test_off_and_on_again(self):
        every = self.rules()
        for name in every:
            self.ask("hide", kind="rule", name=name)
            self.day()
        self.assertEqual(self.rules(), [])
        for name in every:
            self.ask("back", kind="rule", name=name)
        self.assertEqual(sorted(self.rules()), sorted(every))
        self.assertEqual(edits.listing(self.folder), [])

    def test_a_rule_changed_and_looks_added_to_a_kind(self):
        rule = copy.deepcopy(next(r for r in self.value("rules.json", "rules") if r["id"] == "pair-2"))
        self.save("rule", "pair-2", dict(rule, modes=["steady-warm-white"]))
        tag = self.value("rules.json", "tags")["red-on-multi"]
        self.save("tag", "red-on-multi", dict(tag, looks=["All Red", "Red Gold"]))
        self.day()
        self.save("tag", "red-on-multi", {"said": tag["said"]})             # no look at all
        self.day()


class Tastes(Page):
    def test_on_and_off(self):
        self.ask("example", on=True)
        self.assertEqual([t["tree"] for t in edits.overview(self.folder)["example"]["tastes"]], ["Fir", "Spruce", "Cedar"])
        self.day()
        self.ask("example", on=False)
        self.day()
        with self.assertRaises(ValueError):
            self.ask("example", on="yes")


if __name__ == "__main__":
    unittest.main()
