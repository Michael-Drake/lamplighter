"""Look numbers: every look has a short number, to say aloud ("put 14 on the cedar").

The numbers are settings, in settings/looks.json, never in code:
    each entry's "number"        a whole number 1 and up, its own for good
    "next_number"                the number the next new look gets
    "retired_numbers"            [{"number", "name"}]: the numbers of looks that are gone, never reused

A number never changes and is never reused. Every write of looks.json by code (settings.write) runs
on_write: a look that is gone has its number retired, and a look with no number (a new draft) gets
next_number. A file without "next_number" is not numbered: nothing here changes it, and problems() says so.
"""
import re

NUMBER_MAX = 9999          # the highest number a look may have
DIGITS = re.compile(r"^\s*#?\s*(\d{1,4})\s*$")


def as_number(v):
    """A number a person or a program may name a look by (14, "14", "#14") -> int, else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str):
        m = DIGITS.match(v)
        return int(m.group(1)) if m else None
    return None


def _entries(doc):
    looks = doc.get("looks") if isinstance(doc, dict) else None
    return [e for e in looks if isinstance(e, dict)] if isinstance(looks, list) else []


def _ok(n):
    return isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= NUMBER_MAX


def numbered(doc):
    return isinstance(doc, dict) and "next_number" in doc


def maps(doc):
    """({name: number}, {number: name}) for every entry with a good number (the first of a duplicate)."""
    by_name, by_number = {}, {}
    for e in _entries(doc):
        n, name = e.get("number"), e.get("name")
        if _ok(n) and isinstance(name, str) and n not in by_number and name not in by_name:
            by_name[name], by_number[n] = n, name
    return by_name, by_number


def retired(doc):
    out = {}
    for r in (doc.get("retired_numbers") or []) if isinstance(doc, dict) else []:
        if isinstance(r, dict) and _ok(r.get("number")):
            out[r["number"]] = r.get("name")
    return out


def problems(doc):
    """Every numbering problem in a looks.json document, each naming the look. [] when all is good."""
    if not isinstance(doc, dict):
        return []
    if not numbered(doc):
        return ['the looks are not numbered (no "next_number"): add it, one more than the highest number a look has']
    out = []
    nxt = doc.get("next_number")
    if not _ok(nxt) and nxt != NUMBER_MAX + 1:
        out.append("next_number: a whole number 1-%d" % (NUMBER_MAX + 1))
        nxt = None
    ret = doc.get("retired_numbers", [])
    if not isinstance(ret, list) or not all(isinstance(r, dict) and _ok(r.get("number")) and set(r) <= {"number", "name"}
                                            for r in ret):
        out.append('retired_numbers: a list of {"number", "name"}')
    gone = retired(doc)
    seen = {}
    for e in _entries(doc):
        name, n = e.get("name"), e.get("number")
        if isinstance(name, str) and as_number(name) is not None:
            out.append('look "%s": a name of digits alone reads as a look number; give it words' % name)
        if "number" not in e:
            out.append('look "%s": no number (each look has its own, looks.json "number")' % name)
            continue
        if not _ok(n):
            out.append('look "%s": number %r is not a whole number 1-%d' % (name, n, NUMBER_MAX))
            continue
        seen.setdefault(n, []).append(name)
        if n in gone:
            out.append('look "%s": number %d is retired (it was %s); a number is never reused' % (name, n, gone[n]))
        if nxt is not None and n >= nxt:
            out.append('look "%s": number %d is not below next_number %d' % (name, n, nxt))
    for n, names in sorted(seen.items()):
        if len(names) > 1:
            out.append("number %d: %d looks have it (%s); each look has its own" % (
                n, len(names), ", ".join('"%s"' % x for x in names)))
    return out


def _next(doc):
    used = [e["number"] for e in _entries(doc) if _ok(e.get("number"))] + list(retired(doc))
    nxt = doc.get("next_number")
    return max([nxt if _ok(nxt) else 1] + [n + 1 for n in used])


def on_write(old, doc):
    """Before code writes looks.json (settings.write): retire the number of every look `old` had that
    `doc` has not, and give every look in `doc` with no number the next one. Only a numbered `doc`
    (next_number) is touched. Returns [(name, number)] given."""
    if not numbered(doc):
        return []
    now_used = set(e.get("number") for e in _entries(doc))
    ret = doc.setdefault("retired_numbers", [])
    have = set(retired(doc))
    for e in _entries(old):
        n = e.get("number")
        if _ok(n) and n not in now_used and n not in have:
            ret.append({"number": n, "name": e.get("name")})
            have.add(n)
    return fill(doc)


def _put(e, n):
    """Set entry e's number, first among its keys (the file reads number, name, ...)."""
    rest = [(k, v) for k, v in e.items() if k != "number"]
    e.clear()
    e["number"] = n
    e.update(rest)


def fill(doc):
    """Give every entry of a numbered `doc` with no number the next free one, in file order; next_number
    moves past every number used or retired. Returns [(name, number)] given."""
    if not numbered(doc):
        return []
    nxt, given = _next(doc), []
    for e in _entries(doc):
        if "number" not in e:
            _put(e, nxt)
            given.append((e.get("name"), nxt))
            nxt += 1
    doc["next_number"] = nxt
    return given
