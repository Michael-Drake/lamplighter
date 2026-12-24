"""The example's tastes as the pretend trees' own, for the tests of themes and staples: a Cedar that leans red, a
Spruce that carries gold, and a Fir with some of each."""
import json, os

from lamplighter.engine import settings

ORDER = ("cedar", "spruce", "fir")         # who gets the example's first, second and third taste


def give(folder):
    """Write them into the whole settings folder `folder`."""
    tastes = dict(zip(ORDER, settings.starter("example.json")["tastes"]))
    for name in ("trees.json", "days.json"):
        path = os.path.join(folder, name)
        with open(path) as fh:
            doc = json.load(fh)
        if name == "trees.json":
            for t in doc["trees"]:
                if "theme" in tastes[t["name"]]:
                    t["theme"] = tastes[t["name"]]["theme"]
        else:
            doc["staples"].update((t, v["staples"]) for t, v in tastes.items())
        with open(path, "w") as fh:
            json.dump(doc, fh, indent=1)
