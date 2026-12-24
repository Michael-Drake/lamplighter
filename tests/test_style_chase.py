"""Chasers: lights that run down the tree without a seam, spread around it, and over any look underneath."""
import itertools
import math
import unittest

from lamplighter.engine import library, looks
from lamplighter.engine.named_colors import WHITE
from lamplighter.engine.styles import chase
from lamplighter.engine.trees import top_down_path
from tests.look_tools import FIR, SPRUCE, TREES, column, draft, px, starter_doc

BASE, HEAD, SECONDS, EVERY = (110, 26, 2), (255, 100, 12), 20, 2      # Gold Chasers'
LOOSE = {"scatter": 0.8, "vary": 0.03}
TRIP = SECONDS * looks.FPS                                           # frames


def seamed_chase(tree, seconds=SECONDS, every=EVERY):
    """Chasers drawn the plain way, each jumping from the bottom straight back to the top, and launched an equal
    number of bulbs apart. The checks below must find fault with it."""
    path, trip = top_down_path(tree), seconds * looks.FPS
    frames = []
    for f in range(trip):
        cols = [BASE] * tree.leds
        for start in range(0, trip, every * looks.FPS):
            pos = ((f - start) % trip) * (len(path) - 1) / trip
            for j in range(max(0, int(pos - 6)), min(len(path), int(pos) + 1)):
                if 0 <= pos - j <= 6:
                    a = (1 - (pos - j) / 6) ** 1.5 if pos - j > 0.5 else 1.0
                    cols[path[j]] = tuple(b + (h - b) * a for b, h in zip(BASE, HEAD))
        frames.append(b"".join(looks.clamp(c) for c in cols))
    return frames


def heads(tree, frames):
    """For each frame, the brightest bulb of each lit run along the spiral, from the top down."""
    path, out = top_down_path(tree), []
    for frame in frames:
        found, run = [], []
        for i in path + [None]:
            if i is not None and px(frame, i) != bytes(BASE):
                run.append(i)
            elif run:
                found.append(max(run, key=lambda k: (px(frame, k)[0], -run.index(k))))
                run = []
        out.append(found)
    return out


def side_swings(tree, found):
    """For eight sides of the tree, how far the number of heads that face the side swings over the loop."""
    path = top_down_path(tree)
    angle = {i: a for i, (a, _) in zip(path, chase._round_the_axis(tree, path))}
    out = []
    for v in range(8):
        n = [sum(math.cos(angle[h] - 2 * math.pi * v / 8) > 0 for h in hs) for hs in found]
        out.append(max(n) - min(n))
    return out


def beats_alike(tree, found, launches):
    """The share of frames whose heads stand where the heads stood one launch before, each within 6 bulbs. The
    20 bulbs at either end are left out, since heads come and go there."""
    at = {b: i for i, b in enumerate(top_down_path(tree))}
    mid = [[x for x in sorted(at[h] for h in hs) if 20 < x < len(at) - 20] for hs in found]
    beat, n = round(TRIP / launches), len(mid)
    pairs = [(mid[f], mid[(f + beat) % n]) for f in range(n)]
    return sum(len(a) == len(b) and all(abs(x - y) <= 6 for x, y in zip(a, b)) for a, b in pairs) / n


class Chasers(unittest.TestCase):
    """The look Gold Chasers, whose settings let its lights loose, against an even beat and a seamed chase."""

    @classmethod
    def setUpClass(cls):
        cls.trees = [looks.get_string(t) for t in TREES]
        cls.loose = {t: looks.find("Gold Chasers").build(t) for t in cls.trees}
        cls.even = {t: chase.multi_chase(t, BASE, HEAD, SECONDS, EVERY) for t in cls.trees}
        cls.seamed = {t: seamed_chase(t) for t in cls.trees}
        cls.heads = {t: heads(t, cls.loose[t]) for t in cls.trees}
        cls.plan = {t: chase.chasers_plan(t, BASE, HEAD, SECONDS, EVERY, **LOOSE) for t in cls.trees}
        cls.launches = {t: len(chase.chasers_plan(t, BASE, HEAD, SECONDS, EVERY)[4]) for t in cls.trees}

    def snaps(self, frames, bulbs):
        """How often a bulb goes from over half way to the head's color straight to the base."""
        half = (BASE[0] + HEAD[0]) / 2
        cols = [column(frames, i) for i in bulbs]
        return sum(c[f][0] > half and c[(f + 1) % len(c)] == bytes(BASE) for c in cols for f in range(len(c)))

    def pops(self, frames, bulbs):
        """How often a bulb goes from the base straight to the head's full color."""
        cols = [column(frames, i) for i in bulbs]
        return sum(c[f - 1] == bytes(BASE) and c[f] == bytes(HEAD) for c in cols for f in range(len(c)))

    def test_the_look_has_the_settings_these_tests_measure(self):
        row = next(e for e in starter_doc("looks.json")["looks"] if e["name"] == "Gold Chasers")
        want = dict(LOOSE, base=list(BASE), head=list(HEAD), seconds=SECONDS, every=EVERY, side_swing=5)
        self.assertEqual((row["style"], row["settings"]), ("chasers", want))

    def test_no_light_snaps_off_or_pops_on(self):
        # A light that passes more than a bulb a frame skips part of a bulb's fade wherever it is. At 40 seconds
        # a trip the lights are slow enough on every tree for a skipped fade to mean a seam.
        cases = [(FIR, self.seamed[FIR], [self.loose[FIR], self.even[FIR]])]
        for t in self.trees:
            smooth = [chase.multi_chase(t, BASE, HEAD, 40, 4, **kw) for kw in ({}, LOOSE)]
            cases.append((t, seamed_chase(t, 40, 4), smooth))
        for t, seamed, smooth in cases:
            path = top_down_path(t)
            with self.subTest(tree=t.name, frames=len(seamed)):
                self.assertGreater(self.snaps(seamed, path[-10:]), 0)
                self.assertGreater(self.pops(seamed, path[:3]), 0)
                for frames in smooth:
                    self.assertEqual(self.snaps(frames, path), 0)
                    self.assertEqual(self.pops(frames, path[:3]), 0)

    def test_the_end_of_the_loop_is_an_ordinary_step(self):
        for t in self.trees:
            frames = self.loose[t]
            changed = [sum(px(a, i) != px(b, i) for i in range(t.leds)) for a, b in zip(frames, frames[1:] + frames[:1])]
            self.assertEqual(len(frames), 4 * TRIP)
            self.assertLessEqual(changed[-1], max(changed[:-1]), t.name)

    def test_about_ten_lights_and_about_twenty_seconds_from_top_to_bottom(self):
        for t in self.trees:
            laps = chase._laps_down(t, top_down_path(t))[-1]
            counts = [len(hs) for hs in self.heads[t]]
            with self.subTest(tree=t.name, fewest=min(counts), most=max(counts)):
                self.assertTrue(19 <= laps / int(laps) * SECONDS <= 22)        # it turns whole laps in a trip
                self.assertTrue(9 <= min(counts) and max(counts) <= 13)

    def test_the_lights_stay_spread_around_the_tree(self):
        for t in self.trees:
            mine, seamed = side_swings(t, self.heads[t]), side_swings(t, heads(t, self.seamed[t]))
            with self.subTest(tree=t.name, mine=mine, seamed=seamed):
                self.assertLessEqual(max(mine), 4)
                self.assertLess(max(mine), max(seamed))
                self.assertLess(sum(mine), sum(seamed))

    def test_the_launches_are_uneven_and_the_paces_differ(self):
        for t in self.trees:
            _, _, _, frames, lights, share = self.plan[t]
            n = self.launches[t]
            starts = sorted(s0 for s0, *_ in lights if s0 < TRIP)
            gaps = [b - a for a, b in zip(starts, starts[1:])] + [starts[0] + TRIP - starts[-1]]
            swings = {(round(a, 9), round(k, 9)) for _, _, a, k, _ in lights}
            with self.subTest(tree=t.name, gaps=[round(g) for g in gaps]):
                self.assertEqual((frames, len(lights)), (4 * TRIP, 4 * n))
                self.assertGreater(share, 0)
                self.assertGreater(max(gaps), 1.4 * min(gaps))
                self.assertEqual(len(swings), (n + 1) // 2)              # the lights go in pairs, each on its own clock
                self.assertTrue(all(a > 0 for a, _ in swings))
                self.assertEqual(len({w for _, w, *_ in lights}), 1)       # all about the one pace

    def test_an_even_beat_shows_the_same_picture_at_every_launch_and_a_loose_one_never(self):
        for t in self.trees:
            with self.subTest(tree=t.name):
                self.assertGreater(beats_alike(t, heads(t, self.even[t]), self.launches[t]), 0.95)
                self.assertLess(beats_alike(t, self.heads[t], self.launches[t]), 0.05)
                frames = self.loose[t]
                self.assertFalse(any(a == b for a, b in zip(frames, frames[TRIP:])))      # and no trip is the last

    def test_the_settings_that_loosen_it_default_to_an_even_beat(self):
        for t in self.trees:
            self.assertEqual(chase.multi_chase(t, BASE, HEAD, SECONDS, EVERY, scatter=0, vary=0, side_swing=9), self.even[t])

    def test_side_swing_caps_how_loose_the_lights_get(self):
        ask = {"scatter": 1, "vary": 0.1}
        tight, wide = (chase.chasers_plan(SPRUCE, BASE, HEAD, SECONDS, EVERY, side_swing=n, **ask)[5] for n in (2, 5))
        self.assertTrue(0 < tight < wide == 1, (tight, wide))
        frames = chase.multi_chase(SPRUCE, BASE, HEAD, SECONDS, EVERY, side_swing=5, **ask)
        self.assertLessEqual(max(side_swings(SPRUCE, heads(SPRUCE, frames))), 5)

    def test_with_too_many_lights_the_beat_stays_even(self):
        _, _, _, frames, lights, share = chase.chasers_plan(FIR, BASE, HEAD, SECONDS, 0.5, **LOOSE)
        self.assertGreater(len(lights), chase.LOOSE_LIGHTS_MAX)
        self.assertEqual((frames, share, {a for _, _, a, _, _ in lights}), (TRIP, 0.0, {0}))

    def test_the_settings_are_checked(self):
        ok = {"base": [1, 2, 3], "head": [4, 5, 6], "scatter": 0.5, "vary": 0.1, "side_swing": 6}
        draft("chasers", **ok)
        for bad in ({"scatter": 1.5}, {"scatter": -0.1}, {"scatter": True}, {"vary": 0.6}, {"vary": "a little"},
                    {"side_swing": 0}, {"side_swing": 2.5}, {"side_swing": 21}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                draft("chasers", **dict(ok, **bad))


class OverAPattern(unittest.TestCase):
    """Chasers on a pattern (the style "chasers") and over any other look (the style "chaser over")."""
    CLASSIC_6 = {"name": "Classic 6", "style": "repeat", "tags": ["multi"], "settings": {"colors": "classic 6"}}
    SHUFFLE = {"name": "Six Shuffled", "style": "shuffle", "settings": {"colors": "classic 6 alt", "every": 8}}

    @classmethod
    def setUpClass(cls):
        cls.under = dict(library.UNDER)
        for entry in (cls.CLASSIC_6, cls.SHUFFLE):
            cls.under[entry["name"]] = looks.draft_look(entry)
        cls.classic = cls.under["Classic 6"]

    def layer(self, over, **settings):
        return looks.draft_look({"name": "a layer", "style": "chaser over", "settings": dict(settings, over=over)},
                                under=self.under)

    def frames(self, lk, tree, n):
        """The first n frames as they stream: a loop goes round."""
        fr = looks.stream_build(lk, tree)
        return list(itertools.islice(fr if looks.is_stream(fr) else itertools.cycle(fr), n))

    def runs(self, tree, frames, under):
        """For each frame, the runs of bulbs down the spiral that differ from the look underneath."""
        path, out = top_down_path(tree), []
        for a, b in zip(frames, under):
            differs = itertools.groupby(path, key=lambda i: px(a, i) != px(b, i))
            out.append([list(g) for changed, g in differs if changed])
        return out

    def test_a_pattern_shows_wherever_no_chaser_is(self):
        for base in ("classic 6", ["red", "green", "orange", "blue", "pink", "purple"]):
            lk = draft("chasers", base=base, head="white", seconds=20, count=1)
            for tree in map(looks.get_string, TREES):
                frames, still = lk.build(tree), self.classic.build(tree)[0]
                with self.subTest(tree=tree.name):
                    self.assertEqual(len(frames), 400)
                    self.assertTrue(all(len(r) == 1 and len(r[0]) <= 9 for r in self.runs(tree, frames, [still] * 400)))
                    for i in range(tree.leds):
                        self.assertGreater(column(frames, i).count(px(still, i)), 350, i)

    def test_one_light_over_a_look_has_no_seam(self):
        lk = self.layer("Classic 6", head="white", seconds=20, count=1, tail=6)
        for tree in map(looks.get_string, TREES):
            frames, still = self.frames(lk, tree, 1201), self.classic.build(tree)[0]
            runs = self.runs(tree, frames, [still] * 1201)
            with self.subTest(tree=tree.name):
                self.assertEqual({len(r) for r in runs}, {1})                # one light in every frame
                self.assertEqual(frames[:400], frames[400:800])              # a trip takes 20 s
                changed = [sum(px(a, i) != px(b, i) for i in range(tree.leds)) for a, b in zip(frames, frames[1:])]
                self.assertLessEqual(changed[399], max(changed[:399]))
                # a near-white head in all but the few frames where it comes in at the top or has left the bottom
                no_head = sum(max(min(px(f, i)) for i in r[0]) < 100 for f, r in zip(frames[:400], runs))
                self.assertLessEqual(no_head, 20)

    def test_over_any_look_only_the_chasers_bulbs_change(self):
        for name in ("Gold Glow", "Holly Gold Wink", "Six Shuffled", "Snowdrift"):     # two loops and two streams
            for tree in map(looks.get_string, TREES):
                under = self.frames(self.under[name], tree, 900)
                frames = self.frames(self.layer(name, head="white", count=2, tail=6), tree, 900)
                marks = list(chase._lit(*chase.chasers_plan(tree, None, WHITE, tail=6, count=2)[:5], 6))
                with self.subTest(look=name, tree=tree.name):
                    self.assertGreater(len(set(under)), 5)
                    for f, (a, b) in enumerate(zip(frames, under)):
                        on = {i for i, _ in marks[f % len(marks)]}
                        changed = {i for i in range(tree.leds) if px(a, i) != px(b, i)}
                        self.assertTrue(changed and changed <= on and len(on) <= 16, f)

    def test_every_look_takes_a_chaser(self):
        for name in self.under:
            self.assertEqual([len(f) for f in self.frames(self.layer(name), FIR, 3)], [1200] * 3, name)

    def test_count_speed_and_tail(self):
        still = self.classic.build(FIR)[0]

        def lit(n, **settings):
            return self.runs(FIR, self.frames(self.layer("Classic 6", **settings), FIR, n), [still] * n)
        for n in (1, 2, 3):
            self.assertEqual({len(r) for r in lit(400, count=n)}, {n})
        for n in (5, 10):                                # one more for the moment one leaves as the next comes in
            self.assertLessEqual({len(r) for r in lit(400, count=n)}, {n, n + 1})
        top = top_down_path(FIR)[0]
        for seconds in (10, 20, 40):
            trip = seconds * looks.FPS
            frames = self.frames(self.layer("Classic 6", seconds=seconds), FIR, 2 * trip)
            self.assertEqual(frames[:trip], frames[trip:], seconds)
            on = [px(f, top) != px(still, top) for f in frames[:trip]]
            self.assertEqual(sum(on[f] and not on[f - 1] for f in range(trip)), 1, seconds)      # one launch a trip
        short, long = (max(len(r[0]) for r in lit(200, tail=n)) for n in (3, 20))
        self.assertGreater(long, short + 10)

    def test_a_brighter_head_is_the_bulbs_own_color(self):
        self.assertEqual(chase._head_on((100, 0, 0), chase.BRIGHTER), (255, 100, 70))
        self.assertEqual(chase._head_on((0, 0, 0), chase.BRIGHTER), WHITE)
        self.assertNotEqual(self.frames(self.layer("Classic 6", head="brighter"), FIR, 50),
                            self.frames(self.layer("Classic 6"), FIR, 50))

    def test_a_layer_can_be_loose_too(self):
        plain, loose = (chase.chasers_plan(FIR, None, WHITE, count=8, **kw) for kw in ({}, LOOSE))
        self.assertEqual((plain[3], len(plain[4]), loose[3], len(loose[4])), (400, 8, 1600, 32))
        self.assertGreater(loose[5], 0)
        self.assertEqual(len(self.frames(self.layer("Gold Glow", count=8, **LOOSE), FIR, 10)), 10)

    def test_the_settings_are_checked(self):
        def chasers(**kw):
            return draft("chasers", **dict({"base": "classic 6", "head": "white"}, **kw))
        for good in ({"base": [[1, 2, 3], "red"]}, {"base": "gold"}, {"head": "brighter", "count": 20}):
            chasers(**good)
        for bad, why in (({"base": "clasic 6"}, "no color or palette called 'clasic 6'"), ({"base": ["red", "rde"]}, "rde"),
                         ({"base": []}, "1-12"), ({"count": 0}, "1-20"), ({"count": 21}, "1-20"),
                         ({"count": 2, "every": 5}, "not both"), ({"head": "brightest"}, "brightest")):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, why):
                chasers(**bad)
        for bad, why in (({"over": "Clasic 6"}, "no look called 'Clasic 6'"), ({"over": 7}, "the name of the look"),
                         ({"count": 1.5}, "1-20"), ({"seconds": 1}, "2-120"), ({"tail": 0}, "1-60"),
                         ({"every": 5}, "not every"), ({"head": "wite"}, "wite")):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, why):
                self.layer(**dict({"over": "Classic 6"}, **bad))
        with self.assertRaisesRegex(ValueError, "needs over"):
            draft("chaser over")

    def test_a_layer_in_the_library_pairs_like_the_look_underneath(self):
        chaser = {"name": "Classic 6 Chaser", "status": "kept", "style": "chaser over", "settings": {"over": "Classic 6"}}
        twice = {"name": "Chaser Twice", "status": "kept", "style": "chaser over", "settings": {"over": "Classic 6 Chaser"}}
        got = library.parse_entries({"looks": [dict(self.CLASSIC_6, status="draft"), chaser, twice]})
        self.assertEqual([(lk.name, lk.approved, lk.clear_lights) for lk in got.looks], [("Classic 6 Chaser", True, "either")])
        self.assertEqual(got.tags["Classic 6 Chaser"], ["multi"])
        self.assertEqual(len(got.problems), 1)
        self.assertIn("cannot be underneath", got.problems[0])
        lk = self.layer("Holly Gold Wink")
        self.assertEqual(lk.clear_lights, looks.find("Holly Gold Wink").clear_lights)
        self.assertEqual(looks.DRAFT_TAGS[lk.name], looks.DRAFT_TAGS["Holly Gold Wink"])
        self.assertEqual(looks.DRAFT_COLORS[lk.name], looks.DRAFT_COLORS["Holly Gold Wink"])


if __name__ == "__main__":
    unittest.main()
