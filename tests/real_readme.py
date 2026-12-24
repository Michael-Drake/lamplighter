"""The README's commands, run as they are written, in order, from a fresh clone in an empty folder.

    python3 -m tests.real_readme [--but COMMAND]        --but ./check leaves out a command that ran already

Every indented line of the README is a command; one that is not known here fails, so a new one cannot go unproved. Build the
images first (tools/images.py): until a version is published, the names in the README lead to those on this computer, made
over so that they look for no strings on the network. It
uses port 8790 and the names `lamplighter` and `lamplighter-demo` as written, and refuses to begin when they are taken.
"""
import json, os, re, signal, socket, subprocess, sys, tempfile, time, urllib.request

import tests
from tests.real_packages import HERE, MINE, images

PAGE = "http://localhost:8790/"


def quiet(*args, **more):
    return subprocess.run(args, **more, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)


def commands(text):
    return [c.strip() for c in re.findall(r"(?m)^    (\S.*)$", text)]


def now():
    try:
        with urllib.request.urlopen(PAGE + "now", timeout=5) as r:
            return json.loads(r.read())
    except (OSError, ValueError):
        return None


def wait(what, fine, seconds=90):
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        d = now()
        if d and fine(d):
            return d
        time.sleep(0.5)
    raise SystemExit("readme: %s never came" % what)


def a_demo(line, folder):
    p = subprocess.Popen(line, shell=True, cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        wait("the demo", lambda d: d["demo"] and len(d["trees"]) == 3 and all(t["look"] and t["connected"] for t in d["trees"]))
    finally:
        os.killpg(p.pid, signal.SIGINT)                 # Ctrl and C
        p.wait(40)
    return "three trees play; Ctrl and C ends it"


def the_program(line, folder):
    r = quiet("sh", "-c", line, cwd=folder)
    try:
        if r.returncode:
            raise SystemExit("readme: %s ended with %d: %s" % (line, r.returncode, r.stdout[-500:]))
        wait("the first page", lambda d: d["setup"] and not d["demo"])
        with urllib.request.urlopen(PAGE, timeout=10) as r:
            assert "Welcome to Lamplighter" in r.read().decode(), "not the first page"
    finally:
        if "compose" in line:
            quiet("docker", "compose", "down", cwd=folder)
        quiet("docker", "rm", "-f", "-v", "lamplighter")
        quiet("docker", "volume", "rm", "lamplighter")
    return "the first page is there, and asks for the strings"


def a_check(line, folder):
    subprocess.run(line, shell=True, cwd=folder, check=True)
    return "passes"


KNOWN = ((r"docker run --rm .* demo", a_demo), (r"docker run -d .*", the_program), (r"docker compose up -d", the_program),
         (r"python3 -m lamplighter demo", a_demo), (r"\./check", a_check))


def main(argv):
    but = argv[1:] if argv[:1] == ["--but"] else []
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", 8790)) == 0:
            raise SystemExit("readme: something answers at port 8790 already")
    for kind in ("container", "volume"):
        if quiet("docker", kind, "inspect", "lamplighter").returncode == 0:
            raise SystemExit("readme: there is a %s called lamplighter already; this would take it away" % kind)
    latest = images.NAME + ":latest"
    had = quiet("docker", "image", "inspect", latest).returncode == 0
    subprocess.run(["docker", "build", "--quiet", "--tag", latest, "-"], check=True, stdout=subprocess.DEVNULL,
                   input=("FROM %s\nENV LAMPLIGHTER_FIND=off\n" % images.tag("docker", MINE)).encode())
    tests.TOLD.append(images.NAME)
    try:
        with tempfile.TemporaryDirectory(prefix="readme-") as top:
            clone = os.path.join(top, "lamplighter")
            subprocess.run(["git", "clone", "--quiet", HERE, clone], check=True)
            with open(os.path.join(clone, "README.md"), encoding="utf-8") as fh:
                lines = commands(fh.read())
            assert len(lines) >= len(KNOWN), lines
            for line in lines:
                run = next((f for form, f in KNOWN if re.fullmatch(form, line)), None)
                if run is None:
                    raise SystemExit("readme: nothing here knows how to prove: " + line)
                print("$ %s\n    %s" % (line, "left out, as asked" if line in but else run(line, clone)), flush=True)
    finally:
        if not had:
            quiet("docker", "rmi", latest)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
