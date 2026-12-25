"""The user's changes over the starter set (engine/layer.py, settings.py, edits.py): an update keeps them, the starter
set's files are never written, everything can go back to the original, and a damaged file never stops the lights."""
import datetime, hashlib, json, os, shutil, subprocess, sys, tempfile, time, unittest
import urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from lamplighter import app
from lamplighter.engine import edits, layer, library, looks, settings, trees
from lamplighter.engine.programs import Programs
from lamplighter.strings.pretend import PretendString

STARTER = settings.STARTER
PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAY = datetime.date(2037, 12, 11)
MINE = {"style": "repeat", "settings": {"colors": ["red", "candle"]}, "clear_lights": "either", "tags": ["solid-pair"]}


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as fh:
        return json.load(fh)


def dump(doc, *path):
    with open(os.path.join(*path), "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def digests(folder):
    out = {}
    for where, _, names in os.walk(folder):
        for n in names:
            with open(os.path.join(where, n), "rb") as fh:
                out[os.path.relpath(os.path.join(where, n), folder)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def look(folder, name):
    return next((e for e in settings.read_file(folder, "looks.json")["looks"] if e["name"] == name), None)


def next_starter(folder):
    """Make the starter set at `folder` the next version: a look added, three changed, three removed, a new Christmas."""
    doc = read(folder, "looks.json")
    by = dict((e["name"], e) for e in doc["looks"])
    by["Ember"]["note"] = by["Red Gold"]["note"] = by["Hot Mix"]["note"] = "the next version's"
    gone = ("Red Blue", "Gold Toggle", "Dim Gold Pop")
    doc["looks"] = [e for e in doc["looks"] if e["name"] not in gone]
    new = dict(MINE, name="Brand New", number=92, status="kept", settings={"colors": ["red", "gold"]})
    doc["looks"].append(new)
    doc.update(next_number=93, retired_numbers=[{"number": by[n]["number"], "name": n} for n in gone])
    dump(doc, folder, "looks.json")
    doc = read(folder, "seasons.json")
    doc["seasons"]["christmas"]["to"] = "01-10"
    doc["seasons"]["fall"]["from"] = "09-20"
    dump(doc, folder, "seasons.json")
    doc = read(folder, "colors.json")
    del doc["colors"]["dim gold"]
    dump(doc, folder, "colors.json")


class Layered(unittest.TestCase):
    """A data folder over a starter set of its own, which a test may bring to its next version."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(library.load, STARTER)
        self.starter = os.path.join(self.tmp, "starter")
        shutil.copytree(STARTER, self.starter)
        p = mock.patch.object(settings, "STARTER", self.starter)
        p.start()
        self.addCleanup(p.stop)
        self.root = os.path.join(self.tmp, "data")
        self.folder = settings.begin(self.root)
        library.load(self.folder)

    def update(self):
        next_starter(self.starter)
        settings.begin(self.root)
        library.load(self.folder)


class AnUpdate(Layered):
    def test_the_users_changes_survive_and_the_new_look_appears(self):
        ember = dict(look(self.folder, "Ember"), note="mine now")
        edits.save(self.folder, "look", "Ember", ember)
        edits.save(self.folder, "look", "Porch Light", dict(MINE))
        edits.hide(self.folder, "look", "Hot Mix")
        edits.save(self.folder, "season", "christmas", {"from": "12-01", "to": "12-31", "said": "Mine."})
        mine = look(self.folder, "Porch Light")
        self.update()
        self.assertEqual(look(self.folder, "Ember"), ember)
        self.assertEqual(look(self.folder, "Porch Light"), mine)
        self.assertIsNone(look(self.folder, "Hot Mix"))
        self.assertEqual(settings.read_file(self.folder, "seasons.json")["seasons"]["christmas"]["to"], "12-31")
        # and what the user did not touch is the new version's
        self.assertIsNotNone(look(self.folder, "Brand New"))
        self.assertIsNone(look(self.folder, "Gold Toggle"))
        self.assertEqual(look(self.folder, "Red Gold")["note"], "the next version's")
        self.assertEqual(settings.read_file(self.folder, "seasons.json")["seasons"]["fall"]["from"], "09-20")
        self.assertEqual(settings.check(self.folder), [])
        self.assertIn("Brand New", [lk.name for lk in looks.approved()])

    def test_a_look_both_changed_is_the_users_and_the_original_can_be_seen(self):
        edits.save(self.folder, "look", "Ember", dict(look(self.folder, "Ember"), note="mine now"))
        self.assertEqual([(c["state"], c["original_changed"]) for c in edits.listing(self.folder)], [("changed", False)])
        self.update()
        got, = edits.listing(self.folder)
        self.assertEqual((got["mine"]["note"], got["original"]["note"], got["original_changed"]),
                         ("mine now", "the next version's", True))
        edits.save(self.folder, "color", "red", [250, 0, 0])          # another change leaves it as it is
        self.assertEqual(look(self.folder, "Ember")["note"], "mine now")
        edits.back(self.folder, "look", "Ember")
        self.assertEqual(look(self.folder, "Ember")["note"], "the next version's")

    def test_a_change_an_update_catches_up_with_is_still_the_users(self):
        value = dict(look(self.folder, "Ember"), note="the next version's")
        edits.save(self.folder, "look", "Ember", value)
        self.update()                                   # the starter's is now the same
        edits.save(self.folder, "look", "Porch Light", dict(MINE))
        self.assertEqual([c["name"] for c in edits.listing(self.folder)], ["Ember", "Porch Light"])
        edits.back(self.folder, "look", "Ember")
        self.assertEqual([c["name"] for c in edits.listing(self.folder)], ["Porch Light"])

    def test_a_hidden_look_stays_hidden_when_it_leaves_and_comes_back(self):
        edits.hide(self.folder, "look", "Gold Toggle")
        self.update()
        edits.save(self.folder, "look", "Porch Light", dict(MINE))
        shutil.rmtree(self.starter)
        shutil.copytree(STARTER, self.starter)
        settings.begin(self.root)
        self.assertIsNone(look(self.folder, "Gold Toggle"))

    def test_a_new_look_never_takes_the_number_or_the_name_of_the_users(self):
        edits.save(self.folder, "look", "Porch Light", dict(MINE))
        edits.save(self.folder, "look", "Brand New", dict(MINE, note="mine"))
        self.assertEqual([look(self.folder, n)["number"] for n in ("Porch Light", "Brand New")], [1000, 1001])
        self.update()
        self.assertEqual(look(self.folder, "Brand New")["note"], "mine")
        self.assertEqual(edits.original(self.folder, "look", "Brand New")["number"], 92)
        self.assertEqual(settings.check(self.folder), [])
        edits.back(self.folder, "look", "Brand New")
        self.assertEqual(look(self.folder, "Brand New")["number"], 92)
        edits.save(self.folder, "look", "One More", dict(MINE))
        self.assertEqual(look(self.folder, "One More")["number"], 1002)           # 1001 is never used again

    def test_what_the_users_things_still_name_stays(self):
        edits.save(self.folder, "look", "Porch Light", dict(MINE, settings={"colors": ["red", "dim gold"]}))
        edits.save(self.folder, "day", "ending", dict(settings.read_file(self.folder, "days.json")["ending"], look="Gold Toggle",
                                                      clear="steady-warm-white"))
        self.update()
        self.assertIn("Porch Light", [lk.name for lk in looks.approved()])
        self.assertIsNotNone(look(self.folder, "Gold Toggle"))
        self.assertIsNone(look(self.folder, "Red Blue"))
        self.assertEqual(settings.check(self.folder), [])

    def test_the_installed_program_replaced_by_the_next(self):
        """The same with the real thing: the package's own folder replaced, each version run as a user runs it."""
        site, root = os.path.join(self.tmp, "site"), os.path.join(self.tmp, "home")
        shutil.copytree(os.path.join(PROJECT, "lamplighter"), os.path.join(site, "lamplighter"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        env = dict((k, v) for k, v in os.environ.items() if not k.startswith("LAMPLIGHTER_"))
        env.update(PYTHONPATH=site, PYTHONDONTWRITEBYTECODE="1", LAMPLIGHTER_FIND="off")

        def run(code):
            r = subprocess.run([sys.executable, "-c", "import sys\nfrom lamplighter.engine import edits, settings\n"
                                "folder = settings.begin(sys.argv[1])\n" + code, root], cwd=self.tmp, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout
        run("edits.hide(folder, 'look', 'Hot Mix')\nedits.save(folder, 'look', 'Porch Light', %r)" % MINE)
        next_starter(os.path.join(site, "lamplighter", "starter"))
        names = run("print([e['name'] for e in settings.read_file(folder, 'looks.json')['looks']])")
        for name, there in (("Hot Mix", False), ("Porch Light", True), ("Brand New", True), ("Gold Toggle", False)):
            self.assertEqual(repr(name) in names, there, name)


class TheStarterSetIsNeverWritten(Layered):
    def every_edit(self):
        f = self.folder
        edits.save(f, "look", "Ember", dict(look(f, "Ember"), note="x"))
        edits.save(f, "look", "Porch Light", dict(MINE, status="draft"))
        app.keep_look(f, "Porch Light")
        edits.hide(f, "look", "Hot Mix")
        edits.save(f, "color", "gold", [250, 60, 4])
        edits.save(f, "color", "plum", [120, 0, 90])
        edits.save(f, "palette", "porch", ["plum", "gold"])
        edits.save(f, "tag", "porchy", {"said": "Mine."})
        edits.save(f, "rule", "pair-3", dict(settings.read_file(f, "rules.json")["rules"][2], said="Mine."))
        edits.save(f, "season", "christmas", {"from": "12-01", "to": "12-31"})
        edits.save(f, "transition", "seconds", 6)
        edits.save(f, "day", "on", {"at": "08:00"})
        edits.save(f, "day", "time_zone", "Europe/Paris")
        edits.save(f, "book", "title", "Our Book")
        edits.set_example(f, True)
        edits.add_tree(f, "Sapin", host="192.0.2.60", leds=250)
        edits.add_tree(f, "Second", host="192.0.2.61", leds=100)
        edits.rename_tree(f, "Second", "Balcony tree")
        edits.change_tree(f, "Sapin", height_ft=7)
        edits.remove_tree(f, "Balcony tree")
        os.makedirs(os.path.join(f, "programs"), exist_ok=True)
        dump({"slots": [{"at": "09:00", "all": "Ember"}]}, f, "programs", "2037-12-13.json")

    def test_after_every_kind_of_edit_and_back(self):
        before = digests(self.starter)
        self.every_edit()
        kinds = set(c["kind"] for c in edits.listing(self.folder))
        self.assertEqual(kinds, set(edits.KINDS) - {"families"})
        library.load(self.folder)
        self.assertEqual(settings.check(self.folder), [])
        Programs(self.root).for_day(DAY)
        self.assertEqual(digests(self.starter), before)

        # one item: every one of them, by itself
        for c in edits.listing(self.folder):
            if c["state"] == "added":
                continue
            others = [(x["kind"], x["name"]) for x in edits.listing(self.folder) if (x["kind"], x["name"]) != (c["kind"], c["name"])]
            edits.back(self.folder, c["kind"], c["name"])
            self.assertEqual([(x["kind"], x["name"]) for x in edits.listing(self.folder)], others, c["name"])
            self.assertEqual(edits.original(self.folder, c["kind"], c["name"]), c["original"])
        self.assertEqual(sorted(x["name"] for x in edits.listing(self.folder)), ["Porch Light", "plum", "porch", "porchy"])
        self.assertEqual(digests(self.starter), before)

    def test_everything_goes_back_and_the_trees_stay(self):
        before = digests(self.starter)
        self.every_edit()
        self.assertGreater(edits.back_all(self.folder), 10)
        self.assertEqual(edits.listing(self.folder), [])
        for name in settings.LAYERED:
            if name not in ("trees.json", "looks.json"):
                self.assertEqual(settings.read_file(self.folder, name), read(self.starter, name), name)
        self.assertEqual(settings.read_file(self.folder, "looks.json")["looks"], read(self.starter, "looks.json")["looks"])
        self.assertEqual([t["label"] for t in edits.trees_of(self.folder)["trees"]], ["Sapin"])
        self.assertEqual(os.listdir(os.path.join(self.folder, "programs")), [])
        self.assertEqual(digests(self.starter), before)
        history = os.listdir(os.path.join(self.folder, "history"))
        self.assertTrue(any(n.startswith("looks.") for n in history) and any(n.startswith("programs-") for n in history))

    def test_only_what_changed_is_stored(self):
        edits.save(self.folder, "color", "plum", [120, 0, 90])
        self.assertEqual(read(self.folder, "colors.json"), {"changes": {"colors": {"plum": {"value": [120, 0, 90], "was": None}}}})

    def test_a_change_that_would_break_something_is_refused_and_nothing_is_written(self):
        edits.save(self.folder, "look", "Porch Light", dict(MINE))
        before = digests(self.folder)
        for what in (lambda: edits.save(self.folder, "look", "Bad", dict(MINE, style="nope")),
                     lambda: edits.save(self.folder, "color", "red", [300, 0, 0]),
                     lambda: edits.save(self.folder, "day", "time_zone", "Mars/Base"),
                     lambda: edits.save(self.folder, "day", "nope", 1),
                     lambda: edits.hide(self.folder, "color", "candle"),            # looks are drawn in it
                     lambda: edits.hide(self.folder, "look", "No Such Look"),
                     lambda: edits.back(self.folder, "look", "Porch Light"),        # the starter set has none
                     lambda: edits.save(self.folder, "season", "christmas", {"from": "13-40", "to": "12-31"})):
            with self.assertRaises(ValueError):
                what()
        self.assertEqual(digests(self.folder), before)

    def test_the_evening_goes_on_when_its_ending_is_hidden(self):
        edits.hide(self.folder, "look", "Classic Strings")
        library.load(self.folder)
        prog, name, problems = Programs(self.root).for_day(DAY)
        self.assertEqual(name, "days.json 2037-12-11")
        self.assertTrue(any("the last look plays until the trees go off" in p for p in problems), problems)
        self.assertEqual([s.look for s in prog["slots"][-1][1].values()], [None] * 3)


class TheTimeZone(Layered):
    def test_the_computers_own_until_the_user_says(self):
        self.assertIsNone(settings.read_file(self.folder, "days.json")["time_zone"])
        self.assertLess(abs(settings.now(self.folder) - datetime.datetime.now()), datetime.timedelta(seconds=5))
        edits.save(self.folder, "day", "time_zone", "Asia/Tokyo")
        want = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(hours=9)
        self.assertLess(abs(settings.now(self.folder) - want), datetime.timedelta(seconds=5))
        player = app.Player(self.root, app.StringLink)
        self.addCleanup(player.sock.close)
        self.assertLess(abs(player.now() - want), datetime.timedelta(seconds=5))

    def test_the_one_found_at_setup_is_nobodys_change(self):
        """Where the computer has none, as in most containers, the first page tells it from the device it is open on."""
        def ahead():
            utc = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
            return round((settings.now(self.folder) - utc).total_seconds() / 3600)

        def marked():
            return [(c["kind"], c["name"], c["state"]) for c in edits.listing(self.folder)]
        self.assertFalse(edits.call(self.folder, "zone-found", {"zone": "Asia/Tokyo"}))         # this computer has its own
        with mock.patch.object(settings, "_computer_has_zone", return_value=False):
            self.assertEqual((settings.zone_known(self.folder), marked()), (False, []))
            for bad in ("Mars/Base", "", None, 5):
                with self.assertRaises(ValueError):
                    edits.call(self.folder, "zone-found", {"zone": bad})
            self.assertTrue(edits.call(self.folder, "zone-found", {"zone": "Asia/Tokyo"}))
            self.assertEqual((settings.zone_known(self.folder), settings.found_zone(self.folder), ahead(), marked()),
                             (True, "Asia/Tokyo", 9, []))
            self.assertEqual(settings.damaged(self.folder), [])
            self.assertFalse(edits.call(self.folder, "zone-found", {"zone": "Asia/Dubai"}))     # known: it stays
            for put_back in (lambda: edits.back(self.folder, "day", "time_zone"),
                             lambda: edits.save(self.folder, "day", "time_zone", None), lambda: edits.back_all(self.folder)):
                edits.save(self.folder, "day", "time_zone", "Asia/Dubai")
                self.assertEqual((ahead(), marked()), (4, [("day", "time_zone", "changed")]))
                put_back()
                self.assertEqual((ahead(), marked()), (9, []))
            with open(os.path.join(self.folder, settings.ZONE_FILE), "w") as fh:
                fh.write("{")
            self.assertFalse(settings.zone_known(self.folder))                                  # damaged: asked for again
        self.assertIsNone(settings.found_zone(self.folder))                 # the computer's own goes before it


class ADamagedFile(Layered):
    def test_the_last_good_version_of_each_file_is_used_and_it_is_said(self):
        edits.save(self.folder, "look", "Porch Light", dict(MINE))
        edits.save(self.folder, "color", "plum", [120, 0, 90])
        edits.save(self.folder, "day", "on", {"at": "08:00"})
        edits.save(self.folder, "season", "christmas", {"from": "12-01", "to": "12-31"})
        edits.add_tree(self.folder, "Sapin", host="192.0.2.60", leds=250)
        good = dict((n, settings.read_file(self.folder, n)) for n in settings.LAYERED)
        for name in ("looks.json", "colors.json", "days.json", "seasons.json", "trees.json"):
            with open(os.path.join(self.folder, name), "rb") as fh:
                whole = fh.read()
            for bad in (b"", whole[:len(whole) // 2], b"[]", b"\xff\xfe\x00", b'{"changes": {"looks": 3}}',
                        b'{"changes": {"settings": {"on": {"value": {"at": 7}}}}, "trees": []}'):
                with self.subTest(file=name, bad=bad[:20]):
                    with open(os.path.join(self.folder, name), "wb") as fh:
                        fh.write(bad)
                    self.assertEqual(settings.read_file(self.folder, name), good[name])
                    said = settings.damaged(self.folder)
                    self.assertEqual(len(said), 1, said)
                    self.assertIn("Your changes in %s cannot be read, so their last good version is used" % name, said[0])
            with open(os.path.join(self.folder, name), "wb") as fh:
                fh.write(whole)
            self.assertEqual(settings.damaged(self.folder), [])

    def test_with_no_good_version_the_starter_set_is_used(self):
        dump({"changes": {"colors": {"red": {"value": "very"}}}}, self.folder, "colors.json")
        self.assertEqual(settings.read_file(self.folder, "colors.json"), read(self.starter, "colors.json"))
        self.assertIn("so the starter set is used until they are put right", settings.damaged(self.folder)[0])
        self.assertTrue(any("colors.json" in p for p in settings.check(self.folder)))
        edits.save(self.folder, "color", "plum", [120, 0, 90])           # the next change mends the file
        self.assertEqual(settings.damaged(self.folder), [])

    def test_a_file_left_half_written_by_a_crash_changes_nothing(self):
        edits.save(self.folder, "color", "plum", [120, 0, 90])
        with open(os.path.join(self.folder, "colors.json.new"), "w") as fh:
            fh.write('{"changes": {"col')
        self.assertIn("plum", settings.read_file(self.folder, "colors.json")["colors"])
        self.assertEqual(settings.damaged(self.folder), [])


def wait_for(pred, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


class Playing(unittest.TestCase):
    """A running player on pretend strings, its data folder edited and damaged under it."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.folder = settings.begin(self.root)
        self.fakes = dict((n, PretendString(s.leds)) for n, s in looks.STRINGS.items())
        self.player = None

    def tearDown(self):
        if self.player is not None:
            self.player.stop(saved=False)
        for f in self.fakes.values():
            f.close()
        shutil.rmtree(self.root, ignore_errors=True)
        library.load(STARTER)

    def start(self):
        self.player = app.Player(self.root, hosts=dict((n, f.addr) for n, f in self.fakes.items()),
                                 now=lambda: datetime.datetime(2037, 12, 11, 18, 0))
        self.player.start()
        return self.player

    def playing(self, *names):
        st = self.player.state()["trees"]
        return all(n in st and st[n]["streaming"] and st[n]["mode"] == "rt" and st[n]["look"] for n in names)

    def sent(self, n):
        return self.player.state()["trees"][n]["frames_sent"]

    def test_a_damaged_file_leaves_the_trees_playing(self):
        edits.save(self.folder, "color", "plum", [120, 0, 90])
        dump({"fir": {"level": 40, "slot": None}}, self.root, "brightness.json")
        self.start()
        self.assertTrue(wait_for(lambda: self.playing("fir", "spruce", "cedar")), self.player.state())
        was = self.player.state()["trees"]["fir"]["look"]
        for name in ("looks.json", "colors.json", "days.json", "trees.json", "rules.json", "seasons.json", "transitions.json"):
            with open(os.path.join(self.folder, name), "w") as fh:
                fh.write('{"changes": {"looks": {"Emb')
        self.assertTrue(wait_for(lambda: len([p for p in self.player.state()["problems"] if "cannot be read" in p]) == 7),
                        self.player.state()["problems"])
        n = self.sent("fir")
        self.assertTrue(wait_for(lambda: self.sent("fir") > n + 20))
        self.assertTrue(self.playing("fir", "spruce", "cedar"))
        self.assertEqual(self.player.state()["trees"]["fir"]["look"], was)
        self.player.act("fir", "pick", "Ember")
        self.assertTrue(wait_for(lambda: self.player.state()["trees"]["fir"]["look"] == "Ember"))

    def test_it_starts_on_damaged_files(self):
        for name in ("looks.json", "days.json", "trees.json"):
            with open(os.path.join(self.folder, name), "w") as fh:
                fh.write("{")
        for name in ("holds.json", "offs.json", "staples.json", "brightness.json"):
            with open(os.path.join(self.root, name), "w") as fh:
                fh.write('{"fir": ')
        self.start()
        self.assertTrue(wait_for(lambda: self.playing("fir", "spruce", "cedar")), self.player.state())
        said = self.player.state()["problems"]
        self.assertEqual(len([p for p in said if p.startswith("Your changes in ")]), 3, said)
        self.assertEqual(len([p for p in said if p.startswith("The saved ")]), 4, said)

    def test_the_pages_calls_over_http(self):
        self.start()
        srv = app.serve_http(self.player, 0)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = "http://127.0.0.1:%d" % srv.server_address[1]

        def ask(path, doc=None, kind="application/json"):
            req = urllib.request.Request(base + path, data=None if doc is None else json.dumps(doc).encode(),
                                         headers={"Content-Type": kind})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.status, json.load(r)
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, json.load(e)
        self.assertEqual(ask("/settings/save", {"kind": "look", "name": "Porch Light", "value": MINE})[0], 200)
        self.assertEqual(ask("/settings/hide", {"kind": "look", "name": "Ember"})[0], 200)
        code, got = ask("/settings/example", {"on": True})
        self.assertEqual((code, got["example"]["on"], got["problems"]), (200, True, []))
        self.assertEqual([(c["name"], c["state"]) for c in got["changes"]],
                         [("Porch Light", "added"), ("Ember", "hidden"), ("on", "changed")])
        self.assertTrue(wait_for(lambda: "Porch Light" in self.player.state()["looks"]))
        self.assertNotIn("Ember", self.player.state()["looks"])
        self.assertEqual(len(ask("/settings/back", {"kind": "look", "name": "Ember"})[1]["changes"]), 2)
        self.assertEqual(ask("/settings/back-all", {})[1]["changes"], [])
        self.assertEqual(ask("/settings.json")[1]["trees"]["example"], True)
        code, got = ask("/settings/back", {"kind": "look", "name": "Porch Light"})
        self.assertEqual((code, got["error"]), (400, 'the starter set has no look called "Porch Light"'))
        self.assertEqual(ask("/settings/nope", {})[0], 400)
        with ThreadPoolExecutor(4) as pool:              # changes sent together: none is lost
            codes = list(pool.map(lambda i: ask("/settings/save", {"kind": "color", "name": "c%d" % i, "value": [i, 0, 9]})[0], range(16)))
        self.assertEqual((codes, len(ask("/settings.json")[1]["changes"])), ([200] * 16, 16))
        self.assertEqual(ask("/settings/back-all", {}, "text/plain")[0], 415)      # a form on another site can send no more


class TheLayer(unittest.TestCase):
    def test_a_document_split_and_merged_again_is_the_same(self):
        for name in settings.LAYERED:
            if name in layer.WHOLE:
                continue
            base = settings.starter(name)
            self.assertEqual(layer.split(name, base, {}, layer.merge(name, base, {})).get("changes"), {}, name)

    def test_the_map_of_a_tree_may_be_the_users_own(self):
        with tempfile.TemporaryDirectory() as root:
            folder = settings.begin(root)
            os.makedirs(os.path.join(folder, "shapes"))
            dump({"coordinates": [{"x": 0, "y": i / 99, "z": 0} for i in range(100)]}, folder, "shapes", "mine.json")
            edits.add_tree(folder, "Sapin", host="192.0.2.60", leds=100, layout="mine.json")
            try:
                library.load(folder)
                self.assertEqual(trees.load_layout(looks.get_string("Sapin"))[99]["y"], 1)
            finally:
                library.load(STARTER)


if __name__ == "__main__":
    unittest.main()
