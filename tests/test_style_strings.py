"""Strings of old-fashioned bulbs: how they lie on the tree, and how whole strings blink."""
import datetime
import itertools
import math
import tracemalloc
import unittest
from unittest import mock

from lamplighter.engine import looks
from lamplighter.engine.named_colors import CLEAR_MATCH, GREEN, RED
from lamplighter.engine.night import tonight
from lamplighter.engine.styles import strings
from tests.look_tools import CEDAR, FIR, NIGHT, OFF, SPRUCE, TREES, column, frames_of, on_night, pixels

ON = bytes(CLEAR_MATCH)
STRINGS_ON = ((FIR, 10, 4), (SPRUCE, 15, 6), (CEDAR, 5, 2))       # tree, strings of 40, how many blink


def night_after(night, days=1):
    return night + datetime.timedelta(days=days)


def by_string(which, frames, tree):
    """{string: its color in every frame}. Fails unless all bulbs of a string are always alike."""
    out = {}
    for i in range(tree.leds):
        col = column(frames, i)
        if out.setdefault(which[i], col) != col:
            raise AssertionError("bulb %d is not as the rest of string %d" % (i, which[i]))
    return out


class WrappedStrings(unittest.TestCase):
    def test_strings_blink_hard_and_some_never_do(self):
        frames = frames_of(looks.find("Red Strings"))
        self.assertEqual({p for f in frames[::20] for p in pixels(f)}, {bytes(RED), OFF})
        dark = [pixels(f).count(OFF) for f in frames]
        self.assertTrue(0 < max(dark) < FIR.leds, max(dark))

    def test_the_two_kinds_of_string_can_have_a_color_each(self):
        frames = frames_of(looks.find("Green Red"))
        self.assertEqual({p for f in frames[::20] for p in pixels(f)}, {bytes(GREEN), bytes(RED), OFF})
        steady = set(pixels(frames[0]))
        for f in frames:
            steady &= set(pixels(f))
        self.assertIn(bytes(GREEN), steady)                  # the steady strings' color is always there


class Winding(unittest.TestCase):
    """Candle Strings: strings of 40 bulbs, end to end around the tree, wound afresh for each tree each night."""
    NIGHTS = [night_after(NIGHT, k) for k in range(60)]

    def test_sixty_nights_on_every_tree(self):
        seen = {}
        for tree, count, blinking in STRINGS_ON:
            co, n = looks.tree_coords(tree), tree.leds
            for night in self.NIGHTS:
                with self.subTest(tree=tree.name, night=night):
                    w = seen[tree.name, night] = strings.winding(tree, night)
                    # one line around the tree: a bulb's place on it is at the bulb's own angle ...
                    for i, c in enumerate(co):
                        off = (w.direction * c[0] / (2 * math.pi) - w.start - w.along[i]) % 1
                        self.assertLess(min(off, 1 - off), 1e-6)
                    # ... and a turn further along it is always lower
                    for i, j in itertools.combinations(range(0, n, 7), 2):
                        if abs((w.along[i] - w.along[j] + 0.5) % 1 - 0.5) < 0.01 and w.along[i] + 0.5 < w.along[j]:
                            self.assertGreaterEqual(co[i][1], co[j][1] - 0.02)
                    # every string is one unbroken run of 40 bulbs along it, from the top down
                    order = sorted(range(n), key=lambda i: (w.along[i], i))
                    runs = [(s, len(list(g))) for s, g in itertools.groupby(w.which[i] for i in order)]
                    self.assertEqual(runs, [(s, 40) for s in range(count)])
                    # the strings that blink are never side by side, and never all in one half
                    self.assertEqual(len(w.blinkers), blinking)
                    self.assertTrue(all(b - a > 1 for a, b in zip(w.blinkers, w.blinkers[1:])))
                    self.assertTrue(w.blinkers[0] < count / 2 <= w.blinkers[-1])
        for night in self.NIGHTS:
            self.assertEqual(len({seen[t, night].blinkers for t in TREES}), 3, night)
            self.assertNotEqual(seen["fir", night].which, seen["cedar", night].which, night)
        for before, night in zip(self.NIGHTS, self.NIGHTS[1:]):
            for t in TREES:
                self.assertNotEqual(seen[t, night].blinkers, seen[t, before].blinkers, (t, night))
                self.assertNotEqual(seen[t, night].which, seen[t, before].which, (t, night))

    def test_the_turns_are_a_little_uneven(self):
        for tree in map(looks.get_string, TREES):
            by_hand = strings.winding(tree, NIGHT)
            with mock.patch.object(strings, "WOUND_UNEVEN", 0.0):
                even = strings.winding(tree, NIGHT)
            self.assertEqual((by_hand.laps, by_hand.direction, by_hand.start), (even.laps, even.direction, even.start))
            self.assertNotEqual(by_hand.along, even.along)

    def test_the_layout_holds_all_night_and_changes_at_noon(self):
        def first(*when):
            return looks.first_frames(strings.candle_strings(FIR, night=tonight(datetime.datetime(*when))), 200)
        evening = first(2037, 12, 8, 23, 50)
        self.assertEqual(first(2037, 12, 9, 0, 30), evening)
        self.assertEqual(first(2037, 12, 9, 11, 59), evening)
        self.assertNotEqual(first(2037, 12, 9, 12, 0), evening)

    def test_the_look_plays_the_night_it_is_built_on(self):
        other = datetime.date(2037, 12, 19)
        with on_night(other):
            got = looks.first_frames(looks.find("Candle Strings").build(FIR), 200)
        self.assertEqual(got, looks.first_frames(strings.candle_strings(FIR, night=other), 200))
        self.assertNotEqual(got, looks.first_frames(strings.candle_strings(FIR, night=NIGHT), 200))


class WoundStringsBlink(unittest.TestCase):
    def test_whole_strings_blink_hard_and_the_beat_is_the_same_everywhere(self):
        def histories(frames, tree):
            return {tuple(c != OFF for c in column(frames, i)) for i in range(tree.leds)}
        beats = histories(looks.first_frames(strings.warm_strings(FIR, blink_share=0.4, warm=CLEAR_MATCH, level=1.0, even=True),
                                             2400), FIR)
        self.assertEqual(len(beats), 5)                          # steady, and four beats
        for tree, _, blinking in STRINGS_ON:
            for night in (NIGHT, night_after(NIGHT)):
                with self.subTest(tree=tree.name, night=night):
                    w = strings.winding(tree, night)
                    frames = looks.first_frames(strings.candle_strings(tree, night=night), 2400)
                    self.assertEqual({p for f in frames for p in pixels(f)}, {ON, OFF})
                    mine = by_string(w.which, frames, tree)
                    self.assertEqual({s for s, col in mine.items() if OFF in col}, set(w.blinkers))
                    got = histories(frames, tree)
                    self.assertTrue(beats <= got or got <= beats)     # a tree with more blinkers has more beats
                    self.assertEqual(len(got), 1 + blinking)
                    for s in w.blinkers:
                        runs = [(c, len(list(g)) / looks.FPS) for c, g in itertools.groupby(mine[s])][1:-1]
                        for c, seconds in runs:
                            low, high = (1.0, 3.0) if c == ON else (0.6, 1.5)
                            self.assertTrue(low - 0.06 <= seconds <= high + 0.06, (c, seconds))

    def test_with_every_string_blinking_each_has_its_own_beat(self):
        lk = looks.find("Candle Strings Blink")
        for tree, count, _ in STRINGS_ON:
            for night in (NIGHT, night_after(NIGHT)):
                with self.subTest(tree=tree.name, night=night):
                    with on_night(night):
                        frames = looks.first_frames(lk.build(tree), 60 * looks.FPS)
                    mine = by_string(strings.winding(tree, night).which, frames, tree)    # wound as Candle Strings
                    self.assertEqual(sorted(mine), list(range(count)))
                    for s, col in mine.items():
                        self.assertEqual(set(zip(col, col[1:])), {(ON, ON), (ON, OFF), (OFF, OFF), (OFF, ON)}, s)
                    self.assertEqual(len(set(map(tuple, mine.values()))), count)

    def test_two_hours_of_it_take_little_memory(self):
        stream = looks.find("Candle Strings Blink").build(SPRUCE)
        looks.first_frames(stream, 1200)
        tracemalloc.start()
        try:
            for _ in itertools.islice(stream, 2 * 3600 * looks.FPS):
                pass
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 200 * 1000)                        # a few frames of 1800 bytes


if __name__ == "__main__":
    unittest.main()
