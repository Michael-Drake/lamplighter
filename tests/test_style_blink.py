"""Blink: which bulbs of a pattern go dark, and for how long."""
import unittest

from lamplighter.engine import looks
from lamplighter.engine.styles.blink import classic6_blink
from tests.look_tools import CEDAR, FIR, OFF, TREES, column, draft, lit_runs, px

RED, YELLOW, CANDLE, GOLD = [255, 0, 0], [255, 150, 0], [255, 110, 16], [255, 62, 4]


def palette(name):
    return [bytes(c) for c in looks.NAMED_PALETTES[name]]


class Blink(unittest.TestCase):
    def test_a_bulb_shows_its_own_color_or_nothing(self):
        for name, colors in (("Classic 6 Blink", "classic 6"), ("Classic 6 Alt", "classic 6 alt"), ("Warm Mix Blink", "warm mix")):
            pat, fr = palette(colors), looks.find(name).build(FIR)
            blinking = [i for i in range(FIR.leds) if OFF in column(fr, i)]
            self.assertEqual(len(blinking), 40, name)                           # a tenth of the bulbs
            for i in range(FIR.leds):
                self.assertEqual(set(column(fr, i)) - {OFF}, {pat[i % len(pat)]}, (name, i))

    def test_the_colors_do_not_change_which_bulbs_blink_or_when(self):
        a, b = looks.find("Classic 6 Alt").build(FIR), looks.find("Classic 6 Blink").build(FIR)
        for f in (0, 123):
            self.assertEqual([px(a[f], i) == OFF for i in range(FIR.leds)], [px(b[f], i) == OFF for i in range(FIR.leds)])

    def test_with_every_bulb_blinking_no_two_share_a_beat(self):
        for name, pat in (("Candle Blink", [bytes(CANDLE)]), ("Warm All Blink", palette("warm mix"))):
            for tree in map(looks.get_string, TREES):
                with self.subTest(look=name, tree=tree.name):
                    fr, beats = looks.find(name).build(tree), set()
                    for i in range(tree.leds):
                        col = column(fr, i)
                        self.assertEqual(set(col), {pat[i % len(pat)], OFF}, i)
                        beats.add(tuple(c == OFF for c in col))
                    self.assertEqual(len(beats), tree.leds)


class BlinkSomeColors(unittest.TestCase):
    """`blink_colors` names the colors that may blink, and `share` is then the share of those bulbs."""

    def draft(self, **settings):
        return draft("blink", **dict({"colors": [RED, YELLOW]}, **settings))

    def test_every_bulb_of_the_color_blinks_in_each_loop_and_no_other(self):
        for seconds in (2, 20):
            for tree in map(looks.get_string, TREES):
                with self.subTest(tree=tree.name, seconds=seconds):
                    fr = self.draft(blink_colors=[YELLOW], share=1.0, seconds=seconds).build(tree)
                    self.assertEqual(len(fr), looks.FPS * seconds)
                    for i in range(tree.leds):
                        self.assertEqual(set(column(fr, i)), {bytes(YELLOW), OFF} if i % 2 else {bytes(RED)}, i)

    def test_share_is_the_share_of_the_chosen_color(self):
        for tree in map(looks.get_string, TREES):
            fr = self.draft(blink_colors=[YELLOW], share=0.2).build(tree)
            blinking = [i for i in range(tree.leds) if OFF in column(fr, i)]
            self.assertTrue(all(i % 2 == 1 for i in blinking))
            self.assertEqual(len(blinking), int(tree.leds // 2 * 0.2))

    def test_naming_every_color_is_the_same_as_naming_none(self):
        plain = classic6_blink(FIR, colors=[tuple(RED), tuple(YELLOW)], share=0.2)
        self.assertEqual(self.draft(share=0.2).build(FIR), plain)
        self.assertEqual(self.draft(share=0.2, blink_colors=[RED, YELLOW]).build(FIR), plain)

    def test_only_the_yellow_of_classic_candle_blinks(self):
        pat, yellow = palette("classic candle"), bytes(looks.NAMED_COLORS["classic yellow"])
        self.assertEqual((len(pat), pat.count(yellow)), (8, 1))
        fr = looks.find("Classic Candle").build(FIR)
        for i in range(FIR.leds):
            c = pat[i % 8]
            self.assertEqual(set(column(fr, i)), {c, OFF} if c == yellow else {c}, i)

    def test_bad_settings_are_refused(self):
        for settings, why in (({"blink_colors": [[0, 0, 255]]}, "not one of the look's colors"),
                              ({"blink_colors": []}, "1-12"),
                              ({"blink_colors": [YELLOW], "share": 1.5}, "0 to 1")):
            with self.subTest(settings=settings), self.assertRaisesRegex(ValueError, why):
                self.draft(**settings)
        draft("blink", blink_colors=[RED])                       # without `colors` the colors are Classic 6's
        with self.assertRaisesRegex(ValueError, "not one of"):
            draft("blink", blink_colors=[YELLOW])


class BlinkTiming(unittest.TestCase):
    """`on` and `off` are ranges of seconds, and each blink draws its own from them."""

    def draft(self, **settings):
        return draft("blink", **dict({"colors": [CANDLE, YELLOW, CANDLE, GOLD], "blink_colors": [YELLOW], "share": 1.0}, **settings))

    def offs(self, tree, fr):
        """The lengths in frames of each yellow bulb's dark stretches."""
        return [lit_runs(column(fr, i), OFF) for i in range(1, tree.leds, 4)]

    def test_a_bulbs_dark_stretches_span_the_range(self):
        for tree in map(looks.get_string, TREES):
            with self.subTest(tree=tree.name):
                offs = self.offs(tree, self.draft(on=[1, 4], off=[0.2, 2.0]).build(tree))
                self.assertGreaterEqual(min(len(set(r)) for r in offs), 3)       # not one length: several
                spreads = sorted((max(r) - min(r)) / looks.FPS for r in offs)
                self.assertGreaterEqual(spreads[len(spreads) // 2], 1.2)           # the typical bulb: two thirds of the range
                self.assertGreaterEqual(spreads[0], 0.4)
                pooled = [n for r in offs for n in r]
                self.assertLessEqual(min(pooled), 0.3 * looks.FPS)
                self.assertGreaterEqual(max(pooled), 1.9 * looks.FPS)

    def test_without_them_a_bulb_is_off_for_a_moment(self):
        lengths = [n for r in self.offs(FIR, self.draft().build(FIR)) for n in r]
        # 0.2-0.6 s is 4-12 frames; where the loop wraps two may join, so up to 24
        self.assertTrue(lengths and all(4 <= n <= 24 for n in lengths), (min(lengths), max(lengths)))
        self.assertEqual(self.draft(on=[1, 4], off=[0.2, 0.6]).build(FIR), self.draft().build(FIR))

    def test_a_short_loop_stays_seamless(self):
        fr = self.draft(seconds=10, on=[0.5, 1.5], off=[0.3, 1.0]).build(CEDAR)
        self.assertEqual(len(fr), 10 * looks.FPS)
        for r in self.offs(CEDAR, fr):
            self.assertTrue(r and min(r) >= 0.3 * looks.FPS, r)

    def test_bad_timing_is_refused(self):
        for settings, why in (({"off": [2.0, 0.2]}, "low is above high"),
                              ({"off": [0.2]}, "two numbers"),
                              ({"off": [0.01, 1]}, "off: seconds from 0.05 to 10"),
                              ({"on": [0.1, 2]}, "on: seconds from 0.25 to 30"),
                              ({"off": [0.2, 11]}, "off: seconds from"),
                              ({"off": ["a", 1]}, "expected a number"),
                              ({"on": [10, 20], "off": [1, 5], "seconds": 20}, "fit in the 20 s loop")):
            with self.subTest(settings=settings), self.assertRaisesRegex(ValueError, why):
                self.draft(**settings)


if __name__ == "__main__":
    unittest.main()
