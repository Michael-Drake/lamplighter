"""The night sky: a loop when it is saved on a string, and an endless sky when it is streamed."""
import io
import itertools
import json
import random
import unittest

from lamplighter import app
from lamplighter.engine import looks
from lamplighter.engine.styles import night
from tests.look_tools import FIR, draft, px

MINUTE = 60 * looks.FPS


class EndlessSky(unittest.TestCase):
    def test_the_look_is_a_loop_and_its_stream_never_ends(self):
        lk = looks.find("Starry Night")
        self.assertNotIn(lk.name, looks.STREAM_ONLY)
        self.assertFalse(looks.is_stream(lk.build(FIR)))
        stream = looks.stream_build(lk, FIR)
        self.assertTrue(looks.is_stream(stream))
        self.assertEqual([len(f) for f in looks.first_frames(stream, 3)], [1200] * 3)

    def test_a_sky_with_settings_of_its_own_streams_too(self):
        lk = draft("night sky", sky=[[0, 0, 10], [0, 5, 30]], shots=3, seconds=30)
        self.assertFalse(looks.is_stream(lk.build(FIR)))
        self.assertTrue(looks.is_stream(looks.stream_build(lk, FIR)))

    def test_what_the_endless_sky_cannot_do_stays_a_loop(self):
        self.assertFalse(looks.is_stream(looks.stream_build(draft("night sky", star_sets=3, star_every=20), FIR)))
        self.assertFalse(looks.is_stream(looks.stream_build(looks.find("Ember"), FIR)))

    def test_the_plan_never_repeats_over_half_an_hour(self):
        shots, fields, busy = {}, {}, 0
        for f, layers, shoot in itertools.islice(night._starry_plan(FIR, random.Random(7)), 30 * MINUTE):
            for sh in shoot:
                shots[sh[0]] = sh
            busy = max(busy, sum(1 for s0, _, _, run in shoot if 0 <= f - s0 < run + night.STARRY_FADE))
            for stars, _ in layers:
                fields.setdefault(id(stars), (f, stars))
            if f in (6000, 12100, 12400):                # in a star field; as it moves at ten minutes; in the next
                self.assertEqual(sorted(round(w, 3) for _, w in layers), {6000: [1.0], 12100: [0.5, 0.5], 12400: [1.0]}[f])
        self.assertEqual(busy, 1)                        # never two shooting stars at once
        starts = sorted(shots)
        self.assertEqual(len(starts), 180)               # six a minute, as in the loop
        self.assertGreater(len({b - a for a, b in zip(starts, starts[1:])}), 60)       # not on a beat
        paths = [shots[s][1:3] for s in starts]
        self.assertGreater(len(set(paths)), 150)
        top = int(len(looks.top_down_path(FIR)) * 0.15)
        self.assertTrue(all(p0 >= top and 8 <= length <= 45 for p0, length in paths))
        minutes = [tuple((s % MINUTE,) + p for s, p in zip(starts, paths) if s // MINUTE == m) for m in range(30)]
        self.assertEqual(len(set(minutes)), 30)
        # the stars move every ten minutes
        self.assertEqual(sorted(f for f, _ in fields.values()), [0, 10 * MINUTE, 20 * MINUTE])
        self.assertEqual(len({frozenset(stars) for _, stars in fields.values()}), 3)
        self.assertEqual({len(stars) for _, stars in fields.values()}, {int(FIR.leds * 0.125)})

    def test_a_minute_is_not_drawn_again(self):
        frames = looks.first_frames(night.starry_stream(FIR, seed=3), 3 * MINUTE)
        minutes = [frames[m * MINUTE:(m + 1) * MINUTE] for m in range(3)]
        for a, b in itertools.combinations(minutes, 2):
            self.assertGreater(sum(x != y for x, y in zip(a, b)), 150)

    def test_the_sky_is_the_loops(self):
        a, b = looks.first_frames(night.starry_stream(FIR, seed=3), 1)[0], night.starry_night(FIR)[0]
        stars = set(next(night._starry_plan(FIR, random.Random(3)))[1][0][0])
        stars |= set(night._starry_stars(FIR, random.Random(81), 0.125, 0.35, (255, 215, 160), (255, 85, 0)))
        sky = [i for i in range(FIR.leds) if i not in stars]
        self.assertGreater(len(sky), FIR.leds * 0.7)
        self.assertEqual([px(a, i) for i in sky], [px(b, i) for i in sky])

    def test_each_tree_gets_its_own_stream(self):
        lk = looks.find("Starry Night")
        one, two = (looks.first_frames(looks.stream_build(lk, FIR), 400) for _ in range(2))
        self.assertNotEqual(one, two)
        one, two = (looks.first_frames(night.starry_stream(FIR, seed=5), 50) for _ in range(2))
        self.assertEqual(one, two)

    def test_the_player_renders_it_as_a_stream(self):
        class Reader(io.BytesIO):                        # hangs up after a few frames, as the Player does
            def write(self, b):
                if self.tell() > 30 * 1200:
                    raise BrokenPipeError
                return io.BytesIO.write(self, b)
        out = Reader()
        app.render("fir", "Starry Night", out=out)
        head, _, rest = out.getvalue().partition(b"\n")
        self.assertEqual(json.loads(head.decode()), {"kind": "stream"})
        self.assertGreaterEqual(len(rest), 30 * 1200)


if __name__ == "__main__":
    unittest.main()
