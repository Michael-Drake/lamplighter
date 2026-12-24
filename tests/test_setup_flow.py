"""From an empty data folder to playing trees: the calls the setup page makes, in its order, over HTTP to the real server.

The strings are pretend ones on 127.0.0.1."""
import json, struct, time, unittest, urllib.error, urllib.parse, urllib.request

from lamplighter.demo import PretendHome
from lamplighter.strings import find
from lamplighter.strings.pretend import PretendString
from tests.home import at_hour

PATIENCE = 90          # s: the most a first day may take to make on a busy computer


class Setup(unittest.TestCase):
    def home(self, spare):
        self.addCleanup(at_hour())
        home = PretendHome(trees=[], spare=spare, wait=False)
        self.addCleanup(home.close)
        self.url = home.url
        return home

    def get(self, path):
        with urllib.request.urlopen(self.url + path, timeout=30) as r:
            return r.read()

    def now(self):
        return json.loads(self.get("now"))

    def post(self, path, **body):
        """(status, document)"""
        ask = urllib.request.Request(self.url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(ask, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def until(self, what, get):
        end = time.monotonic() + PATIENCE
        while time.monotonic() < end:
            got = get()
            if got:
                return got
            time.sleep(0.2)
        self.fail("%s did not happen in %d s: %s" % (what, PATIENCE, self.now()))

    def lit(self, names):
        """{tree: its bulbs} once `live` brings frames with light in them for every one of `names`."""
        raw = self.get("live?trees=" + urllib.parse.quote(",".join(names)))
        size = struct.unpack(">I", raw[:4])[0]
        head, at, out = json.loads(raw[4:4 + size]), 4 + size, {}
        for t in head["trees"]:
            each = 3 * t["leds"]
            if any(raw[at:at + each * len(t["ticks"])]):
                out[t["name"]] = t["leds"]
            at += each * len(t["ticks"])
        self.assertEqual(at, len(raw))
        return out if set(out) == set(names) else None

    def playing(self, count):
        """The rows of `now` when `count` trees play a look. One that the schedule has off at this hour is turned on."""
        def ready():
            rows = self.now()["trees"]
            for t in rows:
                if t["state"] == "off":
                    self.post("tree/%s/on" % t["name"])
            return rows if len(rows) == count and all(t["on"] and t["look"] for t in rows) else None
        return self.until("playing", ready)

    def test_two_strings_from_nothing_to_frames(self):
        home = self.home([100, 60])
        d = self.now()
        self.assertEqual((d["setup"], d["trees"], d["finding"]), (True, [], True))
        self.assertIn(b"static/setup.js", self.get("setup"))

        code, found = self.post("strings/find")
        self.assertEqual((code, found["said"]), (200, None))
        rows = sorted(found["strings"], key=lambda s: -s["leds"])
        self.assertEqual([(s["leds"], s["host"], s["tree"], s["problem"]) for s in rows],
                         [(100, home.spare[0].host, None, None), (60, home.spare[1].host, None, None)])

        self.assertEqual(self.post("settings/tree-add", label="Window tree", host=rows[0]["host"], height_ft=6)[0], 200)
        # one that fails says why, and stops neither the other nor another try
        code, no = self.post("settings/tree-add", label="Window tree", host=rows[1]["host"])
        self.assertEqual((code, bool(no["error"])), (400, True))
        self.assertEqual(self.post("settings/tree-add", label="Porch tree", host=rows[1]["host"], height_ft=3)[0], 200)

        trees = self.playing(2)
        self.assertEqual([(t["label"], t["leds"], t["scale"]) for t in trees], [("Window tree", 100, 1), ("Porch tree", 60, 0.5)])
        self.assertFalse(self.now()["setup"])
        names = [t["name"] for t in trees]
        self.assertEqual(self.until("light", lambda: self.lit(names)), dict(zip(names, (100, 60))))

        # the page is "Add a tree" now: both strings are trees already, and adding one again changes nothing
        signed_in = [s.token for s in home.spare]
        self.assertEqual(sorted(s["tree"] for s in self.post("strings/find")[1]["strings"]), ["Porch tree", "Window tree"])
        code, no = self.post("settings/tree-add", label="Another", host=rows[0]["host"])
        self.assertEqual(code, 400)
        self.assertIn("Window tree", no["error"])
        self.assertEqual([s.token for s in home.spare], signed_in)      # and nobody signed in over the trees that play
        self.assertEqual(len(self.now()["trees"]), 2)

    def test_a_typed_address_with_finding_off(self):
        self.home([])
        string = PretendString(80, keep=10)
        self.addCleanup(string.close)
        self.assertFalse(self.now()["finding"])
        self.assertEqual(self.post("strings/find"), (200, {"strings": [], "said": find.OFF}))
        code, no = self.post("strings/look", host="198.51.100")
        self.assertEqual(code, 400)
        self.assertIn("four numbers", no["error"])
        found = self.post("strings/look", host=" http://%s/ " % string.host)[1]["strings"]
        self.assertEqual([(s["host"], s["leds"], s["problem"]) for s in found], [(string.host, 80, None)])
        self.assertEqual(self.post("settings/tree-add", label="Tree 1", host=found[0]["host"])[0], 200)
        name = self.playing(1)[0]["name"]
        self.assertEqual(self.until("light", lambda: self.lit([name])), {name: 80})


if __name__ == "__main__":
    unittest.main()
