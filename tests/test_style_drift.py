"""Snow that falls and piles up, leaves that let go of the tree, and snowfall."""
import unittest

from lamplighter.engine import looks
from lamplighter.engine.styles.drift import drift
from lamplighter.engine.styles.snowfall import snowfall
from tests.look_tools import FIR, frames_of, heights, pixels


class Drift(unittest.TestCase):
    def test_it_runs_for_its_seconds_or_for_ever(self):
        some = list(drift(FIR, seconds=3))
        self.assertEqual(len(some), 3 * looks.FPS)
        self.assertEqual(looks.first_frames(drift(FIR, seconds=None), 100)[:60], some)      # the same snow, only longer
        self.assertEqual(len(looks.first_frames(looks.find("Snowdrift").build(FIR), 50)), 50)

    def test_skipping_ahead_gives_the_same_frames(self):
        whole = list(drift(FIR, seconds=20))
        self.assertEqual(list(drift(FIR, seconds=20, skip=300)), whole[300:])

    def test_it_piles_up_from_the_bottom_under_its_cap(self):
        frames, h = list(drift(FIR, seconds=120)), heights(FIR)

        def bright(frame):
            return {i for i, p in enumerate(pixels(frame)) if sum(p) > 3 * 150}
        # a falling flake moves on, so a bulb that is bright at the end and was 5 s before is in the pile
        pile = bright(frames[-1]) & bright(frames[-1 - 5 * looks.FPS])
        self.assertTrue(pile, "two minutes should pile up some snow")
        self.assertLessEqual(max(h[i] for i in pile), 0.22 + 1e-9)          # the highest a drift may be


class LeafDrift(unittest.TestCase):
    def test_leaves_fall_from_the_crown_and_land_low(self):
        frames, h = frames_of(looks.find("Leaf Drift Dark")), heights(FIR)      # no sky, so what is lit is a leaf

        def lit(frame):
            return {i for i, p in enumerate(pixels(frame)) if any(p)}
        start, end = lit(frames[0]), lit(frames[-1])
        self.assertTrue(start and min(h[i] for i in start) >= 0.72, "the crown starts full of leaves")
        self.assertTrue([i for i in end - start if h[i] < 0.4], "within a minute some have landed low on the tree")


class Snowfall(unittest.TestCase):
    def test_the_settings_for_other_flakes_default_to_plain_snow(self):
        self.assertEqual(snowfall(FIR, dots=None, drift_amt=0.6, speeds=(1, 2), seed=71), looks.find("Snowfall").build(FIR))


if __name__ == "__main__":
    unittest.main()
