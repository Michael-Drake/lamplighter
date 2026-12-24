"""Repeat, Swap and the test card: patterns that hold still, or shift on a beat."""
import unittest

from lamplighter.engine import looks
from tests.look_tools import FIR, TREES, draft, heights, pixels


class Repeat(unittest.TestCase):
    def test_a_swap_changes_once_and_holds_each_half_for_its_seconds(self):
        for name, every in (("Red Green Swap", 6), ("Red Blue Swap", 10), ("Red White Swap", 10)):
            fr = looks.find(name).build(FIR)
            self.assertEqual(len(fr), 2 * every * looks.FPS, name)
            self.assertEqual(fr.index(fr[-1]), every * looks.FPS, name)
            self.assertEqual(len(set(fr)), 2, name)

    def test_the_test_card_is_darkest_at_the_top(self):
        for tree in map(looks.get_string, TREES):
            fr = draft("blue test").build(tree)
            h = heights(tree)
            blues = [p[2] for p in pixels(fr[0])]
            order = sorted(range(tree.leds), key=h.__getitem__)
            self.assertEqual([blues[i] for i in order], sorted(blues, reverse=True))
            self.assertEqual(sorted(set(blues)), [2, 4, 7, 11, 16, 24])


if __name__ == "__main__":
    unittest.main()
