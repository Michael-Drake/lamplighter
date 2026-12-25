"""The Light Book's contents, built from the settings folder each time it is asked for. No device access.

The book is one of the pages (site.py, book.html). Its words and their order are the folder's book.json;
everything else comes from the rest of the folder: the looks with their style, built-in lights and note
(looks.json, its drafts too), the trees (trees.json) and the day (the program the player plays, programs/
or days.json). The day section shows today's schedule and tomorrow's, each as the player plays it. The
pictures play each look's real frames from the site's `frames` (viewer.py), so the book holds no copy of any look.

    doc(folder, ...)        the book as JSON for the page (book.json)
    day_slots(program)      a program's slots as the day section shows them, one picture per tree
    live_program(folder)    the program the player plays on a day, chosen as it chooses it

A program is read with the player's own parser (engine/program.py) and chosen by the player's own rule
(engine/programs.py candidates: the day's file, else the day the day maker makes, else the newest from-file
on or before it, else default.json; a bad file falls to the next one down). The schedule check's refusals
are the player's to show (/state); the book shows the file as written.
"""
import datetime, json, os

from lamplighter.engine import day_maker, drafts as drafts_mod, library, programs, settings, streams
from lamplighter.engine import trees as trees_mod
from lamplighter.engine.program import PROGRAM_MAX_BYTES, clear_for, parse_program
from lamplighter.pages import now

BOOK_FILE = settings.BOOK_FILE
OPEN_MINUTES_MAX = 25              # a look is streamed to a page for 30 minutes (viewer.STREAM_MAX_FRAMES)


label = trees_mod.label            # a tree's name as the pages write it


def clock(at):
    """'08:00' -> '8:00 am', '12:30' -> '12:30 pm', '00:15' -> '12:15 am'."""
    h, m = map(int, at.split(":"))
    return "%d:%02d %s" % ((h % 12) or 12, m, "am" if h < 12 else "pm")


def words(clear, table):
    """The trees' built-in lights in plain words, from book.json's clear_words ("" is a tree left as it was)."""
    k = "" if clear is None else clear
    return table.get(k, k.replace("-", " "))


def own_words(b):
    """book.json's own_words over the starter's: a tree's built-in lights in the day's captions, and the "line" they go in."""
    try:
        out = settings.read_file(settings.seed_dir(), BOOK_FILE).get("own_words") or {}
    except (OSError, ValueError):
        out = {}
    mine = b.get("own_words")
    return dict(out, **(mine if isinstance(mine, dict) else {}))


def day_slots(doc, trees, table, rulebook=None):
    """A program document -> [{"time", "minute", "trees": [{"who", "tree", "look", "own"}], one per tree, always,
    or None (every tree off)}]. A tree a slot does not name keeps what it had, as on the player; one no
    slot has named yet is left out. "own" is what the tree's built-in lights do in words: the player's parser
    and resolver say it (parse_program with the pairing rules, clear_for), never a rule here. ValueError:
    the parser refused the program (it names the problem)."""
    parsed = parse_program(doc, trees=trees, rulebook=rulebook, failures=[])
    state, out = {}, []         # a brightness-only slot is not in "slots": it ends no pick, so it is no card
    for m, picks in parsed["slots"]:
        state.update(picks)
        slot = {"time": clock("%02d:%02d" % (m // 60, m % 60)), "minute": m, "trees": None}
        if any(s.look is not None for s in state.values()):
            slot["trees"] = []
            for t in (t for t in trees if t in state):
                clear, mode = clear_for(t, state[t].clear)
                slot["trees"].append({"who": label(t), "tree": t, "look": state[t].look,
                                      "clear": mode or clear,       # nothing to say of lights a tree has not got
                                      "own": words(mode or clear, table) if trees_mod.has_lights(t) else ""})
        out.append(slot)
    return out


def heights(folder, names):
    """{tree: feet} from `folder`'s trees.json, or {} (the trees are drawn equal) when one of them has no
    height there."""
    try:
        got = trees_mod.parse_trees(settings.read_file(folder, settings.TREES_FILE))
    except (OSError, ValueError):
        return {}                # the player says what is wrong with it
    out = dict((t.name, t.height_ft) for t in got if t.height_ft is not None)
    return dict((t, out[t]) for t in names) if all(t in out for t in names) else {}


def tree_rows(folder, names):
    """The book's trees: name, label, bulbs, height_ft (None: not said) and scale, its height over the tallest's."""
    ft = heights(folder, names)
    top = max(ft.values()) if ft else None
    return [{"name": t, "label": label(t), "bulbs": trees_mod.STRINGS[t].leds,
             "height_ft": ft.get(t), "scale": round(ft[t] / float(top), 4) if ft else 1} for t in names]


def live_program(folder, day=None, trees=None, table=None):
    """(program doc, file name, slots, [problems]) for `day` (default: today), chosen as the
    player chooses: the day's own file, else the day the day maker makes (days.json), else the from-files
    and default.json. (None, None, [], problems) when no file is good."""
    day = day or settings.now(folder).date()
    trees = trees or list(trees_mod.STRINGS)
    progs = settings.program_dirs(folder)
    maker = day_maker.maker_for(folder)
    problems = []
    for name in programs.candidates(progs, day, maker.on(day) or maker.problem is not None):
        try:
            if programs.made_day(name) is not None:
                doc = maker.program(day)
                if doc is None:
                    problems.append("%s: %s" % (name, maker.problem or "absent"))
                    continue
                problems += maker.plan(day)["problems"]
                return doc, name, day_slots(doc, trees, table or {}, maker.rulebook), problems
            path = next((p for p in (os.path.join(d, name) for d in progs) if os.path.isfile(p)), None)
            if path is None:
                if name == "default.json":
                    problems.append("%s: absent" % name)
                continue
            with open(path) as fh:
                raw = fh.read(PROGRAM_MAX_BYTES + 1)
            if len(raw) > PROGRAM_MAX_BYTES:
                raise ValueError("over %d bytes" % PROGRAM_MAX_BYTES)
            doc = json.loads(raw)
            return doc, name, day_slots(doc, trees, table or {}, maker.rulebook), problems
        except (OSError, ValueError, KeyError, TypeError) as e:
            problems.append("%s: %s" % (name, e))
    return None, None, [], problems


def staples_line(folder, name, day, words=None):
    """The day's staples in book.json's `words` (days.json), "" on a day a program file makes
    (`name`): each tree's staples, and from when a tree plays nothing else that day."""
    if programs.made_day(name) is None:
        return ""
    plan, w = day_maker.maker_for(folder).plan(day), words or {}
    line = w.get("staples") or "Staples on the {tree}, played a little more often: {looks}."
    only = w.get("staples_only") or "Only staples on the {tree} from {time}."
    out = [only.replace("{tree}", label(t)).replace("{time}", clock("%02d:%02d" % (m // 60, m % 60)))
           for t, m in sorted(plan["only"].items())]
    return " ".join(out + [line.replace("{tree}", label(t)).replace("{looks}", ", ".join(names))
                           for t, names in sorted(plan["staples"].items()) if names])


def book_settings(folder):
    """book.json from `folder`, else the starter's."""
    for d in (folder, settings.seed_dir()):
        try:
            return settings.read_file(d, BOOK_FILE)
        except FileNotFoundError:
            continue
    raise ValueError("no %s in %s or the starter settings" % (BOOK_FILE, folder))


def _clear_pill(cl, table):
    return "Built-in lights " + words(cl, table)


def opens_at(lk, b):
    """The frame a look's picture opens at: 0, or for a look that begins empty and fills as it plays
    book.json's open_minutes in, so the picture is never a bare dark tree."""
    m = b.get("open_minutes")
    m = m if isinstance(m, (int, float)) and not isinstance(m, bool) and 0 <= m <= OPEN_MINUTES_MAX else 20
    return int(m * 60 * trees_mod.FPS) if lk is not None and streams.fills(lk) else 0


def look_row(lk, table, key_of, b, status=None):
    return {"start": opens_at(lk, b), "number": library.number_of(lk.name), "name": lk.name, "style": lk.style,
            "clear": lk.clear_lights, "clear_on": lk.clear_lights != "off",
            "pill": _clear_pill(lk.clear_lights, table), "note": lk.note or "",
            "status": status or ("kept" if lk.approved else "tried"), "v": key_of(lk)}


def doc(folder, key_of=lambda lk: "", drafts=None, draft_errors=(), examples=None, day=None, trees=None, no_trees=False):
    """The book for the page. `folder` is the settings folder the library was loaded from; `drafts` the
    folder's draft looks; `examples` {name: Look} the styles' example entries (book.json), already built;
    `key_of(look)` a short key that changes when a look's frames would; `no_trees`: the user has none yet, so the
    looks are drawn on the first example tree and the day is empty. A look's "mine" is "starter", "changed" or "added"."""
    b = book_settings(folder)
    table, own = b.get("clear_words", {}), own_words(b)
    trees = trees or list(trees_mod.STRINGS)[:1 if no_trees else None]
    mine = now.mine_of(folder, settings.LOOKS_FILE, "looks")
    day_b = b.get("day", {})
    by_name = dict((lk.name, lk) for lk in library.LOOKS)
    today = day or settings.now(folder).date()
    days = []
    for n, d in enumerate(() if no_trees else (today, today + datetime.timedelta(days=1))):
        prog, prog_file, slots, problems = live_program(folder, day=d, trees=trees, table=own)
        for s in slots:
            for e in s["trees"] or ():
                lk = by_name.get(e["look"])
                e["number"] = library.number_of(e["look"]) if e["look"] else None
                e["v"], e["start"] = key_of(lk) if lk else "", opens_at(lk, b)
                e["clear_on"] = e["clear"] != "off" and trees_mod.has_lights(e["tree"])
                if e["own"]:
                    e["own"] = own.get("line", "built-in lights {words}").replace("{words}", e["own"])
        times = [s["time"] for s in slots]
        about = ("%s to %s." % (times[0], times[-1]) if times else "No program reads that day.")
        if day_b.get("about"):
            about += " " + day_b["about"]
        staples = staples_line(folder, prog_file, d, day_b)
        if staples:
            about += " " + staples
        which = (day_b.get("today", "Today") if n == 0 else day_b.get("tomorrow", "Tomorrow"))
        days.append({"title": "%s, %s" % (which, d.strftime("%A %B ") + str(d.day)), "date": d.isoformat(),
                     "about": about, "file": prog_file, "slots": slots,
                     "problems": problems + (settings.damaged(folder) if n == 0 else [])})

    if no_trees:
        days = [{"title": day_b.get("today", "Today"), "date": today.isoformat(), "about": "", "file": None, "slots": [],
                 "problems": settings.damaged(folder)}]
    examples = examples if examples is not None else built_examples(folder)
    styles = []
    for r in b.get("styles", {}).get("rows", []):
        name = r.get("look") or (r.get("example") or {}).get("name")
        lk = by_name.get(name) or examples.get(name)
        styles.append({"name": r.get("name", ""), "does": r.get("does", ""), "settings": r.get("settings", ""),
                       "say": r.get("say", ""), "look": lk.name if lk else None, "v": key_of(lk) if lk else "",
                       "start": opens_at(lk, b), "clear_on": bool(lk) and lk.clear_lights == "on"})

    def row(lk, status=None):
        return dict(look_row(lk, table, key_of, b, status), mine=mine.get(lk.name, "starter"))
    saved_b = b.get("saved", {})
    named, tried = saved_groups(saved_b)
    groups = [{"name": g, "looks": [row(by_name[n]) for n in names]} for g, names in named]
    tried = [("%s %s" % (library.number_of(n), n)) if library.number_of(n) else n for n in tried]

    return {
        "title": b.get("title", "Light Book"), "intro": b.get("intro", ""),
        "trees": tree_rows(folder, trees), "no_trees": no_trees, "words": (b.get("buttons") or {}).get("words", {}),
        "day": dict(days[0], heading=day_b.get("heading", "A day on the trees"), sub=day_b.get("sub", ""),
                    days=days),
        "styles": {"heading": b.get("styles", {}).get("heading", "Styles"),
                   "sub": b.get("styles", {}).get("sub", "").replace("{n}", str(len(styles))), "rows": styles},
        "combine": b.get("combine", {}),
        "saved": {"heading": saved_b.get("heading", "Saved looks"), "sub": saved_b.get("sub", ""), "groups": groups,
                  "tried": (saved_b.get("tried_line", "Tried and not kept: {names}.").replace("{names}", ", ".join(tried))
                            if tried else "")},
        "drafts": {"heading": b.get("drafts", {}).get("heading", "Drafts"), "sub": b.get("drafts", {}).get("sub", ""),
                   "none": b.get("drafts", {}).get("none", ""),
                   "looks": [row(lk, "draft") for lk in drafts or []],
                   "errors": list(draft_errors)},
    }


def saved_groups(saved_b):
    """book.json "saved" -> ([(group name, [look names])], [tried names]): the book's library, in its order.
    Kept looks no group names go in the new_group; a tried look no group names is on the tried line."""
    by_name = dict((lk.name, lk) for lk in library.LOOKS)
    placed, groups = set(), []
    for g in saved_b.get("groups", []):
        names = [n for n in g.get("looks", []) if n in by_name and n not in placed]
        placed.update(names)
        if names:
            groups.append((g.get("name", ""), names))
    new = [lk.name for lk in library.LOOKS if lk.approved and lk.name not in placed]
    if new:
        groups.append((saved_b.get("new_group", "New looks"), new))
    tried = [lk.name for lk in library.LOOKS if not lk.approved and lk.name not in placed]
    return groups, tried


def every_name(d):
    """Every look name the book has a row for."""
    out = set()
    for g in d["saved"]["groups"]:
        out.update(r["name"] for r in g["looks"])
    out.update(r["name"] for r in d["drafts"]["looks"])
    return out


def examples_of(folder):
    """The styles' example entries in book.json (drafts format), as draft entries."""
    try:
        b = book_settings(folder)
    except ValueError:
        return []
    return [r["example"] for r in b.get("styles", {}).get("rows", []) if isinstance(r.get("example"), dict)]


def built_examples(folder):
    """{name: Look}: the styles' example entries, built as drafts are (a name a library look has is refused)."""
    taken = set(lk.name for lk in library.LOOKS + library.TEST_CARDS)
    out, _, _ = drafts_mod.parse_drafts(examples_of(folder), taken)
    return dict((lk.name, lk) for lk in out)
