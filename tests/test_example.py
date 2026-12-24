"""The example of per-tree tastes (settings/example.json, engine/example.py): off by default, one setting turns it all
on or off, and the days made with it follow each taste."""
import datetime, shutil, tempfile, unittest

from lamplighter.engine import edits, example, library, looks, settings
from lamplighter.engine.programs import Programs, can_play_staples, staples_now

FIRST = datetime.date(2037, 12, 1)
DAYS = [FIRST + datetime.timedelta(days=n) for n in range(21)]


class Example(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp()
        cls.folder = settings.begin(cls.root)
        for i, n in enumerate(("Première", "Gold", "Troisième", "Quatrième")):
            edits.add_tree(cls.folder, n, host="192.0.2.%d" % (20 + i), leds=100, clear_entity="light.pretend_%d" % i, clear_modes=True)
        library.load(cls.folder)
        cls.trees = list(looks.STRINGS)
        cls.programs = Programs(cls.root)
        cls.tastes = settings.starter("example.json")["tastes"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)
        library.load(settings.STARTER)

    def setUp(self):
        edits.set_example(self.folder, True)

    def picks(self, tree):
        """[[look]] a day, without the evening's ending."""
        out = []
        for d in DAYS:
            prog, name, problems = self.programs.for_day(d)
            self.assertEqual((name, problems), ("days.json " + d.isoformat(), []))
            out.append([p[tree].look for _, p in prog["slots"][:-2] if tree in p])
        return out

    def slots(self):
        return [self.programs.for_day(d)[0]["slots"] for d in DAYS]

    def test_off_by_default_and_one_setting(self):
        self.assertIs(settings.starter("example.json")["on"], False)
        on = self.slots()
        edits.set_example(self.folder, False)
        self.assertEqual(self.programs.checker.get() and self.programs.checker.themes, {})
        off = self.slots()
        self.assertNotEqual(on, off)
        self.assertFalse(any(can_play_staples(self.programs, FIRST, t) for t in self.trees))
        edits.set_example(self.folder, True)
        self.assertEqual(self.slots(), on)
        edits.back(self.folder, "example", "on")                         # the original is off
        self.assertEqual(self.slots(), off)
        self.assertEqual([c for c in edits.listing(self.folder) if c["kind"] != "book"], [])

    def test_the_first_tree_leans_red(self):
        tree, theme = self.trees[0], self.tastes[0]["theme"]
        for day in self.picks(tree):
            mk = self.programs.checker.makeups(tree, sorted(set(day)))
            red = [lk for lk in day if lk in self.tastes[0]["staples"]["looks"]
                   or sum(mk[lk].get(f, 0) for f in theme["prefer"]["mostly"]) >= theme["prefer"]["mostly_share"]]
            self.assertGreaterEqual(len(red), len(day) - theme["others_a_day"], day)
        plain = self.trees[3]
        self.assertGreater(self.redness(tree), self.redness(plain) + 0.1)

    def redness(self, tree):
        every = [lk for day in self.picks(tree) for lk in day]
        mk = self.programs.checker.makeups(tree, sorted(set(every)))
        return sum(mk[lk].get("red", 0) + mk[lk].get("candle/warm white", 0) for lk in every) / len(every)

    def often(self, tree, names):
        """How many times as often a look of `names` plays on `tree` as another of its looks."""
        every = [lk for day in self.picks(tree) for lk in day]
        mine, rest = [lk for lk in every if lk in names], [lk for lk in every if lk not in names]
        return (len(mine) / len(names)) / (len(rest) / len(set(rest)))

    def test_the_second_carries_gold_and_the_third_has_its_staples(self):
        for tree, taste in zip(self.trees[1:3], self.tastes[1:3]):
            names = taste["staples"]["looks"]
            self.assertGreater(self.often(tree, names), 1.15, taste["name"])
            self.assertLess(self.often(self.trees[3], names), 1.15)
        for n in self.tastes[1]["staples"]["looks"]:
            mk = self.programs.checker.makeups(self.trees[1], [n])[n]
            self.assertGreater(mk.get("gold/yellow", 0) + mk.get("orange/amber", 0) + mk.get("candle/warm white", 0), 0.2, (n, mk))

    def test_on_a_day_of_staples_the_three_play_only_their_staples_together(self):
        since = datetime.datetime(2037, 12, 5, 17, 0)
        lists = [t["staples"]["looks"] for t in self.tastes]
        seen = set()
        for hour in range(17, 22):
            at = datetime.datetime(2037, 12, 5, hour, 5)
            got = [staples_now(self.programs, at, t, since, since).look for t in self.trees[:3]]
            places = [names.index(lk) for names, lk in zip(lists, got)]
            self.assertEqual(len(set(places)), 1, got)
            seen.add(places[0])
        self.assertGreater(len(seen), 1)
        self.assertFalse(can_play_staples(self.programs, since.date(), self.trees[3]))

    def test_a_trees_own_tastes_win(self):
        mine = {self.trees[1]: {"looks": ["Ice Blue", "Blue White"]}}
        edits.save(self.folder, "day", "staples", mine)
        try:
            self.assertEqual(self.programs.maker.get()["staples"][self.trees[1]]["looks"], ["Ice Blue", "Blue White"])
            self.assertEqual(self.programs.maker.get()["staples"][self.trees[0]]["looks"], self.tastes[0]["staples"]["looks"])
        finally:
            edits.back(self.folder, "day", "staples")

    def test_what_the_pages_say_of_it(self):
        got = example.state(self.folder)
        self.assertEqual([t["tree"] for t in got["tastes"]], ["Première", "Gold", "Troisième"])
        self.assertIs(got["on"], True)


if __name__ == "__main__":
    unittest.main()
