"""The demo (lamplighter/demo.py), started as a person starts it: `python3 -m lamplighter demo`, in a process of its own."""
import datetime, json, os, signal, socket, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request

from lamplighter import demo

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Demo(unittest.TestCase):
    """One demo for each class. TMPDIR is a folder of the test's, to see what the demo leaves there."""
    PACKAGE = None

    @classmethod
    def setUpClass(cls):
        if cls is Demo:
            raise unittest.SkipTest("only what the demos below share")
        cls.port, cls.tmp, cls.data = free_port(), tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.addClassCleanup(cls.data.cleanup)
        env = dict((k, v) for k, v in os.environ.items() if not k.startswith("LAMPLIGHTER_"))
        env.update(TMPDIR=cls.tmp.name, LAMPLIGHTER_ROOT=cls.data.name, LAMPLIGHTER_FIND="off", PYTHONDONTWRITEBYTECODE="1")
        if cls.PACKAGE:
            env["LAMPLIGHTER_PACKAGE"] = cls.PACKAGE
        cls.log = tempfile.TemporaryFile("w+")
        cls.addClassCleanup(cls.log.close)
        cls.demo = subprocess.Popen([sys.executable, "-m", "lamplighter", "demo", "--port", str(cls.port), "--listen", "127.0.0.1"],
                                    cwd=HERE, env=env, stdout=cls.log, stderr=subprocess.STDOUT)
        cls.addClassCleanup(cls.stop)
        cls.until(lambda: all(t["look"] and t["connected"] for t in cls.now()["trees"]) and cls.now()["home_assistant"]["state"] == "ok")

    @classmethod
    def stop(cls):
        if cls.demo.poll() is None:
            cls.demo.send_signal(signal.SIGTERM)
            cls.demo.wait(20)

    @classmethod
    def ask(cls, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        r = urllib.request.Request("http://127.0.0.1:%d/%s" % (cls.port, path), data, {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=30) as got:
                return got.status, json.loads(got.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    @classmethod
    def now(cls):
        return cls.ask("now")[1]

    @classmethod
    def until(cls, so, seconds=40):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                if so():
                    return
            except OSError:
                pass
            time.sleep(0.2)
        cls.log.seek(0)
        raise AssertionError("it never came to that; the log:\n" + cls.log.read())

    def tree(self, name):
        return next(t for t in self.now()["trees"] if t["name"] == name)


class FromACheckout(Demo):
    """In the order of the numbers: the last one ends the demo."""

    def test_1_three_trees_play_in_the_evening(self):
        d = self.now()
        self.assertEqual([t["label"] for t in d["trees"]], ["Fir", "Spruce", "Cedar"])
        self.assertEqual(len({t["height_ft"] for t in d["trees"]}), 3)
        self.assertEqual(d["clock"]["minute"] // 60, 18)
        self.assertEqual((d["setup"], d["problems"], [t["problem"] for t in d["trees"]]), (False, [], [None] * 3))
        self.assertEqual(d["demo"], {"here": True, "command": "python3 -m lamplighter serve"})
        self.assertTrue(self.ask("book.json")[1]["day"]["days"][0]["slots"])

    def test_2_a_look_is_picked_held_and_sent_back(self):
        self.assertEqual(self.ask("tree/fir/hold", {"look": "Ember"})[0], 200)
        self.until(lambda: self.tree("fir")["look"] == "Ember" and self.tree("fir")["state"] == "held")
        self.assertEqual(self.ask("tree/fir/program", {})[0], 200)
        self.until(lambda: self.tree("fir")["state"] == "schedule")

    def test_3_the_trees_own_lights_are_multicolor_a_plug_and_none(self):
        got = dict((c["entity"], c) for c in self.ask("homeassistant/lights")[1]["lights"])
        self.assertIn("steady-multi", got["light.fir_lights"]["match"])
        self.assertEqual(got["switch.spruce_plug"]["modes"], [])
        self.assertIn("light.garland", got)                         # for the fourth tree
        self.assertEqual(self.tree("cedar")["own"], "")

    def test_4_a_fourth_tree_is_found_and_added(self):
        found = [s for s in self.ask("strings/find", {})[1]["strings"] if not s["tree"]]
        self.assertEqual(len(found), 1)
        code, got = self.ask("settings/tree-add", {"label": "Pine", "host": found[0]["host"], "height_ft": 5})
        self.assertEqual(code, 200, got)
        self.until(lambda: len(self.now()["trees"]) == 4 and self.now()["trees"][3]["connected"])

    def test_5_it_asks_for_no_other_string_and_no_other_home_assistant(self):
        for host in ("192.0.2.10", "example.com"):
            code, got = self.ask("strings/look", {"host": host})
            self.assertEqual(code, 400)
            self.assertIn("pretend strings", got["error"])
        self.assertEqual(self.ask("homeassistant/connect", {"address": "192.0.2.10", "token": "x" * 40})[0], 400)
        self.assertEqual(self.ask("homeassistant/forget", {})[0], 400)
        self.assertEqual(self.now()["home_assistant"]["state"], "ok")

    def test_6_the_button_starts_the_real_one_and_nothing_is_left(self):
        self.assertEqual(self.ask("demo/leave", {})[0], 200)
        self.until(lambda: self.now()["demo"] is None and self.now()["setup"])
        self.assertIsNone(self.demo.poll())                         # the same process, on the same port
        self.assertEqual([n for n in os.listdir(self.tmp.name) if n.startswith("pretend-home-")], [])
        self.assertIn("settings", os.listdir(self.data.name))
        self.assertEqual(self.ask("demo/leave", {})[0], 400)


class InAContainer(Demo):
    PACKAGE = "docker"

    def test_1_the_page_shows_the_command_that_leaves(self):
        demo = self.now()["demo"]
        self.assertFalse(demo["here"])
        self.assertEqual(self.ask("demo/leave", {})[0], 400)
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        stop, run = demo["command"].split("; ")
        self.assertIn(run + "\n", readme)                           # the same command as there
        self.assertIn("--name " + stop.split()[-1] + " ", readme)   # and the name the demo is started with

    def test_2_it_stops_when_told_and_leaves_nothing(self):
        self.stop()
        self.assertEqual((self.demo.returncode, os.listdir(self.tmp.name), os.listdir(self.data.name)), (0, [], []))


class TheEvening(unittest.TestCase):
    def test_the_hour_has_just_begun_whatever_time_it_is_here(self):
        """Else a schedule that goes on to its next look would end a pick that a test, or a visitor, has just made."""
        for hour in (0, 3, 18, 23):
            self.addCleanup(demo.at_hour(hour))
            now = datetime.datetime.now()
            self.assertEqual((now.hour, now.minute), (hour, 0))


class StaysHere(unittest.TestCase):
    def test_no_other_computer_can_be_called(self):
        """In a process of its own: what stay_here() does cannot be undone."""
        code = r"""
import socket, urllib.request
from lamplighter import demo
demo.stay_here()
def tcp(where): socket.socket().connect(where)
def udp(where): socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", where)
for what in (lambda: tcp(("192.0.2.1", 80)), lambda: udp(("192.0.2.1", 5555)), lambda: udp(("255.255.255.255", 5555)),
             lambda: socket.gethostbyname("example.com"), lambda: socket.create_connection(("example.com", 80)),
             lambda: socket.socket().connect_ex(("192.0.2.1", 80)), lambda: urllib.request.urlopen("http://192.0.2.1/", timeout=2)):
    try:
        what()
    except OSError as e:
        assert "reaches nothing outside" in str(e), e
    else:
        raise SystemExit("one got out")
s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(); tcp(s.getsockname())
print("stayed")
"""
        r = subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=30)
        self.assertEqual((r.returncode, r.stdout.decode().strip()), (0, "stayed"))


if __name__ == "__main__":
    unittest.main()
