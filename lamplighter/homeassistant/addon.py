"""What runs in the Home Assistant add-on's container, around `lamplighter serve`.

    python3 -m lamplighter.homeassistant.addon

The Supervisor starts the container as root, with the add-on's own storage at /data and its options in /data/options.json.
This gives the storage to a user without any rights, becomes that user for good, and keeps Lamplighter running: after a
crash it is started again within seconds. Told to stop, it passes that on, and each string goes back to what it did before.

The add-on uses the host's network, because finding strings needs it. So that the pages are not open to the whole home
network, they are served on the one address the Supervisor reaches, and answer the Supervisor only: whoever comes that
way has signed in to Home Assistant. The option home_network opens them to every device at home as well.
"""
import json, os, pwd, signal, socket, subprocess, sys, threading, time

from lamplighter.cli import ROOT
from lamplighter.engine.log import log

OPTIONS = "options.json"         # the Supervisor's own file: it stays as it is
USER = "lamplighter"             # made in the Dockerfile
SUPERVISOR = "supervisor"        # the name the Supervisor gives itself in every add-on
AGAIN_S = 2                      # s before Lamplighter is started again
STOP_S = 9                       # s to stop in; the Supervisor waits 10


def options(root):
    """The add-on's options; what cannot be read counts as not chosen."""
    try:
        with open(os.path.join(root, OPTIONS), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as e:
        log("the add-on's options cannot be read, so none is on: %s" % e)
        return {}
    return doc if isinstance(doc, dict) else {}


def ways(name=SUPERVISOR, tries=15):
    """(the Supervisor's address, this computer's own address towards it)."""
    for left in range(tries - 1, -1, -1):
        try:
            there = socket.gethostbyname(name)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((there, 80))          # sends nothing: only asks which way it would go
                return there, s.getsockname()[0]
        except OSError as e:
            if not left:
                raise SystemExit("This is the Home Assistant add-on, and there is no Supervisor here (%s). Without Home Assistant, "
                                 "use the Docker image." % e)
            time.sleep(1)


def command(root, chosen, there, here):
    """The program and its arguments."""
    serve = [sys.executable, "-m", "lamplighter", "serve", "--root", root, "--proxy", there]
    return serve + (["--listen", "0.0.0.0"] if chosen.get("home_network") is True else ["--listen", here, "--proxy-only"])


def hand_over(root, uid, gid):
    """Everything in `root` but the options belongs to that user from here on, also what a backup brought back."""
    os.chown(root, uid, gid)
    for where, folders, files in os.walk(root):
        for name in folders + files:
            path = os.path.join(where, name)
            if path != os.path.join(root, OPTIONS):
                os.chown(path, uid, gid, follow_symlinks=False)


def drop(uid, gid):
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)


def keep_running(args):
    """Run it until SIGTERM. Returns the exit code."""
    over, child = threading.Event(), []

    def bye(*_):
        over.set()
        if child and child[0].poll() is None:
            child[0].terminate()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, bye)
    while not over.is_set():
        child[:] = [subprocess.Popen(args)]
        if over.is_set():                       # told so while it was starting
            child[0].terminate()
        while not over.is_set() and child[0].poll() is None:
            over.wait(0.5)
        if not over.is_set():
            log("Lamplighter ended (%s); starting it again in %d s" % (child[0].returncode, AGAIN_S))
            over.wait(AGAIN_S)
    try:
        return child[0].wait(STOP_S)
    except subprocess.TimeoutExpired:
        child[0].kill()
        return 1


def main():
    chosen, (there, here) = options(ROOT), ways()
    if os.getuid() == 0:
        user = pwd.getpwnam(USER)
        hand_over(ROOT, user.pw_uid, user.pw_gid)
        drop(user.pw_uid, user.pw_gid)
    return keep_running(command(ROOT, chosen, there, here))


if __name__ == "__main__":
    sys.exit(main())
