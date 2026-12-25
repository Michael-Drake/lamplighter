"""What is so now, for the pages: `now` (every tree, in words) and `live` (the frames the trees really show).

Both are asked for by every open page, every two seconds and oftener, so they read what the Player has worked out
already: they take no lock of its, make no day and draw nothing.
"""
import json, struct, time

from lamplighter.engine import edits, layer, library, looks, settings
from lamplighter.homeassistant import lights
from lamplighter.strings import find

STALL_S = 5            # s without a tick after which the clock has stopped
BACK = looks.FPS       # ticks sent to a page that has none yet: a second


def finder_of(player):
    return getattr(player, "finder", None) or find.DEFAULT


def home_assistant(player):
    """How the link to Home Assistant stands (homeassistant/link.py status)."""
    link = getattr(player, "homeassistant", None)
    return link.status() if link is not None else {"state": "none", "said": "", "address": None, "addon": False, "problem": None}


def _number(name):
    return library.number_of(name) if name else None


def tree_row(t, tallest):
    """One tree of `now`."""
    s, d, link, st = t.string, t.desired, t.link, t.standing
    if d is None or d == "saved":              # nobody's but its own: a person's choice in the app, or its saved look
        on, look, wanted = True, (link.fallback if d == "saved" else None), None
    else:
        on, look, wanted = d.look is not None, (t.look if d.look is not None else None), d.look
    own = t.own if on else None
    warning = t.warning[1] if t.warning and t.why in ("picked", "hold") and t.warning[0] == d else None
    ft = s.height_ft
    return {"name": t.name, "label": looks.label(s), "leds": s.leds, "height_ft": ft,
            "scale": round(ft / float(tallest), 4) if tallest and ft else 1,
            "on": on, "look": look, "number": _number(look), "wanted": wanted if wanted != look else None,
            "state": st.state, "until": st.until, "said": st.said, "own": own, "brightness": t.brightness,
            "connected": link.state == "ok", "problem": link.trouble(), "notes": link.notes(), "warning": warning,
            "address": link.host}


def now(player):
    """The document at `now`."""
    at, trees = player.now(), list(player.trees.values())
    tall = [t.string.height_ft for t in trees]
    rows = [tree_row(t, max(tall) if tall and all(tall) else None) for t in trees]
    table = own_words(player.settings)
    staples = player.staple_trees
    link = getattr(player, "homeassistant", None)
    for t, r in zip(trees, rows):
        r["clear_on"], r["own"] = own_lights(t, r["own"], table)
        lit, r["built_in"] = lights.doing(t, link)
        r["clear_on"] = r["clear_on"] if lit is None else lit       # the picture shows what is so, where that is known
        r["has_staples"] = t.name in staples
    problems = list(dict.fromkeys(player.all_problems()))
    if player.started and time.monotonic() - player.tick_at > STALL_S:
        problems.insert(0, "Lamplighter's clock has stopped, so the lights stand still. Start Lamplighter again.")
    return {"version": settings.version(player.settings) if player.settings else "", "setup": player.no_trees,
            "example_trees": bool(player.settings) and edits.no_trees(player.settings),
            "demo": player.demo.said() if getattr(player, "demo", None) else None,
            "home_assistant": home_assistant(player), "clock": {"date": at.date().isoformat(), "minute": at.hour * 60 + at.minute},
            "zone_known": not player.settings or settings.zone_known(player.settings),
            "zone_found": settings.found_zone(player.settings) if player.settings else None,
            "making": player.making, "finding": bool(finder_of(player).targets()), "problems": problems, "trees": rows}


_WORDS = [None, {}]


def own_words(folder):
    """book.json's own_words: a tree's built-in lights in words, read again when the file changes."""
    from lamplighter.pages import book
    if not folder:
        return {}
    key = (folder, settings.key(folder, settings.BOOK_FILE))
    if key != _WORDS[0]:
        _WORDS[:] = [key, book.own_words(book.book_settings(folder))]
    return _WORDS[1]


def own_lights(t, clear, table):
    """(whether tree `t`'s built-in lights are lit, what they do in words) for a slot's clear; a tree without: (False, "")."""
    from lamplighter.engine.program import clear_for
    from lamplighter.pages import book
    if not t.string.clear_entity:
        return False, ""
    lit, mode = clear_for(t.name, clear)
    return (mode or lit) not in (None, "off"), book.words(mode or lit, table)


def live(player, after, names):
    """The frames of `live`: 4 bytes of header length, a JSON header, then every frame in the header's order."""
    newest = player.tick - 1
    trees, blobs = [], []
    if after is None or after > newest or after < newest - 2 * looks.FPS:
        after = newest - BACK
    for t in list(player.trees.values()):
        if names is not None and t.name not in names:
            continue
        size = 3 * t.string.leds
        got = [(k, f) for k, f in list(t.recent) if after < k <= newest and len(f) == size] if t.feed is not None else []
        trees.append({"name": t.name, "leds": t.string.leds, "ticks": [k for k, _ in got]})
        blobs += [f for _, f in got]
    head = json.dumps({"tick": newest, "fps": looks.FPS, "trees": trees}).encode()
    return struct.pack(">I", len(head)) + head + b"".join(blobs)


def mine_of(folder, name, section):
    """{item: "changed" or "added"} for what the user made of one part of a settings file."""
    got = settings.changes(folder, name).get("changes", {}).get(section, {})
    have = layer.items(name, settings.starter(name) or {})[section] if got else {}
    return dict((k, "changed" if k in have else "added") for k, e in got.items() if not e.get("hidden"))


def values(folder):
    """Every setting in effect, for the settings page: {"day", "transition", "seasons", "rules", ...}."""
    def items(name):
        return layer.items(name, settings.read_file(folder, name))
    days, trans, colors = items(settings.DAYS_FILE), items(settings.TRANSITIONS_FILE), items(settings.COLORS_FILE)
    rules, mine = items(settings.RULES_FILE), mine_of(folder, settings.LOOKS_FILE, "looks")
    entries = settings.read_file(folder, settings.LOOKS_FILE)["looks"]
    return {"day": dict((k, v) for k, v in days[layer.TOP].items() if k != "note"),
            "transition": dict((k, v) for k, v in trans[layer.TOP].items() if k != "note"),
            "seasons": items(settings.SEASONS_FILE)["seasons"], "rules": list(rules["rules"].values()), "tags": rules["tags"],
            "colors": colors["colors"], "palettes": colors["palettes"], "families": colors[layer.TOP].get("families"),
            "looks": [dict(e, mine=mine.get(e["name"], "starter")) for e in entries],
            "hidden": [{"kind": c["kind"], "name": c["name"]} for c in edits.listing(folder) if c["state"] == "hidden"]}
