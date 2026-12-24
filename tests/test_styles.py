"""What the look editor is told of every style (pages/styles.py) against what the parser and the builders take, and a look's
whole life over HTTP: made, named, tried, played, renamed while it plays, changed, deleted."""
import json, os, shutil, tempfile, time, unittest, urllib.error, urllib.parse, urllib.request

from lamplighter.engine import drafts, edits, library, looks, settings, streams
from lamplighter.demo import PretendHome
from lamplighter.pages import styles
from tests.home import at_hour

DOC = styles.styles_doc(settings.STARTER)
STYLES = dict((s["style"], s) for s in DOC["styles"])
SMALL = looks.get_string("fir")._replace(leds=60, layout=None)       # quick to draw, on the made-up shape
UNDER = "Classic 4"
SPAN = 0.001                    # how far past a limit "just beyond" is, for a number that is not whole


def entry(style, given):
    return {"name": "Try", "style": style, "status": "draft", "settings": given}


def start(s):
    """The settings a new look in style `s` begins with."""
    given = dict(s["start"] if s["offered"] else {})
    for x in s["settings"]:
        if x["required"] and x["name"] not in given:
            given[x["name"]] = UNDER if x["kind"] == "look" else x["default"]
    return given


def frames(style, given, n=3):
    lk = drafts.draft_look(entry(style, given))
    return streams.first_frames(lk.build(SMALL), n)


def color(k):
    return [k * 9 % 256, k * 31 % 256, 7]


def values(x):
    """([values at the limits, every choice too], [values just beyond]) of one setting."""
    lo, hi, kind = x.get("min"), x.get("max"), x["kind"]
    if kind in ("number", "share"):
        return [lo, hi], [lo - SPAN, hi + SPAN]
    if kind == "whole":
        return [lo, hi], [lo - 1, hi + 1]
    if kind == "range":
        d = 1 if x["whole"] else SPAN
        return [[lo, lo], [lo, hi], [hi, hi]], [[lo - d, hi], [lo, hi + d], [hi, lo]]
    if kind == "colors":
        return [[color(k) for k in range(n)] for n in {lo, hi}], [[color(k) for k in range(n)] for n in (lo - 1, hi + 1)]
    if kind == "choice":
        return [o[0] for o in x["options"]], ["no such thing"]
    if kind == "on_off":
        return [True, False], ["yes"]
    if kind == "color":
        return [[0, 0, 0], [255, 255, 255]] + ([x["or"][0]] if "or" in x else []), [[0, 0, 256], [0, -1, 0], "no such color"]
    if kind == "accent":
        return [[[1, 2, 3], 0, 0, 0], [[1, 2, 3], 1, 1, 1]], [[[1, 2, 3], 1.1, 0, 0], [[1, 2, 3], 0, 0, 1.1]]
    if kind == "look":
        return [UNDER], ["No such look"]
    assert kind == "colors_of", kind
    return [], [[color(3)]]


def beside(style, key, v, given):
    """The settings that make room for `key` at `v`: some limits hold for two settings together."""
    given = dict(given)
    if style == "fill":
        given.update({"rest": 0} if key == "seconds" else {"seconds": 2} if key == "rest" else {})
        v = min(v, 60) if key == "seconds" else v           # 2 x (seconds + rest) is at most two minutes
    if style == "blink" and key in ("on", "off"):
        given["seconds"] = 120
    if style == "blink" and key == "seconds":
        given.update(on=[0.25, 0.5], off=[0.05, 0.1])
    given[key] = v
    return given


class TheListOfStyles(unittest.TestCase):
    def setUp(self):
        library.load(settings.STARTER)

    def test_every_style_and_every_setting_is_there(self):
        self.assertEqual(set(STYLES), set(drafts.STYLES))
        for style, (_, _, kinds, required) in drafts.STYLES.items():
            told = [x["name"] for x in STYLES[style]["settings"]]
            left_out = set(k for s, k in styles.NOT_SHOWN if s == style)
            self.assertEqual(sorted(told), sorted(set(kinds) - left_out), style)
            self.assertEqual(set(x["name"] for x in STYLES[style]["settings"] if x["required"]), set(required))
            self.assertEqual(STYLES[style]["name_max"], drafts.name_limit(style))
        json.dumps(DOC)

    def test_every_word_is_there(self):
        for s in DOC["styles"]:
            self.assertTrue(s["name"] and (s["does"] or not s["offered"]), s["style"])
            for x in s["settings"]:
                self.assertTrue(x["label"], (s["style"], x["name"]))
                self.assertTrue(x["default"] is not None or x["required"] or "none" in x or "group" in x, (s["style"], x["name"]))
        self.assertEqual([c[0] for c in DOC["clear_lights"]].sort(), list(looks.CLEAR_LIGHTS).sort())

    def test_a_new_look_can_be_drawn_in_every_style(self):
        for s in DOC["styles"]:
            with self.subTest(style=s["style"]):
                self.assertTrue(any(any(f) for f in frames(s["style"], start(s))))
                if not s["offered"]:
                    self.assertTrue(STYLES[s["near"]["style"]]["offered"])
                    self.assertEqual(len(frames(s["near"]["style"], s["near"]["settings"])), 3 if s["near"]["settings"].get("seconds") or
                                     s["near"]["style"] != "repeat" else 2)

    def test_each_default_is_what_the_builder_does_by_itself(self):
        for s in DOC["styles"]:
            for x in s["settings"]:
                if x["default"] is None or x["required"]:
                    continue
                with self.subTest(style=s["style"], setting=x["name"]):
                    without = dict((k, v) for k, v in start(s).items() if k != x["name"])
                    if "group" in x:
                        without = dict((k, v) for k, v in without.items() if k not in [
                            y["name"] for y in s["settings"] if y.get("group") == x["group"]])
                    if s["style"] == "night sky":
                        self.assertEqual(frames("night sky", dict(without, **{x["name"]: x["default"]})), frames("night sky", without))
                        continue
                    self.assertEqual(frames(s["style"], dict(without, **{x["name"]: x["default"]}), 45), frames(s["style"], without, 45))

    def test_a_look_is_drawn_at_each_limit_and_refused_just_beyond(self):
        for s in DOC["styles"]:
            for x in s["settings"]:
                good, bad = values(x)
                given = start(s)
                if "group" in x:
                    given = dict((k, v) for k, v in given.items() if k not in [
                        y["name"] for y in s["settings"] if y.get("group") == x["group"]])
                if x["name"] == "sparkle_frac":
                    given["steady"] = [9, 9, 9]
                for v in good:
                    with self.subTest(style=s["style"], setting=x["name"], at=v):
                        self.assertTrue(frames(s["style"], beside(s["style"], x["name"], v, given), 2))
                for v in bad:
                    with self.subTest(style=s["style"], setting=x["name"], beyond=v):
                        with self.assertRaises(ValueError) as e:
                            drafts.draft_look(entry(s["style"], beside(s["style"], x["name"], v, given)
                                                    if x["name"] != "seconds" else dict(given, seconds=v)))
                        self.assertGreater(len(str(e.exception).split()), 3)

    def test_every_starter_look_is_within_what_the_editor_can_show(self):
        for e in settings.read_file(settings.STARTER, "looks.json")["looks"]:
            s = STYLES[e["style"]]
            shown = dict((x["name"], x) for x in s["settings"])
            for k, v in e["settings"].items():
                k = s["also"].get(k, k)
                self.assertIn(k, shown, e["name"])
                x = shown[k]
                if x["kind"] == "choice":
                    self.assertIn(v, [o[0] for o in x["options"]], e["name"])


class Http(unittest.TestCase):
    """The look editor's calls, over HTTP, with a tree on a pretend string."""

    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(library.load, settings.STARTER)
        cls.addClassCleanup(at_hour())
        cls.home = PretendHome(trees=[{"label": "Fir", "leds": 60, "height_ft": 6}])
        cls.addClassCleanup(cls.home.close)

    def ask(self, path, body=None, raw=False):
        req = urllib.request.Request(self.home.url + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
                return r.status, data if raw else json.loads(data)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def tree(self):
        return self.ask("now")[1]["trees"][0]

    def until(self, what, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if what():
                return
            time.sleep(0.1)
        self.fail("it did not happen: %r" % self.tree())

    def test_a_looks_whole_life(self):
        fir = self.home.player.trees["fir"]
        self.until(lambda: fir.learned is not None and fir.link._read and fir.learned is fir.link.about)      # it has met its string
        code, doc = self.ask("styles.json")
        self.assertEqual((code, doc), (200, json.loads(json.dumps(styles.styles_doc(self.home.folder)))))
        name = "50% Rd/Grn?"
        value = {"name": name, "style": "repeat", "settings": {"colors": ["red", [0, 90, 0]]}, "status": "draft"}
        code, pic = self.ask("preview", {"tree": "fir", "entry": value, "start": 0}, raw=True)
        self.assertEqual((code, pic[:6], len(pic)), (200, bytes([255, 0, 0, 0, 90, 0]), 2 * 180))
        code, no = self.ask("preview", {"tree": "fir", "entry": dict(value, settings={"colors": []})})
        self.assertEqual(code, 400)
        self.assertIn("1-12", no["error"])
        code, got = self.ask("settings/look-save", {"name": None, "value": value})
        self.assertEqual((code, got.get("error")), (200, None))
        number = got["result"]["number"]
        self.assertEqual(self.ask("frames?tree=fir&look=" + urllib.parse.quote(name, safe=""), raw=True)[1], pic)
        self.assertEqual(self.ask("settings/look-save", {"name": None, "value": value})[0], 400)          # taken

        code, got = self.ask("tree/fir/pick", {"look": name})
        self.assertEqual((code, got.get("error")), (200, None))
        self.until(lambda: self.tree()["look"] == name)
        feed = self.home.player.trees["fir"].feed
        code, got = self.ask("settings/look-rename", {"name": name, "label": "Porch Colors"})
        self.assertEqual((code, got.get("error")), (200, None))
        self.assertEqual(got["result"]["number"], number)
        time.sleep(1)                                   # a few passes of the control loop
        now = self.tree()
        self.assertEqual((now["look"], now["number"], now["state"], now["wanted"]), ("Porch Colors", number, "picked", None))
        self.assertIs(self.home.player.trees["fir"].feed, feed)           # it never stopped

        # changed while it plays: it comes in as it is now
        was = got["result"]
        new = dict(was, settings={"colors": [[0, 0, 200]]})
        code, got = self.ask("settings/look-save", {"name": "Porch Colors", "value": new, "was": was})
        self.assertEqual((code, got.get("error")), (200, None))
        self.until(lambda: self.home.player.trees["fir"].feed not in (None, feed))
        self.assertEqual(self.home.player.trees["fir"].feed.frame(0)[:3], bytes([0, 0, 200]))
        # and by somebody else meanwhile: nothing is lost without a word
        code, got = self.ask("settings/look-save", {"name": "Porch Colors", "value": new, "was": was})
        self.assertEqual(code, 400)
        self.assertIn("Somebody changed", got["error"])

        # held, renamed and held on
        self.ask("tree/fir/hold", {"look": "Porch Colors"})
        self.ask("settings/look-rename", {"name": "Porch Colors", "label": "Blue Porch"})
        self.until(lambda: self.tree()["look"] == "Blue Porch" and self.tree()["state"] == "held")
        with open(os.path.join(self.home.root, "holds.json")) as fh:
            self.assertEqual(json.load(fh)["fir"]["look"], "Blue Porch")

        code, got = self.ask("settings/look-remove", {"name": "Blue Porch"})
        self.assertEqual((code, got.get("error")), (200, None))
        self.until(lambda: self.tree()["state"] == "schedule" and self.tree()["look"] not in (None, "Blue Porch"))
        self.assertEqual(self.ask("settings.json")[1]["changes"], [])
        self.assertEqual(self.ask("frames?look=Blue%20Porch")[0], 404)


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(library.load, settings.STARTER)
        self.folder = settings.begin(self.tmp)
        library.load(self.folder)
        edits.add_tree(self.folder, "Fir", host="127.0.0.1", leds=60)

    def test_names_that_cannot_be(self):
        value = {"style": "repeat", "settings": {"colors": ["red"]}}
        for name, why in (("", "Give the look"), ("   ", "Give the look"), ("x" * 16, "16 characters"), ("12", "digits"), ("#12", "digits"),
                          ("ember", 'already a look called "Ember"'), ("-x", "dash"), ("Off", "cannot be called"), ("a\u0007b", "shown"),
                          (None, "Give the look")):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, why):
                edits.save_look(self.folder, None, dict(value, name=name))
        got = edits.save_look(self.folder, None, dict(value, name="  Two   words "))
        self.assertEqual((got["name"], got["status"], got["number"]), ("Two words", "draft", 1000))
        long = "x" * 40
        edits.save_look(self.folder, None, {"name": long, "style": "strings", "settings": {}, "status": "draft"})
        self.assertIn(long, [lk.name for lk in self.fresh()])
        with self.assertRaisesRegex(ValueError, "41 characters"):
            edits.save_look(self.folder, None, {"name": long + "x", "style": "strings", "settings": {}})

    def fresh(self):
        library.refresh(self.folder)
        return library.LOOKS + library.drafts_of()[0]


if __name__ == "__main__":
    unittest.main()
