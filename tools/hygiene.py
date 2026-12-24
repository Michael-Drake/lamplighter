"""The public hygiene check: nothing that belongs to one person's network or computer, in any text file.

    python3 tools/hygiene.py [FOLDER]

Finds private network addresses, email addresses (example.com and the like, and GitHub's no-reply addresses,
are fine), home folder paths and hardware addresses. For an address in an example, use 192.0.2.* or
198.51.100.*, which belong to nobody. Prints file:line for each and exits 1 if there is any.
"""
import os, re, sys

from files import files, project, report

IPV4 = re.compile(r"(?<![\w.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\w]|\.\d)")
IPV6 = re.compile(r"(?<![\w:])(?:f[cd][0-9a-f]{2}|fe[89ab][0-9a-f]):(?:[0-9a-f]{0,4}:)+[0-9a-f]{0,4}(?![\w:])", re.I)
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@((?:[\w-]+\.)+[a-z]{2,})(?![\w-])", re.I)
EMAIL_FINE = re.compile(r"(?:^|\.)(?:example\.[a-z]+|users\.noreply\.github\.com)$", re.I)
HOME = re.compile(r"(?<![\w.])/(?:Users|home)/[\w.-]+|\b[A-Z]:\\+Users\\+[\w.-]+", re.I)
HARDWARE = re.compile(r"(?<![\w:-])[0-9a-f]{2}([:-])(?:[0-9a-f]{2}\1){4}[0-9a-f]{2}(?![\w:-])", re.I)


def private(a, b, c, d):
    """Is this IPv4 address one that only means something inside one network?"""
    if max(a, b, c, d) > 255:
        return False
    return (a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168) or (a == 169 and b == 254)
            or (a == 100 and 64 <= b <= 127))


def check(text):
    """[(line, why)] for one file's text."""
    found = []
    for i, line in enumerate(text.split("\n"), 1):
        hits = [("a private network address", m.group()) for m in IPV4.finditer(line) if private(*map(int, m.groups()))]
        hits += [("a private network address", m.group()) for m in IPV6.finditer(line)]
        hits += [("an email address", m.group()) for m in EMAIL.finditer(line) if not EMAIL_FINE.search(m.group(1))]
        hits += [("a home folder path", m.group()) for m in HOME.finditer(line)]
        hits += [("a hardware address", m.group()) for m in HARDWARE.finditer(line)]
        found += [(i, "%s: %s" % h) for h in hits]
    return found


def main(argv):
    folder = project(argv)
    found, count = [], 0
    for p in files(folder):
        with open(os.path.join(folder, p), "rb") as fh:
            raw = fh.read()
        if b"\0" in raw:
            continue                # not text
        count += 1
        found += [(p, line, why) for line, why in check(raw.decode("utf-8", "replace"))]
    return report("hygiene", found, count)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
