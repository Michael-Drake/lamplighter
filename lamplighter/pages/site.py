"""Lamplighter's one server: its pages, what they read, and the control API, on one port.

    ./  book  settings  look  setup     the pages (the .html files here); ./ leads to setup while there is no tree
    static/  fonts/  the icons  manifest.webmanifest
    now  live                           what is so now (now.py)
    homeassistant/lights                the lights and plugs to pick a tree's built-in lights from
    settings.json                       every setting in effect, and what the user changed
    looks  layout  frames  transition  transitions  book.json  styles.json      made by the drawing process (drawing.py)
    preview (POST)                      a look that is not saved
    state  health  and the other POSTs  the control API (api.py)

Every address a page uses is relative, and so is every one given here, so Lamplighter also works under a path of
a proxy that takes the path away. Files are read from disk for each request. guard.py says who is answered.
"""
import json, os, re, socket, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer

from lamplighter.engine import settings
from lamplighter.engine.log import log
from lamplighter.pages import guard, icons, now
from lamplighter.pages.api import PORT, Api
from lamplighter.pages.drawing import Drawing

HERE = os.path.dirname(os.path.realpath(__file__))
PAGES = {"": "trees.html", "book": "book.html", "settings": "settings.html", "look": "look.html", "setup": "setup.html"}
KINDS = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2",
         ".svg": "image/svg+xml", ".png": "image/png"}
FILE = re.compile(r"^(static|fonts)/([A-Za-z0-9_-][A-Za-z0-9._-]*)$")
DRAWN = {"looks": ("looks", ("tree",)), "layout": ("layout", ("tree",)), "frames": ("frames", ("tree", "look", "start")),
         "transitions": ("transitions", ()), "book.json": ("book", ()), "styles.json": ("styles", ()),
         "transition": ("transition", ("tree", "from", "to", "type", "seconds", "rings", "color", "brightness", "thickness",
                                       "between_color", "base_look", "base_own_lights", "gap", "ring_one", "ring_two"))}
IDLE = 30              # s: how long an open connection may say nothing
CONNECTIONS = 256      # the most at once; more are turned away
LIVE = re.compile(r"^[0-9]{1,15}$")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    request_queue_size = 64

    def __init__(self, where, handler):
        self.room = threading.BoundedSemaphore(CONNECTIONS)
        super().__init__(where, handler)

    def server_bind(self):
        TCPServer.server_bind(self)      # HTTPServer's would ask the network for this computer's name, which can take seconds
        self.server_name, self.server_port = self.server_address[:2]

    def process_request(self, request, client_address):
        if not self.room.acquire(blocking=False):
            return self.shutdown_request(request)
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.room.release()

    def handle_error(self, request, client_address):        # mostly a browser that went away
        pass


def make_handler(player, drawing, door=guard.Door()):
    api = Api(player)
    icon_made = {}

    class Handler(BaseHTTPRequestHandler):
        protocol_version, timeout = "HTTP/1.1", IDLE
        server_version, sys_version = "Lamplighter", ""
        disable_nagle_algorithm, wbufsize = True, 64 * 1024

        def log_message(self, fmt, *args):
            pass

        # -- answers --
        def _send(self, code, kind, body, cache="no-store", extra=()):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            for k, v in guard.HEADERS + tuple(tuple(e) for e in extra):
                self.send_header(k, v)
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, code, doc):
            return self._send(code, "application/json", json.dumps(doc).encode())

        def _missing(self):
            return self._json(404, {"error": "There is nothing at that address."})

        def send_error(self, code, message=None, explain=None):      # what the base class refuses by itself
            self.close_connection = True
            self._json(code, {"error": message or "That request cannot be answered."})

        def _to(self, where):
            return self._send(302, "text/plain; charset=utf-8", b"", extra=[("Location", where)])

        def _drawn(self, what, ask):
            a = drawing.ask(what, dict(ask, gzip="gzip" in (self.headers.get("Accept-Encoding") or "")))
            return self._send(a.code, a.kind, a.body, extra=a.extra)

        def _file(self, path, kind, cache="no-cache"):
            """A file as it is now; a browser that has it already is told so."""
            try:
                with open(path, "rb") as fh:
                    st, body = os.fstat(fh.fileno()), fh.read()
            except OSError:
                return self._missing()
            tag = '"%x-%x"' % (st.st_mtime_ns, st.st_size)
            if self.headers.get("If-None-Match") == tag:
                return self._send(304, kind, b"", cache, [("ETag", tag)])
            return self._send(200, kind, body, cache, [("ETag", tag)])

        # -- requests --
        def _answer(self, do):
            try:
                body = self.rfile.read(guard.length(self.headers))      # read first, so that a refusal can be heard
                path, _, query = self.path.partition("?")
                door.check(self.command, self.headers, path, self.client_address[0])
                if not path.startswith("/"):
                    raise guard.Refused(400, "That is not an address here.")
                do(path[1:], query, body)
            except guard.Refused as e:
                self.close_connection = True
                self._json(e.code, {"error": e.why})
            except (BrokenPipeError, ConnectionResetError, socket.timeout):
                self.close_connection = True
            except Exception as e:  # noqa: BLE001 - one request failed; the next is another matter
                log("pages: %s %s failed: %s: %s" % (self.command, self.path.partition("?")[0], type(e).__name__, e))
                self.close_connection = True
                self._json(500, {"error": "Lamplighter could not answer that. Its log says why."})

        def do_GET(self):
            self._answer(self._get)

        do_HEAD = do_GET

        def do_POST(self):
            self._answer(self._post)

        def _refuse(self):
            self._answer(lambda *a: self._missing())       # guard.check refuses these

        do_OPTIONS = do_PUT = do_DELETE = do_PATCH = _refuse

        def _get(self, path, query, body):
            q = dict((k, v[0]) for k, v in urllib.parse.parse_qs(query, keep_blank_values=True).items())
            if path in PAGES:
                if path == "" and player.no_trees:
                    return self._to("setup")
                return self._file(os.path.join(HERE, PAGES[path]), "text/html; charset=utf-8")
            if path.endswith("/") and path[:-1] in PAGES:
                return self._to("../" + path[:-1])          # its relative addresses would lead nowhere
            m = FILE.match(path)
            if m:
                kind = KINDS.get(os.path.splitext(path)[1])
                return self._file(os.path.join(HERE, m.group(1), m.group(2)), kind,
                                  "max-age=86400" if m.group(1) == "fonts" else "no-cache") if kind else self._missing()
            if path == "now":
                return self._json(200, now.now(player))
            if path == "live":
                after = q.get("after", "")
                names = [n for n in q["trees"].split(",") if n] if "trees" in q else None
                return self._send(200, "application/octet-stream",
                                  now.live(player, int(after) if LIVE.match(after) else None, names))
            if path in DRAWN:
                what, keys = DRAWN[path]
                ask = dict((k, q[k]) for k in keys if k in q)
                return self._drawn(what, dict(ask, no_trees=player.no_trees) if what == "book" else ask)
            if path == "homeassistant/lights":
                return self._json(*api.lights())
            if path == "settings.json":
                return self._json(*api.settings())
            if path == "state":
                return self._json(*api.state())
            if path == "health":
                return self._json(*api.health())
            if path == "manifest.webmanifest":
                return self._send(200, "application/manifest+json", json.dumps(icons.MANIFEST).encode(), "max-age=3600")
            if path in icons.SIZES:
                a = icon_made.get(path) or drawing.ask("icon", {"name": path})
                if a.code == 200:
                    icon_made[path] = a
                return self._send(a.code, a.kind, a.body, "max-age=86400" if a.code == 200 else "no-store")
            return self._missing()

        def _post(self, path, query, body):
            ask = {}
            if body:
                if not guard.is_json(self.headers):
                    return self._json(415, {"error": "Send the change as application/json."})
                try:
                    ask = json.loads(body.decode("utf-8"))
                except (ValueError, RecursionError):
                    ask = None
                if not isinstance(ask, dict):
                    return self._json(400, {"error": "A change's values are a JSON object."})
            if path == "preview":
                return self._drawn("preview", dict((k, ask[k]) for k in ("tree", "entry", "start") if k in ask))
            got = api.post(path, query, ask)
            return self._json(*got) if got is not None else self._missing()
    return Handler


def serve_http(player, port=PORT, host="127.0.0.1", names=(), proxy=None, proxy_only=False):
    """Serve `player` on threads of their own, to those guard.Door lets in. Returns the server; close() ends it and its
    drawing process."""
    drawing = Drawing(player.settings or settings.default_dir(), getattr(player, "python", None))
    srv = Server((host, port), make_handler(player, drawing, guard.Door(guard.own_names(names), proxy, proxy_only)))
    srv.drawing = drawing

    def close():
        srv.shutdown()
        srv.server_close()
        drawing.close()
    srv.close = close
    threading.Thread(target=srv.serve_forever, args=(0.1,), name="http", daemon=True).start()
    return srv
