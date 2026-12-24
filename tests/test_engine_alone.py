"""The engine stands alone: it imports none of the parts around it, and reaches no string by itself.

Its one network module is socket, for sending frames. The HTTP calls to a string belong to the string link,
which the Player is handed."""
import ast, os, subprocess, sys, unittest

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.path.join(PROJECT, "lamplighter", "engine")
OUTSIDE = tuple("lamplighter." + p for p in ("strings", "pages", "homeassistant", "app", "cli", "__main__"))
NETWORK = {"asyncio", "ftplib", "http", "imaplib", "poplib", "requests", "select", "selectors", "smtplib", "socket",
           "socketserver", "ssl", "telnetlib", "urllib", "webbrowser", "xmlrpc"}
LOADED = """
import importlib, sys
importlib.import_module(sys.argv[1])
print(*sorted(sys.modules))
"""


def modules():
    """{module name: file} of every module of the engine."""
    out = {}
    for where, _, names in os.walk(ENGINE):
        for n in names:
            if n.endswith(".py"):
                path = os.path.join(where, n)
                name = os.path.relpath(path, PROJECT)[:-3].replace(os.sep, ".")
                out[name[:-len(".__init__")] if name.endswith(".__init__") else name] = path
    return out


def imported(name, path):
    """Every name `path` imports, at any depth of the code: "a.b" for both `import a.b` and `from a import b`."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    package = name if path.endswith("__init__.py") else name.rpartition(".")[0]
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            base = n.module or ""
            if n.level:
                up = package.split(".")
                base = ".".join(up[:len(up) - n.level + 1] + ([base] if base else []))
            out.update("%s.%s" % (base, a.name) for a in n.names)
    return out


def outside(names):
    return sorted(n for n in names if any(n == o or n.startswith(o + ".") for o in OUTSIDE))


class EngineAlone(unittest.TestCase):
    def test_there_is_an_engine_to_look_at(self):
        found = modules()
        self.assertIn("lamplighter.engine.player", found)
        self.assertIn("lamplighter.engine.styles.night", found)

    def test_no_import_in_the_code_leaves_the_engine(self):
        for name, path in sorted(modules().items()):
            with self.subTest(module=name):
                got = imported(name, path)
                self.assertEqual(outside(got), [])
                self.assertEqual([n for n in got if n.split(".")[0] == "lamplighter" and not n.startswith("lamplighter.engine")], [])

    def test_socket_is_the_only_network_module(self):
        used = {}
        for name, path in modules().items():
            for n in imported(name, path):
                if n.split(".")[0] in NETWORK:
                    used.setdefault(n.split(".")[0], []).append(name)
        self.assertEqual(sorted(used), ["socket"], used)

    def test_each_module_loads_by_itself_and_brings_in_nothing_outside(self):
        env = dict(os.environ, PYTHONPATH=PROJECT, PYTHONDONTWRITEBYTECODE="1")
        for name in sorted(modules()):
            with self.subTest(module=name):
                r = subprocess.run([sys.executable, "-c", LOADED, name], cwd=PROJECT, env=env, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, universal_newlines=True, timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr)
                loaded = r.stdout.split()
                self.assertEqual(outside(loaded), [])
                self.assertEqual([m for m in loaded if m in ("urllib.request", "http.client", "http.server")], [])


if __name__ == "__main__":
    unittest.main()
