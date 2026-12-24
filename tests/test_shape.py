"""The made-up tree shapes, for strings with no bulb map: one point per bulb, the tree filled from top to bottom."""
import unittest

from lamplighter.engine import looks, shape

BULBS = {"fir": 400, "spruce": 600, "cedar": 200}


class Shapes(unittest.TestCase):
    def test_the_example_trees_have_a_shape_each(self):
        self.assertEqual(dict((n, len(shape.made_up(n, b))) for n, b in BULBS.items()), BULBS)
        self.assertEqual(dict((n, s.leds) for n, s in looks.STRINGS.items()), BULBS)
        self.assertNotEqual(shape.made_up("fir", 400), shape.made_up("cedar", 400))
        self.assertEqual(shape.made_up("fir", 250), shape.cone(250))      # a user's own tree of that name

    def test_every_point_is_in_range_and_the_tree_fills_it(self):
        for name, leds in list(BULBS.items()) + [("mine", 20), ("mine", 105), ("mine", 2000)]:
            with self.subTest(tree=name, leds=leds):
                points = shape.made_up(name, leds)
                self.assertEqual(len(points), leds)
                for p in points:
                    self.assertEqual(sorted(p), ["x", "y", "z"])
                    self.assertTrue(-1 <= p["x"] <= 1 and 0 <= p["y"] <= 1 and -1 <= p["z"] <= 1, p)
                self.assertEqual((min(p["y"] for p in points), max(p["y"] for p in points)), (0, 1))
                self.assertEqual(max(max(abs(p["x"]), abs(p["z"])) for p in points), 1)


if __name__ == "__main__":
    unittest.main()
