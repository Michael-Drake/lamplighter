"""The Player's one login to one Twinkly string (StringLink), kept by the link's own thread.

THE ONLY CLIENT. A string accepts one login token. Home Assistant's own Twinkly integration logs in again
every half minute or so, which freezes a stream, so turn that integration off for these strings: the Player
should be the only thing that logs in. A check once a second notices when somebody picks something in the
Twinkly app (the string leaves its realtime mode, "rt"), and the Player gets out of the way.

BRIGHTNESS is set on the string itself (/xled/v1/led/out/brightness), so it dims a stream and the saved look
alike. It goes over the same login, from the link's thread and never from the clock that sends frames.

GONE AND BACK. Whatever goes wrong is said in plain words (trouble()) and tried again once a second. A string that
is back, restarted or slow is taken up again by itself, and one the router has given another address is looked for by
the name it has for itself. A string is given back (give_back) as it was found.
"""
import base64, collections, threading, time, urllib.error

from lamplighter.engine.log import log
from lamplighter.engine.trees import reach
from lamplighter.strings import about, device
from lamplighter.strings.client import StringError, explain

UNSET = "unset"        # a link's want before the Player has decided anything
CHECK_EVERY = 1.0      # s: each string's mode check
CONFIRM_WAITS = (0.5, 1.5, 3.0)   # s: a set mode is read back after each; a set per wait, 3 in all (~5 s)
SLOW_TIMEOUT = 10.0    # s: how long a string that has been slow is waited for
SLOW_MAX = 5           # checks in a row that may go unanswered before the login is given up
SEARCH_AFTER = 3       # checks in a row that fail before the string is looked for at another address
SEARCH_EVERY = 15.0    # s: between two searches for one string
QUIET = 0.5            # s without a frame after which a string that left rt is taken to have done so by itself
MAP_EVERY = 300.0      # s: at most one reading of the bulb map in this time while connected
RT_AGAIN = 60.0        # s: when a string would not go into rt, until it is asked again
FIGHT = (3, 180.0)     # this many lost logins in this many seconds: somebody else keeps signing in
CHOSEN = ("effect", "color", "demo", "playlist")     # modes Lamplighter never sets: a person did


class StringLink(object):
    """The Player's one login to one string, kept by its own thread. The control side sets
    want(): "rt" (we stream), "off", "movie" (the saved look) or None (hands off: a person has it).
    A want is applied once, firmly: the mode is set, read back, and set again when the string did not
    take it, once per wait in CONFIRM_WAITS (about 5 s in all), with one log line if it never does.
    After that only "rt" is watched: a mode that leaves rt while it is ours means a person picked
    something, so `taken` is set and the string is left alone, unless it left by itself (_by_itself).
    An off is NOT watched: once confirmed it stays done, and a lost link does not apply it again, so a
    person may turn the string on by hand.

    A frame is sent only while send_lock is held and mode is "rt"; a move out of rt marks mode
    under that lock BEFORE the HTTP call, so no frame can reach a string after it is set off."""

    def __init__(self, string, host, udp_addr, timeout=3.0, every=None, finder=None):
        self.string = string
        self.tw = device.Twinkly(host, timeout=timeout, string=string)
        self.udp = udp_addr
        self.every = every or CHECK_EVERY
        self.timeout, self.finder = timeout, finder
        self.token_b = None
        self.state = "starting"
        self.mode = None
        self.fallback = None
        self.taken = False
        self.confirm_waits = CONFIRM_WAITS   # s: after each set, before the read back
        self.send_lock = threading.Lock()
        self.relogins = 0
        self.brightness = None    # the level to set (0-100), or None: leave the string's own
        self.brightness_set = None   # the level this link last set on the string (None: not since connecting)
        self.brightness_error = None
        self._want, self._epoch, self._done = UNSET, 0, -1   # UNSET: no want yet (None is hands off)
        self._ours = False
        # what the string is (strings/about.py)
        self.id = None            # what it calls itself, when that is known: another string there is not played on
        self.about = None         # what it said when it last connected
        self.wire = (3, "RGB")    # how a frame is written for it (feeds.packets)
        self._read, self._read_at = False, None    # its map is read since connecting, and when
        # what it was doing before it was taken over (Client.snapshot), for give_back; the Player keeps it on disk
        self.before = None
        self.found_after = SEARCH_AFTER
        self.moved = None         # the address it was found at after it had gone from its own
        self._fails, self._slow, self._search_at = 0, 0, 0.0
        self._error, self._refused_rt = None, None    # in plain words, for trouble()
        self._logins = collections.deque(maxlen=FIGHT[0])
        self._met = self._again_at = time.monotonic()
        self._restarted = False   # it was off and on again since it last went into rt
        self._sent_at, self._gap = time.monotonic(), 0.0       # when a frame last went out, and the longest pause
        self._stop, self._end = threading.Event(), threading.Event()
        self.tw.may = self._may
        self._poke = threading.Event()
        self.thread = threading.Thread(target=self._run, name="link-" + string, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def want(self, w):
        if w != self._want:
            self._want, self._epoch, self.taken = w, self._epoch + 1, False

    def set_brightness(self, level):
        """Ask for a level; the link's own thread sets it at once (poked), over its existing login."""
        if level != self.brightness:
            self.brightness = level
            self._poke.set()

    def stop(self):
        """The link's own thread makes no call from now on, also in the middle of a check. give_back() still can."""
        self._stop.set()
        self._poke.set()

    def end(self):
        """After stop(): nobody calls the string through this link any more, whatever is still under way."""
        self.stop()
        self._end.set()

    def _may(self):
        return not (self._end.is_set() or self._stop.is_set() and threading.current_thread() is self.thread)

    def sent(self):
        """The clock sent a frame."""
        now = time.monotonic()
        self._gap = max(self._gap, now - self._sent_at)
        self._sent_at = now

    @property
    def host(self):
        return self.tw.host

    def trouble(self):
        """What is wrong with the string now, in plain words, or None."""
        if self._error:
            return self._error
        if self.taken or self._want is None:
            return ("Somebody chose something in the Twinkly app or on the string. Lamplighter leaves it alone until the "
                    "schedule's next change.")
        if self._refused_rt:
            return self._refused_rt
        if len(self._logins) == self._logins.maxlen and time.monotonic() - self._logins[0] < FIGHT[1]:
            return ("Something else keeps signing in to this string, which makes the lights freeze for a moment. If Home Assistant's "
                    "own Twinkly integration is on for it, turn that off; close the Twinkly app.")
        return None

    def notes(self):
        """What a person should know about this string: no bulb map, a model nobody has tried."""
        return about.notes(self.about) if self.about else []

    def _login(self):
        self.tw.login()
        self.token_b = base64.b64decode(self.tw.token)
        self.relogins += 1

    def _call(self, fn, *a):
        """A call with our token; when it is refused (someone else logged in) log in again and retry once."""
        try:
            return fn(*a)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                self._logins.append(time.monotonic())
                self._read = False        # they may have made a new bulb map
                self._meet()
            self._login()
            return fn(*a)

    def _run(self):
        while not self._stop.is_set():
            self.check()
            self._poke.wait(self.every)
            self._poke.clear()

    def check(self):
        """One check of the string (the link thread's loop body)."""
        began = time.monotonic()
        try:
            self.step()
            self.state, self._fails, self._slow = "ok", 0, 0
            self._error = None
            if time.monotonic() - began < self.timeout / 2:
                self.tw.timeout = self.timeout
        except Exception as e:  # noqa: BLE001 - a lost string is retried, never fatal
            if self._stop.is_set():
                return
            why = explain(e, self.tw.host)
            self._fails += 1
            if why.kind == "slow" and self.tw.token is not None and self._slow < SLOW_MAX:
                self._slow += 1           # it is there: the stream goes on over the login it has
                self.tw.timeout = SLOW_TIMEOUT
                self._error = str(why)
                return
            if why.kind == "slow":
                self.tw.timeout = SLOW_TIMEOUT
            if self.state != "lost" or str(why) != self._error:
                log("%s string: lost (%s: %s); retrying" % (self.string, why, e))
            self.state, self._error = "lost", str(why)
            self.tw.token = None
            self._ours, self._read, self._read_at = False, False, None
            if not (self._want == "off" and self._done == self._epoch):
                self._done = -1           # applied again once back; an off already done stays done
            self.brightness_set = None    # set it again once the string is back
            if why.kind in ("away", "other", "strange"):
                self._look_for_it()

    def _look_for_it(self):
        """The router may have given the string another address: ask for it on the network, now and then."""
        if self.finder is None or self.id is None or self._fails < self.found_after or time.monotonic() < self._search_at:
            return
        self._search_at = time.monotonic() + SEARCH_EVERY
        try:
            host = self.finder.where(self.id, self.tw.host, self._stop.is_set)
        except Exception as e:  # noqa: BLE001 - no search, no harm
            log("%s string: could not look for it: %s" % (self.string, e))
            return
        if host and host != self.tw.host and not self._stop.is_set():
            log("%s string: found again at %s (it was at %s)" % (self.string, host, self.tw.host))
            with self.send_lock:
                self.tw.at(host)
                self.udp = reach(host)[1]
            self.moved = host
            self._poke.set()

    def _meet(self):
        """What the string is, and whether it is the right one: before every login, as another may be there by now."""
        try:
            a = about.who(self.tw)
        except urllib.error.HTTPError:        # it does not say what it is: play on it as it was described
            return
        if self.id and a.id and a.id != self.id:
            raise StringError("other", "Another string answers at %s. Lamplighter is looking for this tree's own string. If you "
                              "changed the string, give the tree its address again." % self.tw.host)
        was, now = self.about, time.monotonic()
        if was is not None:
            self._restarted = self._restarted or about.restarted(was.uptime, a.uptime, now - self._met)
            a = a._replace(map=was.map if was.leds == a.leds else about.UNREAD)
        self.id, self.wire, self.about, self._met = self.id or a.id, a.wire, a, now

    def _read_map(self):
        """Read the string's bulb map once it plays: after connecting, and after somebody else was signed in (the
        app may have made one), but not often: it is a big answer for a small computer."""
        if self._read or self.about is None or (self._read_at is not None and time.monotonic() - self._read_at < MAP_EVERY):
            return
        self._read, self._read_at = True, time.monotonic()
        self.about = self._call(lambda: about.with_map(self.tw, self.about))

    def step(self):
        want, epoch = self._want, self._epoch
        if want is None or self.taken:    # a person has it: signing in again would throw their app out
            self._ours, self._done = False, epoch if want is None else self._done
            try:
                if self.tw.token is not None:
                    self.mode = self.tw.mode()
                    self._apply_brightness(want)
            except urllib.error.HTTPError as e:
                if e.code != 401:
                    raise
                self.tw.token = None
            return
        if self.tw.token is None:
            self._meet()
            self._login()
        logins = self.relogins
        self.mode = self._call(self.tw.mode)
        if want is UNSET:
            return                        # the Player has not said what this string is for yet
        if epoch != self._done:
            self._apply(want, epoch)
            self._done = epoch
        elif want == "rt" and self._ours and self.mode != "rt":
            if self._by_itself(self.relogins != logins):
                log("%s string: left the stream by itself (mode %r); taking it back" % (self.string, self.mode))
                self._apply(want, epoch)
            else:
                log("%s string: mode changed to %r by someone else; leaving it to them" % (self.string, self.mode))
                self._ours, self.taken, self.before = False, True, None
        elif want == "rt" and self._refused_rt and time.monotonic() > self._again_at:
            self._apply(want, epoch)
        if self.mode == "rt":
            self._gap = 0.0               # it is still in the stream: a pause so far did no harm
        self._apply_brightness(want)
        self._read_map()

    def _by_itself(self, signed_in):
        """Whether the string left rt without a person: it was restarted, or no frame reached it for a while (a look
        still being drawn, this computer asleep) and it went back to its own look. `signed_in`: the login was gone."""
        return self._restarted or (not signed_in and max(self._gap, time.monotonic() - self._sent_at) > QUIET)

    def _firm(self, m, epoch, first=None):
        """Set mode m and read it back; set it again while it reads otherwise, one set per wait in
        confirm_waits, then one log line. A confirmation of the one command, not a watch: nothing runs after
        it. A new want (epoch) or a stop ends it early."""
        (first or self._set_mode)(m)
        for i, wait in enumerate(self.confirm_waits):
            if wait and self._stop.wait(wait):
                return
            if epoch != self._epoch:
                return
            self.mode = self._call(self.tw.mode)
            if self.mode == m:
                return
            if i + 1 < len(self.confirm_waits):
                self._set_mode(m)
        log("%s string: would not go %s (mode %s)" % (self.string, m, self.mode))

    def _set_mode(self, m, last=False):
        """Set the string's mode, unless the link was stopped (`last`: it is being given back). Leaving rt, mode is
        marked first under send_lock: a frame being sent finishes, and none is sent after, before the string is told."""
        if self._stop.is_set() and not last:
            return
        if m != "rt":
            with self.send_lock:
                self.mode = m
        self._call(self.tw.set_mode, m)
        self.mode = m

    def _apply_brightness(self, want):
        """Set the wanted level when it is not the one last set, AFTER the mode, and never on a string
        that is or should be off: a brightness write wakes an off string into its last mode.
        An off string's level waits here, unsent, until the string is next turned on. There is no new
        login unless the token was refused (401: someone else logged in). Any other refusal is logged
        and not retried until the level changes: a login a second, for a string that will never take
        the level, would freeze its stream."""
        level = self.brightness
        if level is None or level == self.brightness_set:
            return
        if want == "off" or self.mode == "off":
            return                        # kept until the string is on: a write here would light it
        try:
            try:
                self.tw.set_brightness(level)
            except urllib.error.HTTPError as e:
                if e.code != 401:
                    raise
                self._login()
                self.tw.set_brightness(level)
            self.brightness_error = None
            log("%s string: brightness %d" % (self.string, level))
        except urllib.error.HTTPError as e:
            self.brightness_error = "HTTP %s" % e.code
            log("%s string: brightness %d refused (%s); not retried until the level changes"
                % (self.string, level, self.brightness_error))
        self.brightness_set = level

    def _apply(self, want, epoch=None):
        self._ours = False
        epoch = self._epoch if epoch is None else epoch
        if want is not None and (self.before is None or self.mode in CHOSEN):
            self.before = self._call(self.tw.snapshot) or self.before
        if want == "rt":
            if self.mode != "rt":
                self._firm("rt", epoch)
            self._ours = self.mode == "rt"
            self._sent_at, self._gap, self._restarted = time.monotonic(), 0.0, False
            self._again_at = time.monotonic() + RT_AGAIN
            self._refused_rt = None if self._ours or epoch != self._epoch else (
                "This string does not take Lamplighter's pictures (it stays in its own mode, %s), so it plays its own look. "
                "Lamplighter tries again every minute." % (self.mode,))
        elif want == "off":
            if self.mode != "off":
                self._firm("off", epoch)
        elif want == "movie":
            self._firm("movie", epoch, first=lambda m: self.to_saved_look())

    def to_saved_look(self, last=False):
        """Play the string's saved look: the schedule's fallback by name when the string has it,
        else whatever movie is current."""
        if self.fallback:
            for m in self._call(self.tw.movies):
                if m.get("name") == self.fallback:
                    self._call(self.tw.req, "/movies/current", {"id": int(m["id"])})
                    break
        self._set_mode("movie", last)

    def give_back(self, wait=2.0):
        """After stop(): the string does again what it did before it was taken over; its saved look when that is not
        known or it will not. Nothing when a person has it. Returns what was done, in words."""
        if self.thread.ident is not None and self.thread is not threading.current_thread():
            self.thread.join(wait)
        if self._want is None or self.taken:
            return "left as somebody chose it"
        self.tw.timeout = wait
        if self.tw.token is None:
            self._login()
        if self.before:
            with self.send_lock:
                self.mode = self.before["mode"]       # no frame after this
            if self._call(self.tw.restore, self.before):
                said, self.before = "back to what it did before (%s)" % self.before["mode"], None
                return said
        self.to_saved_look(last=True)
        self.before = None
        return "on its saved look"
