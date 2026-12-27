"""Finding strings on the network, and reading the one at an address a person typed.

A string answers the nine bytes "\\x01discover", sent to UDP port 5555, with its address, "OK" and its name. They are
sent to everyone on the network (a broadcast), which does not get out of most containers or into another network: a
typed address always works. LAMPLIGHTER_FIND says where to ask instead: addresses with commas between them, or "off".

An address is host or host:port. A real string has its three jobs on ports 80, 5555 and 7777. A string at host:port
(a pretend one) has all three on that one port.
"""
import ipaddress, os, re, socket, threading, time

from lamplighter.engine import trees
from lamplighter.strings import about
from lamplighter.strings.client import Client, StringError, explain

ASK = b"\x01discover"
PORT = 5555
EVERYONE = "255.255.255.255"
WAIT = 2.0             # s: answers are waited for this long, and asked for three times in it
FOUND_MAX = 64         # the most strings one search reads
NOTHING = ("No Twinkly string answered. Check that the strings are plugged in and on the same Wi-Fi network as Lamplighter. "
           "You can always type a string's address: the Twinkly app shows it in the string's device details.")
OFF = "Looking for strings is turned off. Type a string's address: the Twinkly app shows it in the string's device details."


def tidy(typed):
    """An address as a person types or pastes it -> "192.0.2.10" or "192.0.2.10:8080". ValueError in plain words."""
    words = typed.strip() if isinstance(typed, str) else ""
    m = re.match(r"^(?:https?://)?([\w.-]{1,253})(?::(\d{1,5}))?(?:/.*)?$", words, re.I | re.S)
    if not m:
        raise ValueError("Type the string's address, like 192.0.2.10.")
    host, port = m.groups()
    if not re.match(r"^\d+(\.\d+){3}$", host):
        if re.match(r"^[\d.]+$", host):
            raise ValueError('"%s" is not a whole address. It has four numbers, like 192.0.2.10.' % host)
        try:
            host = socket.gethostbyname(host)
        except (OSError, UnicodeError):
            raise ValueError('Nothing on this network is called "%s". Type the address in numbers, like 192.0.2.10.' % host)
    out = host if port in (None, "80") else "%s:%s" % (host, port)
    try:
        trees.reach(out)
    except ValueError:
        raise ValueError('"%s" is not an address. Each of its four numbers is 0 to 255.' % out)
    return out


def _loopback(host):
    return ipaddress.ip_address(trees.reach(host)[1][0]).is_loopback


def answer(data, sender):
    """One answer to ASK -> the address the string is at, or None. The sender's address is used, not the one inside."""
    if len(data) < 8 or data[4:6] not in (b"OK", b"\x79\x75") or data[-1:] != b"\0":
        return None
    return sender[0] if sender[1] == PORT else "%s:%d" % sender


class Finder(object):
    """Where to ask for strings. `targets`: addresses, [] for nowhere; None: LAMPLIGHTER_FIND, else everyone."""

    def __init__(self, targets=None, wait=WAIT):
        self.given, self.wait = targets, wait
        self.lock = threading.Lock()
        self.seen, self.seen_at = {}, None         # {id: address} of the last search, for where()

    def targets(self):
        if self.given is not None:
            return list(self.given)
        said = os.environ.get("LAMPLIGHTER_FIND", "").strip()
        if said.lower() in ("off", "no", "0"):
            return []
        return [t.strip() for t in said.split(",") if t.strip()] or [EVERYONE]

    def ask(self, over=lambda: False):
        """The addresses of the strings that answer, in order. `over` says when to ask no more."""
        to = []
        for t in self.targets():
            host, _, port = t.partition(":")
            to.append((host, int(port or PORT)))
        found = {}
        if not to:
            return []
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            start, sent = time.monotonic(), 0
            while time.monotonic() - start < self.wait and len(found) < FOUND_MAX and not over():
                if time.monotonic() - start >= sent * self.wait / 4 and sent < 3:
                    for where in to:
                        try:
                            s.sendto(ASK, where)
                        except OSError:             # no network there now
                            pass
                    sent += 1
                s.settimeout(max(0.01, min(self.wait / 8, start + self.wait - time.monotonic())))
                try:
                    data, sender = s.recvfrom(512)
                except OSError:
                    continue
                got = answer(data, sender)
                if got:
                    found[got] = True
        return sorted(found, key=lambda a: (ipaddress.ip_address(a.partition(":")[0]), a))

    def where(self, string_id, was, over=lambda: False):
        """The address the string `string_id` is at now, or None. `was` is its last one. Strings that go missing
        together share one search. `over` says when nobody waits for the answer any more."""
        if self.given is None and self.targets() == [EVERYONE] and _loopback(was):
            return None                           # a pretend string on this computer: nobody else can have it
        with self.lock:
            if self.seen_at is None or time.monotonic() - self.seen_at > 5 * self.wait:
                self.seen = {}
                for host in self.ask(over):
                    if over():
                        break
                    try:
                        self.seen[about.who(Client(host, timeout=3)).id] = host
                    except Exception:  # noqa: BLE001 - whatever answers there, it is not the one looked for
                        pass
                self.seen_at = None if over() else time.monotonic()
            return self.seen.get(string_id)


DEFAULT = Finder()


def read(host, timeout=10, taken=()):
    """(address, About) of the string at an address a person typed. ValueError: why not, in plain words. One whose id is
    in `taken` is a tree already: it is not signed in to, which would take the stream from the tree that plays on it, so
    its map is left UNREAD."""
    host = tidy(host)
    try:
        client = Client(host, timeout=timeout)
        a = about.who(client) if taken else None
        return host, a if a is not None and a.id in taken else about.look(client)
    except Exception as e:  # noqa: BLE001 - anything may answer at a typed address
        raise ValueError(str(explain(e, host)).replace(" Lamplighter keeps trying.", ""))


def _row(host, taken):
    try:
        host, a = read(host, taken=taken)
    except ValueError as e:
        return {"host": host, "problem": str(e)}
    return {"host": host, "id": a.id, "name": a.name, "model": a.model, "leds": a.leds, "colors": a.colors, "fps": a.fps,
            "firmware": a.firmware, "mapped": a.map is not None, "notes": about.notes(a), "tree": taken.get(a.id), "problem": None}


def survey(finder=None, hosts=(), taken=None):
    """What a page shows a person who looks for strings: {"strings": [...], "said": words or None}. `hosts` are read
    too, or alone when the finder is None; `taken` is {id: tree name} of the strings that are trees already."""
    asked = finder.ask() if finder else []
    rows = [None] * len(list(dict.fromkeys(list(hosts) + asked)))
    every = list(dict.fromkeys(list(hosts) + asked))

    def one(i):
        rows[i] = _row(every[i], taken or {})
    jobs = [threading.Thread(target=one, args=(i,), daemon=True) for i in range(len(every))]
    for j in jobs:
        j.start()
    for j in jobs:
        j.join()
    said = None if rows or finder is None else (NOTHING if finder.targets() else OFF)
    return {"strings": rows, "said": said}


def fields(a, host):
    """What trees.json says of a tree on this string (engine/edits.py add_tree), but its bulb map."""
    return {"host": host, "id": a.id, "leds": a.leds, "fps": a.fps, "movie_frames": a.movie_frames, "device": a.device}


__all__ = ["DEFAULT", "Finder", "StringError", "fields", "read", "survey", "tidy"]
