"""Styles draw the same frames for the same settings, also where no look of the starter set shows it.

frames.json holds the looks that ship (test_frames.py). A look of your own may ask for anything a style takes,
and it should not change under you either: these are such looks, one or more for each part of a style that the
starter looks leave out."""
import concurrent.futures
import unittest

from lamplighter.engine import looks
from tests.look_tools import TREES, digest, draft, frames_of

RED, YELLOW, GOLD, ORANGE, WHITE = [255, 0, 0], [255, 150, 0], [255, 62, 4], [255, 28, 0], [255, 200, 140]
GREEN, BLUE, PINK, PURPLE, CANDLE, BLACK = [0, 190, 0], [0, 0, 255], [255, 40, 90], [70, 0, 255], [255, 110, 16], [0, 0, 0]
CLASSIC_6 = [RED, GREEN, ORANGE, BLUE, PINK, PURPLE]
CLASSIC_6_ALT = [RED, BLUE, ORANGE, GREEN, PURPLE, RED, BLUE, ORANGE, GREEN, PINK]
GOLD_CHASERS = {"base": [110, 26, 2], "head": [255, 100, 12], "seconds": 20, "every": 2}
RED_CHASERS = {"base": [90, 0, 0], "head": RED, "seconds": 20, "every": 2}

# what it shows, the style, its settings, how many frames, and their digest on each of the trees
CASES = [
    ("one chaser that stops at the bottom", "chase",
     {"base": ORANGE, "head": WHITE, "seconds": 20, "tail": 6},
     420, {"fir": "0b31d2df1e3cf11f376e1c55", "spruce": "bcc525e3100efd227467f76c", "cedar": "482d7ed371808129092f04b2"}),
    ("chasers on an even beat", "chasers",
     GOLD_CHASERS,
     400, {"fir": "1d6ae01e88cffe22af682d1e", "spruce": "d42fca9fc82a669dcd33b5b8", "cedar": "6fda2ff1542409b1a047e9c0"}),
    ("chasers let loose as far as the sides allow", "chasers",
     dict(GOLD_CHASERS, scatter=1, vary=0.1, side_swing=2),
     1600, {"fir": "3f6576a5d5d4b5c873bb15ba", "spruce": "a0c42fc3945b074ff0fcd21e", "cedar": "09c027dfa526b42adca1c462"}),
    ("chasers that change one channel", "chasers",
     RED_CHASERS,
     400, {"fir": "d16a75f91030e8cfb6adbdbd", "spruce": "23111681c83186090357a834", "cedar": "9c43a7446b931a87ad9b5631"}),
    ("chasers that change one channel, let loose", "chasers",
     dict(RED_CHASERS, scatter=0.8, vary=0.03),
     1600, {"fir": "04e04f2c5e1f02a7ca5e1bd2", "spruce": "354c3a705358e8621efbde43", "cedar": "a3a3777215a934eec539f03f"}),
    ("chasers darker than their base", "chasers",
     {"base": ORANGE, "head": BLUE, "every": 4, "scatter": 0.5},
     1600, {"fir": "bbce7f95b9951d2e0c109f50", "spruce": "fd3f9cb1f3b00a7b50060fcc", "cedar": "0b803a71b730a856fa02a9be"}),
    ("one bright chaser on a pattern", "chasers",
     {"base": CLASSIC_6, "head": "brighter", "count": 1},
     400, {"fir": "6667479d6a792a5cdb07f1f5", "spruce": "698afe3570db782cbf2ea4c6", "cedar": "afb29228a90949a83be99437"}),
    ("a sky with three star fields in turn", "night sky",
     {"seconds": 120, "shots": 12, "star_sets": 3, "star_every": 40},
     2400, {"fir": "19b08209c87de340ece2fa48", "spruce": "0a4aa2746af9f9cafd212a5e", "cedar": "0ae4aafa4e558010012feadc"}),
    ("a shuffle of six colors", "shuffle",
     {"colors": CLASSIC_6_ALT, "every": 8},
     1200, {"fir": "8f2e9f2c3f532fe8cae6442c", "spruce": "dedaf6a44f23abc47b3f381c", "cedar": "881b24c8fa9eec6685f959c0"}),
    ("a fill in another order, without a rest", "fill",
     {"colors": [BLACK, GOLD], "seconds": 10, "rest": 0, "seed": 2},
     400, {"fir": "516499685e126c5add20dd84", "spruce": "09611e0c2a4f995d4179ca72", "cedar": "849053df9cf2bd047b233ebb"}),
    ("one color of three blinking", "blink",
     {"colors": [CANDLE, YELLOW, CANDLE, GOLD], "blink_colors": [YELLOW], "share": 1.0},
     400, {"fir": "b7a17560b55f3ceda8eb32a5", "spruce": "73bc16241b5bc74a94174e0f", "cedar": "e0bc4cf05dc708713e060d69"}),
    ("every second bulb blinking", "blink",
     {"colors": [RED, YELLOW], "blink_colors": [YELLOW], "share": 1.0},
     400, {"fir": "9af491c510296f68dff180fa", "spruce": "d2ee591e39048ef0124881ab", "cedar": "9d5bc582d794b1a2844bd241"}),
    ("a soft sparkle held at its peak", "sparkle",
     {"flash": WHITE, "base": GOLD, "fade": "soft", "hold": 2, "share": 0.5, "seconds": 5},
     100, {"fir": "cddc1b34276ce76b4fa12fb4", "spruce": "88753a44e2bc9f59044bffb3", "cedar": "17f4ffc980977bef9c619bc3"}),
    ("snow that all stays", "drift",
     {},
     2400, {"fir": "99f3073e832271884f50763b", "spruce": "eea094c42332aa3cc997111d", "cedar": "9a34100d0faab96f7c4b4adc"}),
    ("a swirl", "swirl",
     {},
     400, {"fir": "cf3e5d1c1761ea8049afa911", "spruce": "f6e644eb16ccec9521517b22", "cedar": "1e738f1b98d272281e1d863c"}),
    ("strings of old bulbs over patches of the tree", "strings",
     {},
     1200, {"fir": "f02561035b206aa6853111f4", "spruce": "843ab6e702bc94a804da8584", "cedar": "7236dfcf88020f7effd3ed61"}),
    ("a card of dim blues", "blue test",
     {},
     2, {"fir": "af5c52320f21e106539040c9", "spruce": "24184c77c886d7cac8fec1f2", "cedar": "8c0c35c32aa7369cde950d3c"}),
]


def draw(style, settings, tree):
    frames = frames_of(draft(style, **settings), looks.get_string(tree))
    return len(frames), digest(frames)


class StyleFrames(unittest.TestCase):
    def test_the_same_settings_draw_the_same_frames(self):
        with concurrent.futures.ProcessPoolExecutor() as pool:
            drawn = [(what, t, (n, digests[t]), pool.submit(draw, style, settings, t))
                     for what, style, settings, n, digests in CASES for t in TREES]
            for what, t, want, got in drawn:
                with self.subTest(case=what, tree=t):
                    self.assertEqual(got.result(), want)


if __name__ == "__main__":
    unittest.main()
