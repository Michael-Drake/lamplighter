"""A pretend Twinkly string on this computer, for the tests, the demo and the timed run (tests/soak.py).

It speaks the parts of /xled/v1 that Lamplighter uses, the realtime protocol (versions 1, 2 and 3) and the discovery
answer, over real sockets: one port number, HTTP on its TCP side and the other two on its UDP side (strings/find.py).
Like a real string it holds ONE token: a login gives out a new one and the old one stops working (HTTP 401, UDP frames
ignored). A brightness write to an off string lights it in its last mode, as real strings do (wakes_on_brightness).

It can act out. When it is made: any number of bulbs, profile "RGBW", layout None (never mapped), model and firmware
of any words, `without` answers an old firmware lacks. While it runs:

    slow = 2.0             every HTTP answer takes that long
    silent = True          it takes a call and never answers
    refuse_login = True    nobody can sign in
    no_rt = True           it will not go into rt
    unplug(), plug(port)   gone from the network, and back restarted, at its old address or a new one
    restart()              unplugged and back faster than anybody looks
    intrude()              a second client logs in, as Home Assistant's own Twinkly integration would
    person_picks(mode)     somebody chooses something in the Twinkly app
    rt_seconds = 2.0       it leaves rt for its own look when no frame comes for that long, as real strings do

Every complete frame that arrives with the right token is recorded: (arrival time, bytes).
"""
import base64, json, os, socket, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from lamplighter.engine import shape

UP_AT_FIRST = 60       # s: how long it has been on when it is made, so that a restart shows in its uptime
OWN = "own"            # layout: the made-up tree shape for its number of bulbs


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False

    def handle_error(self, *a):       # a client that went away
        pass


class PretendString(object):
    def __init__(self, leds, movies=("Harvest Glow", "Classic 4"), keep=4000, profile="RGB", layout=OWN, source="3d", model=None,
                 firmware="2.9.1", family="F", rate=None, mac=None, name=None, protocol=3, without=(), port=0, listen="127.0.0.1"):
        self.leds, self.profile, self.protocol = leds, profile, protocol
        self.each = {"RGB": 3, "AWW": 3, "RGBW": 4}.get(profile, 5)      # bytes a bulb; a profile nobody knows has 5
        self.size = self.each * leds
        self.layout = [dict(p) for p in shape.cone(leds)] if layout == OWN else layout
        self.source, self.model, self.firmware, self.family = source, model or "TWS%dSTP" % leds, firmware, family
        self.rate = rate or (9 if leds == 600 else 15)
        self.mac = mac or bytes([2]) + os.urandom(5)
        self.name = name or "Twinkly_" + self.mac[3:].hex().upper()
        self.listen = listen              # its own address: another one of this computer's, in a container
        self.without = set(without)       # paths it does not have, like "/led/layout/full"
        self.token = None
        self.mode = "movie"
        self.movies = [{"id": i, "name": n} for i, n in enumerate(movies)]
        self.current = 0
        self.effect = 0
        self.frames = []          # (time, bytes) of every complete, valid frame
        self.keep = keep
        self.rejected = 0
        self.logins = 0
        self.asked = 0            # discovery questions answered
        self.brightness = 100
        self.brightness_sets = []  # every level set, in order
        self.calls = []           # every POST path, in order: [(path, body)]
        self.reads = []           # every GET path, in order
        self.last_on = "movie"    # the mode a brightness write wakes an off string into
        self.own = "movie"        # the mode it goes back to when a stream stops
        self.wakes_on_brightness = True   # False: a string that stays off
        self.slow, self.silent, self.refuse_login, self.no_rt, self.rt_seconds = 0, False, False, False, None
        self.lock = threading.Lock()
        self._parts = {}
        self.plugged = False
        self.plug(port)
        self.started -= UP_AT_FIRST

    def plug(self, port=None):
        """On the network, just started: at `port` (0: a new one), or at its last one."""
        port = self.port if port is None else port
        until = time.monotonic() + 2
        while True:
            http = _Server((self.listen, port), self._handler())
            udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                udp.bind((self.listen, http.server_address[1]))
                break
            except OSError:                 # its UDP side is somebody else's: another number
                http.server_close()
                udp.close()
                if time.monotonic() > until:
                    raise
                if port:                    # or its own, from before: some systems let it go only a moment after it was closed
                    time.sleep(0.05)
        self.http, self.udp, self.port = http, udp, http.server_address[1]
        self.udp.settimeout(0.2)
        self.token, self.started, self.last_frame = None, time.monotonic(), time.monotonic()
        if self.mode == "rt":
            self.mode = self.own
        self._stop = threading.Event()
        self.plugged = True
        threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True).start()
        threading.Thread(target=self._recv, args=(udp, self._stop), daemon=True).start()

    def unplug(self):
        if self.plugged:
            self.plugged = False
            self._stop.set()
            self.http.shutdown()
            self.http.server_close()
            self.udp.close()

    close = unplug

    def restart(self):
        with self.lock:
            self.token, self.started = None, time.monotonic()
            self.mode = self.own if self.mode == "rt" else self.mode

    @property
    def id(self):
        """What it calls itself, as Lamplighter writes it down."""
        return self.mac.hex()

    @property
    def host(self):
        """Its address, as a person would type it."""
        return "%s:%d" % (self.listen, self.port)

    def describe(self):
        """The answer of /gestalt."""
        mac = ":".join("%02x" % b for b in self.mac)
        g = {"product_name": "Twinkly", "product_code": self.model, "device_name": self.name, "hw_id": self.mac[3:].hex(), "mac": mac,
             "uuid": str(uuid.UUID(bytes=self.mac + bytes(10))).upper(),
             "uptime": str(int((time.monotonic() - self.started) * 1000)), "max_supported_led": 1200, "number_of_led": self.leds,
             "led_profile": self.profile, "bytes_per_led": self.each, "frame_rate": self.rate, "movie_capacity": 992,
             "fw_family": self.family, "code": 1000}
        return dict((k, v) for k, v in g.items() if k not in self.without)

    @property
    def addr(self):
        """(http host:port, (udp host, port)) for Player(hosts=...)."""
        return (self.host, (self.listen, self.port))

    def login(self):
        with self.lock:
            self.token = base64.b64encode(os.urandom(8)).decode()
            self.logins += 1
            return self.token

    def intrude(self):
        """Another client logs in: the Player's token stops working."""
        self.login()

    def person_picks(self, mode="movie"):
        self.login()
        self.mode = mode

    def _recv(self, udp, stop):
        while not stop.is_set():
            if self.rt_seconds and self.mode == "rt" and time.monotonic() - self.last_frame > self.rt_seconds:
                self.mode = self.own
            try:
                p, sender = udp.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            if p == b"\x01discover":
                self.asked += 1
                try:
                    udp.sendto(bytes([1, 0, 0, 127]) + b"OK" + self.name.encode() + b"\0", sender)
                except OSError:
                    pass
                continue
            tok = base64.b64encode(p[1:9]).decode()
            if p[0] != self.protocol or tok != self.token or self.mode != "rt":
                self.rejected += 1
                continue
            fr = self._frame(p)
            if fr is not None and len(fr) == self.size:
                self.last_frame = time.monotonic()
                with self.lock:
                    self.frames.append((time.monotonic(), fr))
                    if len(self.frames) > self.keep:
                        del self.frames[:len(self.frames) - self.keep]

    def _frame(self, p):
        """The whole frame that ends with packet `p`, or None."""
        if self.protocol < 3:
            return p[10:]
        parts = (self.size + 899) // 900
        self._parts[p[11]] = p[12:]
        if p[11] != parts - 1:
            return None
        fr = b"".join(self._parts.get(i, b"") for i in range(parts))
        self._parts = {}
        return fr

    def gaps(self, since=0.0):
        """Inter-arrival times of the valid frames received after `since` (monotonic)."""
        with self.lock:
            ts = [t for t, _ in self.frames if t >= since]
        return [b - a for a, b in zip(ts, ts[1:])]

    def _handler(self):
        string = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, doc):
                body = json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _path(self):
                """The call's path when it is to be answered, after the wait this string makes."""
                p = self.path.split("/xled/v1", 1)[-1]
                while string.silent and string.plugged:
                    time.sleep(0.05)
                if string.slow:
                    time.sleep(string.slow)
                if not string.plugged or string.silent:
                    self.close_connection = True
                    return None
                if p in string.without:
                    return self._send(404, {})
                return p

            def _authed(self):
                if self.headers.get("X-Auth-Token") != string.token or string.token is None:
                    self._send(401, {"code": 1104})
                    return False
                return True

            def do_GET(self):
                p = self._path()
                if p is None:
                    return None
                string.reads.append(p)
                if p == "/gestalt":
                    return self._send(200, string.describe())
                if p == "/fw/version":
                    return self._send(200, {"version": string.firmware, "code": 1000})
                if not self._authed():
                    return None
                if p == "/led/mode":
                    return self._send(200, {"mode": string.mode, "code": 1000})
                if p == "/led/layout/full":
                    flat = string.layout is None      # never mapped: the bulbs in a line
                    return self._send(200, {"source": "linear" if flat else string.source, "synthesized": flat, "code": 1000,
                                            "coordinates": [{"x": i / string.leds, "y": 0, "z": 0} for i in range(string.leds)]
                                            if flat else string.layout})
                if p == "/movies":
                    return self._send(200, {"movies": string.movies, "code": 1000})
                if p == "/movies/current":
                    return self._send(200, {"id": string.current, "code": 1000})
                if p == "/led/effects/current":
                    return self._send(200, {"effect_id": string.effect, "code": 1000})
                if p == "/led/out/brightness":
                    return self._send(200, {"mode": "enabled", "type": "A", "value": string.brightness, "code": 1000})
                return self._send(404, {})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n)
                p = self._path()
                if p is None:
                    return None
                body = json.loads(raw or b"{}")
                if p == "/login":
                    if string.refuse_login:
                        return self._send(401, {})
                    tok = string.login()
                    return self._send(200, {"authentication_token": tok, "authentication_token_expires_in": 14400,
                                            "challenge-response": "x", "code": 1000})
                if not self._authed():
                    return None
                if p == "/verify":
                    return self._send(200, {"code": 1000})
                string.calls.append((p, body))
                if p == "/led/mode":
                    if body["mode"] == "rt" and string.no_rt:
                        return self._send(200, {"code": 1101})
                    if string.mode != "off":
                        string.last_on = string.mode
                    if string.mode not in ("off", "rt"):
                        string.own = string.mode
                    string.mode, string.last_frame = body["mode"], time.monotonic()
                    string.effect = body.get("effect_id", string.effect)
                    return self._send(200, {"code": 1000})
                if p == "/led/out/brightness":
                    string.brightness = body["value"]
                    string.brightness_sets.append(body["value"])
                    if string.wakes_on_brightness and string.mode == "off":
                        string.mode = string.last_on
                    return self._send(200, {"code": 1000})
                if p == "/movies/current":
                    string.current = body["id"]
                    return self._send(200, {"code": 1000})
                return self._send(404, {})
        return H
