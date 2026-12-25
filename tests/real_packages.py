"""Both packages as they are: the images tools/images.py built, started in Docker on this computer.

    python3 -m tests.real_packages                    prove everything below, and take it all away again
    python3 -m tests.real_packages start docker       the first page only, for each kind of machine; and so on, by name
    python3 -m tests.real_packages open               leave the add-on running in a pretend Home Assistant, to look at; `close` ends it

    schema    the add-on's files pass the check of Home Assistant's own Supervisor, as when the repository is added to it
    start     all four images start and serve the first page, healthy, as a user without rights, and stop within seconds
    docker    the command of the README: a string added by its address plays; the container is thrown away and started again from
              a newer image, and the tree and the changes are still there
    addon     the add-on with a pretend Supervisor: signed in by itself, its page works under Home Assistant's path and for nobody
              who comes another way, its option opens it at home, a crash and a stop end well
    demo      the command of the README for the demo: three trees play, also in a container that has no network at all

Another kind of machine than this one is emulated, which is slow: there only the first page is asked for.
"""
import json, os, platform, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request

from tests.real_home_assistant import docker, until

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import images  # noqa: E402

NAME = "lamplighter-try"                                # of every container, network and volume here
HOUSE, NET, DATA, NEWER = NAME + "-house", NAME + "-net", NAME + "-data", NAME + "-newer"
PORT, HA, LOOK = 18790, 18791, 18792                    # on this computer only
TOKEN = "a-pretend-token.of-no-worth-1234567890"         # lamplighter/homeassistant/pretend.py
STOP_S = 5
NOT_FOUND = ["-e", "LAMPLIGHTER_FIND=off"]              # no container of these looks for strings: tests/__init__.py refuses one that may
MINE = "arm64" if platform.machine() in ("arm64", "aarch64") else "amd64"


def ask(url, body=None, cookie=None, **headers):
    """(status, text) of a request; status 0 when nobody is there."""
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(url, data, dict({"Content-Type": "application/json"}, **headers))
    if cookie:
        r.add_header("Cookie", cookie)
    try:
        with urllib.request.urlopen(r, timeout=90) as got:
            return got.status, got.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except OSError:
        return 0, ""


def said(url, **more):
    code, text = ask(url, **more)
    assert code == 200, (url, code, text[:300])
    return json.loads(text)


def healthy(name=NAME):
    return docker("inspect", "--format", "{{.State.Health.Status}}", name).strip() == "healthy"


def user(name=NAME):
    """The users that the program's processes run as, eight letters of each."""
    return set(line.split()[0] for line in docker("exec", name, "ps", "-o", "user,args").splitlines() if "lamplighter serve" in line)


def stop(name=NAME):
    began = time.monotonic()
    docker("stop", name)
    took = time.monotonic() - began
    code = docker("inspect", "--format", "{{.State.ExitCode}}", name).strip()
    assert took < STOP_S and code == "0", "it took %.1f s to stop, exit code %s" % (took, code)
    return took


def clean():
    docker("rm", "-f", "-v", NAME, HOUSE)
    for kind, name in (("volume", DATA), ("network", NET), ("image", NEWER)):
        subprocess.run(["docker", kind, "rm", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def house(*args):
    """The pretend house, in a container of this machine's kind: its strings' addresses."""
    docker("create", "--name", HOUSE, "--network", NET, "--network-alias", "supervisor", "--user", "0", *NOT_FOUND,
           "-p", "127.0.0.1:%d:8123" % HA, "-p", "127.0.0.1:%d:8099" % LOOK, "--entrypoint", "python3",
           images.tag("docker", MINE), "/house/pretend_house.py", *args)
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "house"))
        for f in ("pretend_house.py",):
            shutil.copy(os.path.join(HERE, "tests", f), os.path.join(d, "house"))
        docker("cp", os.path.join(d, "house"), HOUSE + ":/house")
    docker("start", HOUSE)
    until("the pretend house is up", lambda: ask(look())[0] == 200, 30)
    return [s["host"] for s in said(look())["strings"]]


def look():
    return "http://127.0.0.1:%d/" % LOOK


def network():
    docker("network", "create", NET)


def run_addon(image, options=None):
    """The add-on as the Supervisor starts it, but for the host's network: here it is a network of its own."""
    docker("volume", "create", DATA)
    # as the Supervisor makes them: the storage and the options are root's, and nobody else may read the options
    docker("run", "--rm", *NOT_FOUND, "--user", "0", "-v", DATA + ":/data", "--entrypoint", "sh", images.tag("docker", MINE), "-c",
           "umask 077; echo '%s' > /data/options.json; chown root:root /data" % json.dumps(options or {"home_network": False}))
    docker("create", "--init", "--name", NAME, "--network", NET, "-p", "127.0.0.1:%d:8790" % PORT, "-v", DATA + ":/data",
           "-e", "TZ=Europe/Paris", "-e", "SUPERVISOR_TOKEN=" + TOKEN, *NOT_FOUND, image)
    docker("start", NAME)


SUPERVISOR = "ghcr.io/home-assistant/%s-hassio-supervisor:2026.12.4"
READ = """
import json, logging, pathlib
from supervisor.apps.validate import SCHEMA_APP_CONFIG, SCHEMA_APP_TRANSLATIONS
from supervisor.store.validate import SCHEMA_REPOSITORY_CONFIG
from supervisor.utils.yaml import read_yaml_file
said = []
log = logging.getLogger()
log.addHandler(type("Keep", (logging.Handler,), {"emit": lambda self, r: said.append(r.getMessage())})(logging.WARNING))
here = pathlib.Path("/repo")
found = [p for p in here.glob("**/config.*") if p.suffix in (".yaml", ".yml", ".json")      # as its store looks for them
         and not any(x.startswith(".") or x == "rootfs" for x in p.parts)]
SCHEMA_REPOSITORY_CONFIG(read_yaml_file(here / "repository.yaml"))
app = SCHEMA_APP_CONFIG(read_yaml_file(found[0]))
SCHEMA_APP_TRANSLATIONS(read_yaml_file(found[0].parent / "translations" / "en.yaml"))
print(json.dumps({"found": [str(p) for p in found], "said": said, "version": str(app["version"]), "image": app["image"],
                  "changes": (found[0].parent / "CHANGELOG.md").read_text()[:9]}))
"""


def step_schema():
    got = json.loads(docker("run", "--rm", *NOT_FOUND, "-v", HERE + ":/repo:ro", "--entrypoint", "python3",
                            SUPERVISOR % images.MACHINES[MINE], "-c", READ).splitlines()[-1])
    assert got == {"found": ["/repo/addon/config.yaml"], "said": [], "version": images.version.version(),
                   "image": images.tag("addon").rpartition(":")[0], "changes": "# Changes"}, got
    return "the Supervisor 2026.12.4 takes the repository and its one add-on, without a warning"


def step_start():
    out = []
    network()
    for machine in sorted(images.MACHINES):
        docker("run", "-d", "--platform", "linux/" + machine, "--name", NAME, "-p", "127.0.0.1:%d:8790" % PORT,
               *NOT_FOUND, images.tag("docker", machine))
        out.append(first_page("docker " + machine, "http://127.0.0.1:%d/" % PORT))
        house("--addon", NAME)
        run_addon(images.tag("addon", machine))
        cookie = "ingress_session=a-pretend-session"
        out.append(first_page("add-on " + machine, "http://127.0.0.1:%d/api/hassio_ingress/a-pretend-ingress-token/" % HA, cookie))
        clean_but_network()
    return "; ".join(out)


def clean_but_network():
    docker("rm", "-f", "-v", NAME, HOUSE)
    subprocess.run(["docker", "volume", "rm", DATA], stdout=subprocess.DEVNULL)


def first_page(what, url, cookie=None):
    began = time.monotonic()
    until("%s serves its first page" % what, lambda: ask(url, cookie=cookie)[0] == 200, 120)
    up = time.monotonic() - began
    page = ask(url, cookie=cookie)[1]
    assert "static/setup.js" in page, page[:300]                       # nothing is set up, so this is the page
    assert "import" in ask(url + "static/setup.js", cookie=cookie)[1]
    assert json.loads(ask(url + "now", cookie=cookie)[1])["setup"] is True
    until("%s is healthy" % what, healthy, 90)
    assert user() == {"lampligh"}, user()
    took = stop()
    docker("rm", "-f", "-v", NAME)
    return "%s up in %.1f s, stopped in %.1f s" % (what, up, took)


def documented():
    """The README's docker command, with this test's names, port and image in place of its own."""
    with open(os.path.join(HERE, "README.md"), encoding="utf-8") as fh:
        m = re.search(r"(?m)^    (docker run -d .*(?:\\\n.*)*)$", fh.read())
    words = m.group(1).replace("\\\n", " ").split()
    swap = {"lamplighter": NAME, "8790:8790": "127.0.0.1:%d:8790" % PORT, "lamplighter:/data": DATA + ":/data",
            images.NAME: images.tag("docker", MINE)}
    assert set(swap) <= set(words), words
    words = [swap.get(w, w) for w in words]
    return words[1:2] + ["--network", NET] + NOT_FOUND + words[2:]


def newer():
    """An image of the same program as the next version."""
    with tempfile.TemporaryDirectory() as d:
        shutil.copytree(os.path.join(HERE, "lamplighter"), os.path.join(d, "lamplighter"), ignore=shutil.ignore_patterns("__pycache__"))
        for f in ("LICENSE", "Dockerfile"):
            shutil.copy(os.path.join(HERE, f), d)
        with open(os.path.join(d, "lamplighter", "__init__.py"), "w") as fh:
            fh.write('__version__ = "9.9.9"\n')
        docker("buildx", "build", "--target", "docker", "--load", "--tag", NEWER, d)


def plays(url, wait=120):
    """The first tree, once it plays and its string gets frames."""
    def playing():
        t = json.loads(ask(url + "now")[1] or '{"trees": []}')["trees"]
        return t and t[0]["connected"] and t[0]["look"] and t[0]["on"] and t[0]
    tree = until("the tree plays", playing, wait)
    until("its string gets frames", lambda: said(look())["strings"][0]["mode"] == "rt" and said(look())["strings"][0]["frames"], 30)
    return tree


def step_docker():
    url = "http://127.0.0.1:%d/" % PORT
    network()
    string = house()[0]
    docker(*documented())
    until("it answers", lambda: ask(url)[0] == 200, 60)
    assert said(url + "now")["zone_known"] is False              # the first page tells it, from the device it is open on
    said(url + "settings/zone-found", body={"zone": zone_where_it_is_evening()})
    assert said(url + "settings.json")["changes"] == []          # it is nobody's change
    found = said(url + "strings/look", body={"host": string})["strings"][0]
    assert found["leds"] == 400 and not found["problem"], found
    said(url + "settings/tree-add", body={"label": "Window tree", "host": string, "height_ft": 6})
    plays(url)
    said(url + "tree/window_tree/hold", body={"look": "Ember"})
    until("Ember plays", lambda: plays(url)["look"] == "Ember", 60)
    said(url + "settings/tree-rename", body={"tree": "window_tree", "label": "Porch tree"})
    said(url + "tree/window_tree/brightness", body={"level": 42})
    until("the string is at 42 %", lambda: said(look())["strings"][0]["brightness"] == 42, 15)
    was = said(url + "settings.json")
    took = stop()
    assert said(look())["strings"][0]["mode"] == "movie", said(look())          # back to what it did before
    docker("rm", NAME)
    newer()
    again = [NEWER if w == images.tag("docker", MINE) else w for w in documented()]
    docker(*again)
    until("the newer one answers", lambda: ask(url)[0] == 200, 60)
    now = said(url + "settings.json")
    assert (was["about"]["version"], now["about"]["version"]) == (images.version.version(), "9.9.9")
    assert now["trees"] == was["trees"] and now["trees"]["trees"][0]["label"] == "Porch tree", now["trees"]
    tree = plays(url)
    assert (tree["label"], tree["look"], tree["brightness"]) == ("Porch tree", "Ember", 42), tree
    assert said(url + "now")["zone_known"] is True
    stop()
    return "by the README's command: a string added by address plays, is given back in %.1f s, and tree, name, look, brightness " \
           "and time zone outlive the container and the version" % took


def zone_where_it_is_evening():
    """A time zone where it is about 19:00 now, so that the schedule has the trees on."""
    ahead = (19 - time.gmtime().tm_hour + 12) % 24 - 12
    return "Etc/GMT%+d" % -ahead if ahead else "Etc/GMT"


def step_addon():
    network()
    string = house("--addon", NAME)[0]
    run_addon(images.tag("addon", MINE))
    inside, outside = "http://127.0.0.1:%d/api/hassio_ingress/a-pretend-ingress-token/" % HA, "http://127.0.0.1:%d/" % PORT
    cookie = "ingress_session=a-pretend-session"
    until("its page is there", lambda: ask(inside, cookie=cookie)[0] == 200, 60)
    assert ask(inside)[0] == 401                                                 # not signed in to Home Assistant
    # the browser's own name for Home Assistant, whatever it is; and a change sent by another site's page
    away = {"Host": "home.example.com", "Origin": "https://home.example.com", "Sec-Fetch-Site": "same-origin"}
    assert ask(inside + "now", cookie=cookie, **away)[0] == 200
    assert ask(inside + "strings/look", body={"host": string}, cookie=cookie, **away)[0] == 200
    assert ask(inside + "strings/look", body={"host": string}, cookie=cookie, Origin="https://elsewhere.example.com")[0] == 403
    code, text = ask(outside)                                                    # another device, straight to the port
    assert code == 403 and "Home Assistant" in text, (code, text)
    assert sorted(json.loads(ask(outside + "health")[1])) == ["clock_age", "ok"]      # all that anybody may know
    until("it is healthy", healthy, 60)
    until("it is signed in", lambda: said(inside + "now", cookie=cookie)["home_assistant"]["state"] == "ok", 60)
    assert said(inside + "now", cookie=cookie)["zone_known"] is True
    said(inside + "settings/save", body={"kind": "day", "name": "time_zone", "value": zone_where_it_is_evening()}, cookie=cookie)
    said(inside + "settings/tree-add", body={"label": "Window tree", "host": string, "clear_entity": "switch.window_plug"}, cookie=cookie)
    until("its controls are there", lambda: len(said(look())["controls"]) == 5, 60)

    def tree():
        return said(inside + "now", cookie=cookie)["trees"][0]
    until("it plays", lambda: tree()["look"] and said(look())["strings"][0]["mode"] == "rt", 120)
    said(look(), body={"action": "input_select.select_option", "entity": "input_select.lamplighter_window_tree_look", "option": "Ember"})
    until("Ember, chosen in Home Assistant, plays", lambda: tree()["look"] == "Ember", 60)
    assert user() == {"lampligh"}, user()
    listed = docker("exec", NAME, "ls", "-ln", "/data").splitlines()
    assert [x.split()[2] for x in listed if x.endswith("options.json")] == ["0"], listed
    assert set(x.split()[2] for x in listed[1:] if not x.endswith("options.json")) == {"1000"}, listed
    assert TOKEN not in docker("logs", NAME)
    docker("exec", NAME, "pkill", "-9", "-f", "lamplighter serve")               # a crash
    until("it is back by itself", lambda: "starting it again" in docker("logs", NAME) and ask(inside, cookie=cookie)[0] == 200, 60)
    until("and plays", lambda: tree()["look"] and tree()["connected"] and said(look())["strings"][0]["mode"] == "rt", 120)
    took = stop()
    assert said(look())["strings"][0]["mode"] == "movie", said(look())
    docker("rm", NAME)
    run_addon(images.tag("addon", MINE), {"home_network": True})                 # the option, in a new container on the same storage
    until("it answers at home", lambda: ask(outside)[0] == 200, 60)
    assert ask(inside, cookie=cookie)[0] == 200
    assert ask(outside, Host="home.example.com")[0] == 403                       # as everywhere: only names of a home network
    assert tree()["label"] == "Window tree"
    until("it is healthy again", healthy, 60)
    stop()
    return "signed in by itself, five controls made; its page works under Home Assistant's path and is refused to everybody else; " \
           "opened at home by its option; back after a crash; stopped in %.1f s" % took


def step_demo():
    """The README's command, and then the same in a container that has no network at all."""
    with open(os.path.join(HERE, "README.md"), encoding="utf-8") as fh:
        words = re.search(r"(?m)^    (docker run --rm .* demo)$", fh.read()).group(1).split()
    swap = {"lamplighter-demo": NAME, "8790:8790": "127.0.0.1:%d:8790" % PORT, images.NAME: images.tag("docker", MINE)}
    assert set(swap) <= set(words), words
    words = [swap.get(w, w) for w in words[1:] if w != "--rm"]
    out = []
    for more, ask_now in ((["-d"], lambda: ask("http://127.0.0.1:%d/now" % PORT)[1]),
                          (["-d", "--network", "none"], lambda: docker("exec", NAME, "wget", "-qO-", "http://127.0.0.1:8790/now"))):
        docker(*words[:1] + more + NOT_FOUND + [w for w in words[1:] if "none" not in more or w not in ("-p", swap["8790:8790"])])

        def play():
            try:
                d = json.loads(ask_now() or "{}")
            except SystemExit:                         # wget says so while nobody listens yet
                return False
            return d.get("demo") and len(d["trees"]) == 3 and all(t["look"] and t["connected"] for t in d["trees"]) and d
        d = until("three trees play", play, 60)
        assert (d["clock"]["minute"] // 60, d["demo"]["here"], d["problems"]) == (18, False, []), d
        until("it is healthy", healthy, 60)
        out.append(stop())
        docker("rm", "-v", NAME)
    return ("by the README's command three trees play at six in the evening, and the same with no network at all; "
            "stopped in %.1f s" % max(out))


def step_open():
    network()
    strings = house("--addon", NAME)
    run_addon(images.tag("addon", MINE))
    print("open http://localhost:%d/ and type a string's address: %s" % (HA, " or ".join(strings)))


STEPS = {"schema": step_schema, "start": step_start, "docker": step_docker, "addon": step_addon, "demo": step_demo}


def main(argv):
    clean()
    if argv == ["close"]:
        return 0
    if argv == ["open"]:
        step_open()
        return 0
    for name in argv or STEPS:
        began = time.monotonic()
        try:
            print("%-7s ok  %s (%d s)" % (name, STEPS[name](), time.monotonic() - began), flush=True)
        except BaseException:
            print("the log:", file=sys.stderr, flush=True)
            subprocess.run(["docker", "logs", "--tail", "30", NAME], stdout=sys.stderr)
            raise
        finally:
            clean()
    print("all of it holds")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
