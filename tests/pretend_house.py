"""A house for a container of Lamplighter's: pretend strings and, for the add-on, a pretend Supervisor and Home Assistant.
It runs in a container of its own beside it, so that Lamplighter reaches both over a network, as it does at home.
tests/real_packages.py copies this folder there and starts it as a file:

    python3 pretend_house.py [--strings 400,600] [--addon HOST]

    port 80      the Supervisor's Home Assistant: http://supervisor/core, for whoever has the token
    port 8123    Home Assistant as a browser sees it: / signs in, and shows the add-on's page in a frame, as its side bar does
    port 8099    what this house looks like, as JSON, for the test: the strings, and Lamplighter's controls
"""
import argparse, http.client, json, socket, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from lamplighter.strings.pretend import PretendString
from lamplighter.homeassistant.pretend import PretendHomeAssistant

SESSION = "ingress_session=a-pretend-session"
INGRESS = "/api/hassio_ingress/a-pretend-ingress-token"
FRAME = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Home Assistant</title>
<style>html, body {margin: 0; height: 100%%} body {display: flex; flex-direction: column; font: 16px system-ui}
header {background: #18bcf2; color: #002; padding: 10px} iframe {flex: 1; border: 0; width: 100%%}</style>
<header>A pretend Home Assistant</header><iframe id="panel" title="Lamplighter" src="%s/"></iframe></html>"""
# What Home Assistant and its Supervisor do not pass on, there and back
NOT_THERE = {"content-length", "content-encoding", "transfer-encoding", "accept-encoding", "connection"}
NOT_BACK = {"transfer-encoding", "content-length", "content-encoding", "connection", "server", "date"}


class Quiet(ThreadingHTTPServer):
    daemon_threads, block_on_close = True, False

    def handle_error(self, request, client_address):
        pass


def serve(port, answer):
    """answer(handler) gives (code, headers, body) for every request."""
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_GET(self):
            code, headers, body = answer(self)
            self.send_response(code)
            for k, v in headers:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        do_POST = do_HEAD = do_GET
    srv = Quiet(("", port), H)
    threading.Thread(target=srv.serve_forever, args=(0.1,), daemon=True).start()
    return srv


def home_assistant(addon):
    """Home Assistant and the Supervisor's gate behind it: a signed-in browser's requests reach the add-on under INGRESS."""
    def answer(h):
        if h.path == "/":
            cookie = SESSION + "; Path=/api/hassio_ingress/; SameSite=Strict; HttpOnly"
            return 200, [("Content-Type", "text/html"), ("Set-Cookie", cookie)], (FRAME % INGRESS).encode()
        if not h.path.startswith(INGRESS + "/"):
            return 404, [], b""
        if SESSION not in (h.headers.get("Cookie") or ""):
            return 401, [], b"401: Unauthorized"
        body = h.rfile.read(int(h.headers.get("Content-Length") or 0))
        headers = dict((k, v) for k, v in h.headers.items() if k.lower() not in NOT_THERE)
        headers.update({"X-Ingress-Path": INGRESS, "X-Forwarded-Prefix": INGRESS, "X-Hass-Source": "core.ingress",
                        "X-Forwarded-Host": h.headers["Host"], "X-Forwarded-Proto": "http", "X-Forwarded-For": h.client_address[0]})
        con = http.client.HTTPConnection(addon, 8790, timeout=100)
        try:
            con.request(h.command, h.path[len(INGRESS):], body or None, headers)
            r = con.getresponse()
            return r.status, [(k, v) for k, v in r.getheaders() if k.lower() not in NOT_BACK], r.read()
        except OSError:
            return 502, [], b"502: Bad Gateway"
        finally:
            con.close()
    return answer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strings", default="400,600")
    ap.add_argument("--addon")
    a = ap.parse_args()
    me = socket.gethostbyname(socket.gethostname())
    strings = [PretendString(int(n), listen=me, keep=10) for n in a.strings.split(",")]
    ha = PretendHomeAssistant(80, listen=me) if a.addon else None
    if ha:
        ha.add("switch.window_plug")
        serve(8123, home_assistant(a.addon))

    def look(h):
        doc = {"strings": [{"host": s.host, "leds": s.leds, "mode": s.mode, "brightness": s.brightness, "logins": s.logins,
                            "frames": len(s.frames), "last": s.last_frame} for s in strings],
               "controls": dict((e, ha.state(e)) for e in ha.ours()) if ha else {}, "sign_ins": ha.sign_ins if ha else 0}
        if h.command == "POST" and ha:                    # {"action", "entity", ...}: a person's action in Home Assistant
            ask = json.loads(h.rfile.read(int(h.headers.get("Content-Length") or 0)))
            ha.act(ask.pop("action"), ask.pop("entity"), **ask)
        return 200, [("Content-Type", "application/json")], json.dumps(doc).encode()
    serve(8099, look)
    threading.Event().wait()


if __name__ == "__main__":
    main()
