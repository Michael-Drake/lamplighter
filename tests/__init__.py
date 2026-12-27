"""No test reaches a network. Every address a test's own process connects to, sends to or looks up has to be this
computer's own (127.0.0.1); anything else is refused before a byte leaves, and fails the test.

Nor does a program that a test starts look for strings on a network. It has to be told so, by LAMPLIGHTER_FIND in what it
is given (`off`, or addresses of this computer): a program without it is not started at all. A container gets nothing from
this process, so `docker run` and `docker create` need it among their own words, or no network at all (`--network none`).
Only Home Assistant's official image needs neither. The image decides, never the container's name.

What is refused may come from a thread that an earlier test left behind, where the error fails nobody. So each refusal is
kept with the test that ran just then and the calls that led to it (Refused), and test_strings.py asks for them."""
import collections, ipaddress, os, re, sys, threading, traceback, unittest

os.environ["LAMPLIGHTER_FIND"] = "off"
Refused = collections.namedtuple("Refused", "what test thread caller")
REFUSED = []           # every address and program refused, a Refused each: test_strings.py looks here
RUNNING = ["no test yet"]         # the test that runs; between two of them, the one that ran last
CALLS = 12             # so many calls that led to a refusal are kept, the last ones
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOLD = []              # images made over to look for nobody, by name: a command that has to stay as it is written may use them
STARTS = {"subprocess.Popen": (1, 3), "os.posix_spawn": (1, 2), "os.exec": (1, 2)}      # where its words and its environment are
DOCKER = re.compile(r"\bdocker\s+(?:-\S+\s+(?:\S+\s+)?)*?(?:(?:container\s+)?(?:run|create)\b(.*)|"
                    r"compose\b.*\b(?:up|run|create|start)\b)", re.S)
ANOTHER = re.compile(r"(ghcr\.io/home-assistant|(docker\.io/)?homeassistant)/home-assistant([:@]\S+)?")   # Home Assistant's official image
NAMING = ("--name", "--hostname", "-h", "--network", "--net", "--network-alias")       # what a container and its surroundings are called
ALONE = ("-d", "--detach", "-i", "--interactive", "-t", "--tty", "-it", "--rm", "--init")      # these take no value


def _noted(run):
    """TestCase.run, with the test's name kept in RUNNING."""
    def noted(self, result=None):
        RUNNING[0] = self.id()
        try:
            return run(self, result)
        finally:
            RUNNING[0] = "after " + self.id()
    return noted


unittest.TestCase.run = _noted(unittest.TestCase.run)


def _refuse(what):
    calls = [f for f in traceback.extract_stack() if f.filename.startswith(HERE + os.sep) and f.filename != os.path.abspath(__file__)]
    REFUSED.append(Refused(what, RUNNING[0], threading.current_thread().name, " < ".join(
        "%s:%d %s" % (os.path.relpath(f.filename, HERE), f.lineno, f.name) for f in reversed(calls[-CALLS:]))))


def who():
    """What was refused so far, in words: the address or program, the test that ran, and where the call came from."""
    return "\n".join(["%d refused:" % len(REFUSED)] + ["%s\n  while this ran: %s\n  called from: %s (thread %s)" % (
        " ".join(map(str, r.what)), r.test, r.caller, r.thread) for r in REFUSED])


def _own(host):
    if host in ("localhost", "", None):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def finds_nobody(said):
    """Whether LAMPLIGHTER_FIND with this in it keeps a search on this computer."""
    said = (said or "").strip().lower()
    return said in ("off", "no", "0") or bool(said) and all(_own(t.strip().partition(":")[0] or "0.0.0.0") for t in said.split(","))


def _words(args):
    return [os.fsdecode(a) for a in ([args] if isinstance(args, (str, bytes, os.PathLike)) else args or ())]


def _is_another(words):
    """Whether the words after `docker run` or `docker create` start Home Assistant's official image, as it is, whatever the
    container is called. Every other image may be Lamplighter, by whatever name: it has to be told."""
    words, said = words.split(), []
    while words and words[0].startswith("-"):
        option, _, value = words.pop(0).partition("=")
        if not value and option not in ALONE and words:
            value = words.pop(0)
        said += [option] if option in NAMING else [option, value]
    return len(words) == 1 and bool(ANOTHER.fullmatch(words[0])) and not re.search("lamplighter|--entrypoint", " ".join(said), re.I)


def _searches(words, env):
    """Whether a program about to be started could look for strings on a network."""
    env = dict((os.fsdecode(k), os.fsdecode(v)) for k, v in (os.environ if env is None else env).items())
    if not finds_nobody(env.get("LAMPLIGHTER_FIND")):
        return True
    line = " ".join(words)
    start = DOCKER.search(line)
    if not start or start.group(1) is not None and _is_another(start.group(1)):
        return False
    if any(name in line.split() or "compose" in line for name in TOLD):
        return False
    told = re.search(r"(?:-e|--env)[ =]LAMPLIGHTER_FIND=(\S+)", line)
    return not (told and finds_nobody(told.group(1)) or re.search(r"--network[ =]none\b", line))


def _guard(event, args):
    if event in STARTS or event == "os.system":
        words, env = (args[STARTS[event][0]], args[STARTS[event][1]]) if event in STARTS else (args[0], None)
        words = _words(words)
        if _searches(words, env):
            _refuse(tuple(words))
            raise PermissionError("a test tried to start a program that may look for strings on the network: %s. "
                                  "Give it LAMPLIGHTER_FIND=off" % " ".join(words)[:200])
        return
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        where = args[1]
    elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
        where = (args[0].decode() if isinstance(args[0], bytes) else args[0],)
    else:
        return
    if isinstance(where, tuple) and not _own(where[0]):
        _refuse(where)
        raise PermissionError("a test tried to reach %s" % (where,))


sys.addaudithook(_guard)
