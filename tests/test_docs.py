"""The README, the docs and their pictures: every link inside the project leads somewhere."""
import hashlib, os, re, struct, sys, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
from files import files  # noqa: E402

SECTIONS = ["What it is", "What you need", "Install", "First run", "The Light Book", "Making a look", "What is tested",
            "What is not supported", "How this was built", "License"]
OURS = "https://github.com/duckin-alabcoat/lamplighter/blob/main/"
PICTURE_PARTS = {b"VP8X", b"VP8 ", b"VP8L", b"ANIM", b"ANMF", b"ALPH"}           # no Exif, no XMP, no color profile


def read(path):
    with open(os.path.join(HERE, path), encoding="utf-8") as fh:
        return fh.read()


def prose(text):
    return re.sub(r"(?m)^    .*$", "", text)             # without the commands


def anchors(text):
    """The names GitHub gives a page's headings."""
    return [re.sub(r"[^\w\- ]", "", re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", h)).strip().lower().replace(" ", "-")
            for h in re.findall(r"(?m)^#+ (.*)$", prose(text))]


PAGES = [p for p in files(HERE) if p.endswith(".md")]


class Docs(unittest.TestCase):
    def test_every_link_inside_the_project_leads_somewhere(self):
        count = 0
        for page in PAGES:
            text = prose(read(page))
            for link in re.findall(r"\]\(([^)\s]+)\)", text):
                link = link.replace(OURS, "/") if link.startswith(OURS) else link
                if re.match(r"[a-z]+:", link):
                    continue
                path, _, at = link.partition("#")
                folder = "" if path.startswith("/") else os.path.dirname(page)
                to = os.path.normpath(os.path.join(folder, path.lstrip("/"))) if path else page
                self.assertTrue(os.path.exists(os.path.join(HERE, to)), "%s: %s" % (page, link))
                if at:
                    self.assertIn(at, anchors(read(to)), "%s: %s" % (page, link))
                count += 1
        self.assertGreater(count, 20)

    def test_the_link_into_home_assistant_names_this_add_on(self):
        """Home Assistant calls an add-on by its repository's address, hashed, and the add-on's own short name."""
        address = re.search(r"(?m)^url: (.*)$", read("repository.yaml")).group(1)
        slug = re.search(r"(?m)^slug: (.*)$", read("addon/config.yaml")).group(1)
        name = "%s_%s" % (hashlib.sha1(address.lower().encode()).hexdigest()[:8], slug)
        self.assertIn("(https://my.home-assistant.io/redirect/supervisor_addon/?addon=%s&repository_url=%s)" % (name, address),
                      read("README.md"))

    def test_the_readme_has_its_parts_in_order(self):
        text = read("README.md")
        self.assertEqual(re.findall(r"(?m)^## (.*)$", text), SECTIONS)
        start = text.split("\n## ")[0]
        places = [start.index(w) for w in ("# Lamplighter", "Light shows", "docs/images/trees.webp",
                                           "https://duckin-alabcoat.github.io/lamplighter/")]
        self.assertEqual(places, sorted(places))

    def test_every_picture_is_shown_small_and_only_a_picture(self):
        shown = set(os.path.normpath(os.path.join(os.path.dirname(p), i)) for p in PAGES
                    for i in re.findall(r"!\[[^]]{20,}\]\(([^)]+)\)", read(p)))
        there = set(p for p in files(HERE) if p.startswith("docs/images/"))
        self.assertEqual(shown, there)                      # each with words for those who do not see it
        for p in there:
            with open(os.path.join(HERE, p), "rb") as fh:
                data = fh.read()
            self.assertLess(len(data), 1536 * 1024, p)
            self.assertEqual((data[:4], data[8:12], struct.unpack("<I", data[4:8])[0] + 8), (b"RIFF", b"WEBP", len(data)), p)
            at = 12
            while at < len(data):
                self.assertIn(data[at:at + 4], PICTURE_PARTS, p)
                size = struct.unpack("<I", data[at + 4:at + 8])[0]
                at += 8 + size + size % 2

    def test_the_author_is_named_twice(self):
        name = re.search(r"Copyright \(c\) \d+ (.+)", read("LICENSE")).group(1)
        found = []
        for p in files(HERE):
            with open(os.path.join(HERE, p), "rb") as fh:
                found += [p] * fh.read().count(name.encode())
        self.assertEqual(sorted(found), ["LICENSE", "README.md"])
