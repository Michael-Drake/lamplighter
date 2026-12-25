"""One connection to Home Assistant: its WebSocket API, and the one REST call that shows a state.

    https://developers.home-assistant.io/docs/api/websocket
    https://developers.home-assistant.io/docs/api/rest

One thread uses a Client. What Home Assistant sends by itself waits in `events` while an answer is waited for.
"""
import collections, http.client, json, socket, ssl, time, urllib.parse

from lamplighter.homeassistant.websocket import Gone, WebSocket

ANSWER_S = 15          # s: how long an answer may take
QUIET_S = 25           # s without a word after which Home Assistant is asked whether it is there


class Refused(Exception):
    """Home Assistant does not take the token."""


class Failed(Exception):
    """Home Assistant answered a request with an error: `code` is its word for it."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Client(object):
    def __init__(self, account, timeout=10.0):
        self.account, self.timeout = account, timeout
        self.events = collections.deque()          # (subscription, event)
        self.number, self.heard, self.asked = 0, time.monotonic(), None
        self.http = None
        self.ws = WebSocket(account.host, account.port, account.socket_path, account.tls, timeout)
        try:
            self._sign_in()
        except BaseException:
            self.close()
            raise

    def _sign_in(self):
        if self._read(self.timeout).get("type") != "auth_required":
            raise Gone("this is not Home Assistant")
        self.ws.send(json.dumps({"type": "auth", "access_token": self.account.token}))
        said = self._read(self.timeout)
        if said.get("type") == "auth_invalid":
            raise Refused()
        if said.get("type") != "auth_ok":
            raise Gone("this is not Home Assistant")
        self.version = said.get("ha_version")

    def _read(self, wait):
        """The next message as an object; {} when none came within `wait`."""
        text = self.ws.receive(wait)
        if text is None:
            return {}
        self.heard, self.asked = time.monotonic(), None
        try:
            got = json.loads(text)
        except ValueError:
            raise Gone("not JSON") from None
        return got if isinstance(got, dict) else {}

    def _send(self, what, more):
        self.number += 1
        self.ws.send(json.dumps(dict(more, id=self.number, type=what)))
        return self.number

    def _take(self, msg):
        if msg.get("type") == "event":
            self.events.append((msg.get("id"), msg.get("event") or {}))

    def call(self, what, **more):
        """Ask for `what` and wait for the answer. Failed when it is an error, Gone when none comes."""
        n, end = self._send(what, more), time.monotonic() + ANSWER_S
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise Gone("no answer")
            msg = self._read(left)
            if msg.get("id") == n and msg.get("type") == "result":
                if not msg.get("success"):
                    raise Failed((msg.get("error") or {}).get("code") or "unknown")
                return msg.get("result")
            self._take(msg)

    def act(self, action, entity, **data):
        """An action on an entity: act("light.turn_on", "light.tree", effect="Twinkle"). Its context's id."""
        domain, _, service = action.partition(".")
        got = self.call("call_service", domain=domain, service=service, service_data=data, target={"entity_id": entity})
        return ((got or {}).get("context") or {}).get("id")

    def wait(self, seconds):
        """Listen for up to `seconds`, or until something came. Gone when Home Assistant has stopped answering."""
        now = time.monotonic()
        if self.asked is not None and now - self.asked > ANSWER_S:
            raise Gone("silent")
        if self.asked is None and now - self.heard > QUIET_S:
            self._send("ping", {})
            self.asked = now
        if self.events:
            seconds = 0
        self._take(self._read(seconds))
        while self.ws._raw:                         # whatever else has come with it
            msg = self._read(0)
            if not msg:
                break
            self._take(msg)

    def _rest(self, method, entity, body=None):
        a = self.account
        for again in (True, False):
            if self.http is None:
                self.http = (http.client.HTTPSConnection if a.tls else http.client.HTTPConnection)(a.host, a.port, timeout=self.timeout)
            try:
                self.http.request(method, "%s/api/states/%s" % (a.path, urllib.parse.quote(entity)),
                                  json.dumps(body) if body is not None else None,
                                  {"Authorization": "Bearer " + a.token, "Content-Type": "application/json"})
                r = self.http.getresponse()
                r.read()
                return r.status
            except (http.client.HTTPException, OSError):       # a kept connection that was closed meanwhile is opened again
                self.http.close()
                self.http = None
                if not again:
                    raise Gone("no answer") from None

    def show(self, entity, state, attributes):
        """Put a state on show. It is only that: nothing in Home Assistant can change it, and a restart forgets it."""
        status = self._rest("POST", entity, {"state": state, "attributes": attributes})
        if status not in (200, 201):
            raise Failed("unauthorized" if status in (401, 403) else "status %d" % status)

    def unshow(self, entity):
        self._rest("DELETE", entity)

    def close(self):
        self.ws.close()
        if self.http is not None:
            self.http.close()


def why(e, host=""):
    """What a failure to connect means, in a sentence or two for the person who typed the address of that host."""
    if isinstance(e, Refused):
        return "Home Assistant did not accept that token. Make a new one there and paste it here."
    if isinstance(e, ssl.SSLCertVerificationError):
        return "Home Assistant's certificate is not one this computer trusts. Use its http:// address at home instead."
    if isinstance(e, ssl.SSLError):
        return "That address does not speak https. Try it with http:// in front."
    if getattr(e, "status", None) is not None or "not Home Assistant" in str(e):
        return "Something answered at that address, but it is not Home Assistant."
    if host == "localhost" or host.startswith("127."):
        return ("Home Assistant did not answer at that address. In a container, %s is the container itself: type the address that "
                "Home Assistant has at home, in numbers." % host)
    if isinstance(e, socket.gaierror):
        return ("Lamplighter does not find the name %s. Type Home Assistant's address in numbers, like 192.0.2.10. Home Assistant "
                "shows it under Settings, System, Network." % host)
    return "Home Assistant did not answer at that address."
