"""The starter set: what a new user gets."""
import json, os, unittest

from lamplighter.engine import settings

LOOKS = 91


def read(name):
    with open(os.path.join(settings.seed_dir(), name), encoding="utf-8") as fh:
        return json.load(fh)


class Starter(unittest.TestCase):
    def setUp(self):
        self.doc = read("looks.json")

    def test_every_look_is_a_kept_one(self):
        self.assertEqual(len(self.doc["looks"]), LOOKS)
        self.assertEqual(len(set(e["name"] for e in self.doc["looks"])), LOOKS)
        self.assertEqual([(e["name"], e.get("status")) for e in self.doc["looks"] if e.get("status") != "kept"], [])

    def test_it_is_never_written(self):
        with self.assertRaises(ValueError):
            settings.write(settings.STARTER, "colors.json", {"colors": {}})


if __name__ == "__main__":
    unittest.main()
