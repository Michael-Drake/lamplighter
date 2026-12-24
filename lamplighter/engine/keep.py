"""Keeping or dropping a draft among the looks (`lamplighter keep|drop`, POST /look/keep|drop).

Each writes a dated copy of the file in history/ first; a running player sees the change within a
second, with no restart. A kept look keeps its draft's number; a dropped draft's number is retired
(settings.write, look_numbers).
"""
from lamplighter.engine import library
from lamplighter.engine import settings


def keep_look(folder, name, now=None):
    """Make the draft `name` a kept look in folder/looks.json (status "kept"), after a dated copy of the
    file in history/. A running player lists it within a second, with no restart. ValueError says
    why not: no such draft, a library look already has the name, or the draft does not check."""
    doc = settings.read_file(folder, settings.LOOKS_FILE)
    entries = doc.get("looks") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        raise ValueError('%s: looks.json is {"note", "looks": [...]}' % folder)
    mine = [e for e in entries if isinstance(e, dict) and e.get("name") == name]
    drafts_ = [e for e in mine if e.get("status") == "draft"]
    others = [e for e in mine if e.get("status", "kept") != "draft"]
    if not drafts_:
        raise ValueError("no draft called %r%s" % (name, " (%r is already %s)" % (name, others[0].get("status", "kept"))
                                                    if others else ""))
    if others:
        raise ValueError("the draft %r has the name of a %s look: rename the draft first" % (
            name, others[0].get("status", "kept")))
    if len(drafts_) > 1:
        raise ValueError("there are %d drafts called %r: drop or rename all but one first" % (len(drafts_), name))
    entry = drafts_[0]
    trial = dict(entry, status="kept")
    named, palettes = settings.load_colors(folder)
    got = library.parse_entries({"looks": [trial]}, named, palettes, among=entries)
    if got.problems:
        raise ValueError("the draft %r does not check as a kept look: %s" % (name, "; ".join(got.problems)))
    entry["status"] = "kept"
    settings.write(folder, settings.LOOKS_FILE, doc, now)
    return entry


def drop_draft(folder, name, now=None):
    """Remove the draft `name` from folder/looks.json, after a dated copy in history/. Only a draft:
    a kept or tried look is never dropped by this. ValueError says why not."""
    doc = settings.read_file(folder, settings.LOOKS_FILE)
    entries = doc.get("looks") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        raise ValueError('%s: looks.json is {"note", "looks": [...]}' % folder)
    gone = [e for e in entries if isinstance(e, dict) and e.get("name") == name and e.get("status") == "draft"]
    if not gone:
        raise ValueError("no draft called %r (only a draft is dropped)" % name)
    if not any(isinstance(e, dict) and e.get("name") == name and e.get("status", "kept") != "draft" for e in entries):
        on_it = [e.get("name") for e in entries if isinstance(e, dict) and isinstance(e.get("settings"), dict)
                 and e["settings"].get("over") == name]
        if on_it:
            raise ValueError("the draft %r is underneath %s: drop or change that first" % (name, ", ".join(map(str, on_it))))
    doc["looks"] = [e for e in entries if not any(e is g for g in gone)]
    settings.write(folder, settings.LOOKS_FILE, doc, now)
    return gone
