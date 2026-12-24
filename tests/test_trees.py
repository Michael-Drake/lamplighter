"""Any number of trees with any names (engine/trees.py, edits.py): a full day for each of them, the pairing rules only
where there are built-in lights, and trees added, renamed and removed while the player plays."""
import datetime, shutil, tempfile, time, unittest, urllib.parse, urllib.request

from lamplighter import app
from lamplighter.engine import edits, library, looks, settings, trees
from lamplighter.engine.programs import Programs
from lamplighter.pages import book, viewer
from lamplighter.strings.pretend import PretendString

STARTER = settings.STARTER
DAY = datetime.date(2037, 12, 11)
# spaces, accents, other alphabets, words the program uses itself, and names that repeat a color or a look
NAMES = ["Sapin de Noël", "Red", "Candle", "Classic 4", "Ember", "樅の木", "All Red", "note", "Trees", "off", "Clear", "at",
         "Grand sapin près de la fenêtre", "<b>Bold</b>", "Ёлка", "Tree 1", "Tree_1", "gold & green", "Multi", "O'Tannenbaum"]


class Trees(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.folder = settings.begin(self.root)
        self.addCleanup(library.load, STARTER)
        self.addCleanup(shutil.rmtree, self.root, True)

    def add(self, *names, lights=lambda i: i % 2 == 0):
        for i, n in enumerate(names):
            has = {"clear_entity": "light.pretend_%d" % i, "clear_modes": i % 4 == 0} if lights(i) else {}
            edits.add_tree(self.folder, n, host="198.51.100.%d" % (i + 1), leds=100 + 25 * i, height_ft=4 + i % 9, **has)
        library.load(self.folder)
        return list(looks.STRINGS)

    def day(self, day=DAY):
        prog, name, problems = Programs(self.root).for_day(day)
        self.assertEqual((name, problems), ("days.json " + day.isoformat(), []))
        return prog


class ADay(Trees):
    def full(self, count, lights):
        names = self.add(*NAMES[:count], lights=lights)
        self.assertEqual(len(names), count)
        self.assertEqual(settings.check(self.folder), [])
        rb = settings_rules(self.folder)
        for day in (DAY, DAY + datetime.timedelta(days=9)):
            prog = self.day(day)
            slots = prog["slots"]
            self.assertEqual((slots[0][0], slots[-1][0]), (8 * 60, 23 * 60))
            self.assertEqual(set(slots[0][1]), set(names))                       # every tree comes on at once
            self.assertEqual(set(s.look for s in slots[-1][1].values()), {None})
            self.assertEqual([s.look for s in slots[-2][1].values()], ["Classic Strings"] * count)
            for t in names:
                mine = [p[t] for _, p in slots if t in p and p[t].look]
                self.assertGreaterEqual(len(mine), 6)
                self.assertTrue(all(a.look != b.look for a, b in zip(mine, mine[1:])))
                if trees.has_lights(t):
                    self.assertEqual([rb.check(s.look, s.clear) for s in mine], [None] * len(mine))
                    self.assertNotIn(None, [s.clear for s in mine])
                else:
                    self.assertEqual(set(s.clear for s in mine), {None})
        return slots

    def test_one_tree(self):
        self.full(1, lambda i: True)

    def test_one_tree_without_lights(self):
        self.full(1, lambda i: False)

    def test_three_trees_some_with_lights(self):
        self.full(3, lambda i: i == 1)

    def test_three_trees_without_lights(self):
        self.full(3, lambda i: False)

    def test_twenty_trees(self):
        began = time.monotonic()
        slots = self.full(20, lambda i: i % 2 == 0)
        self.assertLess(time.monotonic() - began, 60)
        self.assertGreaterEqual(min(len(set(s.look for s in p.values())) for _, p in slots[:-2]), 16)   # few share a look

    def test_twenty_trees_without_lights(self):
        self.full(20, lambda i: False)

    def test_the_rules_do_not_bar_a_look_from_a_tree_without_lights(self):
        bare, lit = self.add("Bare", "Lit", lights=lambda i: i == 1)
        doc = {"slots": [{"at": "09:00", bare: {"look": "Red Blue", "clear": "steady-multi"}}]}       # pair-1 refuses that
        rb = settings_rules(self.folder)
        self.assertEqual(app.parse_program(doc, rulebook=rb)["slots"][0][1][bare], app.Setting("Red Blue", None))
        for doc in ({"slots": [{"at": "09:00", lit: {"look": "Red Blue", "clear": "steady-multi"}}]},
                    {"slots": [{"at": "09:00", "all": {"look": "Red Blue", "clear": "steady-multi"}}]}):
            with self.assertRaises(ValueError):
                app.parse_program(doc, rulebook=rb)
        prog = {"slots": [{"at": "09:00", "all": {"look": "Classic 4", "clear": "steady-multi"}}]}
        self.assertEqual(dict((t, s.clear) for t, s in app.parse_program(prog, rulebook=rb)["slots"][0][1].items()),
                         {bare: None, lit: "steady-multi"})

    def test_the_book_and_the_viewer_take_every_name(self):
        self.add(*NAMES)
        lib = viewer.Library(settings_dir=self.folder)
        d = lib.book()
        self.assertEqual([t["label"] for t in d["trees"]], NAMES)
        self.assertEqual([t["label"] for t in lib.listing()["trees"]], NAMES)
        slot = d["day"]["days"][0]["slots"][0]
        self.assertEqual([bool(e["own"]) for e in slot["trees"]], [i % 2 == 0 for i in range(20)])
        self.assertEqual(book.label("tree_1"), "樅の木")


def settings_rules(folder):
    from lamplighter.engine import rules
    return rules.Rulebook(None, folder=folder)


class Names(Trees):
    def test_each_gets_a_short_word_of_its_own(self):
        names = self.add(*NAMES)
        self.assertEqual(len(set(names)), 20)
        for n in names:
            self.assertRegex(n, r"^[a-z][a-z0-9_]*$")
            self.assertNotIn(n, trees.RESERVED)
        self.assertEqual([trees.label(n) for n in names], NAMES)
        self.assertEqual([trees.named(n) for n in NAMES], names)

    def test_what_a_name_cannot_be(self):
        self.add("Sapin")
        for bad in ("", "   ", "x" * 41, "All", "sapin", " SAPIN ", "a\x07b", None, 7):
            with self.assertRaises(ValueError, msg=repr(bad)):
                edits.add_tree(self.folder, bad, host="192.0.2.9", leds=100)
        for more in ({"leds": 0}, {"leds": True}, {"host": "example"}, {"height_ft": 900}, {"color": "red"}, {"layout": "../x.json"},
                     {"theme": {"forbid": ["teal"]}}):
            with self.assertRaises(ValueError, msg=repr(more)):
                edits.add_tree(self.folder, "Other", **dict({"host": "192.0.2.9", "leds": 100}, **more))
        self.assertEqual([t["label"] for t in edits.trees_of(self.folder)["trees"]], ["Sapin"])

    def test_the_last_tree_can_go_and_comes_back_as_it_was(self):
        self.assertTrue(edits.no_trees(self.folder))
        with self.assertRaises(ValueError):
            edits.remove_tree(self.folder, "fir")                 # an example
        name = self.add("Sapin")[0]
        edits.change_tree(self.folder, name, height_ft=7)
        self.assertFalse(edits.no_trees(self.folder))
        edits.remove_tree(self.folder, name)
        self.assertTrue(edits.no_trees(self.folder))
        self.assertTrue(edits.trees_of(self.folder)["example"])   # as at the start
        self.assertEqual(settings.damaged(self.folder), [])
        got = edits.add_tree(self.folder, "Sapin", host="192.0.2.9")
        self.assertEqual((got["name"], got["height_ft"], [t["label"] for t in edits.trees_of(self.folder)["trees"]]), (name, 7, ["Sapin"]))

    def test_the_examples_give_way_to_the_first_tree_of_the_users(self):
        self.assertTrue(edits.trees_of(self.folder)["example"])
        self.add("Sapin")
        got = edits.trees_of(self.folder)
        self.assertEqual(([t["label"] for t in got["trees"]], got["example"]), (["Sapin"], False))

    def test_a_new_name_changes_nothing_else(self):
        name, _ = self.add("Sapin", "Other")
        edits.save(self.folder, "day", "staples", {name: {"looks": ["Red Blue", "All Red"]}})
        before = self.day()["slots"]
        edits.rename_tree(self.folder, "sapin", "The big one")
        library.load(self.folder)
        self.assertEqual(self.day()["slots"], before)
        self.assertEqual((trees.named("The big one"), trees.named("Sapin")), (name, None))
        # its old name is free, and a tree that takes it is another tree
        new = edits.add_tree(self.folder, "Sapin", host="192.0.2.77", leds=100)["name"]
        self.assertNotEqual(new, name)

    def test_a_tree_that_comes_back_has_its_settings(self):
        name, _ = self.add("Sapin", "Other")
        theme = {"prefer": {"mostly": ["red"], "mostly_share": 0.5}, "others_a_day": 3}
        edits.change_tree(self.folder, "Sapin", theme=theme, height_ft=9)
        edits.save(self.folder, "day", "staples", {name: {"looks": ["All Red"]}})
        edits.remove_tree(self.folder, "Sapin")
        library.load(self.folder)
        self.assertEqual(settings.check(self.folder), [])
        self.assertEqual(set(self.day()["slots"][0][1]), {"other"})
        back = edits.add_tree(self.folder, "Sapin", host="192.0.2.78")
        self.assertEqual((back["name"], back["theme"], back["height_ft"], back["leds"], back["host"]), (name, theme, 9, 100, "192.0.2.78"))


def wait_for(pred, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


class WhilePlaying(Trees):
    def setUp(self):
        super().setUp()
        self.fakes = dict((n, PretendString(b)) for n, b in (("sapin", 100), ("second", 150), ("ete", 100)))
        self.add("Sapin", "Second")
        self.player = self.start()

    def start(self):
        return app.Player(self.root, hosts=dict((n, f.addr) for n, f in self.fakes.items()),
                          now=lambda: datetime.datetime(2037, 12, 11, 18, 0)).start()

    def tearDown(self):
        self.player.stop(saved=False)
        for f in self.fakes.values():
            f.close()
        super().tearDown()

    def tree(self, n):
        return self.player.state()["trees"].get(n) or {}

    def on(self, *names):
        return wait_for(lambda: all(self.tree(n).get("streaming") and self.tree(n)["mode"] == "rt" for n in names))

    def test_a_tree_added_renamed_removed_and_back(self):
        self.assertTrue(self.on("sapin", "second"), self.player.state())
        links = dict((n, t.link) for n, t in self.player.trees.items())
        edits.add_tree(self.folder, "Été", host="192.0.2.90", leds=100)
        self.assertTrue(self.on("sapin", "second", "ete"), self.player.state())

        self.player.act("Second", "hold", "Ember")                     # by the name people use
        self.player.set_brightness("Second", 35)
        self.assertTrue(wait_for(lambda: self.tree("second")["look"] == "Ember"))
        sent = self.tree("second")["frames_sent"]
        edits.rename_tree(self.folder, "Second", "By the door")
        self.assertTrue(wait_for(lambda: self.tree("second")["label"] == "By the door"))
        st = self.tree("second")
        self.assertEqual((st["look"], st["why"], st["brightness"]), ("Ember", "hold", 35))
        self.assertGreaterEqual(st["frames_sent"], sent)
        self.assertIn("By the door: Ember (hold)", self.player.state()["summary"])
        for n in ("sapin", "second"):
            self.assertIs(self.player.trees[n].link, links[n])          # neither string was logged in to again

        edits.remove_tree(self.folder, "By the door")
        self.assertTrue(wait_for(lambda: "second" not in self.player.state()["trees"]))
        self.assertTrue(wait_for(lambda: self.fakes["second"].mode == "movie"))        # back on its saved look
        self.assertTrue(self.on("sapin", "ete"))
        self.player.act("sapin", "hold", "All Red")                     # the files are written with the other gone

        edits.add_tree(self.folder, "By the door", host="192.0.2.91")
        self.assertTrue(self.on("second"), self.player.state())
        self.assertTrue(wait_for(lambda: self.tree("second")["look"] == "Ember"))
        self.assertEqual((self.tree("second")["why"], self.tree("second")["brightness"]), ("hold", 35))

        self.player.stop(saved=False)
        self.player = self.start()
        self.assertEqual((self.tree("second")["brightness"], self.player.trees["second"].hold.look), (35, "Ember"))
        self.assertEqual(self.player.trees["sapin"].hold.look, "All Red")

    def test_a_pick_by_name_over_http(self):
        self.assertTrue(self.on("sapin", "second"), self.player.state())
        edits.rename_tree(self.folder, "Second", "Sapin de Noël")
        self.assertTrue(wait_for(lambda: self.tree("second")["label"] == "Sapin de Noël"))
        srv = app.serve_http(self.player, 0)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = "http://127.0.0.1:%d/tree/%s/pick?look=Red%%20Blue" % (srv.server_address[1], urllib.parse.quote("Sapin de Noël"))
        with urllib.request.urlopen(urllib.request.Request(url, data=b"", method="POST"), timeout=30) as r:
            self.assertEqual(r.status, 200)
        self.assertTrue(wait_for(lambda: self.tree("second")["look"] == "Red Blue"))
        self.assertIsNone(self.tree("second")["clear"])                  # it has no lights of its own to set

    def test_a_string_changed_for_another(self):
        self.assertTrue(self.on("sapin", "second"), self.player.state())
        self.fakes["sapin"].close()
        self.fakes["sapin"] = PretendString(250)
        self.player.hosts["sapin"] = self.fakes["sapin"].addr
        edits.change_tree(self.folder, "Sapin", host="192.0.2.92", leds=250)
        self.assertTrue(wait_for(lambda: self.player.trees["sapin"].string.leds == 250))
        self.assertTrue(self.on("sapin", "second"), self.player.state())
        self.assertEqual(self.player.trees["sapin"].feed.size, 750)


if __name__ == "__main__":
    unittest.main()
