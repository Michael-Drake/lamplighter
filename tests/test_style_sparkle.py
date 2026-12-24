"""Sparkle: how a flash fades back to its base, and how long it holds."""
import json
import os
import tempfile
import unittest

from lamplighter import app
from lamplighter.engine import looks
from lamplighter.engine.named_colors import DIM_GOLD, GOLD, PWHITE
from lamplighter.engine.styles.sparkle import HOLD_MAX, sparkle
from tests.look_tools import CEDAR, FIR, column, draft, lit_runs, pixels

WHITE_OVER_GOLD = {"flash": list(PWHITE), "base": list(GOLD), "per_bulb": [2, 4], "length": [8, 18]}


def strays(frames, base, flash):
    """What is wrong with the fades of `frames`, a list of reasons.

    Take t as how far a channel still is from the base toward the flash: 1 at the peak, 0 at the base. A warm
    fade has blue leaving clearly ahead of green (t_blue <= t_green ** 1.5), or its middle is pink; green
    leaving ahead of red; and never more green than red, which looks blue-green. One unit of rounding is allowed."""
    span = [c - b for b, c in zip(base, flash)]
    tol = [1.0 / abs(s) if s else 0 for s in span]
    out = []
    for p in {p for fr in frames for p in pixels(fr)} - {bytes(base), bytes(flash)}:
        t = [(v - b) / s if s else None for v, b, s in zip(p, base, span)]
        if p[1] > p[0] + 1:
            out.append("blue-green")
        elif t[2] > t[1] ** 1.5 + tol[1] + tol[2]:
            out.append("pink")
        elif t[0] is not None and t[1] > t[0] + tol[0] + tol[1]:
            out.append("green after red")
    return out


class WarmFade(unittest.TestCase):
    """fade_color "warm": a white flash over gold cools like a warm bulb, without a pink moment."""

    def test_a_warm_fade_is_never_pink_or_blue_green(self):
        for name, base in (("Warm Pop", GOLD), ("Dim Gold Pop", DIM_GOLD)):
            fr = looks.find(name).build(FIR)
            self.assertEqual(strays(fr, base, PWHITE), [], name)
            self.assertGreater(sum(pixels(f).count(bytes(PWHITE)) for f in fr), FIR.leds, name)     # and it does flash

    def test_a_linear_fade_is_pink_half_way(self):
        self.assertEqual(set(strays(looks.find("White On Gold").build(FIR), GOLD, PWHITE)), {"pink"})

    def test_every_flash_of_dim_gold_pop_is_held_at_full(self):
        fr = looks.find("Dim Gold Pop").build(FIR)
        runs = []
        for i in range(FIR.leds):
            col = column(fr, i)
            self.assertIn(bytes(DIM_GOLD), col)
            runs += lit_runs(col, bytes(PWHITE))
        self.assertGreaterEqual(min(runs), 1 + 3)            # its hold is 3 frames more than the one of the peak

    def test_the_defaults_are_a_linear_fade_without_a_hold(self):
        args = dict(flash=PWHITE, base=GOLD, per_bulb=(2, 4), length=(8, 18), seconds=4)
        self.assertEqual(sparkle(FIR, **args), sparkle(FIR, fade_color="linear", hold=0, **args))
        for fade in ("flash", "soft"):
            held = sparkle(FIR, fade=fade, hold=2, **args)
            self.assertEqual(len(held), 4 * looks.FPS)
            self.assertNotEqual(held, sparkle(FIR, fade=fade, **args))

    def test_the_settings_are_checked(self):
        self.assertEqual(draft("sparkle", fade_color="warm", **WHITE_OVER_GOLD).build(FIR), looks.find("Warm Pop").build(FIR))
        for key, v in (("fade_color", "pink"), ("fade_color", 1), ("hold", -1), ("hold", HOLD_MAX + 1), ("hold", 2.5),
                       ("hold", True), ("hold", "3")):
            with self.subTest(setting=key, value=v), self.assertRaises(ValueError):
                draft("sparkle", **dict(WHITE_OVER_GOLD, **{key: v}))


class Snap(unittest.TestCase):
    """length [1, 1] and a hold: a bulb switches to the flash color and back with nothing in between."""

    def test_only_the_two_colors_and_every_flash_lasts(self):
        for name, flash in (("Gold Green Snap", (255, 150, 0)), ("Red Green Snap", (255, 0, 0))):
            fr, runs = looks.find(name).build(CEDAR), []
            for i in range(CEDAR.leds):
                col = column(fr, i)
                self.assertEqual(set(col) - {bytes((0, 110, 0)), bytes(flash)}, set(), (name, i))
                runs += lit_runs(col, bytes(flash))
            self.assertGreaterEqual(min(runs), 15, name)       # one frame and a hold of 14; flashes that overlap join


class DraftsFile(unittest.TestCase):
    def test_a_draft_named_like_a_look_is_left_out_and_the_others_load(self):
        green = {"name": "Old Spark", "style": "sparkle",
                 "settings": {"flash": [255, 72, 6], "base": [0, 110, 0], "fade": "soft", "per_bulb": [3, 5], "length": [10, 22]}}
        clash = {"name": "Dim Gold Pop", "style": "sparkle", "settings": {"flash": [255, 195, 110]}}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "drafts.json")
            with open(path, "w") as fh:
                json.dump({"drafts": [green, clash]}, fh)
            got, errors = looks.load_drafts(path)
        self.assertEqual([lk.name for lk in got], ["Old Spark"])
        self.assertEqual(got[0].build(FIR), sparkle(FIR, (255, 72, 6), base=(0, 110, 0), fade="soft", per_bulb=(3, 5),
                                                    length=(10, 22)))
        self.assertEqual(len(errors), 1)
        self.assertIn("already a look", errors[0])
        self.assertIs(app.find_look("Dim Gold Pop", got), looks.find("Dim Gold Pop"))


if __name__ == "__main__":
    unittest.main()
