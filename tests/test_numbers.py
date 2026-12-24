"""Look numbers (look_numbers.py, settings/looks.json): every look has a short number, shown in the Light Book
and in Home Assistant, and taken wherever a look name is.
"""
import json, os, re, shutil, unittest
import urllib.error, urllib.request

from lamplighter import app
from lamplighter.engine import library
from lamplighter.engine import look_numbers
from lamplighter.engine import looks
from lamplighter.engine import settings
from lamplighter.pages import book
from lamplighter.pages.site import serve_http
from lamplighter.strings.pretend import PretendString
from tests.test_schedule_check import mostly_red_cedar
from tests.test_settings import GOLDISH, STARTER, Reloads, command, make_root, read, wait_for, write

THROWAWAY = {"name": "Throwaway", "style": "repeat", "settings": {"colors": ["blue"]}}


def numbers(folder):
    return dict((e["name"], e.get("number")) for e in read(os.path.join(folder, "looks.json"))["looks"])


class TheStarterSet(unittest.TestCase):
    def test_every_look_has_its_own_number_and_the_set_checks_clean(self):
        doc = read(os.path.join(STARTER, "looks.json"))
        nums = [e["number"] for e in doc["looks"]]
        self.assertEqual(sorted(nums), list(range(1, len(nums) + 1)))
        self.assertEqual(doc["next_number"], len(nums) + 1)
        self.assertEqual(doc["retired_numbers"], [])
        self.assertEqual(look_numbers.problems(doc), [])
        self.assertEqual(settings.check(STARTER), [])

    def test_the_numbers_follow_the_book(self):
        d = book.doc(STARTER, drafts=[])
        shown = [r["name"] for g in d["saved"]["groups"] for r in g["looks"]]
        self.assertEqual([library.number_of(n) for n in shown], list(range(1, len(library.LOOKS) + 1)))

    def test_numbering_twice_changes_nothing(self):
        root = make_root()
        try:
            folder = os.path.join(root, "settings")
            before = numbers(folder)
            self.assertFalse(library.number_new(folder))
            self.assertEqual(numbers(folder), before)
        finally:
            shutil.rmtree(root)
            library.load(STARTER)


class TheBook(unittest.TestCase):
    def check(self, d):
        rows = [r for g in d["saved"]["groups"] for r in g["looks"]] + d["drafts"]["looks"]
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r["number"], library.number_of(r["name"]), r["name"])
            self.assertIsInstance(r["number"], int, r["name"])
        for day in d["day"]["days"]:
            self.assertTrue(day["slots"], day["date"])
            for s in day["slots"]:
                for e in s["trees"] or ():
                    self.assertEqual(e["number"], library.number_of(e["look"]) if e["look"] else None)

    def test_every_look_shows_its_number_in_the_library_and_the_schedule(self):
        self.check(book.doc(STARTER, drafts=library.drafts_of()[0]))

    def test_a_draft_and_a_tried_look_show_theirs(self):
        root = make_root([GOLDISH])
        try:
            folder = os.path.join(root, "settings")
            doc = read(os.path.join(folder, "looks.json"))
            doc["looks"].append(dict(THROWAWAY, status="tried"))
            write(os.path.join(folder, "looks.json"), doc)
            library.number_new(folder)
            library.load(folder)
            d = book.doc(folder, drafts=library.drafts_of()[0])
            self.check(d)
            self.assertEqual([r["name"] for r in d["drafts"]["looks"]], ["Goldish"])
            self.assertIn("%d Throwaway" % numbers(folder)["Throwaway"], d["saved"]["tried"])
        finally:
            shutil.rmtree(root)
            library.load(STARTER)

    def test_the_page_puts_the_number_first_and_large(self):
        text = ""
        for name in ("book.css", "book-parts.js"):
            with open(os.path.join(os.path.dirname(book.__file__), "static", name)) as fh:
                text += fh.read()
        self.assertIn(".num {", text)
        self.assertIn('el("span", "num", String(x.number))', text)   # library and drafts rows
        self.assertIn('el("span", "num", String(e.number))', text)   # the schedule's cards


class Stable(Reloads):
    """A number never changes and is never reused; a new look gets the next one with no hand step."""

    def setUp(self):
        self.root = make_root([GOLDISH, THROWAWAY])
        self.folder = os.path.join(self.root, "settings")
        library.number_new(self.folder)      # the hand-written fixture drafts get theirs

    def tearDown(self):
        shutil.rmtree(self.root)
        super().tearDown()

    def test_drop_retires_and_a_new_draft_gets_the_next_number(self):
        before = numbers(self.folder)
        nxt = read(os.path.join(self.folder, "looks.json"))["next_number"]
        gone = before["Throwaway"]
        app.drop_draft(self.folder, "Throwaway")
        # a draft written by code, with no number: it gets the next one on the write
        doc = read(os.path.join(self.folder, "looks.json"))
        doc["looks"].append({"name": "Newish", "style": "repeat", "settings": {"colors": ["red"]}, "status": "draft"})
        settings.write(self.folder, settings.LOOKS_FILE, doc)
        after = numbers(self.folder)
        for name, n in before.items():
            if name != "Throwaway":
                self.assertEqual(after[name], n, name)
        self.assertNotIn("Throwaway", after)
        self.assertEqual(after["Newish"], nxt)
        self.assertNotEqual(after["Newish"], gone)
        doc = read(os.path.join(self.folder, "looks.json"))
        self.assertIn({"number": gone, "name": "Throwaway"}, doc["retired_numbers"])
        self.assertEqual(doc["next_number"], nxt + 1)
        self.assertEqual(look_numbers.problems(doc), [])

    def test_keep_keeps_the_drafts_number(self):
        n = numbers(self.folder)["Goldish"]
        app.keep_look(self.folder, "Goldish")
        self.assertEqual(numbers(self.folder)["Goldish"], n)

    def test_a_dropped_number_is_never_given_again_even_after_a_restart_from_the_file(self):
        gone = numbers(self.folder)["Throwaway"]
        app.drop_draft(self.folder, "Throwaway")
        doc = read(os.path.join(self.folder, "looks.json"))
        for i in range(3):
            doc["looks"].append({"name": "New %d" % i, "style": "repeat", "settings": {"colors": ["red"]},
                                 "status": "draft"})
        settings.write(self.folder, settings.LOOKS_FILE, doc)
        self.assertNotIn(gone, [numbers(self.folder)["New %d" % i] for i in range(3)])

    def test_a_draft_written_by_hand_gets_its_number_from_the_player(self):
        fakes = dict((n, PretendString(s.leds)) for n, s in looks.STRINGS.items())
        player = app.Player(self.root, app.StringLink, hosts=dict((n, f.addr) for n, f in fakes.items()))
        player.start()
        try:
            p = os.path.join(self.folder, "looks.json")
            doc = read(p)
            nxt = doc["next_number"]
            doc["looks"].append({"name": "By Hand", "style": "repeat", "settings": {"colors": ["red"]},
                                 "status": "draft"})
            write(p, doc)                       # not settings.write: a hand edit
            self.assertTrue(wait_for(lambda: player.state()["look_numbers"].get("By Hand") == nxt))
            self.assertEqual(numbers(self.folder)["By Hand"], nxt)
            player.act("fir", "pick", str(nxt))
            self.assertEqual(player.state()["trees"]["fir"]["wanted"], "By Hand")
        finally:
            player.stop(saved=False)
            for f in fakes.values():
                f.close()


class ThePlayer(Reloads):
    """A number wherever a look name goes: pick, hold, HTTP look=, a program slot."""

    def setUp(self):
        self.root = make_root([GOLDISH])
        self.folder = os.path.join(self.root, "settings")
        library.number_new(self.folder)
        self.fakes = dict((n, PretendString(s.leds)) for n, s in looks.STRINGS.items())
        self.player = app.Player(self.root, app.StringLink, hosts=dict((n, f.addr) for n, f in self.fakes.items()))
        self.player.start()
        self.srv = serve_http(self.player, 0)
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.player.stop(saved=False)
        for f in self.fakes.values():
            f.close()
        shutil.rmtree(self.root)
        super().tearDown()

    def post(self, path):
        req = urllib.request.Request(self.url + path, data=b"", method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def get_state(self):
        with urllib.request.urlopen(self.url + "/state", timeout=5) as r:
            return json.loads(r.read())

    def test_post_pick_by_number_puts_that_look_on_the_same_as_its_name(self):
        n = library.number_of("Red Sparkles")
        code, st = self.post("/tree/cedar/pick?look=%d" % n)
        self.assertEqual(code, 200, st)
        self.assertEqual(st["wanted"], "Red Sparkles")
        self.assertEqual(st["why"], "picked")
        by_number = (st["wanted"], st["clear"], st["clear_mode"])
        code, st = self.post("/tree/cedar/pick?look=Red%20Sparkles")
        self.assertEqual(code, 200, st)
        self.assertEqual((st["wanted"], st["clear"], st["clear_mode"]), by_number)
        self.assertTrue(wait_for(lambda: self.player.state()["trees"]["cedar"]["look"] == "Red Sparkles"))

    def test_hold_by_number_and_a_draft_by_number(self):
        code, st = self.post("/tree/fir/hold?look=%d" % library.number_of("Gold Glow"))
        self.assertEqual((code, st["wanted"], st["follow"]), (200, "Gold Glow", False))
        code, st = self.post("/tree/spruce/pick?look=%d" % library.number_of("Goldish"))
        self.assertEqual((code, st["wanted"]), (200, "Goldish"))

    def test_an_unknown_number_is_refused_in_words(self):
        code, st = self.post("/tree/cedar/pick?look=9999")
        self.assertEqual(code, 400)
        self.assertIn("9999", st["error"])

    def test_state_carries_every_looks_number_and_keeps_every_field(self):
        st = self.get_state()
        for k in ("summary", "trees", "clear", "slot", "program", "problems", "looks", "drafts", "clock_age",
                  "late_ticks", "fir", "spruce", "cedar", "fir_clear", "spruce_clear", "cedar_clear"):
            self.assertIn(k, st)
        doc = read(os.path.join(self.folder, "looks.json"))
        self.assertEqual(st["look_numbers"], dict((e["name"], e["number"]) for e in doc["looks"]))
        self.assertEqual(st["looks"], [lk.name for lk in looks.approved()])     # the select options: names
        for name in st["looks"]:
            self.assertNotRegex(name, r"^\d")


class Check(Reloads):
    def setUp(self):
        self.root = make_root()
        self.folder = os.path.join(self.root, "settings")
        mostly_red_cedar(self.folder)
        self.p = os.path.join(self.folder, "looks.json")

    def tearDown(self):
        shutil.rmtree(self.root)
        super().tearDown()

    def run_check(self, *day):
        r = command("check", "--root", self.root, *day)
        out = re.sub(r"(?m)^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", "", r.stdout + r.stderr)   # the log's clock
        return r.returncode, out

    def test_a_missing_number_is_a_problem(self):
        doc = read(self.p)
        del doc["looks"][3]["number"]
        write(self.p, doc)
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn('look "%s": no number' % doc["looks"][3]["name"], out)

    def test_a_duplicate_number_is_a_problem(self):
        doc = read(self.p)
        doc["looks"][5]["number"] = doc["looks"][4]["number"]
        write(self.p, doc)
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("number %d: 2 looks have it" % doc["looks"][4]["number"], out)

    def test_a_file_with_no_next_number_is_a_problem(self):
        doc = read(self.p)
        for e in doc["looks"]:
            e.pop("number")
        del doc["next_number"], doc["retired_numbers"]
        write(self.p, doc)
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("not numbered", out)

    def test_a_program_naming_a_look_by_number_checks_the_same_as_by_name(self):
        def program(cedar):
            write(os.path.join(self.folder, "programs", "2037-12-13.json"),    # a dated file wins the day
                  {"slots": [{"at": "00:00", "fir": "Classic 4", "spruce": "Classic 4", "cedar": cedar}],
                   "fallback": {"fir": "Classic 4"}})
            return self.run_check("2037-12-13")
        by_name = program("Red Steady Mix")
        by_number = program(library.number_of("Red Steady Mix"))
        by_text = program(str(library.number_of("Red Steady Mix")))
        self.assertEqual(by_name, by_number)
        self.assertEqual(by_name, by_text)
        self.assertEqual(by_name[0], 0, by_name[1])
        self.assertIn("plays 2037-12-13.json", by_name[1])
        self.assertIn("cedar=Red Steady Mix", by_name[1])
        # and a refusal by number is the same refusal (the Cedar's red theme refuses Classic 4)
        bad_name, bad_number = program("Classic 4"), program(library.number_of("Classic 4"))
        self.assertEqual(bad_name, bad_number)
        self.assertEqual(bad_name[0], 1, bad_name[1])


if __name__ == "__main__":
    unittest.main()
