"""What may be asked of the Player over HTTP: the calls behind site.py's addresses, as (status, document).

    GET  state      what every tree is doing, in full
    GET  health     200 while the player's clock is ticking, else 500
    POST tree/<tree>/<on|off|pick|hold|staples|program>    {"look", "clear", "transition": 1-3}
    POST tree/all/<staples|program>
    POST tree/<tree|all>/brightness                        {"level": 0-100}
    POST look/<keep|drop>?name=<draft>
    POST settings/<change>   one change (engine/edits.py CALLS: save, hide, back, back-all, example, tree-add,
                             tree-change, tree-rename, tree-remove). A new tree needs its label and the string's
                             host: the string says the rest
    GET  homeassistant/lights   the lights and plugs of Home Assistant: {"lights": [{"entity", "name", "modes", "match"}]}
    POST homeassistant/connect  {"address", "token"}: sign in to it (homeassistant/link.py); the token is never given back
    POST homeassistant/forget   take the controls out of it and forget the token
    POST strings/find        look for strings on the network: {"strings": [...], "said"} (strings/find.py survey)
    POST demo/leave          end the demo and start Lamplighter for trees of one's own in its place (demo.py)
    POST strings/look        {"host": ...}: the same for the one string at an address a person typed

A tree is its short name or the name its user gave it, URL-quoted. A tree call's values may come in the query or in
a JSON body; the body wins. look takes its name from the query only.
"""
import re, time, urllib.parse

from lamplighter import __version__
from lamplighter.engine import edits, looks
from lamplighter.engine.keep import drop_draft, keep_look
from lamplighter.engine.log import log
from lamplighter.homeassistant.link import SHARED
from lamplighter.pages import now
from lamplighter.strings import find

PORT = 8790


def _why(e):
    return {"error": str(e.args[0] if e.args else e)}


class Api(object):
    def __init__(self, player):
        self.player = player

    def health(self):
        age = time.monotonic() - self.player.tick_at
        return 200 if age < 5 else 500, {"ok": age < 5, "clock_age": round(age, 3)}

    def state(self):
        st = self.player.state()
        # each tree at the top level too, for a program that reads one value at a time
        st.update(st["trees"])
        st.update(st["clear"])
        return 200, st

    def _folder(self):
        if not self.player.settings:
            raise ValueError("this player has no settings folder")
        return self.player.settings

    def settings(self):
        """Everything the settings pages show (settings.json)."""
        try:
            folder = self._folder()
            return 200, dict(edits.overview(folder), values=now.values(folder), about={
                "version": __version__, "address_hint": "Open this page on any device at home, at this computer's address."})
        except (KeyError, ValueError, TypeError, OSError) as e:
            return 400, _why(e)

    def post(self, path, query, body):
        """The answer to a POST to `path` (no slash in front), or None when nothing has that address."""
        q = dict((k, v[0]) for k, v in urllib.parse.parse_qs(query).items())
        if path in ("strings/find", "strings/look"):
            return self._strings(path, body)
        if path == "demo/leave":
            demo = getattr(self.player, "demo", None)
            if demo is None or demo.leave is None:
                return 400, {"error": "There is no demo to leave here."}
            demo.leave()
            return 200, {"ok": True}
        if path.startswith("homeassistant/"):
            return self._home_assistant(path, body)
        if path.startswith("settings/"):
            return self._change(path[len("settings/"):], body)
        m = re.match(r"^look/(keep|drop)$", path)
        if m:
            return self._draft(m.group(1), q.get("name"))
        m = re.match(r"^tree/([^/]+)/([a-z]+)$", path)
        return self._tree(urllib.parse.unquote(m.group(1)), m.group(2), q, body) if m else None

    # -- Home Assistant --
    @property
    def home(self):
        return getattr(self.player, "homeassistant", None)

    def lights(self):
        return 200, {"lights": self.home.choices() if self.home else []}

    def _home_assistant(self, path, ask):
        if path not in ("homeassistant/connect", "homeassistant/forget") or self.home is None:
            return None
        try:
            if path.endswith("connect"):
                self.home.connect(ask.get("address"), ask.get("token"))
            else:
                self.home.forget()
            return 200, self.home.status()
        except ValueError as e:
            return 400, _why(e)
        except OSError as e:
            return 400, {"error": "The sign-in could not be written down: %s." % (e.strerror or "the data folder cannot be used")}

    # -- the trees --
    def _tree(self, tree, action, q, body):
        def arg(k):   # the JSON body's value, else the query's; "" is none (a template may send it empty)
            v = body.get(k)
            v = q.get(k) if v is None or v == "" else v
            return None if v == "" else v
        try:
            if action == "brightness":
                level = arg("level")
                if level is None:
                    raise ValueError("brightness needs level=0-100")
                st = self.player.set_brightness(tree, level)
                log("api: %s brightness %s" % (tree, level))
                return 200, st
            look, clear = arg("look"), arg("clear")
            st = self.player.act(tree, action, look, clear, arg("transition"))
            log("api: %s %s %s%s" % (tree, action, look or "", (" clear %s" % clear) if clear else ""))
            return 200, st
        except (KeyError, ValueError, TypeError) as e:
            return 400, _why(e)

    # -- the settings --
    def _draft(self, what, name):
        try:
            folder = self._folder()
            if not name:
                raise ValueError("%s needs name=<draft name>" % what)
            with edits.CHANGING, self.player.lock:
                (keep_look if what == "keep" else drop_draft)(folder, name)
            log("api: %s %s" % (what, name))
            return 200, self.player.state()
        except (KeyError, ValueError, OSError) as e:
            return 400, _why(e)

    def _change(self, what, ask):
        try:
            folder, about = self._folder(), None
            if what in ("tree-add", "tree-change") and ask.get("host") is not None:
                ask, about = self._from_string(ask)
            if what in ("tree-add", "tree-change") and ask.get("clear_entity") and "clear_modes" not in ask and self.home:
                ask = dict(ask, clear_modes=self.home.modes_for(ask["clear_entity"]))      # None: the link says when it knows
            with edits.CHANGING:
                got = edits.call(folder, what, ask)
            if about is not None:
                edits.note_string(folder, got["name"], about)       # its bulb map
            log("api: settings %s %s" % (what, ask.get("name") or ask.get("tree") or ask.get("label") or ""))
            self.player.notice()
            return 200, dict(edits.overview(folder), result=got if isinstance(got, (dict, int)) else None)
        except (KeyError, ValueError, TypeError, OSError) as e:
            return 400, _why(e)

    def _taken(self):
        """{what a string calls itself: its tree's name} of the trees."""
        return dict((t.link.id, looks.label(t.string)) for t in list(self.player.trees.values()) if t.link.id)

    def _from_string(self, ask):
        """A tree's values with what its string says of itself, unless the caller said how many bulbs it has."""
        ask = dict(ask, host=find.tidy(ask["host"]))
        if ask.get("leds") is not None:
            return ask, None
        own = looks.trees.named(ask.get("tree")) if ask.get("tree") else None
        taken = dict((k, v) for k, v in self._taken().items() if own is None or v != looks.label(own))    # its own is read again
        host, about = find.read(ask["host"], taken=taken)        # may take seconds: outside every lock
        tree = taken.get(about.id)
        if tree is not None:
            raise ValueError('The string at %s is already the tree "%s".' % (host, tree))
        return dict(find.fields(about, host), **ask), about

    def _strings(self, path, ask):
        try:
            if path == "strings/find":
                got = find.survey(now.finder_of(self.player), taken=self._taken())
            else:
                host = ask.get("host")
                if getattr(self.player, "demo", None) and not str(host).strip().startswith("127."):
                    raise ValueError("This demo knows only its pretend strings. For one of your own, press \"Use your own trees\".")
                got = find.survey(None, [find.tidy(host)], self._taken())
            for s in got["strings"]:
                name = self.home.shared(s.get("id")) if self.home else None
                if name:
                    s["notes"] = [SHARED % ("this tree", name)] + list(s.get("notes") or ())
            return 200, got
        except ValueError as e:
            return 400, _why(e)
