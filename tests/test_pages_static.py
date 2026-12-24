"""The pages' own files, checked without a browser: nothing inline (the pages' Content-Security-Policy allows only files of
this program), every file a page asks for is there, every address is relative, every name imported from a module is one it
exports, and every element a script looks up by id is in its page."""
import os, re, unittest

PAGES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lamplighter", "pages")
STATIC = os.path.join(PAGES, "static")
OLD = ("viewer.html",)             # not one of these pages
MADE = ("manifest.webmanifest", "apple-touch-icon.png", "icon-192.png", "icon-512.png")     # drawn by the server

COMMENT = re.compile(r"/\*.*?\*/|(?<![:\"'\w])//[^\n]*", re.S)
IMPORT = re.compile(r"import\s+(?:\{([^}]*)\}|\*\s+as\s+\w+)\s+from\s+[\"']([^\"']+)[\"']")
EXPORT = re.compile(r"export\s+(?:async\s+)?(?:function\s+|const\s+|let\s+|var\s+|class\s+)(\w+)")
EXPORT_LIST = re.compile(r"export\s*\{([^}]*)\}")
LOOKUP = re.compile(r"\b(?:q|getElementById)\(\"([\w-]+)\"\)")
MADE_ID = re.compile(r"\.id = \"([\w-]+)\"")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def html():
    return sorted(n for n in os.listdir(PAGES) if n.endswith(".html") and n not in OLD)


def scripts():
    return sorted(n for n in os.listdir(STATIC) if n.endswith(".js"))


def code(name):
    return COMMENT.sub("", read(os.path.join(STATIC, name)))


def exports(name):
    text = code(name)
    out = set(EXPORT.findall(text))
    for names in EXPORT_LIST.findall(text):
        out.update(n.split(" as ")[-1].strip() for n in names.split(",") if n.strip())
    return out


def reached(name, seen=None):
    """`name` and every module it imports, in any number of steps."""
    seen = set() if seen is None else seen
    if name not in seen:
        seen.add(name)
        for _, path in IMPORT.findall(code(name)):
            if os.path.isfile(os.path.join(STATIC, os.path.basename(path))):
                reached(os.path.basename(path), seen)
    return seen


class Pages(unittest.TestCase):
    def test_nothing_is_inline(self):
        for page in html():
            text = read(os.path.join(PAGES, page))
            with self.subTest(page):
                self.assertNotRegex(text, r"<style\b")
                self.assertNotRegex(text, r"\sstyle\s*=")
                self.assertNotRegex(text, r"\son\w+\s*=")
                for tag, body in re.findall(r"<script\b([^>]*)>(.*?)</script>", text, re.S):
                    self.assertIn("src=", tag)
                    self.assertEqual(body.strip(), "")

    def test_every_file_a_page_asks_for_is_there_and_every_address_is_relative(self):
        for page in html():
            text = read(os.path.join(PAGES, page))
            for address in re.findall(r"\b(?:src|href)=\"([^\"]*)\"", text):
                with self.subTest(page, address=address):
                    self.assertNotRegex(address, r"^(/|[a-z]+:)")
                    if re.search(r"\.\w+$", address) and address not in MADE:
                        self.assertTrue(os.path.isfile(os.path.join(PAGES, address)), address)

    def test_css_asks_only_for_files_that_are_there(self):
        for name in sorted(n for n in os.listdir(STATIC) if n.endswith(".css")):
            text = read(os.path.join(STATIC, name))
            self.assertEqual(text.count("{"), text.count("}"), name)
            self.assertNotIn("@import", text, name)
            for address in re.findall(r"url\(([^)]*)\)", text):
                with self.subTest(name, address=address):
                    self.assertTrue(os.path.isfile(os.path.join(STATIC, address.strip("\"'"))), address)

    def test_scripts_ask_for_relative_addresses(self):
        for name in scripts():
            with self.subTest(name):
                self.assertNotRegex(code(name), r"\b(?:fetch|get|post|reach)\(\s*[\"'`](?:/|https?:)")
                self.assertNotRegex(code(name), r"\.innerHTML|insertAdjacentHTML|\beval\(|setAttribute\(\"style\"")

    def test_every_import_is_exported(self):
        for name in scripts():
            for names, path in IMPORT.findall(code(name)):
                with self.subTest(name, module=path):
                    self.assertTrue(path.startswith("./"), path)
                    self.assertTrue(os.path.isfile(os.path.join(STATIC, path[2:])), path)
                    asked = set(n.split(" as ")[0].strip() for n in names.split(",") if n.strip())
                    self.assertEqual(asked - exports(path[2:]), set())

    def test_every_id_a_page_or_its_script_names_is_there(self):
        for page in html():
            text = read(os.path.join(PAGES, page))
            ids = re.findall(r"\sid=\"([^\"]*)\"", text)
            entry = page[:-len(".html")] + ".js"
            with self.subTest(page):
                self.assertEqual(len(ids), len(set(ids)), "an id twice")
                named = " ".join(re.findall(r"\s(?:for|aria-labelledby|aria-describedby|aria-controls)=\"([^\"]*)\"", text)).split()
                self.assertEqual(set(named) - set(ids), set())
                self.assertEqual(set(re.findall(r"href=\"#([^\"]+)\"", text)) - set(ids), set())
                if entry in scripts():
                    made = set(i for n in reached(entry) for i in MADE_ID.findall(code(n)))
                    self.assertEqual(set(LOOKUP.findall(code(entry))) - set(ids) - made, set())


if __name__ == "__main__":
    unittest.main()
