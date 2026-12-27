"""Settings a newer version may have: each is named in plain words, costs nothing but itself, and stays in the user's file."""
import datetime, json, os, shutil, tempfile, time, unittest

from lamplighter.demo import PretendHome, at_hour
from lamplighter.engine import edits, library, settings, unknown
from lamplighter.engine.programs import Programs

DAY = datetime.date(2037, 12, 11)
NAMES = ("sparks", "bells", "gently", "mood", "glitter", "wobble", "except_on", "weather", "scent", "shine")


def put(folder, name, **more):
    settings.write(folder, name, dict(settings.read_file(folder, name), **more))


def add_unknown(folder, tree):
    """One invented setting in every kind of place. The look that got two of them."""
    put(folder, "transitions.json", sparks={"count": 9}, seconds=7)
    put(folder, "days.json", bells=3, on={"at": "09:00", "gently": True},
        staples={"in_step": True, tree: {"looks": ["Classic 4"], "weight": 2, "mood": "calm"}})
    looks = settings.read_file(folder, "looks.json")
    first = looks["looks"][0]
    first["glitter"], first["settings"]["wobble"] = 1, 2
    looks["looks"].append({"name": "Lava Lamp", "style": "lava", "settings": {"heat": 5}, "status": "kept"})
    settings.write(folder, "looks.json", looks)
    rules = settings.read_file(folder, "rules.json")
    rules["rules"][0]["except_on"] = ["sunday"]
    settings.write(folder, "rules.json", rules)
    seasons = settings.read_file(folder, "seasons.json")
    next(iter(seasons["seasons"].values()))["weather"] = "snow"
    settings.write(folder, "seasons.json", seasons)
    trees = settings.read_file(folder, "trees.json")
    trees["trees"][0].update(scent="pine", theme={"prefer": {"mostly": ["red"], "shine": 1}})
    settings.write(folder, "trees.json", trees)
    return first["name"]


class Files(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(library.load, settings.STARTER)
        self.addCleanup(shutil.rmtree, self.root)
        self.folder = settings.begin(self.root)
        edits.add_tree(self.folder, "Porch", host="192.0.2.5", leds=100)
        self.look = add_unknown(self.folder, "porch")
        library.load(self.folder)

    def file(self, name):
        with open(os.path.join(self.folder, name), encoding="utf-8") as fh:
            return json.load(fh)

    def test_each_is_named_and_the_rest_is_used(self):
        said = settings.damaged(self.folder)
        for n in NAMES:
            self.assertEqual(len([s for s in said if '"%s"' % n in s]), 1, n)
        self.assertEqual(len(said), len(NAMES), said)
        self.assertIn('This version of Lamplighter does not know the setting "sparks" in transitions.json. It does nothing '
                      'here; everything else in the file is used.', said)
        self.assertIn('(look "%s")' % self.look, next(s for s in said if "wobble" in s))
        self.assertEqual(settings.read_file(self.folder, "transitions.json")["seconds"], 7)
        self.assertEqual(settings.read_file(self.folder, "days.json")["on"], {"at": "09:00"})
        self.assertEqual([t.name for t in library.trees.STRINGS.values()], ["porch"])
        self.assertIn(self.look, [lk.name for lk in library.LOOKS])

    def test_a_look_of_an_unknown_style_is_named_and_costs_no_day(self):
        self.assertEqual([p for p in library.PROBLEMS if "Lava Lamp" in p and unknown.WORDS in p and '"lava"' in p], library.PROBLEMS)
        self.assertEqual(len(library.PROBLEMS), 1)
        programs = Programs(self.root)
        for n in range(20):                  # the least played looks come first: every look has its turn
            day = DAY + datetime.timedelta(days=n)
            _, name, problems = programs.for_day(day)
            self.assertEqual((name, problems), ("days.json %s" % day, []))

    def test_changes_from_the_pages_leave_them_in_the_files(self):
        edits.save(self.folder, "transition", "type", 1)
        edits.save(self.folder, "day", "on", {"at": "10:00"})
        edits.rename_look(self.folder, self.look, "Fresh Name")
        edits.change_tree(self.folder, "porch", height_ft=7)
        edits.save(self.folder, "season", "winter", {"from": "12-01", "to": "02-20"})
        self.assertEqual(self.file("transitions.json")["changes"]["settings"]["sparks"]["value"], {"count": 9})
        day = self.file("days.json")["changes"]["settings"]
        self.assertEqual((day["bells"]["value"], day["on"]["value"]), (3, {"at": "10:00", "gently": True}))
        look = next(e["value"] for e in self.file("looks.json")["changes"]["looks"].values()
                    if (e.get("value") or {}).get("name") == "Fresh Name")
        self.assertEqual((look["glitter"], look["settings"]["wobble"]), (1, 2))
        tree = self.file("trees.json")["trees"][0]
        self.assertEqual((tree["height_ft"], tree["scent"], tree["theme"]["prefer"]["shine"]), (7, "pine", 1))
        self.assertEqual(len(settings.damaged(self.folder)), len(NAMES))

    def test_a_page_cannot_add_one(self):
        with self.assertRaisesRegex(ValueError, "transitions.json ring is"):
            edits.save(self.folder, "transition", "ring", {"color": "white", "sparkle": 1})
        with self.assertRaisesRegex(ValueError, "fizz"):
            edits.save_look(self.folder, None, {"name": "New", "style": "repeat", "settings": {"colors": ["red"], "fizz": 1}})

    def test_back_to_the_original_takes_them_away(self):
        edits.back_all(self.folder)
        self.assertEqual([s for s in settings.damaged(self.folder) if "trees.json" not in s], [])

    def test_a_whole_file(self):
        settings.write_whole(os.path.join(self.folder, "echoes.json"), {"count": 2})
        self.assertIn('This version of Lamplighter does not know the settings file "echoes.json". It does nothing here.',
                      settings.damaged(self.folder))

    def test_many_places_make_one_sentence(self):
        found = [unknown.Found("looks.json", 'look "%d"' % n, "glitter") for n in range(6)]
        self.assertEqual(len(unknown.say(found)), 1)
        self.assertIn('(look "0", look "1", look "2" and 3 more)', unknown.say(found)[0])

    def test_one_in_a_program_file(self):
        doc = {"mood": "calm", "slots": [{"at": "09:00", "all": {"look": "Classic 4", "clear": "off", "bounce": 2}}]}
        os.makedirs(os.path.join(self.folder, "programs"), exist_ok=True)
        settings.write_whole(os.path.join(self.folder, "programs", "%s.json" % DAY), doc)
        _, name, problems = Programs(self.root).for_day(DAY)
        self.assertEqual(name, "%s.json" % DAY)
        self.assertEqual([[w for w in ("mood", "bounce") if '"%s"' % w in p] for p in problems], [["mood"], ["bounce"]])


class Playing(unittest.TestCase):
    def until(self, fn, seconds=60):
        end = time.monotonic() + seconds
        while not fn():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.1)

    def test_the_tree_plays_on_and_the_page_says_it(self):
        self.addCleanup(at_hour())           # at night the schedule has the tree off
        home = PretendHome([{"label": "Porch", "leds": 50}], wait=False)
        self.addCleanup(home.close)
        string = home.strings["porch"]
        self.until(lambda: string.frames)
        add_unknown(home.folder, "porch")
        self.until(lambda: all(any('"%s"' % n in p for p in home.player.state()["problems"]) for n in NAMES + ("lava",)))
        at = string.frames[-1][0]
        self.until(lambda: string.frames[-1][0] > at + 1)
        self.assertEqual([t.name for t in home.player.trees.values()], ["porch"])
        said = edits.overview(home.folder)["problems"]          # Settings, About
        self.assertTrue(all(any('"%s"' % n in p for p in said) for n in NAMES), said)


if __name__ == "__main__":
    unittest.main()
