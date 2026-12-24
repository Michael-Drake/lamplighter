"""No test reaches a network. Every address a test's own process connects to, sends to or looks up has to be this
computer's own (127.0.0.1); anything else is refused before a byte leaves, and fails the test. The programs that tests
start are told to look for no strings."""
import ipaddress, os, sys

os.environ["LAMPLIGHTER_FIND"] = "off"
REFUSED = []           # every address refused: test_strings.py looks here
SLACK = 4 if os.environ.get("CI") else 1      # the limits on time are this much wider on a shared machine (GitHub sets CI)


def _own(host):
    if host in ("localhost", "", None):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _guard(event, args):
    if event in ("socket.connect", "socket.sendto"):
        where = args[1]
    elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
        where = (args[0].decode() if isinstance(args[0], bytes) else args[0],)
    else:
        return
    if isinstance(where, tuple) and not _own(where[0]):
        REFUSED.append(where)
        raise PermissionError("a test tried to reach %s" % (where,))


sys.addaudithook(_guard)
