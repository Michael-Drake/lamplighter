"""The lights a tree came with have one name for a person, "built-in lights", in everything that is read: the pages, the
messages, the README and the docs, the starter set's words and the names in Home Assistant. "Clear" is the color of a bulb.
The names inside saved settings (clear_lights, own_lights_default) stay as they were, so what was saved before still loads."""
import json, os, re, shutil, sys, tempfile, unittest

from lamplighter.engine import edits, layer, settings
from lamplighter.homeassistant import controls
from lamplighter.pages import book

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
from files import files  # noqa: E402

TEXT = (".py", ".js", ".html", ".css", ".json", ".md", ".yml", ".yaml")
# Names in code have no blank in them: clear_lights, own-lights.js. A line may end in the middle of a name.
OTHER = re.compile(r"\b(own|clear|integrated|pre-?lit|tree(['’]s)?|trees['’])\s+lights?\b(?!\.js)|\b(own|clear)-lights?\s"
                   r"|\blights?\s+of\s+(its|their|your)\s+own\b|\bown\s+built-in\b|\bbuilt\s+in\s+lights?\b", re.I)


def others(text):
    """The other names in it, as they stand there."""
    text = re.sub(r"\n[ \t]*(?:#|//|\*)?[ \t]*|\"\n?\s+\"", " ", text)
    return [m.group() for m in OTHER.finditer(text)]


class OneName(unittest.TestCase):
    def test_the_test_finds_the_others(self):
        for text in ("Clear lights on", "the tree's own lights", "The tree’s own built-in lights", "its own\n    # lights",
                     "with lights of its own", "the clear\n  lights", "an own-lights mode",
                     'have of "\n    "their own lights'):
            self.assertTrue(others(text), text)
        for text in ("built-in lights", "Built-in lights: off for this look.", "clear_lights", 'from "./own-lights.js"',
                     "steady warm white"):
            self.assertFalse(others(text), text)

    def test_everything_a_person_reads(self):
        read = [p for p in files(HERE) if p.endswith(TEXT) and not p.startswith("tests/")]
        for must in ("README.md", "docs/pairing-rules.md", "addon/DOCS.md", "lamplighter/starter/book.json",
                     "lamplighter/pages/static/setup.js", "lamplighter/homeassistant/lights.py", "tools/page/index.html"):
            self.assertIn(must, read)
        found = {}
        for p in read:
            with open(os.path.join(HERE, p), encoding="utf-8") as fh:
                got = others(fh.read())
            if got:
                found[p] = got
        self.assertEqual(found, {})

    def test_the_words_as_they_are_put_together(self):
        words = settings.starter(settings.BOOK_FILE)
        for clear in list(words["clear_words"]):
            self.assertTrue(book._clear_pill(clear, words["clear_words"]).startswith("Built-in lights "))
        self.assertEqual(words["own_words"]["line"], "built-in lights {words}")
        made, shown = controls.controls([("fir", "Fir", True, "Ember", 80, "Ember", {})], ["Ember"])
        names = [c.fields["name"] for c in made.values()] + [a["friendly_name"] for _, a in shown.values()]
        self.assertEqual(len(names), 5)
        self.assertEqual([n for n in names if others(n)], [])


class SavedBefore(unittest.TestCase):
    """A data folder as version 1.0.0 wrote it, with its words for these lights, before the pages had one name."""
    ENDING = {"look": "Classic Strings", "clear": "off", "from": "20:45", "to": "21:15",
              "said": "The last look of the evening, on every tree, with the trees' own lights off; choose any."}
    LOOK = {"number": 1000, "name": "Porch Test", "style": "repeat", "settings": {"colors": ["red", "green"]}, "status": "kept",
            "clear_lights": "steady-warm-white", "note": "over the tree's own lights"}
    WORDS = {"line": "own lights {words}", "off": "dark"}

    def test_it_loads_unchanged(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        folder = settings.begin(root)
        starter = settings.starter(settings.DAYS_FILE)
        prefer = dict(starter["own_lights_default"], modes=["steady-multi"])
        was = dict(starter["own_lights_default"], said="What a tree's own lights may do.")
        tree = {"name": "fir", "label": "Fir", "host": "192.0.2.10", "leds": 400, "clear_entity": "light.garland",
                "clear_modes": {"steady-multi": "Program B"}}
        saved = {settings.DAYS_FILE: {"changes": {layer.TOP: {
                     "own_lights_default": {"value": prefer, "was": was},
                     "ending": {"value": self.ENDING, "was": self.ENDING}, "time_zone": {"value": "Europe/Paris", "was": None}}}},
                 settings.LOOKS_FILE: {"changes": {"looks": {"Porch Test": {"value": self.LOOK, "was": None}}},
                                       "next_number": 1001, "retired_numbers": []},
                 settings.BOOK_FILE: {"changes": {layer.TOP: {"own_words": {"value": self.WORDS, "was": self.WORDS}}}},
                 settings.TREES_FILE: {"trees": [tree]}}
        for name, doc in saved.items():
            with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
        settings.begin(root)                                         # the next start, with this version
        self.assertEqual(settings.damaged(folder), [])
        self.assertEqual(settings.check(folder), [])
        for name, doc in saved.items():
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                self.assertEqual(json.load(fh), doc, name)           # not a letter of it is written again
        days = settings.read_file(folder, settings.DAYS_FILE)
        self.assertEqual((days["own_lights_default"], days["ending"], days["time_zone"]), (prefer, self.ENDING, "Europe/Paris"))
        self.assertIn(self.LOOK, settings.read_file(folder, settings.LOOKS_FILE)["looks"])
        self.assertEqual(book.own_words(settings.read_file(folder, settings.BOOK_FILE))["line"], self.WORDS["line"])
        self.assertEqual(settings.read_file(folder, settings.TREES_FILE)["trees"], [tree])
        self.assertEqual(sorted(c["name"] for c in edits.listing(folder)),
                         ["Porch Test", "ending", "own_lights_default", "own_words", "time_zone"])


if __name__ == "__main__":
    unittest.main()
