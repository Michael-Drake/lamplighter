"""Settings this version does not know: a newer one's, or a slip in a file edited by hand.

One of those never costs a person the rest of the file, or a tree its lights. The parsers ask extra() for the keys they
do not know. In a change from a page there may be none, and the parser refuses it. While a person's own file is read
(set_aside), each is taken out of what the program uses and noted, and the file on the disk keeps it: put_back() adds it
to what is written there later. say() puts the notes in plain words, for the pages.
"""
import collections, contextlib, copy, threading

WORDS = "This version of Lamplighter does not know"
NAMED = 3                    # the most places a sentence names
Found = collections.namedtuple("Found", "file place key")          # place: "ring", 'look "Ember"', "" for the file itself
_HERE = threading.local()
IDS = ("number", "id", "name")               # what an entry of a list is known by


def extra(v, known, place=""):
    """The keys of the dict `v` that are not in `known`, sorted. While set_aside() reads they are taken out and noted: []."""
    got = sorted((k for k in v if k not in known), key=str)
    found = getattr(_HERE, "found", None)
    if found is None:
        return got
    for k in got:
        del v[k]
        found.append(Found(_HERE.file, place, k))
    return []


@contextlib.contextmanager
def set_aside(file):
    """While this lasts, extra() takes out what is not known, in this thread. Gives the list of Found."""
    was = getattr(_HERE, "found", None), getattr(_HERE, "file", None)
    _HERE.found, _HERE.file = [], file
    try:
        yield _HERE.found
    finally:
        _HERE.found, _HERE.file = was


def say(found):
    """A sentence for each unknown setting, naming where it is."""
    where = collections.OrderedDict()
    for f in found:
        places = where.setdefault((f.file, f.key), [])
        if f.place and f.place not in places:
            places.append(f.place)
    out = []
    for (file, key), places in where.items():
        at = ", ".join(places[:NAMED]) + (" and %d more" % (len(places) - NAMED) if len(places) > NAMED else "")
        out.append(WORDS + ' the setting "%s" in %s%s. It does nothing here; everything else '
                   'in the file is used.' % (key, file, " (%s)" % at if at else ""))
    return out


def put_back(new, clean, raw):
    """`new`, a document about to be written, with what was taken out of `raw` to make `clean`, where its place is still there."""
    if isinstance(raw, dict) and isinstance(clean, dict) and isinstance(new, dict):
        for k, v in raw.items():
            if k not in clean:
                new.setdefault(k, copy.deepcopy(v))
            elif k in new:
                put_back(new[k], clean[k], v)
    elif isinstance(raw, list) and isinstance(clean, list) and isinstance(new, list):
        for c, r in zip(clean, raw):
            if c != r:
                put_back(next((n for n in new if _same(n, c)), None), c, r)
    return new


def _same(a, b):
    if a == b:
        return True
    by = next((k for k in IDS if isinstance(b, dict) and k in b), None)
    return by is not None and isinstance(a, dict) and a.get(by) == b[by]
