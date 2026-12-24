"""The settings folder (settings.py): the starter set, the looks as data (library.py, drafts.py), named colors,
keeping and dropping a draft, loud name clashes, the history of each file, `lamplighter check` and the first start.

The frame digests of every look of the starter set are test_frames.py's.
"""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
import urllib.error, urllib.request

from lamplighter import app
from lamplighter.engine import library
from lamplighter.engine import looks
from lamplighter.engine import named_colors
from lamplighter.engine import rules
from lamplighter.engine import settings
from lamplighter.strings.pretend import PretendString

FIR = looks.get_string("fir")
STARTER = settings.STARTER
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    with open(path) as fh:
        return json.load(fh)


def write(path, doc):
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=1)


def command(*args):
    """Run `python3 -m lamplighter` with `args`: the finished process, its output as text."""
    return subprocess.run([sys.executable, "-B", "-m", "lamplighter"] + list(args), capture_output=True, text=True, cwd=REPO)


def wait_for(pred, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


class Reloads(unittest.TestCase):
    """Every test that loads another folder into the library puts the starter set back."""

    def tearDown(self):
        library.load(STARTER)
        super().tearDown()


class TheStarterSet(unittest.TestCase):
    def test_the_folder_has_every_file_and_checks_clean(self):
        for f in settings.FILES:
            self.assertTrue(os.path.exists(os.path.join(STARTER, f)), f)
        self.assertEqual(settings.check(STARTER), [])
        self.assertEqual(library.PROBLEMS, [])

    def test_all_91_looks_are_kept_entries(self):
        doc = read(os.path.join(STARTER, "looks.json"))
        self.assertEqual(len(doc["looks"]), 91)
        self.assertEqual(set(e["status"] for e in doc["looks"]), {"kept"})
        self.assertEqual((len(looks.LOOKS), looks.TEST_CARDS), (91, []))
        self.assertEqual(library.drafts_of(), ([], [], {}))
        # the one-off builders are named styles an entry points at (the test card's has none here)
        used = set(e["style"] for e in doc["looks"])
        self.assertEqual(looks.NAMED_STYLES - used, {"blue test"})

    def test_the_named_colors_are_the_builders_own(self):
        named, palettes = settings.load_colors(STARTER)
        want = {"red": named_colors.RED, "green": named_colors.GREEN, "orange": named_colors.ORANGE, "blue": named_colors.BLUE,
                "pink": named_colors.PINK, "purple": named_colors.PURPLE, "white": named_colors.WHITE, "gold": named_colors.GOLD,
                "yellow gold": named_colors.YGOLD, "amber": named_colors.AMBER, "pure white": named_colors.PWHITE,
                "dim gold": named_colors.DIM_GOLD, "candle": named_colors.CLEAR_MATCH, "yellow": named_colors.YELLOW,
                "classic gold": named_colors.CLASSIC_GOLD, "classic yellow": named_colors.CLASSIC_YELLOW}
        self.assertEqual(named, want)
        for name, const in (("warm mix", named_colors.WARM_MIX), ("hot mix", named_colors.HOT_MIX),
                            ("classic candle", named_colors.CLASSIC_CANDLE), ("classic 6", list(named_colors.CLASSIC6)),
                            ("classic 6 alt", named_colors.CLASSIC_6_ALT), ("warm shuffle", named_colors.WARM_SHUFFLE),
                            ("golds", named_colors.GOLDS), ("golds 2", named_colors.GOLDS2), ("embers", named_colors.EMBERS),
                            ("harvest", named_colors.HARVEST), ("leaves", named_colors.LEAVES)):
            self.assertEqual(palettes[name], list(const), name)

    def test_the_trees_are_settings(self):
        doc = read(os.path.join(STARTER, "trees.json"))
        self.assertEqual([t["name"] for t in doc["trees"]], list(looks.STRINGS))
        self.assertEqual(looks.STRINGS["spruce"]._replace(device=""), looks.TreeString(
            "spruce", "192.0.2.12", 600, None, 10, 2000, "", "light.spruce_lights", True, 7))
        self.assertEqual(looks.first_tree(), "fir")
        self.assertIsNone(looks.trees.PROBLEM)

    def test_a_looks_tags_are_on_its_entry_or_in_the_rules_file(self):
        self.assertEqual(sorted(looks.LOOK_TAGS["Classic Candle"]), ["gold"])
        r = rules.load(os.path.join(STARTER, "rules.json"))
        self.assertEqual(r.tags_of("Warm Mix"), {"multi"})
        self.assertEqual(r.tags_of("Candy Twist"), {"red-white", "solid-pair"})
        self.assertEqual(r.tags_of("All Red"), {"red-on-multi"})             # named in rules.json
        self.assertEqual(r.check_tags(looks.LOOK_TAGS), [])

    def test_its_one_program_is_the_default(self):
        self.assertEqual(os.listdir(os.path.join(STARTER, "programs")), ["default.json"])
        app.parse_program(read(os.path.join(STARTER, "programs", "default.json")))

    def test_no_look_row_is_code(self):
        with open(library.__file__) as fh:
            src = fh.read()
        for word in ("Look(\"", "classic6_blink(", "Red Sparkles", "CLASSIC_CANDLE"):
            self.assertNotIn(word, src)


class NamedColors(Reloads):
    def folder(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        shutil.copytree(STARTER, os.path.join(d, "s"))
        return os.path.join(d, "s")

    def test_a_color_by_name_or_rgb_is_the_same_look(self):
        a = looks.draft_look({"name": "By Name", "style": "repeat", "settings": {"colors": ["candle", "classic gold"]}})
        b = looks.draft_look({"name": "By Rgb", "style": "repeat",
                              "settings": {"colors": [list(named_colors.CLEAR_MATCH), list(named_colors.CLASSIC_GOLD)]}})
        self.assertEqual(a.build(FIR), b.build(FIR))
        c = looks.draft_look({"name": "By Palette", "style": "repeat", "settings": {"colors": "classic candle"}})
        self.assertEqual(c.build(FIR), looks.alternate(FIR, named_colors.CLASSIC_CANDLE))

    def test_an_unknown_name_is_refused_in_words(self):
        with self.assertRaises(ValueError) as cm:
            looks.draft_look({"name": "Nope", "style": "repeat", "settings": {"colors": ["mauve"]}})
        self.assertIn("no color called 'mauve'", str(cm.exception))

    def test_retuning_a_named_color_changes_every_look_that_uses_it(self):
        d = self.folder()
        before = dict((n, looks.find(n).build(FIR)) for n in ("Red Blue", "Red Gold", "Gold Glow", "Classic Candle"))
        doc = read(os.path.join(d, "colors.json"))
        doc["colors"]["red"] = [250, 0, 0]
        write(os.path.join(d, "colors.json"), doc)
        library.load(d)
        self.assertEqual(library.PROBLEMS, [])
        self.assertNotEqual(looks.find("Red Blue").build(FIR), before["Red Blue"])
        self.assertNotEqual(looks.find("Red Gold").build(FIR), before["Red Gold"])
        self.assertEqual(looks.find("Gold Glow").build(FIR), before["Gold Glow"])        # no red in it
        self.assertEqual(looks.find("Classic Candle").build(FIR), before["Classic Candle"])
        self.assertEqual(looks.find("Red Blue").build(FIR)[0][:3], bytes([250, 0, 0]))


class Drafts(unittest.TestCase):
    def test_multi_and_solid_are_worked_out_from_the_colors(self):
        r = rules.load(os.path.join(STARTER, "rules.json"))
        looks.draft_look({"name": "Three Cols", "style": "repeat", "settings": {"colors": ["red", "green", "blue"]}})
        looks.draft_look({"name": "One Col", "style": "repeat", "settings": {"colors": ["red", "red"]}})
        looks.draft_look({"name": "Names Gold", "style": "repeat", "tags": ["gold"],
                          "settings": {"colors": ["gold", "amber", "yellow gold"]}})
        self.assertEqual(r.tags_of("Three Cols"), {"multi"})
        self.assertEqual(r.tags_of("One Col"), {"solid"})
        self.assertEqual(r.tags_of("Names Gold"), {"gold", "multi"})
        self.assertIsNone(r.check("Three Cols", "steady-multi"))

    def test_a_streamed_look_may_have_a_long_name_and_so_may_a_draft_of_one(self):
        self.assertGreater(len("Candle Strings Blink"), 15)
        self.assertTrue(looks.find("Candle Strings Blink").approved)
        self.assertTrue(looks.draft_look({"name": "Candle Strings Long", "style": "candle strings", "settings": {}}))
        with self.assertRaises(ValueError) as cm:       # a loop is stored in the string under its name
            looks.draft_look({"name": "Candle Repeat Long", "style": "repeat", "settings": {"colors": ["red"]}})
        self.assertIn("1-15", str(cm.exception))


def make_root(drafts=()):
    """A player root whose settings are the starter set, with these drafts, one plain program and no made days."""
    root = tempfile.mkdtemp()
    folder = os.path.join(root, "settings")
    shutil.copytree(STARTER, folder)
    os.remove(os.path.join(folder, "days.json"))
    p = os.path.join(folder, "looks.json")
    doc = read(p)
    doc["looks"] += [dict(d, status="draft") for d in drafts]
    write(p, doc)
    write(os.path.join(folder, "programs", "default.json"),
          {"slots": [{"at": "00:00", "fir": "Classic 4", "spruce": "Classic 4", "cedar": "Red Steady Mix"}],
           "fallback": {"fir": "Classic 4"}})
    return root


GOLDISH = {"name": "Goldish", "style": "repeat", "settings": {"colors": ["classic gold", "candle"]}, "note": "a trial"}


class KeepADraft(Reloads):
    def setUp(self):
        self.root = make_root([GOLDISH, {"name": "Throwaway", "style": "repeat", "settings": {"colors": ["blue"]}}])
        self.folder = os.path.join(self.root, "settings")
        self.fakes = dict((n, PretendString(s.leds)) for n, s in looks.STRINGS.items())
        self.player = app.Player(self.root, app.StringLink, hosts=dict((n, f.addr) for n, f in self.fakes.items()))
        self.player.start()

    def tearDown(self):
        self.player.stop(saved=False)
        for f in self.fakes.values():
            f.close()
        shutil.rmtree(self.root)
        super().tearDown()

    def test_keep_is_one_command_and_the_player_lists_it_without_a_restart(self):
        st = self.player.state()
        self.assertIn("Goldish", st["drafts"])
        self.assertNotIn("Goldish", st["looks"])
        r = command("keep", "--root", self.root, "Goldish")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("kept 'Goldish'", r.stdout)
        st = self.player.state()
        self.assertIn("Goldish", st["looks"])
        self.assertNotIn("Goldish", st["drafts"])
        self.assertTrue(looks.find("Goldish").approved)
        entry = [e for e in read(os.path.join(self.folder, "looks.json"))["looks"] if e["name"] == "Goldish"][0]
        self.assertEqual((entry["status"], entry["note"]), ("kept", "a trial"))
        # the old copy is in history
        # (two copies: the player numbering the hand-written drafts at its start, then keep)
        hist = sorted(h for h in os.listdir(os.path.join(self.folder, "history")) if h.startswith("looks."))
        self.assertEqual(len(hist), 2)
        olds = [[(e["status"], e.get("number")) for e in read(os.path.join(self.folder, "history", h))["looks"]
                 if e["name"] == "Goldish"] for h in hist]
        self.assertIn([("draft", entry["number"])], olds)     # the copy keep made: a draft, with its number
        # a kept look plays, and a program may name it (never a draft)
        self.player.act("fir", "pick", "Goldish")
        self.assertTrue(wait_for(lambda: self.player.state()["trees"]["fir"]["look"] == "Goldish"
                                 and self.player.state()["trees"]["fir"]["streaming"]))
        app.parse_program({"slots": [{"at": "10:00", "all": "Goldish"}]})

    def test_keep_and_drop_over_http(self):
        srv = app.serve_http(self.player, 0)
        self.addCleanup(srv.shutdown)
        url = "http://127.0.0.1:%d/look/" % srv.server_address[1]
        with urllib.request.urlopen(urllib.request.Request(url + "drop?name=Throwaway", method="POST")) as resp:
            st = json.load(resp)
        self.assertNotIn("Throwaway", st["drafts"])
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(urllib.request.Request(url + "keep?name=Classic%204", method="POST"))
        self.assertIn("no draft called 'Classic 4'", json.load(cm.exception)["error"])
        with urllib.request.urlopen(urllib.request.Request(url + "keep?name=Goldish", method="POST")) as resp:
            self.assertIn("Goldish", json.load(resp)["looks"])
        self.assertEqual(len(os.listdir(os.path.join(self.folder, "history"))), 2)

    def test_drop_never_drops_a_kept_look(self):
        with self.assertRaises(ValueError):
            app.drop_draft(self.folder, "Classic 4")
        self.assertTrue(looks.find("Classic 4").approved)


class LoudClashes(Reloads):
    def setUp(self):
        self.root = make_root([{"name": "Classic 4", "style": "repeat", "settings": {"colors": ["red"]}},
                               {"name": "A Name Too Long", "style": "repeat", "settings": {"colors": ["red"]}},
                               {"name": "A Name Far Too Long", "style": "repeat", "settings": {"colors": ["red"]}},
                               GOLDISH])
        self.player = app.Player(self.root, app.StringLink, hosts=dict((n, ("127.0.0.1:9", ("127.0.0.1", 9)))
                                                               for n in looks.STRINGS))

    def tearDown(self):
        shutil.rmtree(self.root)
        super().tearDown()

    def test_a_draft_named_like_a_kept_look_is_a_problem_with_its_reason(self):
        st = self.player.state()
        clash = [p for p in st["problems"] if "Classic 4" in p]
        self.assertEqual(len(clash), 1, st["problems"])
        self.assertIn("already a look", clash[0])
        self.assertIn("Goldish", st["drafts"])
        self.assertIn("A Name Too Long", st["drafts"])     # 15 characters: fine

    def test_pick_or_hold_of_the_clashing_name_answers_with_the_clash(self):
        for action in ("pick", "hold"):
            with self.assertRaises(ValueError) as cm:
                self.player.act("fir", action, "Classic 4")
            self.assertIn("already a look", str(cm.exception))
        self.assertIsNone(self.player.trees["fir"].hold)

    def test_the_15_character_limit_is_loud_the_same_way(self):
        st = self.player.state()
        self.assertTrue(any("A Name Far Too Long" in p and "1-15" in p for p in st["problems"]), st["problems"])
        with self.assertRaises(ValueError) as cm:
            self.player.act("fir", "pick", "A Name Far Too Long")
        self.assertIn("1-15", str(cm.exception))

    def test_a_chaser_over_a_draft_plays_and_a_bad_one_answers_with_why(self):
        folder = os.path.join(self.root, "settings")
        doc = settings.read_file(folder, "looks.json")
        doc["looks"] += [{"name": "Goldish Long Chaser", "style": "chaser over", "status": "draft",
                          "settings": {"over": "Goldish", "count": 2}},
                         {"name": "Lost Chaser", "style": "chaser over", "status": "draft", "settings": {"over": "Goldsh"}},
                         {"name": "Lost Base", "style": "chasers", "status": "draft",
                          "settings": {"base": "clasic 6", "head": "white"}}]
        settings.write(folder, "looks.json", doc)
        self.player.act("fir", "hold", "Goldish Long Chaser")
        self.assertEqual(self.player.trees["fir"].hold.look, "Goldish Long Chaser")
        for name, why in (("Lost Chaser", "no look called 'Goldsh'"), ("Lost Base", "no color or palette")):
            with self.assertRaises(ValueError) as cm:      # pages/api.py answers a ValueError with a 400
                self.player.act("fir", "hold", name)
            self.assertIn(why, str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            app.drop_draft(folder, "Goldish")
        self.assertIn("Goldish Long Chaser", str(cm.exception))
        self.assertEqual(app.keep_look(folder, "Goldish Long Chaser")["status"], "kept")

    def test_keep_refuses_a_clashing_draft(self):
        with self.assertRaises(ValueError) as cm:
            app.keep_look(os.path.join(self.root, "settings"), "Classic 4")
        self.assertIn("rename the draft first", str(cm.exception))


class History(unittest.TestCase):
    def test_every_write_keeps_a_dated_copy_and_history_is_capped(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        settings.write(d, "colors.json", {"colors": {}})        # first write: nothing to copy
        self.assertFalse(os.path.exists(os.path.join(d, "history")))
        was = settings.HISTORY_KEEP
        settings.HISTORY_KEEP = 3
        try:
            for i in range(5):
                settings.write(d, "colors.json", {"colors": {}, "note": str(i)})
        finally:
            settings.HISTORY_KEEP = was
        hist = sorted(os.listdir(os.path.join(d, "history")))
        self.assertEqual(len(hist), 3)
        self.assertTrue(all(h.startswith("colors.") and h.endswith(".json") for h in hist))
        self.assertEqual(read(os.path.join(d, "colors.json"))["note"], "4")


class Check(unittest.TestCase):
    def test_the_starter_set_checks_clean(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        settings.begin(root)
        r = command("check", "--root", root, "2037-01-02")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("SETTINGS", r.stdout)
        self.assertIn("plays days.json 2037-01-02", r.stdout)

    def test_check_names_the_file_and_the_entry(self):
        root = make_root()
        self.addCleanup(shutil.rmtree, root)
        p = os.path.join(root, "settings", "looks.json")
        doc = read(p)
        [e for e in doc["looks"] if e["name"] == "Red Blue"][0]["settings"]["colors"] = ["red", "mauve"]
        [e for e in doc["looks"] if e["name"] == "Ember"][0]["tags"] = ["nope"]
        write(p, doc)
        t = os.path.join(root, "settings", "trees.json")
        tdoc = read(t)
        tdoc["trees"][1]["fps"] = 0
        write(t, tdoc)
        r = command("check", "--root", root, "2037-12-10")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('SETTINGS looks.json: look "Red Blue": colors: no color called \'mauve\'', r.stdout)
        self.assertIn('SETTINGS looks.json: look "Ember": tag nope is not a tag of rules.json', r.stdout)
        self.assertIn("SETTINGS trees.json tree spruce: fps is a whole number 1-20", r.stdout)

    def test_a_bad_entry_never_takes_the_others_down(self):
        doc = read(os.path.join(STARTER, "looks.json"))
        doc["looks"][0]["style"] = "nope"
        got = library.parse_entries(doc)
        self.assertEqual(len(got.looks) + len(got.test_cards), 90)
        self.assertEqual(len(got.problems), 1)
        self.assertIn('look "Classic 4": style:', got.problems[0])


class FirstStart(Reloads):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.folder = os.path.join(self.root, "settings")

    def tearDown(self):
        shutil.rmtree(self.root)
        super().tearDown()

    def test_a_new_data_folder_holds_no_copy_and_reads_as_the_starter_set(self):
        self.assertEqual(settings.begin(self.root), self.folder)
        self.assertEqual(settings.check(self.folder), [])
        self.assertEqual([f for f in os.listdir(self.folder) if f.endswith(".json")], [])
        for name in settings.LAYERED:
            self.assertEqual(settings.read_file(self.folder, name), read(os.path.join(STARTER, name)) if name != "looks.json"
                             else dict(read(os.path.join(STARTER, name)), next_number=1000), name)

    def test_a_folder_that_is_a_whole_set_is_never_touched(self):
        shutil.copytree(STARTER, self.folder)
        settings.write(self.folder, "colors.json", {"colors": {"red": [250, 0, 0]}})
        settings.begin(self.root)
        self.assertFalse(settings.is_layer(self.folder))
        self.assertEqual(read(os.path.join(self.folder, "colors.json")), {"colors": {"red": [250, 0, 0]}})

    def test_the_players_state_is_kept_across_the_first_start(self):
        write(os.path.join(self.root, "holds.json"), {"spruce": {"look": "Classic Candle", "clear": "steady-warm-white"}})
        write(os.path.join(self.root, "brightness.json"), {"fir": {"level": 80, "slot": None}})
        settings.begin(self.root)
        player = app.Player(self.root, app.StringLink, hosts=dict((n, ("127.0.0.1:9", ("127.0.0.1", 9))) for n in looks.STRINGS))
        self.assertEqual(player.settings, self.folder)
        self.assertEqual(player.trees["spruce"].hold, app.Setting("Classic Candle", "steady-warm-white"))
        self.assertEqual(player.trees["fir"].brightness, 80)
        self.assertEqual(player.programs.dirs[0], os.path.join(self.folder, "programs"))


if __name__ == "__main__":
    unittest.main()
