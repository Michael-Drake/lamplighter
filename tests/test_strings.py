"""The strings layer: finding strings, reading what they are and their bulb maps from them, and a string that acts out.

Everything goes over real sockets to pretend strings on 127.0.0.1; tests/__init__.py refuses any other address. The
strings are trees of a running player at their own addresses, as a user's are."""
import contextlib, datetime, io, json, math, os, random, shutil, socket, subprocess, sys, tempfile, threading, time, unittest
import urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import tests
from lamplighter import app
from lamplighter.engine import control, edits, feeds, library, looks, settings, shape, trees
from lamplighter.strings import about, bulbmap, find, link
from lamplighter.strings.client import Client, StringError, explain
from lamplighter.strings.pretend import PretendString
from tests.steady import no_gap, steady

PACKAGE = os.path.dirname(os.path.abspath(app.__file__))
sys.path.insert(0, os.path.join(os.path.dirname(PACKAGE), "tools"))
import images  # noqa: E402
EVENING = datetime.datetime(2037, 12, 11, 18, 0)
MINUTE = 20          # s: how long "a minute" is in GoneAndBack: enough for forty searches, one every half second


def wait_for(pred, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


def wound(leds, seed=5):
    """A bulb map no made-up shape is: wound from the bottom up, seven times round."""
    out = shape.coordinates(leds, 0.3, 0.1, 3, 7, seed)
    return sorted(out, key=lambda p: p["y"])


class Case(unittest.TestCase):
    def pretend(self, leds=100, **kw):
        s = PretendString(leds, **kw)
        self.addCleanup(s.close)
        return s


class NothingLeaves(unittest.TestCase):
    """The guard of tests/__init__.py works, and no test before this one ran into it."""

    def test_another_address_is_refused(self):
        self.assertEqual(tests.REFUSED, [], tests.who())
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for where in (("192.0.2.1", 5555), ("255.255.255.255", 5555)):
                with self.assertRaises(PermissionError):
                    s.sendto(b"x", where)
        with self.assertRaises(PermissionError):
            socket.create_connection(("192.0.2.1", 80), timeout=1)
        with self.assertRaises(PermissionError):
            socket.gethostbyname("example.com")
        self.assertEqual(len(tests.REFUSED), 4, tests.who())
        tests.REFUSED.clear()

    def test_a_program_that_may_search_is_not_started(self):
        """As a check would start it that forgot to turn searching off."""
        serve = [sys.executable, "-m", "lamplighter", "serve", "--root", "/nowhere"]
        plain = dict((k, v) for k, v in os.environ.items() if k != "LAMPLIGHTER_FIND")
        run = ["docker", "run", "--rm", "ghcr.io/example/lamplighter"]
        careless = [(serve, plain), (serve, dict(plain, LAMPLIGHTER_FIND="")), (serve, dict(plain, LAMPLIGHTER_FIND="192.0.2.255")),
                    (serve, dict(plain, LAMPLIGHTER_FIND="127.0.0.1:5555,255.255.255.255")), (serve[:3] + ["demo"], plain),
                    ([sys.executable, "-c", "from lamplighter import cli"], {}), (run, None),
                    (run[:2] + ["-e", "LAMPLIGHTER_FIND="] + run[2:], None),
                    (["docker", "compose", "up", "-d"], None), ("python3 -m lamplighter serve", plain)]
        with mock.patch("_posixsubprocess.fork_exec", side_effect=AssertionError("it was started")), \
                mock.patch("os.posix_spawn", side_effect=AssertionError("it was started")):
            for words, env in careless:
                with self.subTest(words=words), self.assertRaisesRegex(PermissionError, "LAMPLIGHTER_FIND=off"):
                    subprocess.Popen(words, env=env, shell=isinstance(words, str))
        with mock.patch.dict(os.environ, LAMPLIGHTER_FIND=""):
            for start in (lambda: subprocess.Popen(serve), lambda: os.system("true"), lambda: os.execv("/nowhere", ["/nowhere"]),
                          lambda: os.posix_spawn("/nowhere", ["/nowhere"], {})):
                with self.assertRaises(PermissionError):
                    start()
        self.assertEqual(len(tests.REFUSED), len(careless) + 4, tests.who())
        tests.REFUSED.clear()

    def test_one_that_is_told_not_to_is_started(self):
        for said in ("off", "127.0.0.1:%d" % 5555):
            subprocess.run([sys.executable, "-c", ""], env=dict(os.environ, LAMPLIGHTER_FIND=said), check=True)
        for more in (["-e", "LAMPLIGHTER_FIND=off"], ["--network", "none"]):
            self.assertFalse(tests._searches(["docker", "run"] + more + ["ghcr.io/example/lamplighter"], None))
        for words in (["network", "create", "lamplighter-try"], ["volume", "create", "lamplighter"], ["start", "lamplighter"]):
            self.assertFalse(tests._searches(["docker"] + words, None))                      # these start no new container
        self.assertTrue(tests._searches(["docker", "--context", "x", "container", "create", "example/lamplighter"], None))
        self.assertEqual(tests.REFUSED, [], tests.who())

    def test_a_refusal_names_the_test_and_the_caller(self):
        """Also one that comes from a thread, where the error itself fails no test."""
        def left_behind():
            with contextlib.suppress(OSError):
                Client("192.0.2.1", timeout=1).gestalt()
        with mock.patch.object(tests, "REFUSED", []):
            th = threading.Thread(target=left_behind, name="link-maple")
            th.start()
            th.join()
            with self.assertRaises(AssertionError) as e:
                self.assertEqual(tests.REFUSED, [], tests.who())
        for words in ("192.0.2.1", self.id(), "test_strings.py:", "left_behind", "client.py:", "gestalt", "link-maple"):
            self.assertIn(words, str(e.exception))

    def test_the_image_decides_and_not_the_containers_name(self):
        """Home Assistant's own image may be called anything. Lamplighter's has to be told, whatever it is called."""
        named = ([], ["--name", "lamplighter-try-home-assistant"], ["--name=lamplighter"], ["--name", "garden", "-h", "lamplighter"])
        more = ["-p", "127.0.0.1:18123:8123", "--add-host", "host.docker.internal:host-gateway"]
        for start in (["docker", "run", "-d", "--rm"], ["docker", "create"], ["docker", "container", "create"]):
            for name in named:
                for image in ("ghcr.io/home-assistant/home-assistant:stable", "homeassistant/home-assistant",
                              "docker.io/homeassistant/home-assistant@sha256:" + "0" * 64):
                    with self.subTest(start=start, name=name, image=image):
                        self.assertFalse(tests._searches(start + name + more + [image], None))
                        self.assertFalse(tests._searches(" ".join(start + name + more + [image]), None))
                for image in ([images.tag(p, m) for p in images.PACKAGES for m in ("amd64", "arm64")]
                              + [images.NAME, "lamplighter", "garden:1", "0123456789ab", "home-assistant/lamplighter",
                                 "ghcr.io/example/home-assistant"]):
                    with self.subTest(start=start, name=name, image=image):
                        self.assertTrue(tests._searches(start + name + more + [image], None))
                        self.assertTrue(tests._searches(start + name + [image, "demo"], None))
                        self.assertFalse(tests._searches(start + name + ["-e", "LAMPLIGHTER_FIND=off", image], None))
        official = "ghcr.io/home-assistant/home-assistant:stable"        # Lamplighter inside it, or after it
        for words in (["-v", "/src/lamplighter:/src", official], [official, "python3", "-m", "lamplighter", "serve"],
                      ["--entrypoint", "/src/start", official], [official, "&&", "docker", "run", "lamplighter"],
                      ["-e", "NAME=" + official, "lamplighter"], ["--name", official, "lamplighter"]):
            with self.subTest(words=words):
                self.assertTrue(tests._searches(["docker", "run"] + words, None))


class Finding(Case):
    def finder(self, *strings):
        return find.Finder([s.host for s in strings], wait=0.6)

    def test_two_are_found_and_a_third_is_read_at_its_address_with_finding_off(self):
        one, two, third = self.pretend(120), self.pretend(250), self.pretend(90)
        got = find.survey(self.finder(one, two))
        self.assertEqual(sorted((s["host"], s["leds"], s["mapped"]) for s in got["strings"]),
                         sorted([(one.host, 120, True), (two.host, 250, True)]))
        self.assertIsNone(got["said"])
        with mock.patch.dict(os.environ, LAMPLIGHTER_FIND="off"):
            self.assertEqual(find.survey(find.Finder()), {"strings": [], "said": find.OFF})
            host, a = find.read(" http://%s/ " % third.host)
        self.assertEqual((host, a.leds, a.id, third.asked), (third.host, 90, third.id, 0))

    def test_where_it_asks(self):
        self.assertEqual(find.Finder().targets(), [])                    # off in every test
        with mock.patch.dict(os.environ, LAMPLIGHTER_FIND=""):
            self.assertEqual(find.Finder().targets(), [find.EVERYONE])
            with mock.patch.object(find.Finder, "ask", side_effect=AssertionError("it asked the network")):
                self.assertIsNone(find.Finder().where("02aabbccddee", "127.0.0.1:8080"))      # a pretend string's
        with mock.patch.dict(os.environ, LAMPLIGHTER_FIND="192.0.2.255, 198.51.100.7"):
            self.assertEqual(find.Finder().targets(), ["192.0.2.255", "198.51.100.7"])

    def test_nobody_answers(self):
        gone = self.pretend()
        gone.unplug()
        self.assertEqual(find.survey(self.finder(gone)), {"strings": [], "said": find.NOTHING})

    def test_an_answer_is_read_with_care(self):
        good = bytes([10, 2, 0, 192]) + b"OKWindow string\0"
        self.assertEqual(find.answer(good, ("192.0.2.10", 5555)), "192.0.2.10")
        self.assertEqual(find.answer(good, ("127.0.0.1", 4000)), "127.0.0.1:4000")
        for bad in (b"", b"\0" * 8, b"\x01discover", good[:-1], b"x" * 500):
            self.assertIsNone(find.answer(bad, ("192.0.2.10", 5555)), bad)

    def test_what_a_person_types(self):
        for typed, want in ((" 192.0.2.10 ", "192.0.2.10"), ("http://192.0.2.10/", "192.0.2.10"), ("192.0.2.10:80", "192.0.2.10"),
                            ("192.0.2.10:8080", "192.0.2.10:8080"), ("localhost:81", "127.0.0.1:81")):
            self.assertEqual(find.tidy(typed), want)
        for typed in ("", None, 7, "192.0.2", "192.0.2.300", "192.0.2.10:99999", "my tree", "a b"):
            with self.assertRaises(ValueError, msg=repr(typed)):
                find.tidy(typed)
        with mock.patch.object(socket, "gethostbyname", side_effect=OSError):
            with self.assertRaisesRegex(ValueError, 'Nothing on this network is called "tree.example"'):
                find.tidy("tree.example")

    def test_what_is_wrong_at_an_address_is_said_plainly(self):
        class Page(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"<html>a printer</html>")
        web = HTTPServer(("127.0.0.1", 0), Page)
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        threading.Thread(target=web.serve_forever, args=(0.05,), daemon=True).start()
        gone, shut, tiny = self.pretend(), self.pretend(), self.pretend(8)
        gone.unplug()
        shut.refuse_login = True
        for host, why in (("127.0.0.1:%d" % web.server_address[1], "does not answer like a Twinkly string"),
                          (gone.host, "No answer from the string"), (shut.host, "refuses to let Lamplighter sign in"),
                          (tiny.host, "has 8 bulbs. Lamplighter plays on strings of 20 to 2000")):
            with self.assertRaisesRegex(ValueError, why):
                find.read(host)
        slow = self.pretend()
        slow.silent = True
        with self.assertRaisesRegex(ValueError, "very slow to answer"):
            find.read(slow.host, timeout=0.3)

    def test_the_command(self):
        s = self.pretend(105, profile="RGBW", layout=None)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(app.main(["strings", s.host]), 0)
            self.assertEqual(app.main(["strings", "nonsense nonsense"]), 1)
            self.assertEqual(app.main(["strings"]), 1)               # finding is off here
        for words in ("105 bulbs of 4 colors", "no bulb map", "map it with the phone's camera", find.OFF):
            self.assertIn(words, out.getvalue())


class WhatAStringSays(Case):
    def read(self, s):
        return find.read(s.host)[1]

    def test_the_count_and_the_map_come_from_the_string(self):
        points = wound(137)
        a = self.read(self.pretend(137, layout=points))
        self.assertEqual((a.leds, a.colors, len(a.map)), (137, 3, 137))
        for p, q in zip(points, a.map):
            for k in "xyz":
                self.assertAlmostEqual(p[k], q[k])

    def test_the_package_has_no_map_file(self):
        found = []
        for where, _, names in os.walk(PACKAGE):
            for n in names:
                if n.endswith(".json"):
                    with open(os.path.join(where, n), encoding="utf-8") as fh:
                        if '"coordinates"' in fh.read():
                            found.append(n)
        self.assertEqual(found, [])

    def test_frame_rates(self):
        for says, leds, want in ((12, 400, 20), (15, 400, 20), (9, 600, 10), (24, 250, 20), (1, 250, 20), (1, 700, 10),
                                 (None, 250, 20), (4, 100, 5), ("fast", 100, 20), (True, 100, 20)):
            self.assertEqual(about._fps(says, leds), want, (says, leds))

    def test_kinds_of_string(self):
        for kw, colors, wire in (({}, 3, (3, "RGB")), ({"profile": "RGBW", "family": "G"}, 4, (3, "RGBW")),
                                 ({"profile": "AWW"}, 3, (3, "AWW")),
                                 ({"profile": "XYZZY"}, 5, (3, "+2")), ({"firmware": "2.3.5", "family": "D"}, 3, (1, "RGB")),
                                 ({"firmware": "2.4.6"}, 3, (2, "RGB")), ({"firmware": "nightly"}, 3, (3, "RGB")),
                                 ({"without": ["led_profile", "bytes_per_led", "frame_rate", "movie_capacity", "uptime"]}, 3, (3, "RGB"))):
            a = self.read(self.pretend(100, **kw))
            self.assertEqual((a.colors, a.wire), (colors, wire), kw)

    def test_notes_are_for_strings_nobody_tried_and_strings_without_a_map(self):
        self.assertEqual(about.notes(self.read(self.pretend(400))), [])
        note, = about.notes(self.read(self.pretend(400, firmware="3.0.0")))
        self.assertIn("tested on 400 and 600 bulb strings, with firmware 2.9.1 and 2.11.0", note)
        self.assertIn("TWS400STP, 400 bulbs, firmware 3.0.0", note)
        note, = about.notes(self.read(self.pretend(600, layout=None)))
        self.assertIn("map it with the phone's camera", note)
        self.assertEqual(self.read(self.pretend(400, without=["/led/layout/full"])).map, None)

    def test_words_from_the_network_are_kept_short_and_plain(self):
        a = about.facts({"product_name": "x", "product_code": "T\n\x00" + "W" * 999, "number_of_led": 100, "mac": ["no"],
                         "hw_id": "0a0b0c0d", "frame_rate": 1e99, "movie_capacity": "many", "uptime": {}, "bytes_per_led": -1})
        self.assertEqual((a.model, a.id, a.fps, a.movie_frames, a.uptime, a.wire), ("T" + "W" * 39, "0a0b0c0d", 20, None, None, (3, "RGB")))
        for bad in ({}, {"product_name": "x"}, {"product_name": "x", "number_of_led": "100"}, {"number_of_led": 10 ** 9}):
            with self.assertRaises(StringError):
                about.facts(bad)

    def test_a_restart_shows_in_the_uptime(self):
        for was, now, seconds, want in ((100, 150, 3, True), (9000, 10200, 60, True), (7200000, 9000, 60, True), (7200, 9, 60, True),
                                        (100, 3100, 3, False), (9000, 69000, 60, False), (9, 69, 60, False), (10, 10, 0.1, False),
                                        (500, 500, 0, False), (None, 5, 60, False), (5, None, 60, False)):
            self.assertIs(about.restarted(was, now, seconds), want, (was, now, seconds))

    def test_any_error_has_plain_words(self):
        for e in (OSError(65, "No route to host"), ValueError("x"), KeyError("x"), socket.timeout(), RecursionError(),
                  urllib.error.HTTPError("", 500, "", None, None)):
            words = str(explain(e, "192.0.2.10"))
            self.assertIn("192.0.2.10", words)
            self.assertNotRegex(words, "Error|Traceback|Errno")

    def test_no_proxy_is_asked(self):
        s = self.pretend()
        with mock.patch.dict(os.environ, http_proxy="http://192.0.2.99:3128", HTTP_PROXY="http://192.0.2.99:3128"):
            self.assertEqual(Client(s.host).gestalt()["number_of_led"], 100)


class BulbMaps(unittest.TestCase):
    def test_a_map_as_the_strings_have_it_is_left_as_it_is(self):
        points = shape.cone(400)
        self.assertEqual(bulbmap.read({"source": "3d", "synthesized": False, "coordinates": points}, 400), points)

    def test_another_scale_is_brought_to_ours(self):
        points = [{"x": 300 * p["x"], "y": 50 + 700 * p["y"], "z": 300 * p["z"]} for p in shape.cone(100)]
        for p, q in zip(shape.cone(100), bulbmap.read({"source": "3d", "coordinates": points}, 100)):
            for k in "xyz":
                self.assertAlmostEqual(p[k], q[k])

    def test_a_flat_map_is_given_depth(self):
        round_ = [{"x": (1 - 0.9 * t) * math.cos(40 * t), "y": t, "z": (1 - 0.9 * t) * math.sin(40 * t)}
                  for t in (i / 399 for i in range(400))]
        got = bulbmap.read({"source": "2d", "coordinates": [{"x": p["x"], "y": p["y"]} for p in round_]}, 400)
        self.assertGreater(max(p["z"] for p in got), 0.6)
        self.assertLess(min(p["z"] for p in got), -0.6)
        self.assertTrue(all(abs(p["z"]) <= 1 for p in got))
        same = sum((p["z"] > 0) == (q["z"] > 0) for p, q in zip(round_, got))         # front and back are told apart (or mirrored)
        self.assertGreater(max(same, 400 - same), 280)

    def test_no_map(self):
        good = shape.cone(50)
        for doc in (None, {}, {"coordinates": []}, {"coordinates": good[:-1]}, {"coordinates": [{"x": 0, "y": 0, "z": 0}] * 50},
                    {"source": "linear", "coordinates": good}, {"synthesized": True, "coordinates": good}, {"coordinates": [3] * 50},
                    {"coordinates": good[:-1] + [{"x": float("nan"), "y": 0, "z": 0}]}, {"coordinates": good[:-1] + [{"x": "a"}]}):
            self.assertIsNone(bulbmap.read(doc, 50))

    def test_every_look_draws_on_every_way_to_wind_a_string(self):
        rng, base = random.Random(4), shape.cone(60)
        ways = {"up": wound(60), "down": wound(60)[::-1], "in no order": rng.sample(base, 60),
                "flat": bulbmap.read({"source": "2d", "coordinates": [{"x": p["x"], "y": p["y"]} for p in base]}, 60)}
        with tempfile.TemporaryDirectory() as folder:
            for way, points in ways.items():
                path = os.path.join(folder, "map.json")
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump({"coordinates": points}, fh)
                tree = looks.with_layout(looks.get_string("fir")._replace(leds=60), path)
                down = [points[i]["y"] for i in trees.top_down_path(tree)]
                self.assertGreater(len(down), 30, way)
                self.assertTrue(down[0] > 0.8 and down[-1] < 0.2 and all(b < a + 0.3 for a, b in zip(down, down[1:])), (way, down))
                for lk in looks.approved():
                    with self.subTest(way=way, look=lk.name):
                        first = next(iter(lk.build(tree)))
                        self.assertEqual(len(first), 180)


class TheWire(unittest.TestCase):
    TOK = b"ABCDEFGH"

    def test_white_first_and_the_white_they_share(self):
        self.assertEqual(feeds.colored(bytes([255, 0, 0, 9, 9, 9, 200, 100, 50]), "RGBW"),
                         bytes([0, 255, 0, 0, 9, 0, 0, 0, 50, 150, 50, 0]))
        self.assertEqual(feeds.colored(bytes([10, 10, 10, 0, 0, 0]), "AWW"), bytes([10, 10, 10, 0, 0, 0]))
        self.assertEqual(feeds.colored(bytes([1, 2, 3, 4, 5, 6]), "+2"), bytes([0, 0, 1, 2, 3, 0, 0, 4, 5, 6]))

    def test_the_three_protocols(self):
        frame = bytes(range(150))
        self.assertEqual(app.packets(frame, self.TOK, 1), [b"\x01ABCDEFGH\x32" + frame])
        self.assertEqual(app.packets(frame, self.TOK, 2), [b"\x02ABCDEFGH\x00" + frame])
        self.assertEqual(app.packets(frame, self.TOK, 3), [b"\x03ABCDEFGH\x00\x00\x00" + frame])
        self.assertEqual([len(p) - 12 for p in app.packets(bytes(3 * 400), self.TOK, 3, "RGBW")], [900, 700])


class Playing(Case):
    """A player on a user's own trees: "Steady" and "Calm" behave; each test's string acts out."""

    PROGRAM = {"slots": [{"at": "08:00", "all": "Gold Glow"}, {"at": "19:00", "all": "Red Strings"}, {"at": "21:00", "all": "off"}]}

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(library.load, settings.STARTER)
        self.folder = settings.begin(self.root)
        os.makedirs(os.path.join(self.folder, "programs"), exist_ok=True)
        with open(os.path.join(self.folder, "programs", "2037-12-11.json"), "w", encoding="utf-8") as fh:
            json.dump(self.PROGRAM, fh)
        for name, v in (("CHECK_EVERY", 0.1), ("SEARCH_EVERY", 0.5)):
            p = mock.patch.object(link, name, v)
            p.start()
            self.addCleanup(p.stop)
        self.now, self.steps = EVENING, []
        self.finder = find.Finder([], wait=0.4)
        self.player = None
        self.steady, self.calm = self.pretend(100), self.pretend(150)
        self.add("Steady", self.steady)
        self.add("Calm", self.calm)
        self.addCleanup(self.stop)

    def stop(self, saved=False):
        if self.player is not None:
            self.player.stop(saved=saved)
            self.player = None

    def add(self, label, s, **more):
        """Add a tree the way the page does: its string is read, and what it says is written down."""
        host, a = find.read(s.host)
        entry = edits.add_tree(self.folder, label, **dict(find.fields(a, host), **more))
        edits.note_string(self.folder, entry["name"], a)
        return entry["name"]

    def start(self):
        self.player = app.Player(self.root, finder=self.finder, now=lambda: self.now).start()
        return self.player

    def tree(self, n):
        return self.player.state()["trees"].get(n) or {}

    def plays(self, s, n, look, timeout=40, count=10):
        """Frames of `look` reach the string of tree `n`."""
        self.steps.append(time.monotonic())
        def frames():
            t = self.tree(n)
            return t.get("look") == look and t.get("string") == "ok" and s.mode == "rt" and len(s.frames)
        ok = wait_for(frames, timeout)
        had = len(s.frames)
        ok = ok and wait_for(lambda: len(s.frames) >= min(had + count, s.keep), 10)
        self.assertTrue(ok, (self.tree(n), s.mode, len(s.frames), s.rejected))

    def others_go_on(self, since):
        """The two that behave had no gap: none longer than two frames since `since`, and the machine's own hiccups
        (a stalled clock would show on both at the same moment) are let pass once."""
        time.sleep(max(0.0, since + 3 - time.monotonic()))
        no_gap(self, {"Steady": (self.steady, 0.1), "Calm": (self.calm, 0.1)}, since, spared=0.25)

    def says(self, n, words, timeout=30):
        self.steps.append(time.monotonic())
        ok = wait_for(lambda: words in (self.tree(n).get("problem") or ""), timeout)
        self.assertTrue(ok, self.tree(n))
        self.assertTrue(any(p.startswith(looks.label(n) + ": ") and words in p for p in self.player.state()["problems"]))

    def act_out(self, **kw):
        """Two trees play; a third string made with `kw` joins. (string, tree name, when it came)."""
        self.start()
        self.plays(self.steady, "steady", "Gold Glow")
        self.plays(self.calm, "calm", "Gold Glow")
        s = self.pretend(**kw)
        t = time.monotonic()
        return s, self.add("Odd One", s), t


@steady
class ActingOut(Playing):
    def test_another_number_of_bulbs(self):
        s, n, t = self.act_out(leds=333)
        self.plays(s, n, "Gold Glow")
        self.assertEqual({len(f) for _, f in s.frames}, {999})
        self.assertEqual((self.tree(n)["problem"], looks.STRINGS[n].leds), (None, 333))
        self.others_go_on(t)

    def test_a_string_changed_for_a_bigger_one_at_the_same_address(self):
        s, n, t = self.act_out(leds=100)
        self.plays(s, n, "Gold Glow")
        s.unplug()
        new = self.pretend(180, port=s.port)
        self.says(n, "Another string answers at")
        self.assertEqual(new.frames, [])                              # never played on by mistake
        host, a = find.read(new.host)                                 # the person gives the address again
        edits.change_tree(self.folder, n, **find.fields(a, host))
        self.plays(new, n, "Gold Glow")
        self.assertTrue(wait_for(lambda: (self.tree(n)["problem"], looks.STRINGS[n].id) == (None, new.id)))
        self.others_go_on(t)

    def test_four_colors(self):
        s, n, t = self.act_out(leds=250, profile="RGBW", family="G")
        self.plays(s, n, "Gold Glow")
        self.assertEqual(len(s.frames[-1][1]), 1000)
        self.assertGreater(sum(s.frames[-1][1][1::4]), 0)                # red, after white
        self.others_go_on(t)

    def test_never_mapped_and_then_mapped_in_the_app(self):
        with mock.patch.object(link, "MAP_EVERY", 0.5):
            s, n, t = self.act_out(leds=100, layout=None)
            self.plays(s, n, "Gold Glow")
            self.assertIsNone(self.tree(n)["problem"])
            self.assertTrue(any("map it with the phone's camera" in w for w in self.tree(n)["string_notes"]), self.tree(n))
            self.assertEqual(looks.load_layout(looks.get_string(n)), shape.cone(100))
            s.layout = wound(100)
            s.intrude()                                                   # the app signs in to store the map
            self.assertTrue(wait_for(lambda: looks.STRINGS[n].layout is not None))
            self.assertEqual(looks.load_layout(looks.get_string(n)), bulbmap.read({"source": "3d", "coordinates": s.layout}, 100))
            self.assertFalse(any("camera" in w for w in self.tree(n)["string_notes"]))
            self.plays(s, n, "Gold Glow")
        self.others_go_on(t)

    def test_an_unknown_model(self):
        s, n, t = self.act_out(leds=77, model="ZZZ-9", profile="XYZZY", firmware="9.9", without=["/led/layout/full", "movie_capacity"])
        self.plays(s, n, "Gold Glow")
        self.assertIsNone(self.tree(n)["problem"])
        self.assertTrue(any("tested on 400 and 600 bulb strings" in w and "ZZZ-9" in w for w in self.tree(n)["string_notes"]))
        self.others_go_on(t)

    def test_the_first_generation(self):
        s, n, t = self.act_out(leds=105, firmware="2.3.5", family="D", protocol=1, layout=None)
        self.plays(s, n, "Gold Glow")
        self.others_go_on(t)

    def test_one_that_will_not_stream(self):
        s, n, t = self.act_out(leds=60)
        self.plays(s, n, "Gold Glow")
        s.no_rt = True
        s.restart()
        self.says(n, "does not take Lamplighter's pictures")
        self.assertEqual(s.mode, "movie")
        s.no_rt = False
        with mock.patch.object(self.player.trees[n].link, "_again_at", 0):
            self.plays(s, n, "Gold Glow")
        self.assertTrue(wait_for(lambda: self.tree(n)["problem"] is None))
        self.others_go_on(t)

    def test_slow(self):
        s, n, t = self.act_out(leds=100)
        self.plays(s, n, "Gold Glow")
        s.slow = 4.0                                                      # past the usual 3 s of patience
        self.says(n, "very slow to answer")
        had = len(s.frames)
        self.assertTrue(wait_for(lambda: len(s.frames) > had + 20, 5))      # its stream goes on all the same
        s.slow = 0
        self.assertTrue(wait_for(lambda: self.tree(n)["problem"] is None))
        self.plays(s, n, "Gold Glow")
        self.others_go_on(t)

    def test_silent(self):
        s, n, t = self.act_out(leds=100)
        self.plays(s, n, "Gold Glow")
        s.silent = True
        self.says(n, "very slow to answer")
        s.silent = False
        self.assertTrue(wait_for(lambda: self.tree(n)["problem"] is None))
        self.plays(s, n, "Gold Glow")
        self.others_go_on(t)

    def test_dropping_off(self):
        s, n, t = self.act_out(leds=100)
        self.plays(s, n, "Gold Glow")
        s.unplug()
        self.says(n, "No answer from the string at %s. Is it plugged in" % s.host)
        self.others_go_on(t)

    def test_refusing_to_sign_in(self):
        s, n, t = self.act_out(leds=100)
        self.plays(s, n, "Gold Glow")
        s.refuse_login = True
        s.restart()
        self.says(n, "refuses to let Lamplighter sign in")
        s.refuse_login = False
        self.plays(s, n, "Gold Glow")
        self.assertTrue(wait_for(lambda: self.tree(n)["problem"] is None))
        self.others_go_on(t)

    def test_somebody_else_keeps_signing_in(self):
        s, n, t = self.act_out(leds=100)
        self.plays(s, n, "Gold Glow")
        for _ in range(3):
            s.intrude()
            self.plays(s, n, "Gold Glow")
        self.says(n, "Something else keeps signing in to this string")
        self.others_go_on(t)


class GoneAndBack(Playing):
    @steady
    def test_a_minute_away_and_back_one_of_them_at_a_new_address(self):
        """Both are unplugged for a minute; the schedule moves on meanwhile. Nobody does anything."""
        s, n, t = self.act_out(leds=100)
        moved = self.pretend(80)
        m = self.add("Mover", moved)
        self.plays(s, n, "Gold Glow")
        self.plays(moved, m, "Gold Glow")
        was = moved.host
        s.unplug()
        moved.unplug()
        self.says(n, "No answer from the string")
        self.now = EVENING.replace(hour=19, minute=30)
        self.steps.append(time.monotonic())
        time.sleep(MINUTE)
        self.steps.append(time.monotonic())
        s.frames, moved.frames = [], []
        s.plug()
        moved.plug(0)
        self.assertNotEqual(moved.host, was)
        self.finder.given = [self.steady.host, moved.host]
        self.plays(s, n, "Red Strings")
        self.plays(moved, m, "Red Strings")
        self.assertTrue(wait_for(lambda: (self.tree(n)["problem"], self.tree(m)["problem"]) == (None, None)))
        self.assertTrue(wait_for(lambda: looks.STRINGS[m].host == moved.host))         # and written down
        entry = next(e for e in edits.trees_of(self.folder)["trees"] if e["name"] == m)
        self.assertEqual((entry["host"], entry["id"]), (moved.host, moved.id))
        self.others_go_on(t)

        self.stop()                                                   # a restart finds it where it is now
        moved.frames = []
        self.start()
        self.plays(moved, m, "Red Strings")

    def test_two_strings_that_changed_addresses(self):
        one, n, _ = self.act_out(leds=60)
        two = self.pretend(90)
        k = self.add("Other One", two)
        self.plays(one, n, "Gold Glow")
        self.plays(two, k, "Gold Glow")
        a, b = one.port, two.port
        one.unplug()
        two.unplug()
        one.frames, two.frames = [], []
        one.plug(b)
        two.plug(a)
        self.finder.given = [one.host, two.host]
        self.plays(one, n, "Gold Glow")
        self.plays(two, k, "Gold Glow")
        self.assertEqual(({len(f) for _, f in one.frames}, {len(f) for _, f in two.frames}), ({180}, {270}))

    def test_a_restart_nobody_saw_is_not_a_person(self):
        s, n, _ = self.act_out(leds=100)
        self.plays(s, n, "Gold Glow")
        self.assertTrue(wait_for(lambda: self.player.trees[n].link._ours))
        s.restart()
        self.assertEqual(s.mode, "movie")
        self.assertTrue(wait_for(lambda: s.mode == "rt"))
        self.assertEqual(self.tree(n)["why"], "program")
        self.plays(s, n, "Gold Glow")

    def test_a_string_that_gave_up_waiting_for_frames_is_taken_back(self):
        s, n, _ = self.act_out(leds=100)
        self.plays(s, n, "Gold Glow")
        self.assertTrue(wait_for(lambda: self.player.trees[n].link._ours))
        lk = self.player.trees[n].link
        s.rt_seconds = 1.0
        with lk.send_lock:                                            # no frame goes out, as when this computer sleeps
            self.assertTrue(wait_for(lambda: s.mode == "movie"))
            time.sleep(link.QUIET)
        self.plays(s, n, "Gold Glow")
        self.assertEqual(self.tree(n)["why"], "program")

    @steady
    def test_the_twinkly_app_has_it_until_the_schedules_next_change(self):
        s, n, t = self.act_out(leds=100)
        self.plays(s, n, "Gold Glow")
        self.assertTrue(wait_for(lambda: self.player.trees[n].link._ours))
        s.person_picks("effect")
        self.says(n, "Somebody chose something in the Twinkly app")
        logins = s.logins
        s.intrude()                                                   # the app goes on using it
        time.sleep(1)
        self.assertEqual((s.logins, s.mode), (logins + 1, "effect"))   # and is not thrown out
        self.now = EVENING.replace(hour=19, minute=30)
        self.plays(s, n, "Red Strings")
        self.assertTrue(wait_for(lambda: self.tree(n)["problem"] is None))
        self.others_go_on(t)


class WrittenDown(Playing):
    def entry(self, n):
        return next(e for e in edits.trees_of(self.folder)["trees"] if e["name"] == n)

    def test_late_news_of_a_string_that_was_changed_is_not_written(self):
        _, old = find.read(self.steady.host)
        host, new = find.read(self.pretend(180).host)
        edits.change_tree(self.folder, "steady", **dict(find.fields(new, host), host=self.steady.host))      # at the same address
        now = self.entry("steady")
        self.assertFalse(edits.note_string(self.folder, "steady", old, at=self.steady.host))
        self.assertEqual((self.entry("steady"), now["id"], now["leds"]), (now, new.id, 180))
        edits.change_tree(self.folder, "calm", host="192.0.2.50")                                           # at another
        now = self.entry("calm")
        _, old = find.read(self.calm.host)
        self.assertFalse(edits.note_string(self.folder, "calm", old, "192.0.2.51", at=self.calm.host))
        self.assertEqual((self.entry("calm"), now.get("id")), (now, None))


class GivenBack(Playing):
    def one(self, **state):
        s = self.pretend(100)
        for k, v in state.items():
            setattr(s, k, v)
        return s, self.add("Odd One", s)

    def doing(self, s):
        return s.mode, s.current, s.effect, s.brightness

    def test_each_goes_back_to_what_it_did_when_lamplighter_stops(self):
        s, n = self.one(mode="effect", effect=3, brightness=40)
        self.steady.current, self.calm.mode = 1, "off"
        self.start()
        for x, name in ((s, n), (self.steady, "steady"), (self.calm, "calm")):
            self.plays(x, name, "Gold Glow")
        self.assertTrue(wait_for(lambda: s.brightness == 100))
        self.stop(saved=True)
        self.assertEqual(self.doing(s), ("effect", 0, 3, 40))
        self.assertEqual(self.doing(self.steady), ("movie", 1, 0, 100))
        self.assertEqual(self.calm.mode, "off")

    def test_one_that_does_not_answer_holds_up_none_of_the_others(self):
        s, n = self.one()
        self.start()
        self.plays(s, n, "Gold Glow")
        self.plays(self.steady, "steady", "Gold Glow")
        s.silent = True
        began = time.monotonic()
        self.stop(saved=True)
        self.assertLess(time.monotonic() - began, 12)
        self.assertEqual((self.steady.mode, self.calm.mode), ("movie", "movie"))

    def test_a_removed_tree_goes_back_and_the_others_play_on(self):
        s, n = self.one(mode="color", brightness=55)
        self.start()
        self.plays(s, n, "Gold Glow")
        self.plays(self.steady, "steady", "Gold Glow")
        edits.remove_tree(self.folder, n)
        self.assertTrue(wait_for(lambda: s.mode == "color" and s.brightness == 55), self.doing(s))
        time.sleep(0.5)
        self.assertEqual(self.doing(s), ("color", 0, 0, 55))
        self.plays(self.steady, "steady", "Gold Glow")

    def test_one_removed_while_the_player_works_out_what_to_show_goes_back_too(self):
        s, n = self.one(mode="color", brightness=55)
        self.start()
        self.plays(s, n, "Gold Glow")
        real, removed = control.program_state, []

        def state(*args):
            if not removed:
                removed.append(edits.remove_tree(self.folder, n))
            return real(*args)
        with mock.patch.object(control, "program_state", state):
            self.assertTrue(wait_for(lambda: s.mode == "color" and s.brightness == 55), self.doing(s))
        self.assertNotIn(("/led/mode", {"mode": "off"}), s.calls)

    def test_after_a_crash_it_still_knows(self):
        s, n = self.one(mode="effect", effect=5)
        self.start()
        self.plays(s, n, "Gold Glow")
        self.assertTrue(wait_for(lambda: os.path.exists(os.path.join(self.root, "before.json"))))
        self.stop(saved=False)                                        # it ends without giving anything back
        s.mode = "movie"                                              # what a string falls back to
        self.start()
        self.plays(s, n, "Gold Glow")
        self.stop(saved=True)
        self.assertEqual((s.mode, s.effect), ("effect", 5))

    def test_one_that_is_off_stays_off_and_goes_back_another_time(self):
        s, n = self.one(mode="effect", effect=2)
        self.now = EVENING.replace(hour=21, minute=30)                # the schedule has every tree off
        self.start()
        self.assertTrue(wait_for(lambda: s.mode == "off"))
        self.stop(saved=True)
        self.assertEqual(s.mode, "off")
        self.now = EVENING
        self.start()
        self.plays(s, n, "Gold Glow")
        self.stop(saved=True)
        self.assertEqual((s.mode, s.effect), ("effect", 2))

    def test_what_a_person_chose_in_the_app_is_left(self):
        s, n = self.one()
        self.start()
        self.plays(s, n, "Gold Glow")
        self.assertTrue(wait_for(lambda: self.player.trees[n].link._ours))
        s.person_picks("color")
        self.says(n, "Somebody chose")
        had = len(s.calls)
        self.stop(saved=True)
        self.assertEqual((s.mode, s.calls[had:]), ("color", []))

    def test_one_that_cannot_go_back_shows_its_saved_look(self):
        s, n = self.one(mode="playlist")
        self.start()
        self.plays(s, n, "Gold Glow")
        with mock.patch.object(Client, "restore", return_value=False):
            self.stop(saved=True)
        self.assertEqual(s.mode, "movie")


class ThePagesCalls(Playing):
    def ask(self, path, doc, kind="application/json"):
        req = urllib.request.Request(self.base + path, data=json.dumps(doc).encode(), headers={"Content-Type": kind})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def test_from_finding_a_string_to_a_tree_that_plays(self):
        self.start()
        srv = app.serve_http(self.player, 0)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.base = "http://127.0.0.1:%d" % srv.server_address[1]
        found, typed = self.pretend(130, layout=wound(130)), self.pretend(170, layout=None)
        self.finder.given = [self.steady.host, found.host]
        self.assertTrue(wait_for(lambda: self.player.trees["steady"].link.id))
        code, got = self.ask("/strings/find", {})
        self.assertEqual((code, sorted((s["host"], s["leds"], s["tree"]) for s in got["strings"])),
                         (200, sorted([(self.steady.host, 100, "Steady"), (found.host, 130, None)])))
        code, got = self.ask("/settings/tree-add", {"label": "Found", "host": found.host})
        self.assertEqual((code, got["result"]["leds"], got["result"]["id"]), (200, 130, found.id))
        self.plays(found, "found", "Gold Glow")
        self.assertEqual(len(trees._read_map(trees.layout_path(looks.get_string("found")))), 130)

        self.finder.given = []                                        # finding is off: a typed address does it
        code, got = self.ask("/strings/find", {})
        self.assertEqual((code, got), (200, {"strings": [], "said": find.OFF}))
        code, got = self.ask("/strings/look", {"host": " http://%s/ " % typed.host})
        self.assertEqual((code, got["strings"][0]["leds"], got["strings"][0]["mapped"]), (200, 170, False))
        code, got = self.ask("/settings/tree-add", {"label": "Typed", "host": typed.host})
        self.assertEqual((code, got["result"]["leds"]), (200, 170))
        self.plays(typed, "typed", "Gold Glow")
        self.assertEqual(typed.asked, 0)

        for path, doc, why in (("/settings/tree-add", {"label": "Again", "host": found.host}, 'already the tree "Found"'),
                               ("/settings/tree-add", {"label": "Nobody", "host": "127.0.0.1:1"}, "No answer from the string"),
                               ("/settings/tree-add", {"label": "Words", "host": "not an address"}, "Type the string's address"),
                               ("/strings/look", {"host": 5}, "Type the string's address"), ("/strings/look", {}, "Type the string's")):
            code, got = self.ask(path, doc)
            self.assertEqual(code, 400, got)
            self.assertIn(why, got["error"])
        self.assertEqual(self.ask("/strings/find", {}, "text/plain")[0], 415)
        code, got = self.ask("/strings/look", {"host": "127.0.0.1:1"})
        self.assertIn("No answer", got["strings"][0]["problem"])


class TheProgram(Case):
    def test_it_starts_plays_and_gives_back_as_a_process_of_its_own(self):
        """`serve`, as a user runs it, on two strings; SIGTERM ends it."""
        with tempfile.TemporaryDirectory() as root:
            folder = settings.begin(root)
            made = [self.pretend(60, layout=wound(60)), self.pretend(90)]
            for i, s in enumerate(made):
                s.current = 1
                edits.add_tree(folder, "Tree number %d" % i, host=s.host, leds=100)      # a wrong count: the string knows better
            os.makedirs(os.path.join(folder, "programs"), exist_ok=True)
            with open(os.path.join(folder, "programs", "default.json"), "w", encoding="utf-8") as fh:
                json.dump({"slots": [{"at": "00:00", "all": "Gold Glow"}]}, fh)
            for d in (-1, 0, 1):
                day = datetime.date.today() + datetime.timedelta(days=d)
                shutil.copy(os.path.join(folder, "programs", "default.json"), os.path.join(folder, "programs", "%s.json" % day))
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            p = subprocess.Popen([sys.executable, "-B", "-m", "lamplighter", "serve", "--root", root, "--port", str(port),
                                  "--listen", "127.0.0.1"],
                                 cwd=os.path.dirname(PACKAGE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            try:
                self.assertTrue(wait_for(lambda: all(len(s.frames) > 40 for s in made), 60), [len(s.frames) for s in made])
                p.terminate()
                out = p.communicate(timeout=30)[0].decode()
            finally:
                p.kill()
            self.assertEqual(([s.mode for s in made], [s.current for s in made]), (["movie"] * 2, [1, 1]), out)
            self.assertNotIn("Traceback", out)
            self.assertIn("back to what it did before (movie)", out)


if __name__ == "__main__":
    unittest.main()
