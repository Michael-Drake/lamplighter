"""A look renamed, saved from the editor or deleted, and a color removed: everything that names it follows, in one step."""
import copy, datetime, json, os, shutil, tempfile, unittest
from unittest import mock

from lamplighter.engine import day_maker, edits, layer, library, looks, mentions, settings, together

DAY = datetime.date(2037, 12, 11)
OLD, NEW = "Classic Strings", "Every Evening"
RED = {"name": "Porch Red", "style": "repeat", "settings": {"colors": ["red"]}, "status": "kept", "tags": ["solid"]}


class Cut(BaseException):
    """The power goes."""


class Edited(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(library.load, settings.STARTER)
        self.folder = settings.begin(self.root)
        edits.add_tree(self.folder, "Fir", host="127.0.0.1", leds=60)
        edits.add_tree(self.folder, "Spruce", host="127.0.0.2", leds=60)
        library.load(self.folder)

    def read(self, name):
        return settings.read_file(self.folder, name)

    def look(self, name):
        return next((e for e in self.read("looks.json")["looks"] if e["name"] == name), None)

    def everywhere(self, name):
        """Have every kind of place name the look `name`."""
        days = self.read("days.json")
        edits.save(self.folder, "day", "ending", dict(days["ending"], look=name))
        edits.save(self.folder, "day", "staples", {"fir": {"looks": ["Ember", name]}, "spruce": {"looks": [name]}})
        edits.save(self.folder, "day", "leave_out", {"looks": ["Orange White", name]})
        edits.save(self.folder, "day", "fallback", {"fir": name})
        edits.save(self.folder, "tag", "solid", {"said": "One color.", "looks": [name]})
        edits.save(self.folder, "rule", "pair-7", {
            "id": "pair-7", "date": "2037-01-01", "said": "Not these.", "keep_out": [name], "tag": "gold-white"})
        edits.change_tree(self.folder, "fir", theme={"forbid": ["green"], "always": [name]})
        edits.save(self.folder, "transition", "two_rings", dict(self.read("transitions.json")["two_rings"], base_look=name))
        book = self.read("book.json")["saved"]
        book["groups"][0]["looks"].append(name)
        edits.save(self.folder, "book", "saved", book)
        edits.save_look(self.folder, None, {"name": "Chaser Over It", "style": "chaser over", "settings": {"over": name}})
        os.makedirs(os.path.join(self.folder, "programs"), exist_ok=True)
        settings.write_whole(os.path.join(self.folder, "programs", "2030-01-01.json"), {
            "fallback": {"fir": name}, "slots": [{"at": "08:00", "all": name}, {"at": "08:00", "fir": {"look": name, "clear": "off"}}]})
        settings.write_whole(os.path.join(self.root, "holds.json"), {"fir": {"look": name, "clear": None, "since": "2037-12-11T10:00:00"}})

    def all_docs(self):
        docs = mentions.documents(self.folder)
        docs["colors.json"], docs["seasons.json"] = self.read("colors.json"), self.read("seasons.json")
        return docs

    def files(self):
        out = {}
        for where, _, names in os.walk(self.root):
            if "history" not in where:
                for n in names:
                    with open(os.path.join(where, n), "rb") as fh:
                        out[os.path.relpath(os.path.join(where, n), self.root)] = fh.read()
        return out


class Renaming(Edited):
    def test_every_place_that_names_it_follows(self):
        self.everywhere(OLD)
        number, before, said = self.look(OLD)["number"], self.all_docs(), settings.check(self.folder)
        there = mentions.naming(before, OLD)
        self.assertEqual(set(f for f, _ in there), set(f for f in before if f not in ("colors.json", "seasons.json", "programs/")))
        got = edits.rename_look(self.folder, OLD, " Every  Evening ")
        self.assertEqual((got["name"], got["number"]), (NEW, number))
        after = self.all_docs()
        self.assertEqual(mentions.naming(after, OLD), [])
        self.assertEqual(sorted(mentions.naming(after, NEW), key=str), sorted(there, key=str))
        # nothing else says the old name either, but the words of the book and what the user's folder remembers of it
        for name, doc in after.items():
            if name not in ("looks.json", "book.json"):
                self.assertNotIn(OLD, layer.words_in(doc), name)
        self.assertEqual(settings.check(self.folder), [w.replace(OLD, NEW) for w in said])
        self.assertEqual(sorted((c["name"], c["state"]) for c in edits.listing(self.folder) if c["kind"] == "look"),
                         [("Chaser Over It", "added"), (OLD, "hidden"), (NEW, "added")])

    def test_the_users_own_look(self):
        number = edits.save_look(self.folder, None, dict(RED))["number"]
        edits.rename_look(self.folder, "Porch Red", "Window Red")
        self.assertEqual(self.look("Window Red"), dict(RED, name="Window Red", number=number))
        self.assertEqual([c["name"] for c in edits.listing(self.folder)], ["Window Red"])
        self.assertEqual(self.read("looks.json")["retired_numbers"], [])
        self.assertEqual(edits.save_look(self.folder, None, dict(RED))["number"], number + 1)
        for name, why in ((None, "Give"), ("ember", "already"), ("7", "digits")):
            with self.assertRaisesRegex(ValueError, why):
                edits.rename_look(self.folder, "Window Red", name)
        with self.assertRaisesRegex(ValueError, "no look called"):
            edits.rename_look(self.folder, "Porch Blue", "X")
        edits.rename_look(self.folder, "Window Red", "window red")            # only its capitals

    def test_the_day_stays_as_it_is(self):
        def plan():
            library.refresh(self.folder)
            return day_maker.DayMaker(self.root, folder=self.folder).program(DAY)["slots"]
        edits.save_look(self.folder, None, dict(RED))
        before = json.dumps(plan())
        for old, new in (("Red Gold", "Aardvark"), ("Porch Red", "Zebra Red"), ("Ember", "Zz")):
            edits.rename_look(self.folder, old, new)
            before = before.replace('"%s"' % old, '"%s"' % new)
        self.assertEqual(json.dumps(plan()), before)

    def test_a_renamed_starter_look_and_the_original(self):
        number = self.look("Ember")["number"]
        edits.rename_look(self.folder, "Ember", "Coals")
        edits.back(self.folder, "look", "Ember")                # both: each has a number of its own
        self.assertEqual((self.look("Coals")["number"], self.look("Ember")["number"]), (number, 1000))
        self.assertEqual(settings.check(self.folder), [])
        self.assertEqual(settings.begin(self.root), self.folder)
        edits.back_all(self.folder)
        self.assertEqual((self.look("Coals"), self.look("Ember")["number"]), (None, number))
        self.assertEqual(settings.check(self.folder), [])

    def test_renamed_and_renamed_back(self):
        was = self.look("Ember")
        edits.rename_look(self.folder, "Ember", "Coals")
        edits.rename_look(self.folder, "Coals", "Ember")
        self.assertEqual(self.look("Ember"), was)
        self.assertEqual(settings.check(self.folder), [])

    def test_it_happens_whole_or_not_at_all(self):
        self.everywhere(OLD)
        real, before = settings.write_whole, self.files()
        steps = 0
        while True:                                     # fail at the first file written, then the second, ...
            steps += 1
            left = [steps]

            def write(path, doc, sync=True):
                left[0] -= 1
                if left[0] == 0:
                    raise OSError(28, "No space left on device")
                return real(path, doc, sync)
            try:
                with mock.patch.object(settings, "write_whole", write):
                    edits.rename_look(self.folder, OLD, NEW)
                break
            except OSError:
                self.assertEqual(self.files(), before, steps)
                self.assertIsNotNone(self.look(OLD))
        self.assertGreater(steps, 10)
        self.assertNotIn(os.path.join("settings", together.JOURNAL), self.files())

    def test_a_power_cut_is_made_good_at_the_next_start(self):
        self.everywhere(OLD)
        kept, real = self.root + "-kept", settings.write_whole
        shutil.copytree(self.root, kept)
        self.addCleanup(shutil.rmtree, kept, True)
        for cut in (1, 2, 5, 9):
            shutil.rmtree(self.root)
            shutil.copytree(kept, self.root)
            settings._READ.clear()
            left = [cut + 1]

            def write(path, doc, sync=True):
                left[0] -= 1
                if left[0] == 0:
                    raise Cut()
                return real(path, doc, sync)
            with mock.patch.object(settings, "write_whole", write), self.assertRaises(Cut):
                edits.rename_look(self.folder, OLD, NEW)
            settings._READ.clear()
            settings.begin(self.root)
            self.assertEqual(mentions.naming(self.all_docs(), OLD), [], cut)
            self.assertIsNotNone(self.look(NEW))
            self.assertFalse(os.path.exists(os.path.join(self.folder, together.JOURNAL)))


class Saving(Edited):
    def test_what_somebody_else_changed_is_not_lost(self):
        was = self.look("Ember")
        edits.save(self.folder, "look", "Ember", dict(was, note="theirs"))
        with self.assertRaisesRegex(ValueError, "Somebody changed"):
            edits.save_look(self.folder, "Ember", dict(was, note="mine"), was)
        self.assertEqual(self.look("Ember")["note"], "theirs")
        now = dict(self.look("Ember"), mine="changed")                       # as settings.json has it
        edits.save_look(self.folder, "Ember", dict(was, note="mine"), now)
        self.assertEqual((self.look("Ember")["note"], self.look("Ember")["number"]), ("mine", was["number"]))
        edits.hide(self.folder, "look", "Ember")
        with self.assertRaisesRegex(ValueError, "any more"):
            edits.save_look(self.folder, "Ember", was, was)

    def test_a_new_name_and_new_settings_in_one_step(self):
        was = self.look("Gold Solid")
        got = edits.save_look(self.folder, "Gold Solid", dict(was, name="Red Solid", settings={"colors": ["red"]}), was)
        self.assertEqual((got["number"], got["settings"], self.look("Gold Solid")), (was["number"], {"colors": ["red"]}, None))
        self.assertIn("Red Solid", sum((g["looks"] for g in self.read("book.json")["saved"]["groups"]), []))

    def test_a_look_that_cannot_be_drawn_is_not_saved(self):
        before = self.files()
        for bad, why in (({"colors": []}, "1-12"), ({"colors": ["no such"]}, "no such"), ({}, "needs colors")):
            with self.assertRaisesRegex(ValueError, why):
                edits.save_look(self.folder, None, dict(RED, settings=bad))
        with self.assertRaisesRegex(ValueError, "Choose a style"):
            edits.save_look(self.folder, None, {"name": "X"})
        self.assertEqual(self.files(), before)

    def test_out_of_the_schedule(self):
        end = self.look(OLD)
        with self.assertRaisesRegex(ValueError, "ends every evening"):
            edits.save_look(self.folder, OLD, dict(end, status="draft"), end)
        edits.save(self.folder, "day", "staples", {"fir": {"looks": ["Ember", "Red Gold"]}, "spruce": {"looks": ["Ember"]}})
        edits.save_look(self.folder, "Ember", dict(self.look("Ember"), status="draft"))
        self.assertEqual(self.read("days.json")["staples"], {"fir": {"looks": ["Red Gold"]}})
        self.assertEqual(settings.check(self.folder), [])


class Removing(Edited):
    def test_what_lists_the_users_look_lets_it_go(self):
        edits.save_look(self.folder, None, dict(RED))
        clean = copy.deepcopy(self.all_docs())
        self.everywhere("Porch Red")
        for why, put_right in (
                ("ends every evening", lambda: edits.back(self.folder, "day", "ending")),
                ('"Chaser Over It" is built on "Porch Red"', lambda: edits.remove_look(self.folder, "Chaser Over It")),
                ("between the two rings", lambda: edits.back(self.folder, "transition", "two_rings")),
                ('"2030-01-01.json" plays "Porch Red"', lambda: os.remove(os.path.join(self.folder, "programs", "2030-01-01.json")))):
            with self.assertRaisesRegex(ValueError, why):
                edits.remove_look(self.folder, "Porch Red")
            self.assertIsNotNone(self.look("Porch Red"))
            put_right()
        edits.remove_look(self.folder, "Porch Red")
        docs = self.all_docs()
        self.assertEqual([f for f, _ in mentions.naming(docs, "Porch Red")], [mentions.HOLDS])      # the player's own to end
        self.assertEqual(docs["days.json"]["staples"], {"fir": {"looks": ["Ember"]}})
        self.assertEqual(docs["book.json"], clean["book.json"])
        self.assertEqual(settings.check(self.folder), [])

    def test_a_starter_look_is_hidden_and_comes_back(self):
        edits.save(self.folder, "day", "staples", {"fir": {"looks": ["Ember"]}})
        edits.remove_look(self.folder, "Ember")
        edits.remove_look(self.folder, "Classic 4")             # in the program for when there is no other
        self.assertNotIn("fir", self.read("days.json")["staples"])
        self.assertEqual([h["name"] for h in edits.listing(self.folder) if h["state"] == "hidden"], ["Classic 4", "Ember"])
        edits.back(self.folder, "look", "Ember")
        self.assertIn("Ember", sum((g["looks"] for g in self.read("book.json")["saved"]["groups"]), []))

    def test_after_a_rename_the_program_for_every_day_is_no_reason_not_to(self):
        edits.rename_look(self.folder, "Gold Solid", "Mine")
        self.assertIn("default.json", os.listdir(os.path.join(self.folder, "programs")))
        edits.remove_look(self.folder, "Mine")
        self.assertIn(OLD, layer.words_in(settings.read(os.path.join(self.folder, "programs", "default.json"))))
        self.assertEqual(settings.check(self.folder), [])

    def test_a_color_goes_and_everything_keeps_its_color(self):
        library.load(self.folder)
        fir = looks.get_string("fir")
        pick = ("Gold Solid", "Warm Mix", "Classic Candle", "Orange White", "Candle Strings", "Holly Gold Wink", "Red Gold Blink")

        def drawn():
            library.refresh(self.folder)
            return [looks.first_frames(looks.find(n).build(fir), 3) for n in pick]
        before = drawn()
        for name in ("gold", "warm mix", "orange", "candle", "red", "classic candle"):
            got = edits.remove_color(self.folder, name)
            self.assertTrue(got["looks"], name)
            self.assertNotIn(name, layer.words_in(dict(self.read("colors.json"), note=None, families=None)))
        self.assertEqual(drawn(), before)
        self.assertEqual(settings.check(self.folder), [])
        with self.assertRaisesRegex(ValueError, "any more"):
            edits.remove_color(self.folder, "gold")
        edits.back(self.folder, "color", "gold")
        self.assertEqual(settings.check(self.folder), [])


if __name__ == "__main__":
    unittest.main()
