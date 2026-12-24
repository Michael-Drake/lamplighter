"""Saving looks on a string as movies: what is sent, what is refused before anything is sent, and the command
that does it by hand. No string is contacted: the calls to one are caught."""
import contextlib
import io
import json
import unittest
from unittest import mock

from lamplighter.engine import looks
from lamplighter.strings import device, tool
from tests import test_frames
from tests.look_tools import FIR, SPRUCE, digest, frames_of


class Case(unittest.TestCase):
    def string(self, host="192.0.2.1", saved=(), profile="RGB", **kw):
        """A client whose calls end up in self.calls, for a string that holds the movies `saved`."""
        tw = device.Twinkly(host, **kw)
        self.calls = []

        def req(path, body=None, raw=False, method=None):
            self.calls.append((path, body if not raw else len(body)))
            if path == "/movies":
                return {"movies": [{"name": n, "id": k} for k, n in enumerate(saved)]}
            if path == "/gestalt":
                return {"product_name": "Twinkly", "number_of_led": tw.string.leds, "led_profile": profile}
            return {"code": 1000}
        for name, fake in (("login", lambda: "t"), ("req", req)):
            patch = mock.patch.object(tw, name, side_effect=fake)
            patch.start()
            self.addCleanup(patch.stop)
        return tw

    def sent(self, path):
        return [body for p, body in self.calls if p == path]


class Upload(Case):
    def test_a_look_that_is_saved_already_is_skipped(self):
        self.string(saved=["Classic 4"]).upload(["Classic 4", "Red Blue"], log=lambda s: None)
        new, = self.sent("/movies/new")
        self.assertEqual((new["name"], new["leds_per_frame"], new["fps"]), ("Red Blue", 400, 20))
        self.assertEqual(self.sent("/movies/full"), [2 * 400 * 3])

    def test_a_string_with_a_white_light_gets_four_colors_a_bulb(self):
        self.string(profile="RGBW").upload(["Red Blue"], log=lambda s: None)
        self.assertEqual([n["descriptor_type"] for n in self.sent("/movies/new")], ["rgbw_raw"])
        self.assertEqual(self.sent("/movies/full"), [2 * 400 * 4])

    def test_a_plan_saves_each_look_at_its_own_step(self):
        plan = [["Red Blue", 1], ["Ember", 2], ["Classic 4", 1]]
        self.string(saved=["Classic 4"]).upload_plan(plan, log=lambda s: None)
        self.assertEqual([(n["name"], n["fps"], n["frames_number"]) for n in self.sent("/movies/new")],
                         [("Red Blue", 20, 2), ("Ember", 10, 200)])
        self.assertEqual(self.sent("/movies/full"), [2 * 1200, 200 * 1200])

    def test_a_look_is_built_for_the_string_it_goes_to(self):
        for host, leds, fps, frames in (("spruce", 600, 10, 120), ("cedar", 200, 20, 240)):
            with self.subTest(string=host):
                self.string(host).upload(["Red Green Swap"], log=lambda s: None)
                new, = self.sent("/movies/new")
                self.assertEqual((new["leds_per_frame"], new["fps"], new["frames_number"]), (leds, fps, frames))
                self.assertEqual(self.sent("/movies/full"), [frames * leds * 3])

    def test_the_whole_plan_is_checked_before_anything_is_sent(self):
        for bad in (["Ember", 3], ["Ember", 0], ["Ember", True], ["Ember"], ["Snowdrift", 2]):
            tw = self.string()
            with self.subTest(entry=bad), self.assertRaises(ValueError):
                tw.upload_plan([["Red Blue", 1], bad], log=lambda s: None)
            self.assertEqual(self.calls, [])
        with self.assertRaises(KeyError):
            self.string().upload_plan([["Nope", 1]], log=lambda s: None)

    def test_with_no_names_every_look_that_can_be_saved_is(self):
        tw, seen = self.string(), []
        with mock.patch.object(tw, "upload_plan", side_effect=lambda plan, log: seen.extend(plan)):
            tw.upload()
        self.assertEqual(seen, [(lk.name, 1) for lk in looks.LOOKS if lk.name not in looks.STREAM_ONLY])

    def test_every_streamed_look_is_refused(self):
        self.assertTrue(looks.STREAM_ONLY)
        for name in sorted(looks.STREAM_ONLY):
            tw = self.string()
            with self.subTest(look=name), self.assertRaisesRegex(ValueError, "cannot be saved as a movie"):
                tw.upload([name], log=lambda s: None)
            self.assertEqual(self.calls, [])

    def test_a_look_longer_than_the_strings_memory_is_refused(self):
        long = looks.draft_look({"name": "Long Sky", "style": "night sky", "settings": {"seconds": 120}})
        with mock.patch.object(looks, "find", lambda name: long):
            with self.assertRaisesRegex(ValueError, "2400 frames; the spruce string holds 2000"):
                self.string("spruce").upload_plan([["Long Sky", 1]], log=lambda s: None)
        self.assertEqual(self.sent("/movies/new"), [])

    def test_every_look_that_can_be_saved_fits_on_its_own(self):
        for name, on in test_frames.read().items():
            if name not in looks.STREAM_ONLY:
                for tree, line in on.items():
                    st = looks.get_string(tree)
                    self.assertLessEqual(int(line.split()[0]) // looks.save_step(st), st.movie_frames, (name, tree))


class WhichString(unittest.TestCase):
    def test_by_name_or_address(self):
        self.assertEqual((device.Twinkly("spruce").host, device.Twinkly("spruce").string), ("192.0.2.12", SPRUCE))
        self.assertEqual(device.Twinkly("192.0.2.12").string, SPRUCE)
        with self.assertRaises(KeyError):
            device.Twinkly("maple")

    def test_an_unknown_address_is_the_string_named_or_the_default(self):
        self.assertEqual(device.Twinkly("192.0.2.1").string, FIR)
        self.assertEqual(device.Twinkly("192.0.2.1", string="spruce").string, SPRUCE)

    def test_a_known_address_named_as_another_string_is_refused(self):
        with self.assertRaises(ValueError):
            device.Twinkly("192.0.2.12", string="fir")


class Tool(unittest.TestCase):
    def run_tool(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("a call to a string")):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = tool.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_strings_and_list(self):
        code, out, _ = self.run_tool("strings")
        self.assertEqual(code, 0)
        for st in looks.STRINGS.values():
            self.assertRegex(out, r"%s +%s +%d bulbs" % (st.name, st.host.replace(".", r"\."), st.leds))
        code, out, _ = self.run_tool("list")
        self.assertEqual((code, len(out.splitlines())), (0, len(looks.LOOKS)))

    def test_show(self):
        for args, name, tree, streamed in ((("Red Blue",), "Red Blue", FIR, False), (("Green Red",), "Green Red", FIR, True),
                                           (("Red Green Swap", "--string", "spruce"), "Red Green Swap", SPRUCE, False)):
            with self.subTest(args=args):
                code, out, _ = self.run_tool("show", *args)
                got = json.loads(out)
                self.assertEqual((code, got["bulbs"], got["streamed"]), (0, tree.leds, streamed))
                self.assertEqual(got["sha256"][:24], digest(frames_of(looks.find(name), tree)))

    def test_what_is_refused_says_why(self):
        for args, why in ((("upload", "192.0.2.1", "Snowdrift"), "cannot be saved as a movie"),
                          (("--string", "fir", "upload", "192.0.2.12", "Ember"), "is the spruce string, not fir"),
                          (("--string", "maple", "list"), "maple"),
                          (("upload-plan", "192.0.2.1", "not json"), "upload-plan"),
                          (("upload-plan", "192.0.2.1", '{"Ember": 2}'), "upload-plan")):
            with self.subTest(args=args):
                code, _, err = self.run_tool(*args)
                self.assertEqual(code, 2)
                self.assertIn(why, err)


if __name__ == "__main__":
    unittest.main()
