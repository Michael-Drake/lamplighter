"""The code style check, over every Python file of the project.

    python3 tools/style.py [FOLDER]

Finds imports nothing uses (`# noqa: F401` on one of the import's lines allows it), lines over 140 characters,
trailing whitespace, tabs, a file that does not end in exactly one newline, and code that Python 3.9 cannot
compile. Prints file:line for each and exits 1 if there is any.
"""
import ast, os, re, sys, warnings

from files import files, project, report

LINE_MAX = 140
PYTHON = (3, 9)
ALLOWED = re.compile(r"#\s*noqa:[^#]*\bF401\b")


def unused_imports(tree, lines):
    """[(line, why)]: a name an import gives that no code in the file reads. An __all__ entry is a use."""
    used = set(n.id for n in ast.walk(tree) if isinstance(n, ast.Name))
    for n in ast.walk(tree):
        if isinstance(n, (ast.Assign, ast.AugAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
                used.update(c.value for c in ast.walk(n.value) if isinstance(c, ast.Constant) and isinstance(c.value, str))
    found = []
    for n in ast.walk(tree):
        if not isinstance(n, (ast.Import, ast.ImportFrom)) or getattr(n, "module", None) == "__future__":
            continue
        if any(ALLOWED.search(line) for line in lines[n.lineno - 1:n.end_lineno]):
            continue
        for a in n.names:
            name = a.asname or (a.name.split(".")[0] if isinstance(n, ast.Import) else a.name)
            if name != "*" and name not in used:
                found.append((n.lineno, "%s is imported and not used" % name))
    return found


def check(raw):
    """[(line, why)] for one file's bytes."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        return [(raw[:e.start].count(b"\n") + 1, "not UTF-8")]
    lines, found = text.split("\n"), []
    for i, line in enumerate(lines, 1):
        if len(line) > LINE_MAX:
            found.append((i, "%d characters, over %d" % (len(line), LINE_MAX)))
        if line != line.rstrip():
            found.append((i, "trailing whitespace"))
        if "\t" in line:
            found.append((i, "a tab"))
    if text and not text.endswith("\n"):
        found.append((len(lines), "no newline at the end"))
    elif text.endswith("\n\n") or text == "\n":
        found.append((len(lines) - 1, "blank lines at the end"))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text, feature_version=PYTHON)
            compile(text, "file", "exec", dont_inherit=True)
    except (SyntaxError, ValueError) as e:
        return sorted(found + [(getattr(e, "lineno", None) or 1, "does not compile on Python %d.%d: %s" % (PYTHON + (e,)))])
    return sorted(found + unused_imports(tree, lines))


def main(argv):
    folder = project(argv)
    paths = [p for p in files(folder) if p.endswith(".py")]
    found = []
    for p in paths:
        with open(os.path.join(folder, p), "rb") as fh:
            found += [(p, line, why) for line, why in check(fh.read())]
    return report("style", found, len(paths))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
