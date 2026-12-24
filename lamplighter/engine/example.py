"""An example of per-tree tastes, turned on and off as one setting (settings/example.json).

A tree may have tastes of its own: a theme (trees.json: the colors it leans to) and staples (days.json: the looks
it plays more often, and alone on days you choose). The starter set has none. The example shows what they do:

    {"on": false, "in_step": true, "tastes": [{"name", "said", "theme": {...}, "staples": {"looks", "weight"}}, ...]}

When it is on, the first taste goes to the first tree, the second to the second, and so on; more trees than
tastes, and the rest have none. A tree's own theme or staples always win over the example's.
"""
from lamplighter.engine import settings, unknown

KEYS = {"note", "said", "on", "in_step", "tastes"}


def parse(doc):
    """example.json, checked. ValueError says what is wrong."""
    if not isinstance(doc, dict) or unknown.extra(doc, KEYS) or not isinstance(doc.get("on", False), bool) \
            or not isinstance(doc.get("in_step", False), bool) or not isinstance(doc.get("tastes"), list):
        raise ValueError('example.json is {"on": true or false, "in_step": true or false, "tastes": [...]}')
    for n, t in enumerate(doc["tastes"]):
        if not isinstance(t, dict) or unknown.extra(t, {"name", "said", "theme", "staples"}, "taste %d" % (n + 1)):
            raise ValueError('example.json taste %d: {"name", "said", "theme", "staples"}' % (n + 1))
        if "theme" in t:
            settings.parse_theme(t.get("name"), t["theme"], None)
    return doc


def tastes(folder, trees):
    """{tree: its taste} for the trees (names, in order) the example speaks for; {} when it is off or absent."""
    try:
        doc = parse(settings.read_file(folder, settings.EXAMPLE_FILE))
    except (OSError, ValueError):
        return {}                 # settings.check and settings.damaged say what is wrong with it
    return dict(zip(trees, doc["tastes"])) if doc.get("on") else {}


def over_days(folder, trees, doc):
    """A days.json document with the example's staples for the trees that have none of their own."""
    got = dict((t, v["staples"]) for t, v in tastes(folder, trees).items() if "staples" in v)
    if not got or not isinstance(doc, dict) or not isinstance(doc.get("staples", {}), dict):
        return doc
    step = settings.read_file(folder, settings.EXAMPLE_FILE).get("in_step", False)
    return dict(doc, staples=dict(dict({"in_step": step}, **got), **doc.get("staples", {})))


def state(folder):
    """{"on", "said", "tastes": [{"name", "said", "tree": the name of the tree it goes to, or None}]} for the pages."""
    from lamplighter.engine import trees
    doc = parse(settings.read_file(folder, settings.EXAMPLE_FILE))
    who = [trees.label(trees.parse_tree(t)) for t in settings.read_file(folder, settings.TREES_FILE)["trees"]]
    return {"on": doc.get("on", False), "said": doc.get("said", ""),
            "tastes": [{"name": t.get("name", ""), "said": t.get("said", ""), "tree": who[i] if i < len(who) else None}
                       for i, t in enumerate(doc["tastes"])]}
