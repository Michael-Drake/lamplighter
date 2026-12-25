"""The one server (pages/site.py): what it answers, whom it refuses (guard.py), what is so now (now.py), and the process
that draws for it (drawing.py). Each test has the real program on pretend strings on this computer."""
import http.client, json, os, re, struct, subprocess, sys, tempfile, threading, time, unittest

from lamplighter.engine import library, settings
from lamplighter.engine import log as log_module
from lamplighter.demo import PretendHome
from lamplighter.pages import drawing, guard, icons, site
from tests.steady import in_time, steady
from tests import home as home_module

PAGES = os.path.dirname(site.__file__)
JSON = {"Content-Type": "application/json"}
LOOK = {"name": "Mine", "style": "glow", "clear_lights": "off", "note": "",
        "settings": {"palette": [[0, 20, 255], [0, 60, 255]], "lo": 0.3, "hi": 0.6, "seconds": 2}}


def wait_for(what, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.03)
    return False


class Home(unittest.TestCase):
    """One pretend home for the tests of a class that change nothing that lasts."""
    TREES, SPARE, NAMES = home_module.some_trees(2), (), ()

    @classmethod
    def setUpClass(cls):
        cls.sink, log_module.SINK = log_module.SINK, lambda *a: None
        cls.zone_back = staticmethod(home_module.at_hour())
        cls.home = PretendHome(trees=cls.TREES, spare=cls.SPARE, names=cls.NAMES)
        cls.port = cls.home.site.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.home.close()
        cls.zone_back()
        log_module.SINK = cls.sink
        library.load(settings.seed_dir())

    def ask(self, path, doc=None, method=None, headers=None, body=None, wait=60):
        """(status, headers, body) of one request; `headers` over the plain ones, None takes one away."""
        body = json.dumps(doc).encode() if doc is not None else body
        h = {"Host": "127.0.0.1:%d" % self.port}
        if body is not None:
            h["Content-Length"] = str(len(body))
        if doc is not None:
            h.update(JSON)
        h.update(headers or {})
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=wait)
        try:
            con.putrequest(method or ("POST" if body is not None else "GET"), "/" + path, skip_host=True, skip_accept_encoding=True)
            for k, v in h.items():
                for one in v if isinstance(v, list) else [v]:
                    if one is not None:
                        con.putheader(k, one)
            con.endheaders(body)
            r = con.getresponse()
            return r.status, r.headers, r.read()
        finally:
            con.close()

    def json(self, path, doc=None, **more):
        code, _, body = self.ask(path, doc, **more)
        return code, json.loads(body)

    def now(self):
        code, d = self.json("now")
        self.assertEqual(code, 200, d)
        return d

    def tree(self, name="fir"):
        return next(t for t in self.now()["trees"] if t["name"] == name)


def live_of(raw):
    n = struct.unpack(">I", raw[:4])[0]
    head, at, frames = json.loads(raw[4:4 + n]), 4 + n, {}
    for t in head["trees"]:
        size = 3 * t["leds"]
        frames[t["name"]] = [raw[at + i * size:at + (i + 1) * size] for i in range(len(t["ticks"]))]
        at += size * len(t["ticks"])
    return head, frames, len(raw) - at


class Reads(Home):
    def test_pages_and_files_come_as_they_are_on_disk(self):
        for path, name in site.PAGES.items():
            code, headers, body = self.ask(path)
            there = os.path.isfile(os.path.join(PAGES, name))
            self.assertEqual(code, 200 if there else 404, path)
            for k, v in guard.HEADERS:
                self.assertEqual(headers[k], v)
            self.assertFalse([k for k in headers if k.lower().startswith("access-control")])
        code, headers, body = self.ask("static/common.js")
        with open(os.path.join(PAGES, "static", "common.js"), "rb") as fh:
            self.assertEqual((code, body, headers.get_content_type()), (200, fh.read(), "text/javascript"))
        self.assertEqual(self.ask("static/common.js", headers={"If-None-Match": headers["ETag"]})[0], 304)
        self.assertEqual(self.ask("fonts/inter.woff2")[1]["Content-Type"], "font/woff2")
        code, headers, _ = self.ask("book/")
        self.assertEqual((code, headers["Location"]), (302, "../book"))

    def test_nothing_outside_the_pages_files_is_given(self):
        for path in ("static/../site.py", "static/%2e%2e/site.py", "static/..%2fsite.py", "static//etc/hosts", "static/.hidden.js",
                     "fonts/inter.OFL.txt", "static/", "static/sub/x.js", "site.py", "book.html", "static/common.js/", "static/x\\y.js",
                     "../site.py", "nothing"):
            self.assertEqual(self.ask(path)[0], 404, path)

    def test_now_says_how_each_tree_stands(self):
        d = self.now()
        self.assertEqual((d["setup"], d["example_trees"], d["making"], d["finding"]), (False, False, False, True))
        self.assertEqual([(t["name"], t["label"], t["leds"], t["scale"]) for t in d["trees"]],
                         [("fir", "Fir", 400, 0.6), ("spruce", "Spruce", 600, 1)])
        self.assertEqual({"name", "label", "leds", "height_ft", "scale", "on", "look", "number", "wanted", "state", "until", "said",
                          "clear_on", "own", "built_in", "brightness",
                          "connected", "problem", "notes", "warning", "address", "has_staples"},
                         set(d["trees"][0]))
        self.assertEqual(self.tree()["state"], "schedule")
        self.assertEqual(self.json("tree/fir/pick", {"look": "Ember"})[0], 200)
        t = self.tree()
        self.assertEqual((t["state"], t["on"]), ("picked", True))
        self.assertRegex(t["until"], r"^(tomorrow at )?\d{1,2}:\d\d [ap]m$")
        self.assertEqual(t["said"], "Picked, until " + t["until"])
        self.assertTrue(wait_for(lambda: self.tree()["look"] == "Ember"))
        self.assertIsNone(self.tree()["wanted"])
        self.assertEqual(self.json("tree/fir/hold", {"look": "Ember"})[0], 200)
        self.assertEqual((self.tree()["state"], self.tree()["said"][:11]), ("held", "Held, until"))
        self.assertEqual(self.json("tree/fir/brightness", {"level": 40})[0], 200)
        self.assertEqual(self.tree()["brightness"], 40)
        self.assertEqual(self.json("tree/fir/off", {})[0], 200)
        t = self.tree()
        self.assertEqual((t["state"], t["on"], t["look"], t["clear_on"]), ("off", False, None, False))
        self.assertEqual(live_of(self.ask("live?trees=fir")[2])[0]["trees"], [{"name": "fir", "leds": 400, "ticks": []}])
        self.assertEqual(self.json("tree/fir/on", {})[0], 200)
        self.assertEqual(self.json("tree/fir/program", {})[0], 200)
        self.assertEqual(self.tree()["state"], "schedule")
        code, d = self.json("tree/fir/pick", {"look": "Nope"})
        self.assertEqual(code, 400)
        self.assertIn("Nope", d["error"])

    def test_live_is_what_the_string_gets(self):
        self.assertTrue(wait_for(lambda: self.home.player.trees["fir"].link._read))       # its map: it is drawn anew then
        self.assertTrue(wait_for(lambda: len(live_of(self.ask("live?trees=fir")[2])[1]["fir"]) >= 20))
        head, frames, rest = live_of(self.ask("live?trees=fir")[2])
        self.assertEqual((head["fps"], rest, [t["name"] for t in head["trees"]]), (20, 0, ["fir"]))
        self.assertGreaterEqual(len(frames["fir"]), 15)
        shown = [f for _, f in self.home.strings["fir"].frames]
        self.assertTrue(any(f in shown for f in frames["fir"]))
        more, _, _ = live_of(self.ask("live?after=%d" % head["tick"])[2])
        self.assertTrue(all(k > head["tick"] for t in more["trees"] for k in t["ticks"]))
        for odd in ("live?after=x", "live?after=-3", "live?after=99999999", "live?after="):
            self.assertLessEqual(len(live_of(self.ask(odd)[2])[1]["fir"]), 21, odd)

    def test_the_version_follows_every_way_a_setting_changes(self):
        was = self.now()["version"]
        self.assertEqual(self.now()["version"], was)
        self.assertEqual(self.json("settings/save", {"kind": "look", "name": "Mine", "value": LOOK})[0], 200)
        page = self.now()["version"]
        self.assertNotEqual(page, was)
        path = os.path.join(self.home.folder, settings.LOOKS_FILE)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8") as fh:               # by hand
            fh.write(text.replace('"hi": 0.6', '"hi": 0.7'))
        self.assertNotEqual(self.now()["version"], page)
        d = self.json("settings.json")[1]
        look = next(e for e in d["values"]["looks"] if e["name"] == "Mine")
        self.assertEqual((look["mine"], look["settings"]["hi"]), ("added", 0.7))
        self.assertEqual(self.json("settings/hide", {"kind": "look", "name": "Mine"})[0], 200)

    def test_settings_json_holds_every_setting(self):
        d = self.json("settings.json")[1]
        self.assertEqual(set(d["values"]), {"day", "transition", "seasons", "rules", "tags", "colors", "palettes", "families", "looks",
                                            "hidden"})
        self.assertIn("slots", d["values"]["day"])
        self.assertEqual({e["mine"] for e in d["values"]["looks"] if e["name"] == "Ember"}, {"starter"})
        self.assertRegex(d["about"]["version"], r"^\d")

    def test_the_drawing_process_answers_what_pictures_need(self):
        d = self.json("book.json")[1]
        self.assertEqual((d["no_trees"], [t["name"] for t in d["trees"]]), (False, ["fir", "spruce"]))
        self.assertEqual(len(self.json("layout?tree=spruce")[1]["coordinates"]), 600)
        code, headers, body = self.ask("frames?tree=fir&look=Classic%204")
        self.assertEqual((code, len(body)), (200, 1200 * int(headers["X-Look-Frames"])))
        code, headers, body = self.ask("preview", {"tree": "fir", "entry": LOOK})
        self.assertEqual((code, len(body), headers["X-Look-Bulbs"]), (200, 40 * 1200, "400"))
        code, d = self.json("preview", {"tree": "fir", "entry": dict(LOOK, style="wobble")})
        self.assertEqual(code, 400)
        self.assertIn("style", d["error"])
        for bad in ({}, {"tree": "maple", "entry": LOOK}, {"tree": "fir", "entry": 5}, {"tree": "fir", "entry": LOOK, "start": "x"}):
            self.assertEqual(self.json("preview", bad)[0], 400, bad)
        self.assertEqual(self.json("frames?tree=maple&look=Ember")[0], 400)
        self.assertEqual(self.json("frames?tree=fir&look=Nope")[0], 404)

    def test_the_sign_in_token_is_never_shown(self):
        self.assertTrue(wait_for(lambda: all(t.link.token_b for t in self.home.player.trees.values())))
        paths = ["now", "live", "state", "health", "settings.json", "book.json", "styles.json", "transitions", "looks", "layout",
                 "frames?look=Ember", "transition?from=Ember&to=Classic%204", "manifest.webmanifest", "nothing"]
        paths += list(site.PAGES) + ["static/" + n for n in os.listdir(os.path.join(PAGES, "static"))]
        self.assertTrue(set(site.DRAWN) <= set(p.partition("?")[0] for p in paths))
        for p in paths:
            body = self.ask(p)[2]
            for t in self.home.player.trees.values():
                raw = t.link.token_b
                for shown in (t.link.tw.token.encode(), raw, raw.hex().encode(), raw.hex().upper().encode()):
                    self.assertNotIn(shown, body, p)

    def test_as_home_assistant_calls_it(self):
        """What a simple program sends: a bodyless POST, its values in the query, from a program and not a browser."""
        code, d = self.json("state")
        self.assertEqual((code, d["fir"]["label"]), (200, "Fir"))
        code, d = self.json("health")
        self.assertEqual((code, d["ok"]), (200, True))
        form = {"Content-Type": "application/x-www-form-urlencoded"}            # urllib says so of an empty body
        self.assertEqual(self.json("tree/spruce/pick?look=Ember&clear=", body=b"", headers=form)[1]["wanted"], "Ember")
        self.assertEqual(self.json("tree/spruce/brightness?level=55", body=b"", headers=form)[1]["brightness"], 55)
        self.assertEqual(self.json("tree/spruce/program?look=&clear=", body=b"")[0], 200)

    def test_one_connection_serves_many_requests(self):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        self.addCleanup(con.close)
        for _ in range(5):
            con.request("GET", "/now")
            r = con.getresponse()
            r.read()
            self.assertFalse(r.will_close)
        con.request("HEAD", "/now")
        self.assertEqual(con.getresponse().read(), b"")


class WhoIsAnswered(Home):
    NAMES = ("Lights.example.com",)
    POSTS = [("tree/fir/off", {}), ("tree/fir/pick", {"look": "Ember"}), ("tree/fir/hold", {"look": "Ember"}), ("tree/fir/on", {}),
             ("tree/fir/program", {}), ("tree/fir/staples", {}), ("tree/all/staples", {}), ("tree/all/program", {}),
             ("tree/fir/brightness", {"level": 3}), ("tree/all/brightness", {"level": 3}), ("look/keep?name=Try", {}),
             ("look/drop?name=Try", {}), ("settings/save", {"kind": "look", "name": "Mine", "value": LOOK}),
             ("settings/hide", {"kind": "look", "name": "Ember"}), ("settings/back", {"kind": "look", "name": "Ember"}),
             ("settings/back-all", {}), ("settings/example", {"on": True}),
             ("settings/tree-add", {"label": "New", "host": "127.0.0.1:1", "leds": 100}),
             ("settings/tree-change", {"tree": "fir", "height_ft": 9}), ("settings/tree-rename", {"tree": "fir", "label": "Other"}),
             ("settings/tree-remove", {"tree": "fir"}), ("settings/look-rename", {"name": "Ember", "label": "Other"}),
             ("settings/look-save", {"name": "Mine", "value": LOOK}), ("settings/look-remove", {"name": "Ember"}),
             ("settings/color-remove", {"name": "candle"}), ("settings/zone-found", {"zone": "Europe/Paris"}),
             ("homeassistant/connect", {"address": "127.0.0.1:1", "token": "x" * 40}), ("homeassistant/forget", {}),
             ("demo/leave", {}),
             ("strings/find", {}), ("strings/look", {"host": "127.0.0.1:1"}), ("preview", {"tree": "fir", "entry": LOOK})]

    def attacks(self):
        here = "http://127.0.0.1:%d" % self.port
        return {
            "another site": {"Origin": "https://evil.example"},
            "another site, newer browser": {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
            "a page of nowhere": {"Origin": "null"},
            "another port here": {"Origin": "http://127.0.0.1:%d" % (self.port + 1), "Sec-Fetch-Site": "same-site"},
            "a site that says little": {"Sec-Fetch-Site": "cross-site"},
            "a name that starts like ours": {"Origin": here + ".evil.example"},
            "ours in the user part": {"Origin": here + "@evil.example"},
            "a name led here": {"Host": "evil.example:%d" % self.port, "Origin": "http://evil.example:%d" % self.port,
                                "Sec-Fetch-Site": "same-origin"},
            "a name led here, no browser": {"Host": "evil.example"},
            "no name": {"Host": None}, "two names": {"Host": ["127.0.0.1", "evil.example"]},
            "a proxy's name that is not its own": {"Origin": "https://evil.example", "X-Forwarded-Host": "lights.example.com"},
        }

    def as_it_is(self):
        out = {}
        for folder, _, names in os.walk(self.home.root):
            for n in names:
                if n not in ("before.json", "color-measure.json"):
                    with open(os.path.join(folder, n), "rb") as fh:
                        out[os.path.join(folder, n)] = fh.read()
        trees = [(t.name, t.why, t.brightness, t.off, t.hold, t.staples_since) for t in self.home.player.trees.values()]
        return out, trees, [len(s.brightness_sets) for s in self.home.strings.values()]

    def settled(self):
        self.assertTrue(wait_for(lambda: all(t.link.about and t.learned is t.link.about and t.link._read
                                             and t.link.brightness_set is not None for t in self.home.player.trees.values())))
        time.sleep(0.6)
        return self.as_it_is()

    def test_another_site_changes_nothing(self):
        from lamplighter.engine import edits
        self.assertTrue(set("settings/" + c for c in edits.CALLS) <= set(p for p, _ in self.POSTS), "a change that is not tried here")
        was = self.settled()
        for path, doc in self.POSTS:
            for what, headers in self.attacks().items():
                for more in ({}, {"Content-Type": "text/plain"}):
                    code, got = self.json(path, doc, headers=dict(headers, **more))
                    self.assertIn(code, (400, 403), "%s: %s" % (what, path))
                    self.assertTrue(got["error"].endswith("."))
                if "Host" not in headers:
                    self.assertEqual(self.ask(path, body=b"", headers=headers)[0], 403, "%s: %s, no body" % (what, path))
            self.assertEqual(self.ask(path, doc, headers={"Content-Type": "text/plain"})[0], 415, path)      # a form can send this
            self.assertEqual(self.ask(path, doc, headers={"Content-Type": None})[0], 415, path)
            for method in ("OPTIONS", "PUT", "DELETE", "PATCH"):
                code, headers, _ = self.ask(path, method=method, headers={"Origin": "https://evil.example"})
                self.assertEqual(code, 403)
                self.assertFalse([k for k in headers if k.lower().startswith("access-control")])
        self.assertEqual(self.as_it_is(), was)

    def test_no_get_changes_anything(self):
        was = self.settled()
        for path, _ in self.POSTS:
            self.assertEqual(self.ask(path)[0], 404, path)
        self.assertEqual(self.as_it_is(), was)

    def test_names_of_this_computer(self):
        for name in ("127.0.0.1", "192.0.2.7:8790", "[::1]", "[2001:db8::5]:8790", "localhost", "LOCALHOST:8790", "lights", "lights.local",
                     "lights.lan:8790", "a.b.home.arpa", "lights.internal", "lights.home", "lights.localdomain", "lights.example.com",
                     "LIGHTS.example.com:8790", "lights.local."):
            self.assertEqual(self.ask("now", headers={"Host": name})[0], 200, name)
        for name in ("evil.example", "127.0.0.1.evil.example", "local.evil.example", "evil.example.", "lights.example.com.evil.example",
                     "notlights.example.com", "", "a b", "http://127.0.0.1", "127.0.0.1:x", "x@127.0.0.1", "..local/", "evil.example:80"):
            self.assertEqual(self.ask("now", headers={"Host": name})[0], 403, name)
            self.assertEqual(self.ask("", headers={"Host": name, "Sec-Fetch-Mode": "navigate"})[0], 403, name)

    def test_our_own_pages_may(self):
        here = "127.0.0.1:%d" % self.port
        for headers in ({"Origin": "http://" + here, "Sec-Fetch-Site": "same-origin"}, {"Origin": "http://" + here}, {},
                        {"Sec-Fetch-Site": "none"}, {"Host": "lights.local", "Origin": "http://lights.local"},
                        {"Origin": "https://lights.example.com", "X-Forwarded-Host": "lights.example.com", "Sec-Fetch-Site": "same-origin"},
                        {"Origin": "https://out.example", "X-Forwarded-Host": "inner.example, out.example"}):
            self.assertEqual(self.ask("tree/spruce/program", {}, headers=headers)[0], 200, headers)

    def test_another_site_reads_nothing_in_the_background_but_a_link_works(self):
        other = {"Sec-Fetch-Site": "cross-site"}
        self.assertEqual(self.ask("now", headers=dict(other, **{"Sec-Fetch-Mode": "cors"}))[0], 403)
        self.assertEqual(self.ask("static/common.js", headers=dict(other, **{"Sec-Fetch-Mode": "no-cors"}))[0], 403)
        self.assertEqual(self.ask("now", headers=other)[0], 403)
        self.assertEqual(self.ask("", headers=dict(other, **{"Sec-Fetch-Mode": "navigate"}))[0], 200)

    def test_odd_bodies(self):
        path = "settings/save"
        for length, code in (("x", 400), ("-5", 400), ("+5", 400), ("5 5", 400), ("", 400), ("9" * 30, 400), (str(guard.BODY_MAX + 1), 413),
                             (["2", "3"], 400)):
            self.assertEqual(self.ask(path, body=b"{}", headers=dict(JSON, **{"Content-Length": length}))[0], code, length)
        self.assertEqual(self.ask(path, body=b"0\r\n\r\n", headers=dict(JSON, **{"Transfer-Encoding": "chunked"}))[0], 411)
        for body in (b"{", b"[]", b"5", b"null", b"\xff\xfe", b"[" * 100000):
            self.assertEqual(self.ask(path, body=body, headers=JSON)[0], 400, body[:9])


class NoTreesYet(Home):
    TREES, SPARE = [], (400,)

    def test_from_nothing_to_a_tree_and_back(self):
        string = self.home.spare[0]
        d = self.now()
        self.assertEqual((d["setup"], d["trees"], d["example_trees"], d["making"], d["problems"]), (True, [], True, False, []))
        code, headers, _ = self.ask("")
        self.assertEqual((code, headers["Location"]), (302, "setup"))
        time.sleep(0.6)
        self.assertEqual((len(self.home.player.trees), self.home.player.warm, string.reads), (0, {}, []))
        book = self.json("book.json")[1]
        self.assertEqual((book["no_trees"], book["day"]["slots"], len(book["trees"])), (True, [], 1))
        self.assertEqual(self.ask("frames?look=Ember&tree=" + book["trees"][0]["name"])[0], 200)
        self.assertEqual(live_of(self.ask("live")[2])[0]["trees"], [])
        self.assertEqual(self.json("state")[1]["trees"], {})
        found = self.json("strings/find", {})[1]["strings"]
        self.assertEqual([(s["host"], s["tree"]) for s in found], [(string.host, None)])

        began = time.monotonic()
        self.assertEqual(self.json("settings/tree-add", {"label": "Window tree", "host": string.host})[0], 200)
        d = self.now()                                                      # the very next look has it
        self.assertEqual((d["setup"], [t["label"] for t in d["trees"]]), (False, ["Window tree"]))
        slow = 0
        while not string.frames and time.monotonic() - began < 20:
            at = time.monotonic()
            self.now()
            slow = max(slow, time.monotonic() - at)
            time.sleep(0.02)
        self.assertTrue(string.frames)
        self.assertLess(time.monotonic() - began, 10)
        self.assertLess(slow, 0.5)
        self.assertEqual(self.ask("")[0], 200)

        self.assertEqual(self.json("settings/tree-remove", {"tree": "window_tree"})[0], 200)
        d = self.now()
        self.assertEqual((d["setup"], d["trees"]), (True, []))
        self.assertTrue(wait_for(lambda: string.mode == "movie"))           # as it was before


class TheExamples(Home):
    TREES = None

    def test_examples_with_strings_of_their_own_are_trees(self):
        d = self.now()
        self.assertEqual((d["setup"], d["example_trees"], [t["name"] for t in d["trees"]]), (False, True, ["fir", "spruce", "cedar"]))
        self.assertEqual(self.ask("")[0], 200)
        self.assertFalse(self.json("book.json")[1]["no_trees"])


class Twenty(Home):
    TREES = [dict(t, leds=60) for t in home_module.some_trees(20)]

    @steady
    def test_twenty_trees_and_now_stays_quick(self):
        times = []
        for _ in range(20):
            at = time.monotonic()
            d = self.now()
            times.append(time.monotonic() - at)
        self.assertEqual((len(d["trees"]), max(len(t["label"]) for t in d["trees"])), (20, 40))
        in_time(sorted(times)[10], 0.1, "now")
        self.assertEqual(len(self.json("book.json")[1]["trees"]), 20)


class TheDrawingProcess(Home):
    def test_it_comes_back_when_it_dies(self):
        self.assertEqual(self.ask("layout")[0], 200)
        d = self.home.site.drawing
        first = d.child.proc
        first.kill()
        first.wait()
        self.assertEqual(self.ask("layout")[0], 200)
        self.assertNotEqual(d.child.proc.pid, first.pid)

        answers = []                                         # and when it dies with a request in hand
        busy = threading.Thread(target=lambda: answers.append(self.ask("frames?look=Ember&tree=spruce")[0]))
        second = d.child
        busy.start()
        wait_for(lambda: second.waiting or answers, 5)
        second.proc.kill()
        busy.join(60)
        self.assertEqual(answers, [200])

    @steady
    def test_now_is_quick_while_a_heavy_look_is_drawn(self):
        heavy = dict(LOOK, style="drift", settings={"seconds": 60, "every": 0.2})
        done = []
        t = threading.Thread(target=lambda: done.append(self.ask("preview", {"tree": "spruce", "entry": heavy}, wait=300)[0]))
        t.start()
        times, skipped = [], self.home.player.late
        while t.is_alive():
            at = time.monotonic()
            self.now()
            times.append(time.monotonic() - at)
            time.sleep(0.02)
        self.assertEqual(done, [200])
        self.assertGreater(len(times), 3)
        in_time(sorted(times)[len(times) * 9 // 10], 0.1, "now")
        in_time((self.home.player.late - skipped) * self.home.player.period, self.home.player.period, "the clock stood still")

    def test_it_ends_with_the_program(self):
        with tempfile.TemporaryDirectory() as root:
            code = ("import sys, time\nfrom lamplighter.pages.drawing import Drawing\nd = Drawing(%r)\n"
                    "assert d.ask('layout', {}).code == 200\nprint(d.child.proc.pid, flush=True)\ntime.sleep(60)\n" % settings.seed_dir())
            p = subprocess.Popen([sys.executable, "-c", code], cwd=os.path.dirname(os.path.dirname(PAGES)), stdout=subprocess.PIPE,
                                 env=dict(os.environ, LAMPLIGHTER_ROOT=root))
            pid = int(p.stdout.readline())
            os.kill(pid, 2)                                  # Ctrl-C is for the program, not for this
            time.sleep(0.2)
            os.kill(pid, 0)
            p.kill()                                         # not even a chance to say goodbye
            p.wait()
            p.stdout.close()

            def gone():
                try:
                    os.kill(pid, 0)
                    return False
                except ProcessLookupError:
                    return True
            self.assertTrue(wait_for(gone, 10))

    def test_too_many_at_once_wait_their_turn(self):
        d = drawing.Drawing(settings.seed_dir())
        self.addCleanup(d.close)
        for _ in range(drawing.IN_FLIGHT):
            d.turns.acquire()
        was, drawing.TURN = drawing.TURN, 0.05
        try:
            self.assertEqual(d.ask("layout", {}).code, 503)
            d.turns.release()
            self.assertEqual(d.ask("layout", {}).code, 200)
        finally:
            drawing.TURN = was


class UnderAPath(Home):
    def test_everything_works_behind_a_proxy_that_takes_the_path_away(self):
        front = home_module.proxy("/some/path", 0, self.port)
        self.addCleanup(front.server_close)
        self.addCleanup(front.shutdown)
        inner, self.port = self.port, front.server_address[1]
        self.addCleanup(setattr, self, "port", inner)
        self.assertEqual(self.ask("some/path/")[0], 200)
        self.assertEqual(self.ask("some/path/book/")[1]["Location"], "../book")
        self.assertEqual(self.json("some/path/now")[1]["setup"], False)
        origin = {"Origin": "http://127.0.0.1:%d" % self.port}
        self.assertEqual(self.ask("some/path/tree/fir/program", {}, headers=origin)[0], 200)
        self.assertEqual(self.ask("some/path/tree/fir/off", {}, headers={"Origin": "https://evil.example"})[0], 403)

    def test_every_address_in_every_file_is_relative(self):
        found = 0
        for folder in (PAGES, os.path.join(PAGES, "static")):
            for name in sorted(os.listdir(folder)):
                if not name.endswith((".html", ".js", ".css")):
                    continue
                with open(os.path.join(folder, name), encoding="utf-8") as fh:
                    text = fh.read()
                asked = re.findall(r"""(?:\b(?:src|href|action|poster)\s*=\s*|\b(?:fetch|get|post|import)\(\s*|\bfrom\s+)"""
                                   r"""["']([^"']+)["']""", text) + re.findall(r"""\burl\(\s*["']?([^"')]+)""", text)
                found += len(asked)
                for a in asked:
                    self.assertFalse(re.match(r"/|[a-z]+:", a), "%s: %s" % (name, a))
        self.assertGreater(found, 20)
        doc = icons.MANIFEST
        for a in [doc["start_url"], doc["scope"], doc["id"]] + [i["src"] for i in doc["icons"]]:
            self.assertNotRegex(a, r"^(/|[a-z]+:)")


if __name__ == "__main__":
    unittest.main()
