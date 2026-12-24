"""The real program on pretend strings, to try the pages on.

    python3 -m tests.home [--port 8790] [--trees N] [--new] [--strings 2] [--prefix /some/path] [--hour 19]
                          [--home-assistant [connected]]

--trees N    that many trees (default 3); from the sixth on one has a very long name
--new        no tree yet, and --strings pretend strings that a search finds
--prefix     also at port + 100 under that path, through a proxy that takes the path away
--home-assistant   also a pretend Home Assistant at port + 200, with a plug and two lights; `connected`: signed in to already
--hour       the hour it is there when it starts (default 19: at night the schedule has the trees off)
"""
import argparse, http.client, signal, threading
from http.server import BaseHTTPRequestHandler

from lamplighter.demo import PretendHome, at_hour  # noqa: F401 - at_hour is for whoever runs a home
from lamplighter.pages.site import Server
import tests  # noqa: F401 - keeps this process on this computer

LIGHTS = ({"clear_entity": "switch.fir_lights"}, {"clear_entity": "light.spruce_lights", "clear_modes": True}, {})
NAMES = ["Fir", "Spruce", "Cedar", "Window tree", "Porch tree", "Averyveryverylongtreenamewithoutanyspaces"[:40], "Little tree"]


def some_trees(n):
    """`n` trees to add, all sorts of them."""
    names = NAMES + ["Tree %d" % i for i in range(len(NAMES) + 1, n + 1)]
    return [dict({"label": names[i], "leds": (400, 600, 250)[i % 3], "height_ft": (6, 10, 8, 4)[i % 4]}, **LIGHTS[i % 3])
            for i in range(n)]


def proxy(prefix, port, to):
    """A small proxy at `port`: /prefix/x is x at port `to`. Returns its server."""
    prefix = "/" + prefix.strip("/") + "/"

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _pass(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if not self.path.startswith(prefix):
                self.send_response(404)
                self.send_header("Content-Length", "0")
                return self.end_headers()
            headers = dict((k, v) for k, v in self.headers.items() if k.lower() not in ("host", "connection"))
            headers.update({"Host": "127.0.0.1:%d" % to, "X-Forwarded-Host": self.headers.get("Host", "")})
            con = http.client.HTTPConnection("127.0.0.1", to, timeout=100)
            con.request(self.command, self.path[len(prefix) - 1:], body or None, headers)
            r = con.getresponse()
            data = r.read()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in ("connection", "server", "date"):
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)
            con.close()

        do_GET = do_POST = do_OPTIONS = _pass
    srv = Server(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, args=(0.1,), daemon=True).start()
    return srv


def main():
    ap = argparse.ArgumentParser(prog="python3 -m tests.home", description="Lamplighter on pretend strings.")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--trees", type=int, default=3)
    ap.add_argument("--new", action="store_true")
    ap.add_argument("--strings", type=int, default=2)
    ap.add_argument("--prefix")
    ap.add_argument("--home-assistant", nargs="?", const="there", choices=("there", "connected"))
    ap.add_argument("--hour", type=int, default=19, choices=range(24))
    a = ap.parse_args()
    at_hour(a.hour)
    spare = [(400, 600, 250)[i % 3] for i in range(a.strings)] if a.new else []
    home = PretendHome(trees=[] if a.new else some_trees(a.trees), spare=spare, port=a.port, wait=False)
    print("open %s" % home.url, flush=True)
    for s in home.spare:
        print("a string to add: %s" % s.host, flush=True)
    front = proxy(a.prefix, a.port + 100, a.port) if a.prefix else None
    if front:
        print("and http://127.0.0.1:%d/%s/" % (a.port + 100, a.prefix.strip("/")), flush=True)
    if a.home_assistant:
        from lamplighter.homeassistant.pretend import TOKEN, PretendHomeAssistant
        ha = PretendHomeAssistant(a.port + 200)
        ha.add("switch.window_plug")
        modes = ["Steady warm white", "Steady multicolor", "Twinkle warm white", "Slow fade", "Demo"]
        ha.add("light.garland", effect_list=modes, effect="Demo")
        ha.add("light.cabin_lamp", effect_list=["rainbow", "off"])
        print("a pretend Home Assistant: %s token %s" % (ha.address, TOKEN), flush=True)
        if a.home_assistant == "connected":
            home.homeassistant.connect(ha.address, TOKEN)
    done = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: done.set())
    try:
        done.wait()
    finally:
        if front:
            front.shutdown()
        home.close()


if __name__ == "__main__":
    main()
