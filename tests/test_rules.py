"""The pairing-rules framework (rules.py) and the starter set's rules (starter/rules.json).

The rules are data the code evaluates: no rule, tag or mode list lives in Python.
"""
import json, os, subprocess, sys, tempfile, unittest

from lamplighter.engine import looks
from lamplighter.engine import rules
from lamplighter.engine import settings

SHIPPED = os.path.join(settings.STARTER, "rules.json")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def command(*args, **env):
    """Run rules.py with `args`: the finished process, its output as text."""
    return subprocess.run([sys.executable, "-B", "-m", "lamplighter.engine.rules"] + list(args), capture_output=True,
                          text=True, cwd=REPO, env=dict(os.environ, **env))


def doc(**kw):
    d = {"tags": {"warm": {"looks": ["Ember"]}}, "rules": []}
    d.update(kw)
    return d


def rule(rid="r1", **form):
    r = {"id": rid, "date": "2037-01-01", "said": "words"}
    r.update(form)
    return r


class Shipped(unittest.TestCase):
    def setUp(self):
        self.r = rules.load(SHIPPED)

    def test_every_tagged_look_is_a_library_look(self):
        names = {lk.name for lk in looks.LOOKS}
        for t, d in self.r.tags.items():
            self.assertLessEqual(d["looks"], names, t)

    def test_pairs_that_look_good_pass(self):
        for look, mode in (("Classic 4", "steady-multi"), ("Classic 6 Alt", "steady-multi"),
                           ("Classic 6 Blink", "steady-multi"), ("Gold Glow", "steady-multi"),
                           ("Red Steady Mix", "steady-warm-white"), ("Red Sparkles", "twinkle-warm-white"),
                           ("Red Blinkers", "steady-warm-white")):
            self.assertIsNone(self.r.check(look, mode), (look, mode))
        self.assertIn("rule own-1", self.r.check("Gold Glow", "slow-fade-warm-white"))
        for clear in ("off", "on", None):            # off, and anything that is not a mode
            self.assertIsNone(self.r.check("Red Steady Mix", clear))

    def test_each_rule_refuses_with_its_id_and_words(self):
        self.assertIn("rule pair-1", self.r.check("Starry Night", "steady-multi"))
        self.assertIn("rule pair-1", self.r.check("Red Green Swap", "steady-multi"))
        said = next(x["said"] for x in self.r.rules if x["id"] == "pair-1")
        self.assertIn(said, self.r.check("Red Green Swap", "steady-multi"))
        self.assertIn("rule pair-2", self.r.check("Red Steady Mix", "slow-fade-warm-white"))
        for mode in ("slow-switch", "fast-switch", "slow-fade", "slow-fade-multi", "slow-color-change"):
            self.assertIsNotNone(self.r.check("Classic 4", mode), mode)
            self.assertIn("rule pair-3", self.r.check("Classic 4", mode), mode)

    def test_a_draft_is_tagged_by_its_colors_or_its_own_tags(self):
        looks.draft_look({"name": "One Red", "style": "repeat", "settings": {"colors": [[255, 0, 0], [0, 0, 0]]}})
        looks.draft_look({"name": "Two Col", "style": "speckle", "settings": {"base": [255, 0, 0], "dot": [0, 9, 0]}})
        looks.draft_look({"name": "Says Multi", "style": "repeat", "tags": ["multi"],
                          "settings": {"colors": [[255, 0, 0]]}})
        self.assertEqual(self.r.tags_of("One Red"), {"solid"})
        self.assertEqual(self.r.tags_of("Two Col"), {"solid-pair"})
        self.assertIn("multi", self.r.tags_of("Says Multi"))
        self.assertIn("rule pair-1", self.r.check("One Red", "steady-multi"))

    def test_the_cli_says_the_rule_and_exits_1(self):
        r = command("Red Green Swap", "slow-switch")
        self.assertEqual(r.returncode, 1)
        self.assertIn("rule pair-", r.stdout)
        r = command("Classic 4", "steady-multi")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_red_with_white_is_tree_lights_off_only(self):
        for look in ("Candy Twist", "Red White Swap"):
            self.assertIn("rule pair-6", self.r.off_only(look))
            for clear in ("on", "steady-warm-white", "twinkle-warm-white"):
                self.assertIn("rule pair-6", self.r.check(look, clear), (look, clear))
            self.assertIsNone(self.r.check(look, "off"))
        self.assertIsNone(self.r.off_only("Red Blue Swap"))

    def test_the_cli_reads_the_settings_folders_rules_by_default(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "rules.json"), "w") as fh:
                json.dump(doc(rules=[rule("mine-1", never=["fast-switch"])]), fh)
            for name in ("trees.json", "looks.json", "colors.json"):
                os.symlink(os.path.join(settings.STARTER, name), os.path.join(folder, name))
            r = command("Classic 4", "fast-switch", LAMPLIGHTER_SETTINGS=folder)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("rule mine-1", r.stdout)


class Framework(unittest.TestCase):
    def test_the_three_checked_forms(self):
        r = rules.Rules(doc(rules=[rule("a", never=["fast-switch"]),
                                   rule("b", if_tag=["warm"], modes=["steady-warm-white"]),
                                   rule("c", if_mode=["steady-multi"], tags=["warm"]),
                                   rule("d", note="recorded only")]))
        self.assertIn("rule a", r.check("Classic 4", "fast-switch"))
        self.assertIn("rule b", r.check("Ember", "twinkle-warm-white"))
        self.assertIsNone(r.check("Ember", "steady-warm-white"))
        self.assertIn("rule c", r.check("Classic 4", "steady-multi"))
        self.assertIsNone(r.check("Classic 4", "twinkle-warm-white"))

    def test_off_only_and_keep_out(self):
        r = rules.Rules(doc(tags={"warm": {"looks": ["Ember"]}, "busy": {"looks": ["Classic 4"]}},
                            rules=[rule("a", off_only=["warm"]),
                                   rule("b", keep_out=["Orange Solid"], tag="busy")]))
        self.assertIn("rule a", r.check("Ember", "on"))
        self.assertIn("rule a", r.check("Ember", "steady-warm-white"))
        self.assertIsNone(r.check("Ember", "off"))
        self.assertIsNone(r.check("Ember", None))
        self.assertIn("rule a", r.off_only("Ember"))
        self.assertIsNone(r.off_only("Classic 4"))
        self.assertIsNone(r.check("Classic 4", "on"))
        looks.draft_look({"name": "Kept Out", "style": "repeat", "tags": ["busy"], "settings": {"colors": [[9, 9, 9]]}})
        r2 = rules.Rules(doc(tags={"busy": {"looks": []}}, rules=[rule("b", keep_out=["Kept Out"], tag="busy")]))
        self.assertEqual(r2.tags_of("Kept Out"), set())
        with self.assertRaises(ValueError) as cm:
            rules.Rules(doc(tags={"busy": {"looks": ["Classic 4"]}},
                            rules=[rule("b", keep_out=["Classic 4"], tag="busy")]))
        self.assertIn("keeps out", str(cm.exception))
        with self.assertRaises(ValueError):
            rules.Rules(doc(rules=[rule("b", keep_out=["Classic 4"], tag="nope")]))
        with self.assertRaises(ValueError):
            rules.Rules(doc(rules=[rule("a", off_only=[])]))

    def test_a_library_look_is_tagged_by_name_only(self):
        # a draft of the same name must not re-tag a library look
        looks.draft_look({"name": "Gold Solid", "style": "repeat", "tags": ["warm"],
                          "settings": {"colors": [[255, 62, 4]]}})
        r = rules.Rules(doc(tags={"one": {"looks": [], "color_count": [1, 1]}, "warm": {"looks": []}}))
        self.assertEqual(r.tags_of("Gold Solid"), set())

    def test_a_bad_file_is_refused_with_the_reason(self):
        bad = [
            (doc(rules=[rule(never=["warp-speed"])]), "unknown mode"),
            (doc(rules=[rule(if_tag=["nope"], modes=["steady-multi"])]), "unknown tag"),
            (doc(rules=[rule(), rule()]), "exactly one of"),
            (doc(rules=[rule(never=["slow-switch"]), rule(never=["fast-switch"])]), "id of its own"),
            (doc(rules=[{"id": "x", "date": "01-01", "said": "w", "never": ["slow-switch"]}]), "YYYY-MM-DD"),
            (doc(rules=[rule(never=["slow-switch"], modes=["slow-switch"])]), "takes"),
            (doc(extra=1), "rules file"),
            ({"tags": {"Bad Tag": {}}, "rules": []}, "lower-case"),
        ]
        for d, says in bad:
            with self.subTest(says=says):
                with self.assertRaises(ValueError) as cm:
                    rules.Rules(d)
                self.assertIn(says, str(cm.exception))

    def test_the_rulebook_rereads_a_change_and_keeps_the_last_good_rules(self):
        root = tempfile.mkdtemp()
        path = os.path.join(root, "rules.json")
        book = rules.Rulebook(root)
        self.assertIsNone(book.check("Classic 4", "fast-switch"))      # no file: nothing refused
        self.assertIn("no rules are checked", book.problem)
        with open(path, "w") as fh:
            json.dump(doc(rules=[rule("a", never=["fast-switch"])]), fh)
        self.assertIn("rule a", book.check("Classic 4", "fast-switch"))
        with open(path, "w") as fh:
            fh.write("{not json at all")
        self.assertIn("rule a", book.check("Classic 4", "fast-switch"))   # the last good rules
        self.assertIn("keeping the last good rules", book.problem)
        with open(path, "w") as fh:
            json.dump(doc(rules=[rule("b", never=["slow-switch", "fast-switch"])]), fh)
        self.assertIn("rule b", book.check("Classic 4", "fast-switch"))
        self.assertIsNone(book.problem)

    def test_no_rule_lives_in_python(self):
        # no mode name, tag or rule id in the evaluator
        with open(rules.__file__) as fh:
            src = fh.read()
        for word in ("steady-multi", "warm-white", "slow-switch", '"gold"', '"solid"', "pair-1"):
            self.assertNotIn(word, src)


if __name__ == "__main__":
    unittest.main()
