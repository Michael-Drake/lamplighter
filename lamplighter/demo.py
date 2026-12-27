"""Lamplighter without a tree: the real program on pretend strings on this computer (127.0.0.1).

    python3 -m lamplighter demo [--port 8790]

Three trees of different heights play the starter set: one with multicolor built-in lights, one with plain ones on a
plug, one with none. A fourth string waits to be found, and a pretend Home Assistant (homeassistant/pretend.py) switches
the trees' built-in lights. It always begins at six in the evening, as the trees are off at night. Whatever is changed is gone
when it stops, and stay_here() lets nothing leave the computer.

PretendHome is the same for a test, with any trees.
"""
import datetime, ipaddress, os, shutil, sys, tempfile, time

from lamplighter import app
from lamplighter.engine import edits, library, looks, settings
from lamplighter.homeassistant import account as accounts
from lamplighter.homeassistant import lights
from lamplighter.homeassistant import link as homeassistant
from lamplighter.homeassistant.pretend import TOKEN, PretendHomeAssistant
from lamplighter.strings import find
from lamplighter.strings.pretend import PretendString

HOUR = 18
MODES = ["Steady warm white", "Steady multicolor", "Twinkle warm white", "Slow fade"]
TREES = ({"label": "Fir", "leds": 400, "height_ft": 8, "clear_entity": "light.fir_lights", "clear_modes": lights.match(MODES)},
         {"label": "Spruce", "leds": 600, "height_ft": 7, "clear_entity": "switch.spruce_plug"},
         {"label": "Cedar", "leds": 200, "height_ft": 5})
SPARE = (400,)
SAID = ("A pretend Home Assistant stands in for yours in this demo. It switches the built-in lights of Fir and Spruce, "
        "and has a lamp to try with another tree.")
RUN = "python3 -m lamplighter serve"
RUN_DOCKER = ("docker stop lamplighter-demo; docker run -d --name lamplighter --restart unless-stopped -p 8790:8790 "
              "-v lamplighter:/data ghcr.io/duckin-alabcoat/lamplighter")


class PretendHome(object):
    """The real Player and its pages on pretend strings. `trees` None: the starter set's examples; else a list of
    add_tree's values with a label ({"label", "leds", ...}), [] for none yet. `spare`: the bulbs of strings that are no tree,
    for a search to find. `wait`: until the first looks are chosen. `demo`: what `now` says of the demo (pages/now.py)."""

    def __init__(self, trees=None, spare=(), port=0, listen="127.0.0.1", names=(), wait=True, attach=homeassistant.attach, demo=None):
        self.root = tempfile.mkdtemp(prefix="pretend-home-")
        self.folder = os.path.join(self.root, "settings")
        app.start_settings(self.root)
        self.spare, self.strings, hosts = [self._string(n) for n in spare], {}, None
        if trees is None:
            self.strings = dict((n, self._string(s.leds, looks.load_layout(s))) for n, s in looks.STRINGS.items())
            hosts = dict((n, f.addr) for n, f in self.strings.items())
        for t in trees or ():
            string = self._string(t.get("leds", 400))
            entry = edits.add_tree(self.folder, host=string.host, **dict({"leds": string.leds}, **t))
            self.strings[entry["name"]] = string
        finder = find.Finder([f.host for f in list(self.strings.values()) + self.spare], wait=0.6)
        self.player = app.Player(self.root, finder=finder, hosts=hosts)
        self.player.demo = demo
        self.homeassistant = attach(self.player)
        self.site = app.serve_http(self.player, port, listen, names)
        self.url = "http://127.0.0.1:%d/" % self.site.server_address[1]
        self.player.start(wait=wait)
        self.homeassistant.start()

    @staticmethod
    def _string(leds, layout=None):
        return PretendString(leds, keep=10, **({"layout": layout} if layout else {}))

    def close(self):
        self.site.close()
        self.homeassistant.stop()
        self.player.stop(saved=False)
        for f in list(self.strings.values()) + self.spare:
            f.close()
        shutil.rmtree(self.root, ignore_errors=True)
        library.load(settings.STARTER)       # the looks and trees are one set for the whole process: not this home's any more


# ---------------------------------------------------------------- the demo ----

def _here(host):
    if host in ("localhost", "", None):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _guard(event, args):
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        where = args[1]
    elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
        where = (args[0].decode("ascii", "replace") if isinstance(args[0], bytes) else args[0],)
    else:
        return
    if isinstance(where, tuple) and not _here(where[0]):
        raise PermissionError("the demo reaches nothing outside this computer")


def stay_here():
    """From now on this process can call no other computer, whatever a person types on a page. It cannot be undone."""
    sys.addaudithook(_guard)


def at_hour(hour=HOUR):
    """Make it the start of that hour of the day for this process and those it starts, by the time zone, whatever time it is
    here. The schedule may change a look at each quarter hour, so a pick made in the next minutes stays. Returns what puts
    the zone back."""
    was = os.environ.get("TZ")

    def zone(name):
        if name is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = name
        time.tzset()
    utc = datetime.datetime.now(datetime.timezone.utc)
    behind = (utc.hour * 3600 + utc.minute * 60 + utc.second - hour * 3600 + 43200) % 86400 - 43200      # seconds: this form counts so
    zone("TRY%s%d:%02d:%02d" % ("-" if behind < 0 else "+", abs(behind) // 3600, abs(behind) // 60 % 60, abs(behind) % 60))
    return lambda: zone(was)


class DemoLink(homeassistant.Link):
    """The link to the demo's own Home Assistant: always signed in, and to no other."""

    def __init__(self, player, account):
        super().__init__(player)
        self.account, self.state = account, "connecting"

    def status(self):
        return dict(super().status(), said=SAID, address=None, addon=False, demo=True)

    def connect(self, address, token):
        raise ValueError("This is the demo: it has a pretend Home Assistant, and asks for no other.")

    def forget(self):
        raise ValueError("This is the demo: its pretend Home Assistant stays connected.")


class Demo(object):
    """The demo, running. `leave` is called when a person presses the button for trees of their own; None in a container,
    where the page shows the command that does it."""

    def __init__(self, port=0, listen="127.0.0.1", leave=None, wait=False):
        self.assistant = PretendHomeAssistant()
        self.assistant.add("light.fir_lights", effect_list=MODES, effect=MODES[0], friendly_name="Fir's built-in lights")
        self.assistant.add("switch.spruce_plug", friendly_name="Spruce's plug")
        self.assistant.add("light.garland", effect_list=MODES, effect=MODES[0])
        account = accounts.Account(accounts.tidy(self.assistant.address), TOKEN)

        def attach(player):
            player.homeassistant = DemoLink(player, account)
            return player.homeassistant
        self.leave = leave
        self.home = PretendHome(TREES, SPARE, port, listen, wait=wait, attach=attach, demo=self)

    def said(self):
        return {"command": RUN if self.leave else RUN_DOCKER, "here": self.leave is not None}

    def close(self):
        self.home.close()
        self.assistant.stop()


def main(port, listen, done, package=None, ready=lambda: None):
    """Run the demo until the event `done`. True when a person asked for trees of their own."""
    stay_here()
    back, left = at_hour(), []

    def leave():
        left.append(True)
        done.set()
    demo = Demo(port, listen, leave if package is None else None)
    ready()
    try:
        done.wait()
        if left:
            time.sleep(0.5)                 # the page hears that it worked
    finally:
        demo.close()
        back()
    return bool(left)
