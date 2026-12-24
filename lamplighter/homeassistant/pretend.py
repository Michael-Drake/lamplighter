"""A pretend Home Assistant on 127.0.0.1, for the demo (demo.py) and the tests: as much of
its WebSocket and REST API as Lamplighter uses, over real sockets.

It behaves as release 2026.12 was seen to (tests/real_home_assistant.py proves the same on a real one). Every request is
kept in `asked`; a wrong token, a person who is no administrator, missing helpers, silence and a restart can be acted out.
"""
import base64, hashlib, json, re, socket, struct, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "a-pretend-token.of-no-worth-1234567890"
HELPERS = ("input_boolean", "input_select", "input_number", "input_button")
FIRST = {"input_boolean": lambda i: "off", "input_select": lambda i: i["options"][0], "input_number": lambda i: str(i["min"]),
         "input_button": lambda i: "unknown"}


class PretendHomeAssistant(object):
    def __init__(self, port=0, token=TOKEN, listen="127.0.0.1"):
        self.token, self.admin, self.helpers_on, self.running, self.silent = token, True, True, True, False
        self.lock, self.listen = threading.RLock(), listen
        self.states, self.items, self.devices, self.entries = {}, dict((d, {}) for d in HELPERS), [], []
        self.registry = {}                    # entity -> {"platform", "unique_id"}
        self.asked, self.sign_ins, self.links, self.count, self.port = [], 0, [], 0, port
        self.fails = {}                       # an action that fails -> the code it fails with
        self.start()

    # -- what a test does --
    def add(self, entity, state="off", **attributes):
        with self.lock:
            name = entity.partition(".")[2].replace("_", " ").title()
            self.states[entity] = {"s": state, "a": dict({"friendly_name": name}, **attributes)}
        self._tell(entity, {"a": {entity: self._short(entity)}})

    def drop(self, entity):
        with self.lock:
            self.states.pop(entity, None)
        self._tell(entity, {"r": [entity]})

    def state(self, entity):
        s = self.states.get(entity)
        return s and s["s"]

    def name(self, entity):
        return self.states[entity]["a"].get("friendly_name")

    def ours(self):
        return sorted(e for e in self.states if "lamplighter" in e)

    def did(self, action):
        """[(entity, data)] of every time that action was asked for over the WebSocket."""
        return [(m["target"]["entity_id"], m.get("service_data") or {}) for m in list(self.asked)
                if m.get("type") == "call_service" and "%s.%s" % (m["domain"], m["service"]) == action]

    def twinkly(self, mac, title="Window string", disabled=None):
        """Its own Twinkly integration on the string with that hardware address."""
        self.entries = [{"entry_id": "e1", "title": title, "domain": "twinkly", "disabled_by": disabled, "state": "loaded"}]
        self.devices = [{"id": "d1", "name": title, "name_by_user": None, "config_entries": ["e1"], "disabled_by": None,
                         "identifiers": [["twinkly", mac]], "connections": [["mac", mac.lower()]]}]

    def act(self, action, entity, person="a-person", **data):
        """A person's action in Home Assistant."""
        return self._act(action, entity, data)

    def start(self):
        outer = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path in ("/api/websocket", "/core/websocket") and self.headers.get("Upgrade"):
                    return outer._talk(self)
                self._say(404, {})

            def _say(self, code, doc):
                body = json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _state(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.headers.get("Authorization") != "Bearer " + outer.token:
                    return self._say(401, {})
                if not outer.admin:
                    return self._say(401, {})
                entity = self.path.rpartition("/")[2]
                if self.command == "DELETE":
                    there = entity in outer.states
                    outer.drop(entity)
                    return self._say(200 if there else 404, {})
                doc, new = json.loads(body), entity not in outer.states
                outer.states[entity] = {"s": doc["state"], "a": doc["attributes"]}
                self._say(201 if new else 200, {})
            do_POST = do_DELETE = _state

        class Quiet(ThreadingHTTPServer):
            daemon_threads, block_on_close, allow_reuse_address = True, False, True

            def handle_error(self, request, client_address):
                pass
        self.server = Quiet((self.listen, self.port), H)
        self.port = self.server.server_address[1]
        self.address = "http://%s:%d" % (self.listen, self.port)
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def stop(self):
        """Go away as for a restart: helpers and their states are kept, states put on show are not."""
        self.server.shutdown()
        self.server.server_close()
        for link in list(self.links):
            link["over"] = True
            try:
                link["sock"].shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for e in [e for e in self.states if e.startswith("sensor.lamplighter")]:
            del self.states[e]

    close = stop

    # -- its side of a connection --
    def _short(self, entity):
        s = self.states[entity]
        return {"s": s["s"], "a": s["a"], "c": "c0", "lc": time.time()}

    def _talk(self, h):
        key = h.headers["Sec-WebSocket-Key"].encode() + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
        h.send_response(101)
        for k, v in (("Upgrade", "websocket"), ("Connection", "Upgrade"),
                     ("Sec-WebSocket-Accept", base64.b64encode(hashlib.sha1(key).digest()).decode())):
            h.send_header(k, v)
        h.end_headers()
        h.close_connection = True
        link = {"sock": h.connection, "lock": threading.Lock(), "subs": {}, "events": {}, "over": False}
        self._say(link, {"type": "auth_required", "ha_version": "2026.12.3"})
        got = self._hear(h.rfile, link)
        self.sign_ins += 1
        if not got or got.get("access_token") != self.token:
            return self._say(link, {"type": "auth_invalid", "message": "Invalid access token or password"})
        self._say(link, {"type": "auth_ok", "ha_version": "2026.12.3"})
        self.links.append(link)
        try:
            while not link["over"]:
                m = self._hear(h.rfile, link)
                if m is None:
                    return
                self.asked.append(m)
                if self.silent:
                    continue
                if m["type"] == "ping":
                    self._say(link, {"id": m["id"], "type": "pong"})
                    continue
                try:
                    with self.lock:
                        after = []
                        got = self._answer(link, m, after)
                    self._say(link, {"id": m["id"], "type": "result", "success": True, "result": got})
                    for doc in after:
                        self._say(link, doc)
                except KeyError as e:
                    self._say(link, {"id": m["id"], "type": "result", "success": False, "error": {"code": e.args[0], "message": ""}})
        finally:
            self.links.remove(link)

    @staticmethod
    def _hear(f, link):
        head = f.read(2)
        if len(head) < 2 or head[0] & 15 == 8:
            return None
        n = head[1] & 127
        n = struct.unpack(">H", f.read(2))[0] if n == 126 else struct.unpack(">Q", f.read(8))[0] if n == 127 else n
        mask = f.read(4)
        return json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(f.read(n))))

    @staticmethod
    def _say(link, doc):
        body = json.dumps(doc).encode()
        # in two frames when it is long, as a server may
        parts = [body[:1000], body[1000:]] if len(body) > 1000 else [body]
        out = b""
        for i, p in enumerate(parts):
            first = (128 if i == len(parts) - 1 else 0) | (1 if i == 0 else 0)
            out += struct.pack(">BB", first, len(p)) if len(p) < 126 else struct.pack(">BBH", first, 126, len(p)) if len(p) < 65536 \
                else struct.pack(">BBQ", first, 127, len(p))
            out += p
        with link["lock"]:
            try:
                link["sock"].sendall(out)
            except OSError:
                link["over"] = True

    def _tell(self, entity, event):
        for link in list(self.links):
            for sub, entities in list(link["subs"].items()):
                if entity in entities:
                    self._say(link, {"id": sub, "type": "event", "event": event})

    def _answer(self, link, m, after):
        kind = m["type"]
        domain, _, verb = kind.partition("/")
        if kind == "get_config":
            return {"state": "RUNNING" if self.running else "NOT_RUNNING"}
        if kind == "get_states":
            return [{"entity_id": e, "state": s["s"], "attributes": s["a"]} for e, s in self.states.items()]
        if kind == "subscribe_events":
            return None
        if kind == "unsubscribe_events":
            link["subs"].pop(m["subscription"])
            return None
        if kind == "subscribe_entities":
            link["subs"][m["id"]] = set(m["entity_ids"])
            after.append({"id": m["id"], "type": "event", "event": {
                "a": dict((e, self._short(e)) for e in m["entity_ids"] if e in self.states)}})
            return None
        if kind == "call_service":
            action = "%s.%s" % (m["domain"], m["service"])
            if action in self.fails:
                raise KeyError(self.fails[action])
            return {"context": {"id": self._act(action, m["target"]["entity_id"], m.get("service_data") or {}), "parent_id": None}}
        if kind == "config/entity_registry/list":
            return [dict(v, entity_id=e) for e, v in self.registry.items()]
        if kind == "config/device_registry/list":
            return self.devices
        if kind == "config_entries/get":
            return self.entries
        if domain in HELPERS and self.helpers_on:
            return self._helper(domain, verb, m)
        raise KeyError("unknown_command")

    def _helper(self, domain, verb, m):
        items = self.items[domain]
        if verb == "list":
            return list(items.values())
        if not self.admin:
            raise KeyError("unauthorized")
        fields = dict((k, v) for k, v in m.items() if k not in ("id", "type", domain + "_id"))
        if verb == "create":
            uid = re.sub(r"[^a-z0-9]+", "_", fields["name"].lower()).strip("_")
            items[uid] = dict(fields, id=uid)
            self.registry["%s.%s" % (domain, uid)] = {"platform": domain, "unique_id": uid}
            self.add("%s.%s" % (domain, uid), FIRST[domain](fields), friendly_name=fields["name"])
            return items[uid]
        uid = m[domain + "_id"]
        if uid not in items:
            raise KeyError("not_found")
        entity = next(e for e, v in self.registry.items() if (v["platform"], v["unique_id"]) == (domain, uid))
        if verb == "delete":
            del items[uid], self.registry[entity]
            self.drop(entity)
            return None
        items[uid] = dict(fields, id=uid)
        self.states[entity]["a"]["friendly_name"] = fields["name"]
        return items[uid]

    def _act(self, action, entity, data):
        with self.lock:
            self.count += 1
            context, s = "c%d" % self.count, self.states.get(entity)
            if s is None or s["s"] == "unavailable":
                return context
            verb, attributes = action.partition(".")[2], {}
            if verb in ("turn_on", "turn_off"):
                new = verb[5:]
                if data.get("effect"):
                    attributes = {"effect": data["effect"]}
            else:
                new = data["option"] if verb == "select_option" else str(float(data["value"])) if verb == "set_value" else \
                    "pressed %d" % self.count
            if new == s["s"] and not attributes:
                return context
            diff = {"c": context}
            if new != s["s"]:
                diff["s"] = s["s"] = new
            if attributes:
                s["a"].update(attributes)
                diff["a"] = attributes
        self._tell(entity, {"c": {entity: {"+": diff}}})
        return context
