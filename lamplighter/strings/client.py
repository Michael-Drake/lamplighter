"""The HTTP calls to one string over its local interface (/xled/v1), and what goes wrong in plain words.

A string accepts ONE login token at a time: a new login anywhere ends the one before. Only gestalt and the
firmware version can be read without one. docs/strings.md says where each call is described.

The calls go straight to the string: never through a proxy, and never on to another address it may name.
"""
import base64, json, os, socket, urllib.error, urllib.request

ANSWER_MAX = 4 * 1024 * 1024      # the largest answer read: a bulb map of 2,000 bulbs is about 150 KB
OK = 1000                         # the "code" of an answer that worked


class StringError(Exception):
    """Something is wrong with a string. `kind`: away, slow, refused, other (another string answers there) or
    strange; the text is for the person."""

    def __init__(self, kind, words):
        super().__init__(words)
        self.kind = kind


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay())


def explain(e, host):
    """Any error of a call to the string at `host` -> StringError."""
    if isinstance(e, StringError):
        return e
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return StringError("refused", "The string at %s refuses to let Lamplighter sign in. Close the Twinkly app; if that does "
                               "not help, unplug the string for ten seconds. Lamplighter keeps trying." % host)
        return StringError("strange", "The string at %s answered with an error (HTTP %d). Lamplighter keeps trying." % (host, e.code))
    if isinstance(e, socket.timeout):               # it took the call and did not answer in time
        return StringError("slow", "The string at %s is very slow to answer. It may be far from the Wi-Fi. "
                           "Lamplighter keeps trying." % host)
    if not isinstance(e, OSError):
        return StringError("strange", "What answers at %s does not answer like a Twinkly string. Check the address." % host)
    return StringError("away", "No answer from the string at %s. Is it plugged in and on the Wi-Fi? Lamplighter keeps trying." % host)


class Client(object):
    def __init__(self, host, timeout=30):
        self.timeout = timeout
        self.token = None
        self.may = None                   # asked before each call, when it is there: no call goes out unless it says so
        self.at(host)

    def at(self, host):
        """Talk to the string at another address."""
        self.host = host
        self.base = "http://%s/xled/v1" % host
        self.token = None

    def req(self, path, body=None, raw=False, method=None):
        if self.may is not None and not self.may():
            raise StringError("away", "Lamplighter has stopped, so it calls the string at %s no more." % self.host)
        data = None
        headers = {}
        if body is not None:
            data = body if raw else json.dumps(body).encode()
            headers["Content-Type"] = "application/octet-stream" if raw else "application/json"
        if self.token:
            headers["X-Auth-Token"] = self.token
        r = urllib.request.Request(self.base + path, data=data, headers=headers,
                                   method=method or ("POST" if data is not None else "GET"))
        try:
            with OPENER.open(r, timeout=self.timeout) as answer:
                got = json.loads(answer.read(ANSWER_MAX))
        except urllib.error.HTTPError as e:
            e.close()
            raise
        if not isinstance(got, dict):
            raise ValueError("%s: not an object" % path)
        return got

    def login(self):
        """Log in (challenge, then verify) and keep the token. Returns it."""
        self.token = None
        ch = base64.b64encode(os.urandom(32)).decode()
        r = self.req("/login", {"challenge": ch})
        if len(base64.b64decode(r["authentication_token"])) != 8:
            raise ValueError("a token is 8 bytes")
        self.token = r["authentication_token"]
        try:
            self.req("/verify", {"challenge-response": r["challenge-response"]})
        except Exception:
            self.token = None
            raise
        return self.token

    # -- what it is --
    def gestalt(self):
        """What the string says of itself. Needs no login."""
        return self.req("/gestalt")

    def firmware(self):
        """The firmware's version, like "2.9.1". Needs no login."""
        return str(self.req("/fw/version").get("version") or "")[:20]

    def layout(self):
        """The bulb map as the string holds it."""
        return self.req("/led/layout/full")

    # -- what it does --
    def mode(self):
        return self.req("/led/mode").get("mode")

    def set_mode(self, mode):
        return self.req("/led/mode", {"mode": mode})

    def movies(self):
        return self.req("/movies").get("movies", [])

    def brightness(self):
        """The string's own brightness, 0-100 (mode "disabled" is full brightness)."""
        r = self.req("/led/out/brightness")
        return 100 if r.get("mode") == "disabled" else r.get("value")

    def set_brightness(self, level):
        """Set the string's own brightness, 0-100: it dims the stream and a saved movie alike."""
        return self.req("/led/out/brightness", {"mode": "enabled", "type": "A", "value": int(level)})

    def _maybe(self, fn, *a):
        """A call this string's firmware may not have: None when it does not."""
        try:
            return fn(*a)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise
            return None

    def snapshot(self):
        """What the string is doing now, for restore(): {"mode", "movie", "effect", "brightness"}, each but the
        mode only when it can be read. None in "rt": what a stream replaced cannot be read any more."""
        mode = self.mode()
        if mode == "rt" or not isinstance(mode, str):
            return None
        out = {"mode": mode}
        where = {"movie": ("/movies/current", "id", "movie"), "effect": ("/led/effects/current", "effect_id", "effect")}.get(mode)
        if where:
            got = (self._maybe(self.req, where[0]) or {}).get(where[1])
            if isinstance(got, int):
                out[where[2]] = got
        level = self._maybe(self.brightness)
        if isinstance(level, int) and 0 <= level <= 100:
            out["brightness"] = level
        return out

    def restore(self, was):
        """Put the string back on what snapshot() read. True when it says that it took it. The brightness first: a
        write of it wakes a string that is off."""
        if "brightness" in was:
            self._maybe(self.set_brightness, was["brightness"])
        mode = was["mode"]
        if mode == "movie" and "movie" in was:
            self._maybe(self.req, "/movies/current", {"id": was["movie"]})
        if mode == "effect" and "effect" in was:
            self._maybe(self.req, "/led/mode", {"mode": mode, "effect_id": was["effect"]})
        else:
            self._maybe(self.set_mode, mode)
        return self.mode() == mode
