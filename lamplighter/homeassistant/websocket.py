"""A small WebSocket client (RFC 6455): text messages over a plain or TLS connection, and nothing else.

Python's standard library has none, and Lamplighter needs no other package. One thread uses a WebSocket at a time.
"""
import base64, hashlib, os, socket, ssl, struct, time

MESSAGE_MAX = 64 * 1024 * 1024       # a large home's list of entities is a few megabytes
HEAD_MAX = 64 * 1024
MAGIC = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
TEXT, BINARY, CLOSE, PING, PONG = 1, 2, 8, 9, 10


class Gone(OSError):
    """The other side is not there, went away or does not speak this."""


class NotHere(Gone):
    """Something answered, and it is no WebSocket. `where`: the address it sends its callers to, if it does."""

    def __init__(self, status, where=None):
        super().__init__("answered with status %s" % status)
        self.status, self.where = status, where if status in ("301", "302", "307", "308") else None


class WebSocket(object):
    def __init__(self, host, port, path, tls=False, timeout=10.0):
        self.timeout, self._raw, self._parts = timeout, bytearray(), []
        self.sock = socket.create_connection((host, port), timeout)
        try:
            if tls:
                self.sock = ssl.create_default_context().wrap_socket(self.sock, server_hostname=host)
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._shake("[%s]" % host if ":" in host else host, port, path, tls)
        except BaseException:
            self.close()
            raise

    def _shake(self, host, port, path, tls):
        key = base64.b64encode(os.urandom(16))
        where = host if port == (443 if tls else 80) else "%s:%d" % (host, port)
        self.sock.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
                           "Sec-WebSocket-Version: 13\r\n\r\n" % (path, where, key.decode())).encode("ascii"))
        end = time.monotonic() + self.timeout
        while b"\r\n\r\n" not in self._raw:
            if len(self._raw) > HEAD_MAX or not self._more(end - time.monotonic()):
                raise Gone("no answer")
        head, _, rest = bytes(self._raw).partition(b"\r\n\r\n")
        self._raw = bytearray(rest)
        lines = head.decode("latin-1").split("\r\n")
        said = dict((k.strip().lower(), v.strip()) for k, _, v in (x.partition(":") for x in lines[1:]))
        status = (lines[0].split(" ") + ["", ""])[1]
        if status != "101" or said.get("sec-websocket-accept") != base64.b64encode(hashlib.sha1(key + MAGIC).digest()).decode():
            raise NotHere(status, said.get("location"))

    def _more(self, wait):
        """Read what has come, waiting up to `wait` seconds. False: nothing did."""
        try:
            self.sock.settimeout(max(0.001, wait))
            got = self.sock.recv(256 * 1024)
        except (socket.timeout, ssl.SSLWantReadError):
            return False
        if not got:
            raise Gone("closed")
        self._raw += got
        return True

    def _frame(self):
        """The next whole frame as (last, kind, bytes), or None when it is not all there yet."""
        raw = self._raw
        if len(raw) < 2:
            return None
        size, at = raw[1] & 127, 2
        if raw[1] & 128 or raw[0] & 0x70:
            raise Gone("a frame that a server does not send")
        if size > 125:
            at = 4 if size == 126 else 10
            if len(raw) < at:
                return None
            size = struct.unpack(">H" if at == 4 else ">Q", raw[2:at])[0]
        if size + sum(map(len, self._parts)) > MESSAGE_MAX:
            raise Gone("a message too large to read")
        if len(raw) < at + size:
            return None
        got = bool(raw[0] & 128), raw[0] & 15, bytes(raw[at:at + size])
        del raw[:at + size]
        return got

    def receive(self, wait):
        """The next message (str), or None when none is complete within `wait` seconds. Gone when the other side is."""
        end = time.monotonic() + wait
        while True:
            f = self._frame()
            if f is None:
                left = end - time.monotonic()
                if left <= 0 or not self._more(left):
                    return None
                continue
            last, kind, body = f
            if kind == PING:
                self._send(PONG, body)
            elif kind == CLOSE:
                raise Gone("closed")
            elif kind != PONG:
                self._parts.append(body)
                if last:
                    whole, self._parts = b"".join(self._parts), []
                    return whole.decode("utf-8", "replace")

    def send(self, text):
        self._send(TEXT, text.encode("utf-8"))

    def _send(self, kind, body):
        n, mask = len(body), os.urandom(4)
        head = struct.pack(">BB", 128 | kind, 128 | n) if n < 126 else struct.pack(">BBH", 128 | kind, 254, n) if n < 65536 \
            else struct.pack(">BBQ", 128 | kind, 255, n)
        pad = (mask * (n // 4 + 1))[:n]
        hidden = (int.from_bytes(body, "big") ^ int.from_bytes(pad, "big")).to_bytes(n, "big")
        self.sock.settimeout(self.timeout)
        self.sock.sendall(head + mask + hidden)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass
