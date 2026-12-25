"""The look library: the looks of the starter set as a whole, and which of them pair alike with a tree's own
lights. What each look draws is held by test_frames.py, and how each style behaves by the test_style_*.py files."""
import json, os, tempfile, unittest

from lamplighter.engine import library, looks, settings
from tests.look_tools import FIR, SPRUCE, TREES, starter_doc, starter_rules


class Library(unittest.TestCase):
    def test_every_look_comes_from_the_starter_settings_in_their_order(self):
        self.assertEqual(os.path.abspath(library.STATE["dir"]), os.path.abspath(settings.STARTER))
        self.assertEqual(library.PROBLEMS, [])
        self.assertEqual([lk.name for lk in looks.LOOKS], [e["name"] for e in starter_doc("looks.json")["looks"]])
        self.assertEqual(looks.TEST_CARDS, [])

    def test_a_look_saved_as_a_movie_has_a_name_a_string_takes(self):
        for lk in looks.LOOKS:
            if lk.name not in looks.STREAM_ONLY:
                self.assertLessEqual(len(lk.name), looks.NAME_MAX, lk.name)

    def test_every_look_says_what_the_trees_own_lights_do(self):
        for lk in looks.LOOKS:
            self.assertIs(lk.approved, True, lk.name)
            self.assertIn(lk.clear_lights, looks.CLEAR_LIGHTS, lk.name)

    def test_find_names_what_exists(self):
        self.assertEqual(looks.find("Starry Night").name, "Starry Night")
        with self.assertRaises(KeyError) as cm:
            looks.find("Nope")
        self.assertIn("Starry Night", str(cm.exception))

    def test_only_a_kept_look_is_approved_and_a_test_card_is_not_a_look(self):
        def entry(name, status):
            return {"name": name, "status": status, "style": "repeat", "settings": {"colors": [[255, 0, 0]]}}
        got = library.parse_entries({"looks": [entry("Kept", "kept"), entry("Tried", "tried"), entry("Card", "test card"),
                                               entry("Draft", "draft")]})
        self.assertEqual([(lk.name, lk.approved) for lk in got.looks], [("Kept", True), ("Tried", False)])
        self.assertEqual([(lk.name, lk.approved) for lk in got.test_cards], [("Card", False)])
        self.assertEqual([e["name"] for e in got.drafts], ["Draft"])
        self.assertEqual(got.problems, [])


class Strings(unittest.TestCase):
    """A look is built for the string it is given: its bulbs and their places on the tree."""

    def test_a_string_is_found_by_its_name_or_address(self):
        self.assertEqual(TREES, ("fir", "spruce", "cedar"))
        for st in looks.STRINGS.values():
            self.assertIs(looks.string_for(st.name), st)
            self.assertIs(looks.string_for(st.host), st)
        self.assertIsNone(looks.string_for("192.0.2.1"))
        with self.assertRaises(KeyError):
            looks.get_string("maple")

    def test_the_first_tree_is_the_default(self):
        self.assertEqual(looks.first_tree(), starter_doc("trees.json")["trees"][0]["name"])

    def test_a_string_that_draws_slower_saves_fewer_frames(self):
        self.assertEqual([(st.fps, looks.save_step(st)) for st in looks.STRINGS.values()], [(20, 1), (10, 2), (20, 1)])

    def test_each_string_has_its_own_map_and_can_be_given_another(self):
        for st in looks.STRINGS.values():
            self.assertEqual(len(looks.load_layout(st)), st.leds)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "other.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"coordinates": looks.load_layout(SPRUCE)}, fh)
            self.assertEqual(looks.load_layout(looks.with_layout(FIR, path)), looks.load_layout(SPRUCE))
        self.assertIs(looks.with_layout(FIR, None), FIR)


class Pairings(unittest.TestCase):
    """Looks that differ only in how they move go with the same modes of a tree's built-in lights."""
    ALIKE = (("Candle Strings", ("Candle Strings Blink", "Candle Blink")),
             ("Warm Mix", ("Warm All Blink",)),
             ("Classic 6 Alt", ("Warm Shuffle",)),
             ("Red Gold Blink", ("Red Yellow Wink",)),
             ("White On Gold", ("Warm Pop", "Dim Gold Pop")),
             ("Gold On Green", ("Gold Green Snap",)),
             ("Red Green Swap", ("Red Green Snap", "Red Green Fill", "Red Blue Fill", "Red Dark Fill")))

    def test_looks_in_the_same_colors_pair_alike(self):
        rules = starter_rules()
        for name, others in self.ALIKE:
            for other in others:
                self.assertEqual(rules.tags_of(other), rules.tags_of(name), other)
                for mode in looks.CLEAR_MODES + ("on", "off"):
                    with self.subTest(look=other, like=name, mode=mode):
                        self.assertEqual(rules.check(other, mode) is None, rules.check(name, mode) is None)

    def test_what_goes_over_warm_white_and_what_over_multicolor(self):
        rules = starter_rules()
        for warm in ("Candle Blink", "Red Yellow Wink", "Warm Pop", "Gold Green Snap", "Red Green Fill", "Classic Candle"):
            for mode in ("off", "steady-warm-white", "twinkle-warm-white"):
                self.assertIsNone(rules.check(warm, mode), (warm, mode))
        for name in ("Warm All Blink", "Warm Shuffle"):
            self.assertIsNone(rules.check(name, "steady-multi"), name)
        for name in ("Candle Blink", "Candle Strings Blink", "Red Yellow Wink"):
            self.assertIsNotNone(rules.check(name, "steady-multi"), name)


if __name__ == "__main__":
    unittest.main()
