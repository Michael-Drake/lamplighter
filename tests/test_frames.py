"""Every kept look draws exactly the frames it always has.

A look is kept because somebody liked what they saw on a tree, so a kept look never changes its pixels: not
when its style gains a setting, and not when the code that draws it is tidied. frames.json holds what each
look draws on each of the pretend trees, as "<frames> <the first 24 hex digits of the sha256 of the frames>".
A look that streams has no end, so its first looks.STREAM_DIGEST_FRAMES frames stand for it. Some looks are
laid out afresh each night; here it is always the night of look_tools.NIGHT.

When a test here fails after a change, the change altered what a kept look draws. Undo that part of it: give
a style a new setting whose default draws the old frames, or add a new look. Do not edit the digest.

A new look in lamplighter/starter/looks.json needs a line of its own. When it looks right on a tree, add it:

    python3 -m tests.test_frames --add "Name Of The Look"

That writes the look's digests to frames.json, and refuses a look that has them already.
"""
import argparse
import concurrent.futures
import json
import os
import sys
import tempfile
import unittest

from lamplighter.engine import looks
from tests.look_tools import TREES, digest, frames_of, on_night

FRAMES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frames.json")


def read(path=FRAMES):
    with open(path) as fh:
        return json.load(fh)


def draw(name, tree):
    """What frames.json says of a look on a tree."""
    with on_night():
        frames = frames_of(looks.find(name), looks.get_string(tree))
    return "%d %s" % (len(frames), digest(frames))


def streams(name):
    """Whether what the look builds is a stream, whatever the library says of it."""
    with on_night():
        return looks.is_stream(looks.find(name).build(looks.get_string(TREES[0])))


def add(name, path=FRAMES):
    """Write the digests of a look that has none. ValueError when it has them, KeyError when there is no such look."""
    name = looks.find(name).name
    known = read(path)
    if name in known:
        raise ValueError("%s has its frames in %s already, and a kept look never changes them" % (name, os.path.basename(path)))
    known[name] = {t: draw(name, t) for t in TREES}
    with open(path, "w") as fh:
        json.dump(known, fh, indent=1, sort_keys=True)
        fh.write("\n")
    return name


class Frames(unittest.TestCase):
    maxDiff = None

    def test_every_look_has_its_frames_written_down(self):
        known = read()
        self.assertEqual(sorted(known), sorted(lk.name for lk in looks.LOOKS),
                         'a new look is added with: python3 -m tests.test_frames --add "Its Name"')
        for name, on in known.items():
            self.assertEqual(sorted(on), sorted(TREES), name)

    def test_every_look_draws_the_same_frames_on_every_tree(self):
        known = read()
        with concurrent.futures.ProcessPoolExecutor() as pool:
            drawn = {(name, t): pool.submit(draw, name, t) for name in known for t in TREES}
            streamed = {name: pool.submit(streams, name) for name in known}
            for (name, t), got in drawn.items():
                with self.subTest(look=name, tree=t):
                    self.assertEqual(got.result(), known[name][t], "%s draws other frames than it did" % name)
            for name, got in streamed.items():
                with self.subTest(look=name):
                    self.assertEqual(got.result(), name in looks.STREAM_ONLY, "STREAM_ONLY is exactly the looks that stream")


class Adding(unittest.TestCase):
    def test_a_look_is_added_once_and_the_rest_of_the_file_stays_as_it_is(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "frames.json")
            known = read()
            del known["Red Blue"]
            with open(path, "w") as fh:
                json.dump(known, fh)
            add("Red Blue", path)
            with open(path) as a, open(FRAMES) as b:
                self.assertEqual(a.read().strip(), b.read().strip())
            with self.assertRaisesRegex(ValueError, "already"):
                add("Red Blue", path)
            with self.assertRaises(KeyError):
                add("No Such Look", path)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m tests.test_frames",
                                 description="Hold every look to its frames, or write down a new look's.")
    ap.add_argument("--add", metavar="LOOK", help="write a new look's digests to frames.json")
    args = ap.parse_args(argv)
    if args.add is None:
        unittest.main(module="tests.test_frames", argv=["tests.test_frames"])
    try:
        print("%s: added to %s" % (add(args.add), FRAMES))
    except (KeyError, ValueError) as e:
        print(e.args[0], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
