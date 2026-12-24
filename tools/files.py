"""Which files the checks in this folder read: in a git checkout, every tracked file and every untracked one
that is not ignored; anywhere else, every file."""
import os, subprocess, sys


def project(argv):
    """The folder a check was asked to read: its one argument, else the project this file is in."""
    return os.path.abspath(argv[0]) if argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def files(folder):
    """Paths under `folder`, relative to it, in order."""
    if os.path.exists(os.path.join(folder, ".git")):
        out = subprocess.run(["git", "-C", folder, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                             stdout=subprocess.PIPE, check=True).stdout
        found = set(os.fsdecode(p) for p in out.split(b"\0") if p)
    else:
        found = set(os.path.relpath(os.path.join(where, n), folder) for where, _, names in os.walk(folder) for n in names)
    return sorted(p for p in found if os.path.isfile(os.path.join(folder, p)))


def report(what, found, count):
    """Print the findings, [(path, line, why)], and give the exit code."""
    for path, line, why in found:
        print("%s:%d: %s" % (path, line, why))
    print("%s: %d files, %s" % (what, count, "%d findings" % len(found) if found else "clean"),
          file=sys.stderr if found else sys.stdout)
    return 1 if found else 0
