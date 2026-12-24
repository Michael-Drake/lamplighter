"""The live page (tools/page.py): made once from the starter set, then looked at as files. The streams are cut short here."""
import json, os, re, shutil, sys, tempfile, unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import page  # noqa: E402


class LivePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="live-page-")
        cls.addClassCleanup(shutil.rmtree, cls.root, True)
        cls.out = os.path.join(cls.root, "page")
        page.make(cls.out, seconds=3)
        with open(os.path.join(cls.out, "data", "book.json"), encoding="utf-8") as fh:
            cls.book = json.load(fh)

    def test_it_has_every_look_of_the_starter_set_and_no_other(self):
        self.assertEqual(page.wrong(self.out), [])
        self.assertEqual(sorted(lk["name"] for g in self.book["saved"]["groups"] for lk in g["looks"]), sorted(page.starter_looks()))

    def test_a_look_added_to_the_starter_set_is_missed(self):
        with mock.patch.object(page, "starter_looks", return_value=page.starter_looks() + ["Brand New"]):
            self.assertEqual(page.wrong(self.out), ["the starter set's look Brand New is not on the page"])

    def test_a_picture_that_is_gone_or_dark_and_a_foreign_address_are_found(self):
        copy = os.path.join(self.root, "copy")
        shutil.copytree(self.out, copy)
        self.addCleanup(shutil.rmtree, copy)
        os.unlink(os.path.join(copy, "data", self.book["pictures"]["fir|Ember"]))
        with open(os.path.join(copy, "data", self.book["pictures"]["fir|Classic 4"]), "wb") as fh:
            fh.write(page.packed([bytes(1200)] * 2))
        with open(os.path.join(copy, "static", "live.css"), "a", encoding="utf-8") as fh:
            fh.write("\nbody { background: url(https://cdn.example/x.png) }\n")
        bad = " | ".join(page.wrong(copy))
        for words in ("Ember has no picture", "Classic 4 on fir is dark", "https://cdn.example/x.png"):
            self.assertIn(words, bad)

    def test_the_pictures_are_the_frames_the_program_draws(self):
        from lamplighter.engine import library, settings
        from lamplighter.pages import viewer
        library.load(settings.STARTER)
        for look in ("Classic 4", "Ember"):
            with open(os.path.join(self.out, "data", self.book["pictures"]["fir|" + look]), "rb") as fh:
                self.assertEqual(page.unpacked(fh.read(), 1200), viewer.Library().frames(look, 0, "fir")[1], look)

    def test_the_sample_day_has_three_trees_of_three_heights(self):
        day = self.book["day"]
        self.assertEqual(len({t["scale"] for t in self.book["trees"]}), 3)
        self.assertGreater(len(day["slots"]), 5)
        for s in day["slots"][:-1]:
            self.assertEqual([e["tree"] for e in s["trees"]], ["fir", "spruce", "cedar"])
        self.assertIsNone(day["slots"][-1]["trees"])
        self.assertIn(self.book["stage"], [s["minute"] for s in day["slots"]])

    def test_there_is_nothing_that_needs_a_server(self):
        """No button at all, no link into the program's other pages, and nothing of its own scripts that plays or asks `now`."""
        with open(os.path.join(self.out, "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertNotRegex(html, r"<(button|form|select|textarea)\b")
        self.assertEqual(re.findall(r"<input[^>]*id=\"(\w+)\"", html), ["find"])
        ids = set(re.findall(r"\sid=\"([^\"]+)\"", html))
        for address in re.findall(r"<a [^>]*href=\"([^\"]*)\"", html):
            self.assertTrue(address == "https://github.com/Michael-Drake/lamplighter" or address[:1] == "#" and address[1:] in ids, address)
        for name in ("live.js", "book-parts.js"):
            with open(os.path.join(self.out, "static", name), encoding="utf-8") as fh:
                self.assertNotRegex(fh.read(), r'"button"|\bwatch\(|\bpost\(|\bact\(|onclick', name)
        self.assertRegex(html, r"default-src 'none'")

    def test_a_loop_of_a_stream_has_no_jump(self):
        frames = [bytes([k]) * 3 for k in range(0, 120)]
        got = page.faded(frames, 100, 20)
        self.assertEqual(len(got), 100)
        ring = [f[0] for f in got] + [got[0][0]]
        self.assertLess(max(abs(b - a) for a, b in zip(ring, ring[1:])), 8)

    def test_the_preview_picture_is_the_size_its_page_says(self):
        with open(os.path.join(self.out, "preview.png"), "rb") as fh:
            head = fh.read(24)
        self.assertEqual((int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")), (1200, 630))

    def test_it_does_not_write_over_a_folder_of_something_else(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "mine.txt"), "w").close()
            with self.assertRaises(SystemExit):
                page.make(d)
            self.assertEqual(os.listdir(d), ["mine.txt"])


if __name__ == "__main__":
    unittest.main()
