"""The Light Book (pages/book.py, book.html, book.json): every kept look and every look of every program is
in it, the day comes from the program the player plays, and the pictures ask the viewer for real frames."""
import datetime, gzip, itertools, json, os, shutil, subprocess, tempfile, unittest, urllib.request

# The book makes tomorrow, which measures every look on a themed tree: one cache for every temporary folder
# here (it is keyed by what was measured, so sharing is exact).
os.environ.setdefault("LAMPLIGHTER_MEASURE_CACHE", os.path.join(tempfile.gettempdir(), "lamplighter-test-measure.json"))
from lamplighter.engine import library, look_numbers, looks, settings  # noqa: E402
from lamplighter.engine.program import clear_for  # noqa: E402
from lamplighter.engine.programs import Programs  # noqa: E402
from lamplighter.pages import book, viewer  # noqa: E402
from tests import test_viewer  # noqa: E402

viewer.log = lambda line: None
STARTER = settings.seed_dir()
PAGES = os.path.dirname(book.__file__)
TREES = list(looks.STRINGS)


def one(look, clear):
    return {"look": look, "clear": clear}


# A program with every kind of slot: all trees alike, each its own, built-in lights in a mode, and all off.
A_DAY = {"slots": [
    {"at": "08:00", "all": one("Gold Glow", "off")},
    {"at": "09:00", "all": one("Classic 4", "steady-multi")},
    {"at": "11:00", "fir": "Red Green Fill", "spruce": "Red Green Swap", "cedar": "Red Green Snap"},
    {"at": "14:30", "fir": one("Snowdrift", "off"), "spruce": one("Red Blue Fill", "steady-warm-white"),
     "cedar": one("Ice Blue", "twinkle-warm-white")},
    {"at": "18:00", "all": "Classic Strings"},
    {"at": "23:00", "all": "off"}]}


def every(look):
    return [("Fir", look), ("Spruce", look), ("Cedar", look)]


SHOWN = [
    ("8:00 am", every("Gold Glow")),
    ("9:00 am", every("Classic 4")),
    ("11:00 am", [("Fir", "Red Green Fill"), ("Spruce", "Red Green Swap"), ("Cedar", "Red Green Snap")]),
    ("2:30 pm", [("Fir", "Snowdrift"), ("Spruce", "Red Blue Fill"), ("Cedar", "Ice Blue")]),
    ("6:00 pm", every("Classic Strings")),
    ("11:00 pm", None),
]


def read(path):
    with open(path) as fh:
        return json.load(fh)


def write(path, doc):
    with open(path, "w") as fh:
        json.dump(doc, fh)


def add_looks(folder, *entries):
    path = os.path.join(folder, "looks.json")
    doc = read(path)
    doc["looks"] += [dict({"style": "repeat", "settings": {"colors": [[255, 0, 0], [0, 0, 255]]}, "clear_lights": "on",
                           "note": ""}, **e) for e in entries]
    look_numbers.fill(doc)
    write(path, doc)


def table():
    return read(os.path.join(STARTER, "book.json"))["own_words"]


def book_doc(folder=STARTER, day=datetime.date(2037, 12, 10), **kw):
    library.load(folder)
    drafts = library.drafts_of()[0]
    return book.doc(folder, drafts=drafts, day=day, **kw)


class TheDay(unittest.TestCase):
    def test_a_program_gives_its_slots(self):
        got = [(s["time"], None if s["trees"] is None else [(e["who"], e["look"]) for e in s["trees"]])
               for s in book.day_slots(A_DAY, TREES, table())]
        self.assertEqual(got, SHOWN)

    def test_the_trees_own_lights_in_plain_words(self):
        s = dict((x["time"], x) for x in book.day_slots(A_DAY, TREES, table()))
        own = lambda at: [e["own"] for e in s[at]["trees"]]   # noqa: E731
        self.assertEqual(own("8:00 am"), ["off"] * 3)
        self.assertEqual(own("9:00 am"), ["on", "steady multicolor", "steady multicolor"])   # the Fir's have no modes
        self.assertEqual(own("2:30 pm"), ["off", "steady warm white", "twinkling warm white"])
        self.assertIsNone(s["11:00 pm"]["trees"])
        modes = looks.CLEAR_MODES + ("on", "off", "")
        self.assertEqual([m for m in modes if m not in table()], [])       # "": a tree left as it was
        self.assertEqual(len(set(table()[m] for m in modes)), len(modes))  # no two modes read the same

    def test_an_all_slot_is_three_entries_one_per_tree(self):
        for s in book.day_slots(A_DAY, TREES, table()):
            if s["trees"] is not None:
                self.assertEqual([(e["who"], e["tree"]) for e in s["trees"]],
                                 [("Fir", "fir"), ("Spruce", "spruce"), ("Cedar", "cedar")], s["time"])

    def test_a_tree_a_slot_leaves_out_keeps_what_it_had(self):
        doc = {"slots": [{"at": "06:00", "all": "Classic 4"}, {"at": "08:00", "cedar": "Red Gold", "spruce": "off"},
                         {"at": "09:00", "brightness": 40}, {"at": "10:00", "cedar": "off", "fir": "off"}]}
        got = [(s["minute"], s["trees"] and [(e["tree"], e["look"]) for e in s["trees"]])
               for s in book.day_slots(doc, TREES, table())]
        self.assertEqual(got, [(360, [(t, "Classic 4") for t in TREES]),
                               (480, [("fir", "Classic 4"), ("spruce", None), ("cedar", "Red Gold")]), (600, None)])

    def test_every_slot_says_what_the_player_resolves_wherever_the_settings_are(self):
        """The book reads a settings folder of any name, the player <root>/settings: the same pairing rules
        decide the trees' built-in lights in both."""
        d = tempfile.mkdtemp()
        try:
            copy, root = os.path.join(d, "elsewhere", "copy"), os.path.join(d, "player")
            for to in (copy, os.path.join(root, "settings")):
                shutil.copytree(STARTER, to)
                doc = read(os.path.join(to, "days.json"))         # multicolor first, so the rules have to decide
                doc["own_lights"]["cedar"] = ["steady-multi", "steady-warm-white", "off"]
                write(os.path.join(to, "days.json"), doc)
            library.load(STARTER)
            progs, said = Programs(root), set()
            for n in range(7):
                day = datetime.date(2037, 12, 15) + datetime.timedelta(days=n)
                prog, name, _ = progs.for_day(day)
                _, shown, slots, problems = book.live_program(copy, day, TREES, table())
                self.assertEqual((shown, problems, len(slots)), (name, [], len(prog["slots"])))
                state = {}
                for (minute, picks), s in zip(prog["slots"], slots):
                    state.update(picks)
                    self.assertEqual(s["minute"], minute)
                    for e in s["trees"] or ():
                        st = state[e["tree"]]
                        clear, mode = clear_for(e["tree"], st.clear)
                        self.assertEqual((e["look"], e["own"]), (st.look, table()[mode or clear]), (day, s["time"], e["tree"]))
                        said.add((e["tree"], e["own"]))
            self.assertEqual(set(w for t, w in said if t == "fir"), {"on", "off"})
            self.assertIn(("cedar", "steady warm white"), said)
            self.assertIn(("cedar", "steady multicolor"), said)
        finally:
            shutil.rmtree(d)
            library.load(STARTER)

    def test_the_caption_line_and_the_starters_words(self):
        slot = book_doc(day=datetime.date(2037, 12, 15))["day"]["slots"][0]
        self.assertTrue(all(e["own"].startswith("built-in lights ") for e in slot["trees"]), slot)
        self.assertNotIn("own", slot)                              # no separate line for the slot
        self.assertEqual(book.own_words({}), table())              # a folder that names none: the starter's
        self.assertEqual(book.own_words({"own_words": {"on": "lit"}})["on"], "lit")

    def test_the_program_the_player_plays_is_the_one_shown(self):
        d = tempfile.mkdtemp()
        try:
            folder = os.path.join(d, "s")
            shutil.copytree(STARTER, folder)
            progs = os.path.join(folder, "programs")
            days = read(os.path.join(folder, "days.json"))
            write(os.path.join(folder, "days.json"), dict(days, **{"from": "2037-12-11"}))
            write(os.path.join(progs, "from-2037-11-27.json"), A_DAY)
            write(os.path.join(progs, "2037-12-10.json"), dict(A_DAY, slots=A_DAY["slots"][:2]))
            _, name, slots, problems = book.live_program(folder, datetime.date(2037, 12, 10), TREES, table())
            self.assertEqual((name, len(slots), problems), ("2037-12-10.json", 2, []))
            _, name, _, _ = book.live_program(folder, datetime.date(2037, 12, 11), TREES, table())
            self.assertEqual(name, "days.json 2037-12-11")         # the made day, from days.json's "from"
            # a bad file falls to the next one down, and says why
            with open(os.path.join(progs, "2037-12-10.json"), "w") as fh:
                fh.write("{ not json")
            _, name, _, problems = book.live_program(folder, datetime.date(2037, 12, 10), TREES, table())
            self.assertEqual(name, "from-2037-11-27.json")
            self.assertTrue(problems and problems[0].startswith("2037-12-10.json:"), problems)
        finally:
            shutil.rmtree(d)

    def test_clock(self):
        for at, want in (("00:15", "12:15 am"), ("08:00", "8:00 am"), ("12:00", "12:00 pm"), ("23:00", "11:00 pm")):
            self.assertEqual(book.clock(at), want)


class Heights(unittest.TestCase):
    """trees.json height_ft draws each tree at its height beside the tallest."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.folder = os.path.join(self.tmp, "s")
        shutil.copytree(STARTER, self.folder)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def edit(self, change):
        doc = read(os.path.join(self.folder, "trees.json"))
        for t in doc["trees"]:
            change(t)
        with open(os.path.join(self.folder, "trees.json"), "w") as fh:
            json.dump(doc, fh)

    def rows(self):
        return [(t["name"], t["height_ft"], t["scale"]) for t in book.tree_rows(self.folder, TREES)]

    def test_the_book_carries_each_trees_height(self):
        want = [("fir", 8, 1.0), ("spruce", 7, 0.875), ("cedar", 5, 0.625)]
        self.assertEqual([(t["name"], t["height_ft"], t["scale"]) for t in book_doc()["trees"]], want)
        self.edit(lambda t: t.update(height_ft=7.5) if t["name"] == "fir" else None)
        self.assertEqual(self.rows()[0], ("fir", 7.5, 1.0))

    def test_a_missing_height_draws_the_trees_equal(self):
        self.edit(lambda t: t["name"] == "cedar" and t.pop("height_ft"))
        self.assertEqual(self.rows(), [(t, None, 1) for t in TREES])

    def test_a_bad_height_is_named(self):
        for bad in ("12", 0, 41, True, -3):
            doc = read(os.path.join(STARTER, "trees.json"))
            doc["trees"][1]["height_ft"] = bad
            with self.assertRaisesRegex(ValueError, "tree spruce: height_ft"):
                looks.trees.parse_trees(doc)


class EveryLookIsInTheBook(unittest.TestCase):
    """No kept look and no program look is missing from the book."""

    def tearDown(self):
        library.load(STARTER)

    def test_every_kept_look_and_every_program_look_is_in_the_book(self):
        d = book_doc()
        shown = book.every_name(d)
        kept = [lk.name for lk in looks.approved()]
        self.assertEqual([n for n in kept if n not in shown], [])
        for f in sorted(os.listdir(os.path.join(STARTER, "programs"))):
            for s in book.day_slots(read(os.path.join(STARTER, "programs", f)), TREES, table()):
                missing = [e["look"] for e in s["trees"] or () if e["look"] and e["look"] not in shown]
                self.assertEqual(missing, [], "%s %s" % (f, s["time"]))

    def test_the_check_catches_a_look_left_out(self):
        d = book_doc()
        d["saved"]["groups"] = [g for g in d["saved"]["groups"] if "Classic 4" not in [r["name"] for r in g["looks"]]]
        self.assertNotIn("Classic 4", book.every_name(d))

    def test_new_looks_tried_looks_and_drafts_each_have_their_place(self):
        tmp = tempfile.mkdtemp()
        try:
            folder = os.path.join(tmp, "s")
            shutil.copytree(STARTER, folder)
            add_looks(folder, {"name": "Brand New", "status": "kept"}, {"name": "Not Kept", "status": "tried"},
                      {"name": "On Trial", "status": "draft"})
            d = book_doc(folder)
            last = d["saved"]["groups"][-1]                         # a kept look in no group still shows
            self.assertEqual(last["name"], "New looks")
            self.assertEqual((last["looks"][-1]["name"], last["looks"][-1]["pill"]), ("Brand New", "Built-in lights on"))
            self.assertEqual(d["saved"]["tried"], "Tried and not kept: %d Not Kept." % library.number_of("Not Kept"))
            self.assertEqual([(r["name"], r["status"]) for r in d["drafts"]["looks"]], [("On Trial", "draft")])
            self.assertIn("On Trial", book.every_name(viewer.Library(settings_dir=folder).book()))
        finally:
            shutil.rmtree(tmp)

    def test_the_sections(self):
        words = read(os.path.join(STARTER, "book.json"))
        d = book_doc()
        self.assertEqual([g["name"] for g in d["saved"]["groups"]][:4], [g["name"] for g in words["saved"]["groups"]][:4])
        self.assertEqual(d["styles"]["sub"], "16 styles so far. Each takes colors plus a few settings.")
        self.assertTrue(all(r["look"] for r in d["styles"]["rows"]), "every style row plays a look")
        self.assertEqual([w["name"] for w in d["combine"]["ways"]], ["Layer", "Accent"])
        self.assertEqual(d["saved"]["tried"], "")
        self.assertEqual(d["day"]["heading"], "A day on the trees")
        slots = d["day"]["slots"]
        self.assertTrue(d["day"]["about"].startswith("%s to %s. " % (slots[0]["time"], slots[-1]["time"])), d["day"]["about"])
        self.assertEqual([x["date"] for x in d["day"]["days"]], ["2037-12-10", "2037-12-11"])   # today and tomorrow
        self.assertEqual([x["file"] for x in d["day"]["days"]], ["days.json 2037-12-10", "days.json 2037-12-11"])

    def test_a_folder_without_book_json_gets_the_starters(self):
        tmp = tempfile.mkdtemp()
        try:
            folder = os.path.join(tmp, "s")
            shutil.copytree(STARTER, folder)
            os.remove(os.path.join(folder, "book.json"))
            self.assertEqual(book_doc(folder)["title"], "Light Book")
        finally:
            shutil.rmtree(tmp)

    def test_trees_of_any_name_and_number(self):
        tmp, were = tempfile.mkdtemp(), list(looks.STRINGS.items())
        try:
            folder = os.path.join(tmp, "s")
            shutil.copytree(STARTER, folder)
            doc = read(os.path.join(folder, "trees.json"))
            plain = dict((k, v) for k, v in doc["trees"][0].items() if k != "theme")
            for names in (["balsam"], ["balsam", "pine", "larch", "yew", "juniper"]):
                write(os.path.join(folder, "trees.json"), {"trees": [dict(plain, name=n) for n in names]})
                write(os.path.join(folder, "days.json"), dict(read(os.path.join(STARTER, "days.json")), **{"from": "2030-01-01"}))
                write(os.path.join(folder, "programs", "default.json"),
                      {"slots": [{"at": "08:00", "all": "Classic 4"}, {"at": "22:00", "all": "off"}]})
                d = viewer.Library(settings_dir=folder).book()
                self.assertEqual([t["name"] for t in d["trees"]], names)
                self.assertEqual([e["who"] for e in d["day"]["slots"][0]["trees"]], [n.title() for n in names])
        finally:
            looks.STRINGS.clear()
            looks.STRINGS.update(were)
            shutil.rmtree(tmp)


class NoHandKeptCopy(unittest.TestCase):
    """The book page holds no copy of any look: it asks for everything it shows."""

    def test_no_copies(self):
        for path in ("book.html", "static/book.js", "static/lights.js"):
            with open(os.path.join(PAGES, path), encoding="utf-8") as fh:
                text = fh.read()
            for lk in looks.LOOKS:
                if " " in lk.name:                     # "Ember" and "Glow" are words too
                    self.assertNotIn(lk.name, text, path)

    def test_a_picture_whose_request_failed_is_asked_for_again(self):
        """A dropped request (Lamplighter restarting, a computer asleep) is made again, a stream keeps going after
        a failed chunk, and one that ends begins again."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        with open(os.path.join(PAGES, "static", "lights.js"), encoding="utf-8") as fh:
            text = fh.read()
        part = text[text.index("var MAX_BYTES"):text.index("// the look's colors, measured from its frames")]
        js = part + """
        var T = 0, asked = [], down = true, reduce = false; function swatchesOf() {}
        Object.defineProperty(globalThis, "performance", { value: { now: function () { return T; } } });
        globalThis.fetch = function (u) { asked.push([T, u.split("look=")[1]]);
          if (down) return Promise.reject(new TypeError("Load failed"));
          var stream = u.indexOf("Stream") > 0, start = +(u.split("start=")[1] || 0), h = { "X-Look-FPS": "20", "X-Look-Bulbs": "1",
            "X-Look-Stream": stream ? "1" : "0", "X-Look-Ended": start >= 200 ? "1" : "0" };
          return Promise.resolve({ ok: true, headers: { get: function (k) { return h[k]; } },
            arrayBuffer: function () { return Promise.resolve(new Uint8Array(3 * 200).buffer); } }); };
        async function run(look, until) { var got = null;
          for (; T < until; T += 50) {
            var c = clipFor("fir", look, ""); want(c, T, true); got = frameOf(c, T); pump(); await new Promise(setImmediate); }
          return !!got; }
        (async function () {
          var out = [await run("Loop", 5000)]; down = false;
          out.push(await run("Loop", 9000)); out.push(asked.length);
          asked = []; await run("Stream", 12000); down = true; await run("Stream", 19500); down = false;
          out.push(await run("Stream", 60000));
          out.push(asked.filter(function (x) { return x[1] === "Stream"; }).length > 1);
          console.log(JSON.stringify(out)); })();"""
        r = subprocess.run([node, "-e", js], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        # down for 5 s: asked at 0 and 2 s; then at 6 s it comes. The stream plays past its end, from the start
        self.assertEqual(json.loads(r.stdout or b"null"), [False, True, 3, True, True], r.stderr.decode())


class Served(unittest.TestCase):
    """book and book.json as the site serves them, and the frames their pictures play."""

    def setUp(self):
        self.srv = test_viewer.Server(STARTER)
        self.get = self.srv.get

    def tearDown(self):
        self.srv.close()

    def test_the_book_page_and_its_contents(self):
        self.assertIn("<title>", self.get("/book").read().decode())
        d = json.loads(self.get("/book.json").read())
        self.assertTrue(d["day"]["slots"])
        for s in d["day"]["slots"]:
            for e in s["trees"] or ():
                self.assertRegex(e["v"], r"^[0-9a-f]{8}$")
        self.assertEqual((d["no_trees"], d["words"]["on_schedule"]), (False, "on schedule"))
        self.assertEqual({r["mine"] for g in d["saved"]["groups"] for r in g["looks"]}, {"starter"})

    def test_with_no_trees_the_looks_are_drawn_on_an_example_and_the_day_is_empty(self):
        d = viewer.Library(settings_dir=STARTER).book(no_trees=True)
        self.assertEqual((d["no_trees"], len(d["trees"]), d["day"]["slots"], len(d["day"]["days"])), (True, 1, [], 1))
        self.assertTrue(d["saved"]["groups"])

    def test_every_picture_of_the_book_has_frames(self):
        d = json.loads(self.get("/book.json").read())
        rows = [(d["trees"][0]["name"], r["look"]) for r in d["styles"]["rows"]]
        rows += [(e["tree"], e["look"]) for s in d["day"]["slots"] for e in s["trees"] or () if e["look"]]
        rows += [(d["trees"][0]["name"], r["name"]) for r in d["drafts"]["looks"]][:3]
        for tree, look in sorted(set(rows)):
            with self.subTest(tree=tree, look=look):
                r = self.get("/frames?tree=%s&look=%s" % (tree, urllib.request.quote(look)))
                self.assertGreater(len(r.read()), 0)

    def test_a_look_that_begins_empty_opens_part_filled(self):
        """Snowdrift begins as a bare dark tree and fills for many minutes, so its picture at minute 0 would look
        like no picture. The book opens it part way in, on the very frames it plays then."""
        d = json.loads(self.get("/book.json").read())
        rows = dict((r["name"], r["start"]) for g in d["saved"]["groups"] for r in g["looks"])
        self.assertEqual({n: s for n, s in rows.items() if s}, {"Snowdrift": 20 * 60 * looks.FPS})
        snow, st = looks.find("Snowdrift"), looks.STRINGS["fir"]
        plain = b"".join(itertools.islice(snow.build(st), 1200, 1600))
        self.assertEqual(b"".join(itertools.islice(snow.build(st, skip=1200), 400)), plain)
        got = [self.get("/frames?tree=fir&look=Snowdrift&start=%d" % n).read() for n in (1200, 1400)]
        self.assertEqual(b"".join(got), plain)                     # and the next chunk goes on from there
        lit = lambda f: sum(max(f[i:i + 3]) >= 60 for i in range(0, 1200, 3))   # noqa: E731
        late = self.get("/frames?tree=fir&look=Snowdrift&start=%d" % rows["Snowdrift"]).read()
        self.assertLess(lit(self.get("/frames?tree=fir&look=Snowdrift").read()), 3)
        self.assertGreater(lit(late), 40)
        for bad in ("9", -1, 26, True, None):
            self.assertEqual(book.opens_at(snow, {"open_minutes": bad}), 24000)

    def test_frames_gzip_when_asked(self):
        plain = self.get("/frames?look=Gold%20Glow").read()
        r = self.get("/frames?look=Gold%20Glow", {"Accept-Encoding": "gzip"})
        self.assertEqual(r.headers["Content-Encoding"], "gzip")
        self.assertEqual(gzip.decompress(r.read()), plain)
        r = self.get("/frames?look=Green%20Red", {"Accept-Encoding": "gzip"})      # a streamed chunk too
        self.assertEqual(r.headers["X-Look-Stream"], "1")
        self.assertEqual(len(gzip.decompress(r.read())), viewer.STREAM_CHUNK * 1200)


if __name__ == "__main__":
    unittest.main()
