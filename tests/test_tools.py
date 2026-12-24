"""The checks in tools/: each finds what is planted for it, and passes what is fine. The planted strings are
put together from pieces, so that the checks do not find them in this file."""
import os, re, shutil, subprocess, sys, tempfile, unittest

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
ENV = dict((k, v) for k, v in os.environ.items() if not k.startswith("GIT_"))      # a hook's git settings stay out


class ToolCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)

    def write(self, name, text):
        path = os.path.join(self.folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(text if isinstance(text, bytes) else text.encode("utf-8"))

    def run_tool(self, tool):
        r = subprocess.run([sys.executable, "-B", os.path.join(TOOLS, tool), self.folder], env=ENV,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return r.returncode, r.stdout

    def finds(self, tool, text, line, why, name="planted.py"):
        self.write(name, text)
        code, out = self.run_tool(tool)
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"(?m)^%s:%s: " % (re.escape(name), line))
        self.assertIn(why, out)

    def passes(self, tool, text, name="fine.py"):
        self.write(name, text)
        self.assertEqual(self.run_tool(tool)[0], 0, self.run_tool(tool)[1])


class Style(ToolCase):
    def test_an_unused_import(self):
        for text, line, name in (("import os\n", 1, "os"), ("import os, sys\nprint(sys)\n", 1, "os"),
                                 ("x = 1\nfrom a.b import c as d\nc = x\n", 2, "d"), ("import a.b\n", 1, "a"),
                                 ("def f():\n    import json\n", 2, "json")):
            with self.subTest(text=text):
                self.finds("style.py", text, line, "%s is imported and not used" % name)

    def test_a_used_import(self):
        self.passes("style.py", "import os.path\nimport sys as s\nfrom a import b, c\n__all__ = ['c']\n"
                                "print(os.path.sep, s)\n\n\n@b\ndef f():\n    pass\n")

    def test_noqa_allows_an_unused_import_only_for_that_rule(self):
        self.passes("style.py", "import os  # noqa: F401\nfrom a import (  # noqa: E402, F401\n    b,\n    c)\n")
        self.finds("style.py", "import os  # noqa: E402\n", 1, "os is imported")

    def test_whitespace_and_length(self):
        self.finds("style.py", "x = 1\ny = 2 \n", 2, "trailing whitespace")
        self.finds("style.py", "if 1:\n\tx = 1\n", 2, "a tab")
        self.finds("style.py", "x = 1", 1, "no newline at the end")
        self.finds("style.py", "x = 1\n\n", 2, "blank lines at the end")
        self.finds("style.py", "x = '%s'\n" % ("a" * 135), 1, "141 characters")
        self.passes("style.py", "x = '%s'\n" % ("a" * 134), name="planted.py")
        self.passes("style.py", "", name="empty.py")

    def test_what_python_3_9_cannot_compile(self):
        self.finds("style.py", "x = 1\nx = = 2\n", 2, "does not compile")
        self.finds("style.py", "return 1\n", 1, "does not compile")
        self.finds("style.py", "match 1:\n    case 1:\n        pass\n", r"\d+", "does not compile")   # the line differs by version

    def test_only_python_files(self):
        self.passes("style.py", "a line with a space at its end \n", name="notes.txt")


class Hygiene(ToolCase):
    def test_private_addresses(self):
        for a in (("192", "168", "1", "20"), ("10", "0", "0", "7"), ("172", "16", "0", "1"), ("172", "31", "9", "9"),
                  ("169", "254", "3", "4"), ("100", "100", "1", "1")):
            with self.subTest(address=a):
                self.finds("hygiene.py", "fine\nhost: %s.\n" % ".".join(a), 2, "a private network address", "notes.md")
        for a in (("fd12", "3456", "", "1"), ("fe80", "", "1")):
            with self.subTest(address=a):
                self.finds("hygiene.py", "host: %s\n" % ":".join(a), 1, "a private network address", "notes.md")

    def test_other_addresses_are_fine(self):
        self.passes("hygiene.py", "192.0.2.11 198.51.100.4 127.0.0.1 version 1.10.0.0.1\n")
        for a in (("172", "15", "0", "1"), ("172", "32", "0", "1"), ("100", "63", "0", "1"), ("100", "128", "0", "1"),
                  ("11", "0", "0", "1")):
            with self.subTest(address=a):                       # just outside the private ranges
                self.passes("hygiene.py", "host: %s\n" % ".".join(a))

    def test_email(self):
        self.finds("hygiene.py", "write to " + "someone" + "@" + "mail.net.\n", 1, "an email address", "a.txt")
        self.finds("hygiene.py", "someone" + "@" + "notexample.com\n", 1, "an email address", "a.txt")
        self.passes("hygiene.py", "you@example.com, you@mail.example.org, name@1.2.3\n", "a.txt")
        self.passes("hygiene.py", "1+you" + "@" + "users.noreply.github.com\n", "a.txt")

    def test_home_folders(self):
        for p in ("/" + "Users" + "/someone/x", "/" + "home" + "/someone", "C:" + "\\Users\\" + "someone"):
            with self.subTest(path=p):
                self.finds("hygiene.py", '{"path": "%s"}\n' % p, 1, "a home folder path", "a.json")
        self.passes("hygiene.py", "~/.local/share and https://example.com/home and /home\n", "a.json")

    def test_hardware_addresses(self):
        for sep in ":-":
            with self.subTest(sep=sep):
                self.finds("hygiene.py", sep.join(["a4", "b1", "c2", "00", "11", "22"]) + "\n", 1, "a hardware address", "a.yaml")
        self.passes("hygiene.py", "09:00 12:30:45 2037-01-01 ab:cd:ef\n", "a.yaml")

    def test_a_file_that_is_not_text_is_left_out(self):
        self.passes("hygiene.py", b"\0" + b"/" + b"home" + b"/someone\n", "a.bin")


class WhichFiles(ToolCase):
    def git(self, *args):
        subprocess.run(["git", "-C", self.folder] + list(args), env=ENV, check=True, stdout=subprocess.PIPE)

    def test_tracked_and_untracked_but_not_ignored(self):
        self.git("init", "-q")
        for name in ("tracked.py", "untracked.py", "ignored.py", "gone.py"):
            self.write(name, "import os\n")
        self.write(".gitignore", "ignored.py\n")
        self.git("add", "tracked.py", "gone.py")
        os.remove(os.path.join(self.folder, "gone.py"))
        code, out = self.run_tool("style.py")
        self.assertEqual(code, 1)
        self.assertEqual([line.split(":")[0] for line in out.splitlines()], ["tracked.py", "untracked.py"])


if __name__ == "__main__":
    unittest.main()
