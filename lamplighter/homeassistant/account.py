"""Which Home Assistant to use, and the token that signs in to it.

As an add-on Lamplighter is signed in by itself: the Supervisor hands it a token (SUPERVISOR_TOKEN) and passes its calls
on. Elsewhere a person types the address and a token on the settings page, and both are kept in homeassistant.json of
the data folder, a file that only the program's own user can read. The token goes nowhere but to that address: it is in
no log, page, answer or message, and a new address needs the token typed again, so nobody can have it sent elsewhere.
"""
import json, os, re, urllib.parse

FILE = "homeassistant.json"
SUPERVISOR = "http://supervisor/core"
SUPERVISOR_ENV = "SUPERVISOR_TOKEN"
PORT = 8123
TOKEN = re.compile(r"^[A-Za-z0-9._~+/=-]{8,4096}$")


class Account(object):
    """An address and its token. Never prints the token."""

    def __init__(self, address, token, addon=False):
        self.address, self.addon = address, addon
        self.token = token
        u = urllib.parse.urlsplit(address)
        self.host, self.tls = u.hostname, u.scheme == "https"
        self.port = u.port or (443 if self.tls else 80)
        self.path = u.path
        self.socket_path = self.path + ("/websocket" if addon else "/api/websocket")

    def __repr__(self):
        return "Account(%s)" % self.address


def tidy(address):
    """A typed address as http://host:port. ValueError says what is wrong with it."""
    if not isinstance(address, str) or not address.strip():
        raise ValueError("Type the address you open Home Assistant at, like http://homeassistant.local.")
    text = address.strip()
    if "://" not in text:
        text = "http://" + text
    wrong = ValueError("That is not an address. It looks like http://homeassistant.local.")
    try:
        u = urllib.parse.urlsplit(text)
        host, port = u.hostname, u.port
    except ValueError:
        raise wrong from None
    if u.scheme not in ("http", "https") or not host or not re.match(r"^[A-Za-z0-9.:_-]{1,253}$", host) or "@" in u.netloc:
        raise wrong
    if port is None:
        port = 443 if u.scheme == "https" else PORT
    host = "[%s]" % host if ":" in host else host
    return "%s://%s%s" % (u.scheme, host, "" if u.scheme == "https" and port == 443 else ":%d" % port)


def ways(address):
    """The addresses a typed one can mean. Home Assistant listens on port 8123, or on 80 when it was installed new since
    late 2026: without a port, both are tried."""
    first, text = tidy(address), address.strip()
    given = urllib.parse.urlsplit(text if "://" in text else "http://" + text).port
    return [first] if given or first.startswith("https:") else [first, first[:first.rindex(":")] + ":80"]


def moved(account, where):
    """The same Home Assistant at the address it sends its callers to, or None. Newer ones listen on port 80 and only send
    callers of port 8123 there. The token goes to the host a person typed and no other, and never from https back to http."""
    try:
        u = urllib.parse.urlsplit(where or "")
        host, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        return None
    end = "/api/websocket"
    if (account.addon or host != account.host or u.scheme not in ("http", "https") or not u.path.endswith(end)
            or (account.tls and u.scheme == "http")):
        return None
    host = "[%s]" % host if ":" in host else host
    return Account("%s://%s:%d%s" % (u.scheme, host, port, u.path[:-len(end)]), account.token)


def tidy_token(token):
    """A typed token. ValueError, which never repeats it, when it cannot be one."""
    token = "".join(token.split()) if isinstance(token, str) else ""
    if not token:
        raise ValueError("Paste the token from Home Assistant.")
    if not TOKEN.match(token):
        raise ValueError("That is not a Home Assistant token. Copy the whole token and paste it again.")
    return token


def load(root, env=os.environ):
    """The account to use: the add-on's own, else the one typed, else None."""
    if env.get(SUPERVISOR_ENV):
        return Account(SUPERVISOR, env[SUPERVISOR_ENV], addon=True)
    try:
        with open(os.path.join(root, FILE), encoding="utf-8") as fh:
            doc = json.load(fh)
        return Account(tidy(doc["address"]), tidy_token(doc["token"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(root, account):
    path = os.path.join(root, FILE)
    new = path + ".new"
    try:
        os.unlink(new)                       # whoever may read an old one could read this too
    except FileNotFoundError:
        pass
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
        json.dump({"address": account.address, "token": account.token}, fh)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(new, path)


def forget(root):
    try:
        os.unlink(os.path.join(root, FILE))
    except FileNotFoundError:
        pass
