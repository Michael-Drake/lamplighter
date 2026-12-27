"""The Player: each tree's state, its string link, and the threads that drive them, put together
from one module per job:

    store     the trees' holds, offs by hand, staples-only and brightness, kept on disk
    clock     the clock thread, the feeds it plays, and the prefetch
    standing  how each tree stands, in words
    follow    a look renamed, changed or deleted while it plays
    waves     the transitions from one show to the next
    control   the control loop: what each tree should show; start and stop
    actions   what the user asks (on, off, pick, hold, staples, program), drafts, and the state

The engine opens no connection to a string itself: Player(root, link, ...) is given `link`, called as
link(tree name, http address, udp address) once per tree (strings.link.StringLink is the real one). A link says
what its string is (about), what it was doing before (before) and where it was found (moved); control.py keeps those.
"""
import collections, datetime, os, socket, threading, time

from lamplighter.engine import library
from lamplighter.engine import looks
from lamplighter.engine import settings
from lamplighter.engine import transitions
from lamplighter.engine.actions import Actions
from lamplighter.engine.clock import Clock
from lamplighter.engine.control import Control
from lamplighter.engine.follow import Follow
from lamplighter.engine.program import settings_dir
from lamplighter.engine.programs import Programs
from lamplighter.engine.standing import Standing
from lamplighter.engine.store import BEFORE_FILE, BRIGHTNESS_FILE, HOLDS_FILE, OFFS_FILE, STAPLES_FILE, StateStore, Tree
from lamplighter.engine.waves import Waves

LEAD = 20.0            # s: render the next slot's looks this far ahead


class Player(StateStore, Clock, Waves, Control, Follow, Standing, Actions):
    def __init__(self, root, link, hosts=None, now=None, python=None, fps=looks.FPS, lead=LEAD):
        self.root = root
        self.settings = settings_dir(root)
        if self.settings:
            library.load(self.settings)          # the trees too
        self.programs = Programs(root, python=python)
        self.transitions = transitions.Reader(self.settings)
        self.transitions.refresh()
        self.drafts_path = os.path.join(root, "drafts.json")
        self._draft_errors = set()
        self.draft_why = {}       # a refused draft's name -> why (a pick or hold of it says so)
        self.draft_problems = []
        self.now = now or (lambda: settings.now(self.settings) if self.settings else datetime.datetime.now())
        self.python = python
        self.period = 1.0 / fps
        self.lead = lead
        self.lock = threading.RLock()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.link, self.hosts, self.started = link, hosts or {}, False
        self.hosts_given = bool(hosts)
        wanted, self.no_trees = self._wanted()   # no_trees: the user has none yet
        self.trees = collections.OrderedDict((name, self._tree(s)) for name, s in wanted.items())
        self.leaving = []         # (Tree, thread): the trees just removed whose strings are being given back
        self.kept_state = {}      # each state file as last read: {file: {tree: ...}}, for the trees that are gone
        self.state_problems = {}  # a file of the trees' state that could not be read -> why, in plain words
        self.others_problems = ()  # what a part outside the engine has found wrong, in plain words
        self.cues = []
        self.warm = {}            # (tree, look) -> Feed rendered ahead for the next slot
        self.tick = 0
        self.playing = []         # what the clock sends: (tree, feed, its t0, wave), as of its last look under the lock
        self.news = collections.deque()          # the clock's lines for the log, which the control loop writes
        self.tick_at = time.monotonic()
        self.late = 0             # ticks the clock had to skip (the machine stalled)
        self.slot = None
        self.source, self.problems = None, []
        self._stop = threading.Event()
        self.threads = []                        # the clock's and the control loop's
        self.poke = threading.Event()            # look now: do not wait for the next pass
        self.passed, self.begun, self.passes = threading.Condition(), 0, 0      # the control loop's passes: begun, finished
        self.began = self.ready_for = None       # when the pass going on began; the trees a pass was last finished for
        self.bri_path = os.path.join(root, BRIGHTNESS_FILE)
        self._load_brightness()
        self.holds_path = os.path.join(root, HOLDS_FILE)
        self._load_holds()
        self.staples_path = os.path.join(root, STAPLES_FILE)
        self._load_staples()
        self.offs_path = os.path.join(root, OFFS_FILE)
        self.offs_kept = {}       # {tree: {"since": ISO time}} as last written to offs.json
        self._load_offs()
        self.before_path = os.path.join(root, BEFORE_FILE)
        self._load_before()

    def _tree(self, s):
        """A Tree for string `s` (a TreeString), its link not started."""
        http, udp = self.hosts.get(s.name) or looks.trees.reach(s.host)
        t = Tree(s, self.link(s.name, http, udp))
        t.link.id = s.id
        return t
