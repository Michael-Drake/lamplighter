"""The version number. It is in lamplighter/__init__.py; the places that have to repeat it are checked, and set, here.

    python3 tools/version.py            print it; exit 1 when another place says something else
    python3 tools/version.py 1.0.0      set it everywhere; the change log needs its words from you

Home Assistant reads the add-on's version from addon/config.yaml, and it is the tag of the image it downloads. The
newest heading of CHANGELOG.md has to be this version. pyproject.toml and the images take it from the program.
"""
import os, re, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FORM = re.compile(r"^\d+\.\d+\.\d+(-(alpha|beta|rc)\.\d+)?$")
PLACES = (("lamplighter/__init__.py", re.compile(r'(?m)^(__version__ = ")([^"]*)(")')),
          ("addon/config.yaml", re.compile(r'(?m)^(version: ")([^"]*)(")')))
NEWEST = re.compile(r"(?m)^## (\S+)")


def read(path, folder=HERE):
    with open(os.path.join(folder, path), encoding="utf-8") as fh:
        return fh.read()


def version(folder=HERE):
    return PLACES[0][1].search(read(PLACES[0][0], folder)).group(2)


def wrong(folder=HERE):
    """What does not agree with the program's version, in words."""
    want, out = version(folder), []
    if not FORM.match(want):
        out.append("lamplighter/__init__.py: %s is not like 1.2.3 or 1.2.3-beta.1" % want)
    for path, form in PLACES[1:]:
        m = form.search(read(path, folder))
        if m is None or m.group(2) != want:
            out.append("%s says version %s, the program %s" % (path, m and m.group(2), want))
    m = NEWEST.search(read("CHANGELOG.md", folder))
    if m is None or m.group(1) != want:
        out.append("CHANGELOG.md begins with %s, the program is %s" % (m and m.group(1), want))
    return out


def put(new, folder=HERE):
    if not FORM.match(new):
        raise SystemExit("A version is like 1.2.3 or 1.2.3-beta.1.")
    for path, form in PLACES:
        text = form.sub(lambda m: m.group(1) + new + m.group(3), read(path, folder), count=1)
        with open(os.path.join(folder, path), "w", encoding="utf-8") as fh:
            fh.write(text)


def main(argv):
    if argv:
        put(argv[0])
    found = wrong()
    for w in found:
        print(w, file=sys.stderr)
    if not found:
        print(version())
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
