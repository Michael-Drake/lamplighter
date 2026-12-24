"""A look that is renamed, changed or deleted while a tree plays it.

A look's number never changes, so a name that is gone while its number lives on under another name was renamed: the tree
plays on without a break, and what it was asked to play or hold is known by the new name. A look whose colors or settings
were changed is drawn anew and comes in as any other look does. One that is deleted is let go: a tree that was asked to
play or hold it is back on its schedule.
"""
import json

from lamplighter.engine import layer, settings
from lamplighter.engine.look_numbers import maps
from lamplighter.engine.log import log
from lamplighter.engine.program import Setting

READS = (settings.LOOKS_FILE, settings.COLORS_FILE)


def recipes(looks_doc, colors_doc):
    """{look name: a text that changes when the look would be drawn differently}: its style and settings, those of the
    look underneath, and the named colors it uses."""
    entries = dict((e["name"], e) for e in looks_doc["looks"] if isinstance(e, dict) and isinstance(e.get("name"), str))
    named = dict(colors_doc.get("colors", {}))
    palettes = dict((k, [named.get(c, c) if isinstance(c, str) else c for c in v]) for k, v in colors_doc.get("palettes", {}).items())
    out = {}
    for name, e in entries.items():
        got, under = [e.get("style"), e.get("settings")], e
        if isinstance(e.get("settings"), dict) and isinstance(e["settings"].get("over"), str):
            under = entries.get(e["settings"]["over"], {})
            got = [e.get("style"), dict(e["settings"], over=None), under.get("style"), under.get("settings")]
        words = sorted(w.strip().lower() for w in layer.words_in(got))
        out[name] = json.dumps([got, [(w, named.get(w), palettes.get(w)) for w in words if w in named or w in palettes]], sort_keys=True)
    return out


class Follow(object):
    """The Player's part, on each control pass."""
    follow_key, look_names, look_recipes = None, {}, {}

    def _follow_looks(self):
        if not self.settings:
            return
        key = settings.key(self.settings, *READS)
        if key == self.follow_key:
            return
        try:
            doc = settings.read_file(self.settings, settings.LOOKS_FILE)
            made = recipes(doc, settings.read_file(self.settings, settings.COLORS_FILE))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return                                  # the looks read before play on
        numbers, names = maps(doc)
        first, self.follow_key = self.follow_key is None, key
        was_names, was_made = self.look_names, self.look_recipes
        self.look_names, self.look_recipes = names, made
        if first:
            return
        moved = dict((n, names[k]) for k, n in was_names.items() if k in names and names[k] != n and n not in made)
        gone = set(n for n in was_made if n not in made and n not in moved)
        redrawn = set(n for n, how in was_made.items() if moved.get(n, n) in made and made[moved.get(n, n)] != how)
        if moved or gone or redrawn:
            with self.lock:
                self._follow(moved, gone, redrawn)

    def _follow(self, moved, gone, redrawn):
        for c in list(self.cues):                   # one being made ready is made again by its new name, or as it is now
            if c.look in moved or c.look in gone or c.look in redrawn:
                c.close()
                self.cues.remove(c)
        for k in [k for k in self.warm if k[1] in moved or k[1] in gone or k[1] in redrawn]:
            self.warm.pop(k).close()

        def named(st):
            return st._replace(look=moved[st.look]) if isinstance(st, Setting) and st.look in moved else st
        held = False
        for v in self.kept_state.get("holds", {}).values():       # of trees that are gone, for when they come back
            if isinstance(v, dict) and v.get("look") in moved:
                v["look"] = moved[v["look"]]
        for t in self.trees.values():
            if t.look in redrawn and t.feed is not None:
                t.outdated = t.feed
            t.look, t.last_look = moved.get(t.look, t.look), moved.get(t.last_look, t.last_look)
            t.desired = named(t.desired)
            for k in ("override", "own_kept", "warning"):
                v = getattr(t, k)
                if v is not None:
                    setattr(t, k, (named(v[0]),) + tuple(v[1:]))
            for k in ("ask", "failed"):
                v = getattr(t, k)
                if v is not None:
                    setattr(t, k, (moved.get(v[0], v[0]),) + tuple(v[1:]))
            if t.failed is not None and t.failed[0] in redrawn:
                t.failed = None                     # as it is now it may well be drawn
            if t.last_look in gone:
                t.last_look = None
            if t.override is not None and t.override[0].look in gone:
                log("%s: %s was deleted; back on the schedule" % (t.name, t.override[0].look))
                t.override = None
            if t.hold is not None and (t.hold.look in moved or t.hold.look in gone):
                held = True
                if t.hold.look in gone:
                    log("%s: %s was deleted; back on the schedule" % (t.name, t.hold.look))
                    t.hold = t.hold_since = None
                else:
                    t.hold = named(t.hold)
        if held:
            self._save_holds()

    @staticmethod
    def _outdated(t):
        """Whether what tree `t` plays was changed since it was drawn."""
        return t.feed is not None and t.outdated is t.feed
