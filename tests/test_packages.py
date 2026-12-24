"""The two packages, as far as they can be tested without Docker: their files, and the add-on's wrapper.
tests/real_packages.py starts the images themselves."""
import http.client, io, os, re, shutil, signal, subprocess, sys, tempfile, time, unittest
from contextlib import redirect_stdout
from unittest import mock

from lamplighter import __version__, cli
from lamplighter.engine import settings
from lamplighter.homeassistant import addon
from lamplighter.demo import PretendHome
from lamplighter.pages.site import serve_http

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import images, version  # noqa: E402


def read(*parts):
    with open(os.path.join(HERE, *parts), encoding="utf-8") as fh:
        return fh.read()


class Files(unittest.TestCase):
    """The standard library reads no YAML, so these are checks on the text."""

    def test_one_version_everywhere(self):
        self.assertEqual(version.wrong(), [])
        self.assertEqual(version.version(), __version__)
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        for p in ("lamplighter/__init__.py", "addon/config.yaml", "CHANGELOG.md"):
            os.makedirs(os.path.join(folder, os.path.dirname(p)), exist_ok=True)
            shutil.copy(os.path.join(HERE, p), os.path.join(folder, p))
        version.put("7.8.9", folder)
        self.assertEqual(version.version(folder), "7.8.9")
        self.assertEqual(["CHANGELOG.md" in w for w in version.wrong(folder)], [True])       # its words are a person's to write
        with self.assertRaises(SystemExit):
            version.put("7.8", folder)

    def test_every_file_names_the_same_images(self):
        docker, on = (images.NAME + images.PACKAGES[p] for p in ("docker", "addon"))
        self.assertIn("image: %s\n" % on, read("addon", "config.yaml"))
        self.assertIn("image: %s\n" % docker, read("compose.yaml"))
        self.assertIn(" %s\n" % docker, read("README.md"))
        for target in images.PACKAGES:
            self.assertRegex(read("Dockerfile"), r"(?m)^FROM program AS %s$" % target)
        for theirs in images.MACHINES.values():
            self.assertIn("  - %s\n" % theirs, read("addon", "config.yaml"))

    def test_the_addon_asks_for_nothing_more(self):
        asked = set(re.findall(r"(?m)^(\w+):", read("addon", "config.yaml")))
        self.assertEqual(asked, {"name", "version", "slug", "description", "url", "image", "arch", "ingress", "ingress_port",
                                 "panel_icon", "host_network", "homeassistant_api", "options", "schema"})
        for line in re.findall(r"(?m)^(?:host_network|homeassistant_api): .*", read("addon", "config.yaml")):
            self.assertRegex(line, r"true +# to \w+")                                     # each says why
        self.assertIn("ingress_port: %d\n" % cli.PORT, read("addon", "config.yaml"))

    def test_outside_actions_are_pinned_and_rights_are_few(self):
        folder = os.path.join(HERE, ".github", "workflows")
        for name in os.listdir(folder):
            text = read(".github", "workflows", name)
            for used in re.findall(r"uses: (.*)", text):
                self.assertRegex(used, r"^(\./\S+|[\w.-]+/[\w.-]+@[0-9a-f]{40} # v[\d.]+)$", name)
            self.assertIn("\npermissions: {}\n", text)
            rights = {"packages: write", "pages: write", "id-token: write"} if name == "release.yml" else set()
            self.assertEqual(set(re.findall(r"[\w-]+: write", text)), rights, name)


class Wrapper(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def options(self, text):
        with open(os.path.join(self.root, "options.json"), "w") as fh:
            fh.write(text)
        with mock.patch.object(addon, "log"):
            return addon.options(self.root)

    def test_only_the_supervisor_is_answered_unless_the_option_says_so(self):
        for text in ("{}", '{"home_network": false}', '{"home_network": "yes"}', "[1]", "{half"):
            args = addon.command(self.root, self.options(text), "192.0.2.2", "192.0.2.1")
            self.assertEqual(args[args.index("--root"):],
                             ["--root", self.root, "--proxy", "192.0.2.2", "--listen", "192.0.2.1", "--proxy-only"], text)
        args = addon.command(self.root, self.options('{"home_network": true}'), "192.0.2.2", "192.0.2.1")
        self.assertEqual(args[args.index("--proxy"):], ["--proxy", "192.0.2.2", "--listen", "0.0.0.0"])

    def test_the_way_to_the_supervisor(self):
        with mock.patch("socket.gethostbyname", return_value="127.0.0.1"):
            self.assertEqual(addon.ways(), ("127.0.0.1", "127.0.0.1"))
        with mock.patch("socket.gethostbyname", side_effect=OSError("nobody")), self.assertRaisesRegex(SystemExit, "use the Docker image"):
            addon.ways(tries=1)

    def test_the_storage_is_handed_over_but_for_the_options(self):
        os.makedirs(os.path.join(self.root, "settings"))
        for p in ("options.json", "settings/trees.json", "settings/options.json"):
            open(os.path.join(self.root, p), "w").close()
        with mock.patch("os.chown") as chown:
            addon.hand_over(self.root, 1000, 1000)
        given = sorted(os.path.relpath(c[0][0], self.root) for c in chown.call_args_list)
        self.assertEqual(given, [".", "settings", "settings/options.json", "settings/trees.json"])

    def test_it_starts_again_after_a_crash_and_stops_when_told(self):
        said = os.path.join(self.root, "said")
        child = ("import signal, sys, time\n"
                 "say = lambda w: print(w, file=open(%r, 'a'), flush=True)\n"
                 "first = not __import__('os').path.exists(%r)\n"
                 "signal.signal(signal.SIGTERM, lambda *a: (say('told to stop'), sys.exit(0)))\n"
                 "say('up')\n"
                 "sys.exit(3) if first else time.sleep(30)\n" % (said, said))
        run = subprocess.Popen([sys.executable, "-c", "import sys; from lamplighter.homeassistant import addon; addon.AGAIN_S = 0.1; "
                                "sys.exit(addon.keep_running([sys.executable, '-c', sys.argv[1]]))", child], cwd=HERE,
                               stdout=subprocess.PIPE, universal_newlines=True)
        try:
            end = time.monotonic() + 20
            while time.monotonic() < end and self.said(said) != ["up", "up"]:
                time.sleep(0.05)
            run.send_signal(signal.SIGTERM)
            out = run.communicate(timeout=20)[0]
        finally:
            run.kill()
        self.assertEqual(self.said(said), ["up", "up", "told to stop"])
        self.assertIn("Lamplighter ended (3); starting it again", out)
        self.assertEqual(run.returncode, 0)

    @staticmethod
    def said(path):
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return fh.read().split("\n")[:-1]


class Doors(unittest.TestCase):
    """Who is answered when a proxy has signed people in, and what a container needs from the program."""

    @classmethod
    def setUpClass(cls):
        cls.home = PretendHome(trees=[], wait=False)

    @classmethod
    def tearDownClass(cls):
        cls.home.close()

    def door(self, **how):
        site = serve_http(self.home.player, 0, **how)
        self.addCleanup(site.close)

        def ask(path="/now", method="GET", **headers):
            con = http.client.HTTPConnection("127.0.0.1", site.server_address[1], timeout=20)
            con.request(method, path, "{}" if method == "POST" else None,
                        dict({"Content-Type": "application/json"}, **dict((k.replace("_", "-"), v) for k, v in headers.items())))
            r = con.getresponse()
            text = r.read().decode()
            con.close()
            return r.status, text
        return ask

    def test_who_comes_by_the_proxy_may_use_any_name_but_not_another_site(self):
        away = {"Host": "home.example.com", "Origin": "https://home.example.com"}
        for only in (False, True):
            ask = self.door(proxy="127.0.0.1", proxy_only=only)
            self.assertEqual(ask(Host="home.example.com")[0], 200)
            self.assertEqual(ask("/strings/find", "POST", **away)[0], 200)
            self.assertEqual(ask("/strings/find", "POST", **dict(away, Origin="https://elsewhere.example.com"))[0], 403)
            self.assertEqual(ask("/strings/find", "POST", Sec_Fetch_Site="cross-site", **away)[0], 403)

    def test_nobody_else_is_answered_when_told_so(self):
        ask = self.door(proxy="192.0.2.9", proxy_only=True)
        for path in ("/", "/now", "/settings.json", "/static/setup.js", "/health/", "/healthy"):
            code, text = ask(path)
            self.assertEqual((code, "in Home Assistant" in text), (403, True), path)
        self.assertEqual(ask(X_Forwarded_For="192.0.2.9")[0], 403)
        self.assertEqual(ask("/strings/find", "POST")[0], 403)
        self.assertEqual(ask("/health")[0], 200)                       # a container's health check, which may come from any address

    def test_beside_the_proxy_the_usual_names_hold(self):
        ask = self.door(proxy="192.0.2.9")
        self.assertEqual([ask()[0], ask(Host="home.example.com")[0]], [200, 403])

    def test_the_time_zone_is_asked_for_where_there_is_none(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("TZ", None)
            with mock.patch.object(settings.os.path, "exists", return_value=False), \
                    mock.patch.object(settings, "read_file", return_value={"time_zone": None}) as days:
                self.assertFalse(settings.zone_known())
                days.return_value = {"time_zone": "Europe/Paris"}
                self.assertTrue(settings.zone_known())
                days.side_effect = ValueError("damaged")
                self.assertTrue(settings.zone_known())
                days.side_effect, days.return_value = None, {}
                os.environ["TZ"] = "Europe/Paris"
                self.assertTrue(settings.zone_known())
        self.assertIn('"zone_known": ', self.door()()[1])

    def test_where_the_health_check_looks(self):
        path = os.path.join(self.home.root, "health")
        with mock.patch.dict(os.environ, LAMPLIGHTER_HEALTH=path):
            for listen, host in (("0.0.0.0", "127.0.0.1"), ("192.0.2.1", "192.0.2.1")):
                cli.say_health(listen, 8790)
                with open(path) as fh:
                    self.assertEqual(fh.read(), "http://%s:8790/health\n" % host)

    def test_the_log_names_an_address_that_is_of_use(self):
        self.assertIn("http://localhost:8790/", cli.addresses("0.0.0.0", 8790, "docker")[0])
        self.assertEqual(len(cli.addresses("0.0.0.0", 8790, "docker")), 1)          # not the container's own name
        self.assertEqual(cli.addresses("192.0.2.1", 8790, "addon"), ["Lamplighter in Home Assistant"])
        self.assertEqual(len(cli.addresses("0.0.0.0", 8790, "addon")), 2)

    def test_a_data_folder_it_may_not_write_in_is_said_plainly(self):
        out = io.StringIO()
        with mock.patch.object(cli, "start_settings", side_effect=PermissionError(13, "Permission denied")), redirect_stdout(out):
            self.assertEqual(cli.main(["serve", "--root", "/nowhere"]), 1)
            self.assertEqual(cli.main(["serve", "--proxy-only"]), 2)
        self.assertIn("cannot write in its data folder /nowhere", out.getvalue())


if __name__ == "__main__":
    unittest.main()
