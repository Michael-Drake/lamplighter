"""Fill (the whole tree turns from one color to another and back) and Shuffle (bulbs trade colors for ever)."""
import collections
import itertools
import json
import os
import tempfile
import unittest

from lamplighter.engine import looks
from lamplighter.engine.styles.fill import shuffle
from tests.look_tools import CEDAR, FIR, TREES, column, draft, pixels

FPS = looks.FPS


def load(entries):
    """(looks, errors) of a drafts file with these entries."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "drafts.json")
        with open(path, "w") as fh:
            json.dump({"drafts": entries}, fh)
        return looks.load_drafts(path)


class Fill(unittest.TestCase):
    A, B = bytes((0, 110, 0)), bytes((255, 0, 0))
    RUN, REST = 45 * FPS, 3 * FPS

    @classmethod
    def setUpClass(cls):
        cls.n = CEDAR.leds
        cls.frames = looks.find("Red Green Fill").build(CEDAR)
        cls.counts = [pixels(f).count(cls.B) for f in cls.frames]       # how many bulbs are on the second color

    def test_every_pixel_is_one_color_or_the_other(self):
        self.assertEqual(len(self.frames), 2 * (self.RUN + self.REST))
        self.assertEqual({p for f in self.frames for p in pixels(f)}, {self.A, self.B})

    def test_each_bulb_switches_once_out_and_once_back(self):
        out, back = self.counts[:self.RUN + self.REST], self.counts[self.RUN + self.REST:]
        self.assertEqual((out, back), (sorted(out), sorted(back, reverse=True)))
        for i in range(self.n):
            col = column(self.frames, i)
            self.assertEqual(sum(col[f] != col[f - 1] for f in range(len(col))), 2, i)

    def test_it_fills_empties_and_loops_without_a_seam(self):
        self.assertEqual((max(self.counts), min(self.counts), self.counts[-1]), (self.n, 0, 0))
        self.assertLessEqual(sum(a != b for a, b in zip(pixels(self.frames[-1]), pixels(self.frames[0]))), 1)

    def test_the_switches_come_at_an_even_rate(self):
        window = 5 * FPS
        for start, sign in ((0, 1), (self.RUN + self.REST, -1)):
            seg = [self.counts[start - 1] if start else 0] + self.counts[start:start + self.RUN]
            for f in range(self.RUN - window + 1):
                self.assertTrue(14 <= sign * (seg[f + window] - seg[f]) <= 31, start + f)      # 200 bulbs in 45 s: 22

    def test_the_settings_are_checked(self):
        def entry(name, **settings):
            return {"name": name, "style": "fill", "settings": settings}
        blue, yellow = [0, 0, 255], [255, 150, 0]
        got, errors = load([entry("Good", colors=[blue, yellow], seconds=20), entry("One", colors=[blue], seconds=20),
                            entry("Three", colors=[blue, yellow, [255, 0, 0]]), entry("Same", colors=[blue, blue]),
                            entry("Long", colors=[blue, yellow], seconds=60), entry("Rest", colors=[blue, yellow], rest=-1),
                            entry("None", seconds=20)])
        self.assertEqual([lk.name for lk in got], ["Good"])
        self.assertEqual(len(got[0].build(FIR)), 2 * (20 + 3) * FPS)
        whys = ("exactly two colors", "exactly two colors", "two different colors", "at most 60 seconds",
                "expected a number 0 to 30", "fill needs colors")
        self.assertEqual(len(errors), len(whys))
        for error, why in zip(errors, whys):
            self.assertIn(why, error)


class Shuffle(unittest.TestCase):
    MINUTES = 10

    @classmethod
    def setUpClass(cls):
        cls.n = CEDAR.leds
        cls.pattern = looks.NAMED_PALETTES["classic 6 alt"]
        frames = draft("shuffle", colors="classic 6 alt", every=8).build(CEDAR)
        cls.bulbs = [pixels(f) for f in itertools.islice(frames, cls.MINUTES * 60 * FPS)]

    def test_it_begins_as_the_pattern(self):
        self.assertEqual(self.bulbs[0], [bytes(self.pattern[i % 10]) for i in range(self.n)])

    def test_the_number_of_bulbs_on_each_color_never_changes(self):
        want = collections.Counter(self.bulbs[0])
        self.assertEqual(sorted(want.values()), [20, 20, 40, 40, 40, 40])
        for f, now in enumerate(self.bulbs):
            self.assertEqual(collections.Counter(now), want, f)

    def test_a_bulb_holds_a_color_for_a_second_and_shows_them_all(self):
        for i in range(self.n):
            col = [b[i] for b in self.bulbs]
            changes = [f for f in range(1, len(col)) if col[f] != col[f - 1]]
            self.assertGreaterEqual(min(b - a for a, b in zip(changes, changes[1:])), FPS, i)
            self.assertEqual(len(set(col)), 6, i)

    def test_the_changes_come_at_an_even_rate(self):
        changed = [sum(a != b for a, b in zip(p, c)) for p, c in zip(self.bulbs, self.bulbs[1:])]
        window, want = 5 * FPS, self.n * 5 / 8.0               # each bulb changes every 8 s or so
        run = sum(changed[:window])
        for f in range(window, len(changed)):
            self.assertTrue(0.7 * want <= run <= 1.3 * want, (f, run))
            run += changed[f] - changed[f - window]

    def test_it_streams_on_every_string(self):
        for tree in map(looks.get_string, TREES):
            frames = looks.stream_build(looks.find("Warm Shuffle"), tree)
            self.assertTrue(looks.is_stream(frames))
            self.assertEqual({len(f) for f in looks.first_frames(frames, 200)}, {3 * tree.leds})

    def test_the_seed_fixes_the_stream(self):
        def first(seed):
            return looks.first_frames(shuffle(FIR, seed=seed), 400)
        self.assertEqual(first(5), first(5))
        self.assertNotEqual(first(5), first(6))

    def test_warm_shuffle_is_two_thirds_red_and_orange(self):
        mix = collections.Counter(pixels(looks.first_frames(looks.find("Warm Shuffle").build(CEDAR), 1)[0]))
        self.assertEqual(mix[bytes((255, 0, 0))] + mix[bytes((255, 28, 0))], 134)

    def test_the_settings_are_checked(self):
        def entry(name, **settings):
            return {"name": name, "style": "shuffle", "settings": settings}
        red, green, blue = [255, 0, 0], [0, 110, 0], [0, 0, 255]
        got, errors = load([entry("Good", colors=[red, green], every=4, seed=2), entry("One", colors=[red]),
                            entry("Same", colors=[red, red]), entry("Long", colors=[red, blue] * 7),
                            entry("Fast", colors=[red, blue], every=1), entry("Slow", colors=[red, blue], every=61),
                            entry("None", every=8), entry("Seconds", colors=[red, blue], seconds=20)])
        self.assertEqual([lk.name for lk in got], ["Good"])
        self.assertEqual(looks.DRAFT_COLORS["Good"], [tuple(green), tuple(red)])
        frames = looks.first_frames(looks.stream_build(got[0], FIR), 400)
        first, last = (collections.Counter(pixels(f)) for f in (frames[0], frames[-1]))
        self.assertEqual((first, sorted(first.values())), (last, [200, 200]))
        self.assertNotEqual(frames[0], frames[-1])
        whys = ("a repeating pattern of 2-12 colors", "at least two different colors", "a repeating pattern of 2-12 colors",
                "expected a number 2 to 60", "expected a number 2 to 60", "shuffle needs colors", "not seconds")
        self.assertEqual(len(errors), len(whys))
        for error, why in zip(errors, whys):
            self.assertIn(why, error)


if __name__ == "__main__":
    unittest.main()
