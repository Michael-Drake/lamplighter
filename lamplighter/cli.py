"""The command line: python3 -m lamplighter <command>.

    strings    find the Twinkly strings on the network, or read the one at an address
    serve      play the trees: own the strings, stream each tree's look, serve the pages
    demo       the same on three pretend trees, to try everything without a string; nothing is kept
    check      check the settings and print one day's schedule
    days       print the schedules of the coming days, and what is wrong with them
    render     write a look's frames for one string to stdout (the Player runs this for every look)
    keep       make a draft a kept look
    drop       remove a draft
    drafts     list the drafts and what is wrong with them
    fallback   put each string on its saved look and leave it there

Everything of the user's is in the data folder (--root): what they changed in its settings/ folder, over the starter
set inside the program, and beside it what each tree was told to do.
"""
import argparse, datetime, functools, json, os, signal, socket, sys, threading

from lamplighter.engine import day_maker, library, looks, rules, settings
from lamplighter.engine import log as log_module
from lamplighter.engine.feeds import UDP_PORT, render
from lamplighter.engine.keep import drop_draft, keep_look
from lamplighter.engine.log import log
from lamplighter.engine.player import Player
from lamplighter.engine.program import clear_for, clear_want, settings_dir
from lamplighter.engine.programs import Programs, program_state
from lamplighter.homeassistant import link as homeassistant
from lamplighter.pages.api import PORT
from lamplighter.pages.site import serve_http
from lamplighter.strings import find
from lamplighter.strings.link import StringLink

PACKAGE_ENV = "LAMPLIGHTER_PACKAGE"        # which package this is: "docker" or "addon"
ROOT = os.environ.get("LAMPLIGHTER_ROOT") or os.path.expanduser("~/.local/share/lamplighter")
USAGE = "Lamplighter: light shows for Twinkly tree strings, on a schedule made fresh each day."


def parse_hosts(spec):
    """fir=127.0.0.1:18080/17777,spruce=... -> {tree: (http host[:port], (udp host, udp port))}."""
    out = {}
    for part in filter(None, (spec or "").split(",")):
        name, _, addr = part.partition("=")
        http, _, udp = addr.partition("/")
        host, _, port = http.partition(":")
        out[name] = (http, (host, int(udp or port or UDP_PORT)))
    return out


def parser():
    ap = argparse.ArgumentParser(prog="python3 -m lamplighter", description=USAGE)
    sub = ap.add_subparsers(dest="cmd", metavar="command")
    in_root = argparse.ArgumentParser(add_help=False)
    in_root.add_argument("--root", default=ROOT, help="the data folder (default: LAMPLIGHTER_ROOT, else %(default)s)")
    to_strings = argparse.ArgumentParser(add_help=False)
    to_strings.add_argument("--hosts", default=os.environ.get("LAMPLIGHTER_HOSTS", ""),
                            help="other addresses for the strings: tree=host[:port][/udp port],... "
                                 "(default: LAMPLIGHTER_HOSTS, else trees.json)")
    p = sub.add_parser("strings", help="find the Twinkly strings on the network, or read the one at an address")
    p.add_argument("host", nargs="*", help="a string's address, like 192.0.2.10 (default: ask the network)")
    p = sub.add_parser("serve", parents=[in_root, to_strings], help="play the trees until stopped")
    p.add_argument("--port", type=int, default=PORT, help="the port of the pages and the control API (default: %(default)s)")
    p.add_argument("--listen", default="0.0.0.0", metavar="ADDRESS",
                   help="the address to answer at (default: %(default)s, every device on the home network; "
                        "127.0.0.1: this computer only)")
    p.add_argument("--name", action="append", default=[], metavar="NAME",
                   help="another name this computer is opened by, like lights.example.com (also LAMPLIGHTER_NAMES, commas between)")
    p.add_argument("--proxy", metavar="ADDRESS", help="a proxy that has signed people in already: what it passes on may name any computer")
    p.add_argument("--proxy-only", action="store_true", help="answer nobody but that proxy")
    p = sub.add_parser("demo", help="three pretend trees to try everything on; nothing is kept and nothing leaves this computer")
    p.add_argument("--port", type=int, default=PORT, help="the port of the pages (default: %(default)s)")
    p.add_argument("--listen", metavar="ADDRESS", default="0.0.0.0" if os.environ.get(PACKAGE_ENV) else "127.0.0.1",
                   help="the address to answer at (default: %(default)s; 0.0.0.0: other devices on the home network too)")
    p = sub.add_parser("check", parents=[in_root], help="check the settings and print one day's schedule")
    p.add_argument("date", nargs="?", help="YYYY-MM-DD (default: today)")
    p = sub.add_parser("days", parents=[in_root], help="print the schedules of the coming days")
    p.add_argument("--from", dest="first", help="the first day, YYYY-MM-DD (default: today)")
    p.add_argument("-n", type=int, default=7, help="how many days, 1-62 (default: %(default)s)")
    p = sub.add_parser("render", help="write a look's frames for one string to stdout")
    p.add_argument("string", help="the tree's name")
    p.add_argument("look", help="the look's name or number")
    p.add_argument("--drafts", help="a drafts file to find the look in too")
    p.add_argument("--settings", help="the settings folder to read the looks from")
    for word, what in (("keep", "make a draft a kept look"), ("drop", "remove a draft")):
        p = sub.add_parser(word, parents=[in_root], help=what)
        p.add_argument("name", help="the draft's name")
    sub.add_parser("drafts", parents=[in_root], help="list the drafts and what is wrong with them")
    sub.add_parser("fallback", parents=[in_root, to_strings], help="put each string on its saved look")
    return ap


def main(argv=None):
    ap = parser()
    a = ap.parse_args(argv)
    if a.cmd is None:
        ap.print_help()
        return 2
    return COMMANDS[a.cmd](a)


def cmd_render(a):
    log_module.SINK = lambda *words: print(*words, file=sys.stderr)       # stdout is for the frames
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)      # end quietly when the reader stops reading
    render(a.string, a.look, drafts_path=a.drafts, settings_path=a.settings)
    return 0


def cmd_keep_or_drop(a):
    folder = settings_dir(a.root)
    if not folder:
        print("no settings folder under %s" % a.root)
        return 2
    try:
        if a.cmd == "keep":
            keep_look(folder, a.name)
            print("kept %r: a kept look in %s (the old file is in history/); a running player lists it within a second"
                  % (a.name, os.path.join(folder, settings.LOOKS_FILE)))
        else:
            drop_draft(folder, a.name)
            print("dropped the draft %r (the old file is in history/)" % a.name)
    except (ValueError, OSError) as e:
        print("NOT %s: %s" % ("KEPT" if a.cmd == "keep" else "DROPPED", e))
        return 1
    return 0


def cmd_drafts(a):
    path = os.path.join(a.root, "drafts.json")
    if settings_dir(a.root):
        library.load(settings_dir(a.root))
        path = os.path.join(settings_dir(a.root), settings.LOOKS_FILE)
        found, errors, _ = library.drafts_of()
    else:
        found, errors = looks.load_drafts(path)
    rb = rules.Rulebook(a.root)
    for lk in found:
        why = rb.check(lk.name, lk.clear_lights)
        print("  %-16s %s, clear %s%s" % (lk.name, lk.style, lk.clear_lights, ("  REFUSED: " + why) if why else ""))
    for e in errors:
        print("  BAD", e)
    if not found and not errors:
        print("  no drafts at %s" % path)
    return 1 if errors else 0


def cmd_days(a):
    first = datetime.date.fromisoformat(a.first) if a.first else datetime.date.today()
    if settings_dir(a.root):
        library.load(settings_dir(a.root))
    progs = Programs(a.root)
    bad = day_maker.report(progs, first, max(1, min(a.n, 62)), sys.stdout)
    for p in progs.problems() + ([progs.maker.problem] if progs.maker.problem else []):
        print("SCHEDULE CHECK", p)
    return 1 if bad else 0


def cmd_check(a):
    day = datetime.date.fromisoformat(a.date) if a.date else datetime.date.today()
    bad_settings = []
    if settings_dir(a.root):
        bad_settings = settings.check(settings_dir(a.root))
        for p in bad_settings:
            print("SETTINGS", p)
        library.load(settings_dir(a.root))
        for e in library.drafts_of()[1]:
            print("SETTINGS looks.json:", e)
    progs = Programs(a.root)
    prog, name, problems = progs.for_day(day)
    if progs.rulebook.problem:
        print("RULES", progs.rulebook.problem)
    for p in problems:       # a schedule-check failure names the file, the look, the tree, the slot and why
        print("FAILS" if ": refused: " in p else "SKIPPED", p)
    for p in progs.problems():
        print("SCHEDULE CHECK", p)
    if prog is None:
        print("NO GOOD PROGRAM for %s: the strings would show their saved looks" % day)
        return 1
    print("%s plays %s%s" % (day, name, (" — " + prog["note"]) if prog["note"] else ""))
    for m, trees in prog["slots"]:
        print("  %02d:%02d  %s" % (m // 60, m % 60, "  ".join(
            "%s=%s%s" % (t, s.look or "off", "" if s.look is None or s.clear is None
                         else " (clear %s)" % clear_want(*clear_for(t, s.clear)))
            for t, s in sorted(trees.items()))))
    for m, levels in prog["brightness"]:
        print("  %02d:%02d  brightness %s" % (m // 60, m % 60, "  ".join(
            "%s=%d" % (t, n) for t, n in sorted(levels.items()))))
    print("  fallback (saved on each string): %s" % json.dumps(prog["fallback"]))
    return 1 if problems or bad_settings else 0


def cmd_fallback(a):
    start_settings(a.root)
    player = Player(a.root, StringLink, hosts=parse_hosts(a.hosts))
    _, _, _, _, saved = program_state(player.programs, player.now())
    for t in player.trees.values():
        t.link.fallback, t.link.before = saved.get(t.name), None
    player.stop(saved=True)
    return 0


def cmd_strings(a):
    try:
        got = find.survey(None if a.host else find.DEFAULT, [find.tidy(h) for h in a.host])
    except ValueError as e:
        print(e)
        return 1
    for s in got["strings"]:
        if s["problem"]:
            print("%-21s %s" % (s["host"], s["problem"]))
            continue
        print("%-21s %s: %s, %d bulbs of %d colors, %d frames a second, firmware %s, %s" % (
            s["host"], s["name"] or "a string", s["model"] or "model not said", s["leds"], s["colors"], s["fps"],
            s["firmware"] or "not said", "with its bulb map" if s["mapped"] else "no bulb map"))
        for n in s["notes"]:
            print("%-21s %s" % ("", n))
    if got["said"]:
        print(got["said"])
    return 0 if got["strings"] and not all(s["problem"] for s in got["strings"]) else 1


def cmd_serve(a):
    if a.proxy_only and not a.proxy:
        print("--proxy-only needs --proxy and its address.")
        return 2
    try:
        start_settings(a.root)
    except PermissionError as e:
        print("Lamplighter cannot write in its data folder %s: %s. It runs as user %d; that folder has to be this user's."
              % (a.root, e.strerror, os.getuid()))
        return 1
    link = functools.partial(StringLink, finder=find.DEFAULT)
    player = Player(a.root, link, hosts=parse_hosts(a.hosts))
    home = homeassistant.attach(player)
    done = threading.Event()

    def bye(*_):
        done.set()
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    try:
        site = serve_http(player, a.port, a.listen, a.name, a.proxy, a.proxy_only)
    except OSError as e:
        print("Lamplighter cannot answer at %s port %d: %s. Choose another with --port." % (a.listen, a.port, e.strerror or e))
        return 1
    player.start(wait=False)
    home.start()
    log("lamplighter up: %s" % (", ".join("%s at %s" % (t.name, t.link.tw.host) for t in player.trees.values()) or "no trees yet"))
    for where in addresses(a.listen, a.port, os.environ.get(PACKAGE_ENV)):
        log("open %s" % where)
    say_health(a.listen, a.port)
    try:
        while not done.wait(60):
            st = player.state()
            log("state:", st["summary"], "| late ticks %d" % st["late_ticks"])
    finally:
        log("stopping: strings back to what they did before")
        site.close()
        ending = threading.Thread(target=home.stop, daemon=True)       # beside the strings, which do not wait for it
        ending.start()
        player.stop(saved=True)
        ending.join(3)
    return 0


def cmd_demo(a):
    from lamplighter import demo
    done, package = threading.Event(), os.environ.get(PACKAGE_ENV)
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: done.set())

    def ready():
        say_health(a.listen, a.port)
        log("the demo is up, with three pretend trees; nothing in it is kept")
        for where in addresses(a.listen, a.port, package):
            log("open %s" % where)
    try:
        left = demo.main(a.port, a.listen, done, package, ready)
    except OSError as e:
        print("Lamplighter cannot answer at %s port %d: %s. Choose another with --port." % (a.listen, a.port, e.strerror or e))
        return 1
    if left:                             # the real program in the demo's place, on the same port
        log("the demo is over; here comes Lamplighter for your own trees")
        os.execv(sys.executable, [sys.executable, "-m", "lamplighter", "serve", "--port", str(a.port)])
    return 0


def say_health(listen, port):
    """Write the address that says how Lamplighter is to the file LAMPLIGHTER_HEALTH names: a container's health check reads it."""
    path = os.environ.get("LAMPLIGHTER_HEALTH")
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("http://%s:%d/health\n" % ("127.0.0.1" if listen in ("0.0.0.0", "") else listen, port))


def addresses(listen, port, package=None):
    """The addresses to open in a browser, for a server at `listen`. `package`: "docker", "addon", or None for neither."""
    if package == "addon":
        return ["Lamplighter in Home Assistant"] + (
            ["http://homeassistant.local:%d/ on any device at home" % port] if listen == "0.0.0.0" else [])
    if package == "docker":          # its own name and addresses are the container's: no use to anybody outside
        return ["http://localhost:%d/ on this computer, or this computer's address in numbers on another device at home" % port]
    if listen not in ("0.0.0.0", "::", ""):
        return ["http://%s:%d/" % ("[%s]" % listen if ":" in listen else listen, port)]
    name = socket.gethostname().partition(".")[0].lower()
    return ["http://localhost:%d/ on this computer" % port] + (
        ["http://%s.local:%d/ on another device at home, or this computer's address in numbers" % (name, port)] if name else [])


def start_settings(root):
    library.load(settings.begin(root))


COMMANDS = {"strings": cmd_strings, "serve": cmd_serve, "demo": cmd_demo, "check": cmd_check, "days": cmd_days, "render": cmd_render,
            "keep": cmd_keep_or_drop, "drop": cmd_keep_or_drop, "drafts": cmd_drafts, "fallback": cmd_fallback}
