"""Who may ask Lamplighter for something. There is no sign-in: the pages are for everyone on the home network, and for
nobody else. A web page somewhere on the internet, open in a browser at home, could still send requests to a home
address, so each request is looked at before anything is done:

    another name     A site can make its own name lead to a home address, and its page would then be "this site" to
                     the browser. So only names a home network has are answered: an address in numbers, localhost, a
                     name without dots, a name ending in one of HOME, and those given with --name (LAMPLIGHTER_NAMES).
    another site     A change is taken only from Lamplighter's own pages, or from a program that is no browser. A
                     browser says which it is (Origin, Sec-Fetch-Site), and a page cannot change what it says.
    other reads      What another site's page loads in the background is refused; following a link here is fine.

Behind a proxy the browser's name for the site is in X-Forwarded-Host. Another site's page cannot send that header
without asking first (OPTIONS), and nobody is ever told yes: no answer carries a header that lets another site in.

A proxy that has signed people in already (--proxy: Home Assistant's Supervisor) may pass on requests for any name, as
that is the name its owner opens it by. With --proxy-only nobody else is answered, except about
`health`, which says whether the lights are kept going and nothing more: a container's health check asks it, and Docker
may show that call with any of the computer's addresses.
"""
import ipaddress, os, re

NAMES_ENV = "LAMPLIGHTER_NAMES"
HOME = (".local", ".lan", ".home", ".internal", ".home.arpa", ".localdomain")
BODY_MAX = 256 * 1024          # the largest request read
SELF = "default-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'"
HEADERS = (("Content-Security-Policy", SELF), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "same-origin"))


class Refused(Exception):
    """A request that is not answered: its status and why, in a sentence."""

    def __init__(self, code, why):
        super().__init__(why)
        self.code, self.why = code, why


def own_names(more=()):
    """The names given for this computer, in LAMPLIGHTER_NAMES and `more`."""
    said = os.environ.get(NAMES_ENV, "").split(",") + list(more)
    return set(n.strip().rstrip(".").lower() for n in said if n.strip())


def host_of(where):
    """(name, port or "") of a Host header or the part of an Origin after "://"; None when it is neither."""
    m = re.match(r"^(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9._-]+)(?::(\d{1,5}))?$", where or "")
    if not m:
        return None
    port = m.group(2) or ""
    return m.group(1).lower().rstrip("."), "" if port in ("80", "443") else port


def known(name, names=()):
    """Whether `name` is one that a home network gives a computer."""
    try:
        ipaddress.ip_address(name.strip("[]"))
        return True
    except ValueError:
        pass
    return bool(name) and ("." not in name or name.endswith(HOME) or name in names)


def _one(headers, key):
    got = headers.get_all(key) or []
    if len(got) > 1:
        raise Refused(400, "That request says %s twice." % key)
    return got[0].strip() if got else None


class Door(object):
    """Who may come in. `names`: own_names(); `proxy`: the address of a proxy that has signed people in; `only`: nobody else."""

    def __init__(self, names=(), proxy=None, only=False):
        self.names, self.proxy, self.only = names, proxy, only

    def check(self, method, headers, path, come):
        """Refused when this request, from address `come`, may not be answered."""
        by_proxy = self.proxy is not None and come == self.proxy
        if self.only and not by_proxy and path != "/health":
            raise Refused(403, "Open Lamplighter in Home Assistant.")
        check(method, headers, None if by_proxy else self.names)


def check(method, headers, names=()):
    """Refused when the request may not be answered. `names`: own_names(), or None when any name will do."""
    if method not in ("GET", "HEAD", "POST"):
        raise Refused(403, "Lamplighter does not answer that kind of request.")
    here = host_of(_one(headers, "Host"))
    if here is None or (names is not None and not known(here[0], names)):
        raise Refused(403, "Lamplighter does not answer to that name. Open it at its address in numbers, or start it with "
                           "--name and the name you use.")
    site, origin = (_one(headers, "Sec-Fetch-Site") or "").lower(), _one(headers, "Origin")
    if method != "POST":
        if site == "cross-site" and (_one(headers, "Sec-Fetch-Mode") or "").lower() != "navigate":
            raise Refused(403, "Only Lamplighter's own pages may read that.")
        return
    if origin is not None:
        scheme, _, where = origin.partition("://")
        seen = [here] + [host_of(h.strip()) for h in (_one(headers, "X-Forwarded-Host") or "").split(",") if h.strip()]
        if scheme.lower() not in ("http", "https") or host_of(where) is None or host_of(where) not in seen:
            raise Refused(403, "Only Lamplighter's own pages may change something.")
    if site not in ("", "same-origin", "none"):
        raise Refused(403, "Only Lamplighter's own pages may change something.")


def length(headers):
    """How long the request's body is. Refused when that is not said plainly, or it is too long."""
    if headers.get_all("Transfer-Encoding"):
        raise Refused(411, "Say how long the request is.")
    said = _one(headers, "Content-Length")
    if said is None:
        return 0
    if not re.match(r"^[0-9]{1,12}$", said):
        raise Refused(400, "The request's length is not a number.")
    if int(said) > BODY_MAX:
        raise Refused(413, "A change is at most %d KB." % (BODY_MAX // 1024))
    return int(said)


def is_json(headers):
    return headers.get_content_type() == "application/json" and _one(headers, "Content-Type") is not None
