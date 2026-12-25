"""The link to Home Assistant, with a pretend one over real sockets (lamplighter/homeassistant/pretend.py) and the real program."""
import http.server, json, os, socket, stat, threading, time, unittest, urllib.error, urllib.request
from types import SimpleNamespace
from unittest import mock

from lamplighter.engine import edits, log
from lamplighter.homeassistant import account, client, controls, lights, link
from lamplighter.demo import PretendHome
from tests.home import at_hour
from lamplighter.homeassistant.pretend import TOKEN, PretendHomeAssistant

FAST = {"AWAY_S": (0.2, 0.5), "REFUSED_S": (0.6, 60), "STARTING_S": 0.1, "TWINKLY_S": 0.5, "LOOK_S": 0.1}
GARLAND = ["Steady warm white", "Steady multicolor", "Twinkle warm white", "Demo"]
PAGES = ("", "book", "settings", "setup", "now", "state", "health", "settings.json", "homeassistant/lights")


class Modes(unittest.TestCase):
    def test_modes_are_known_by_their_words(self):
        every = ("steady-warm-white", "twinkle-warm-white", "steady-multi", "slow-fade-multi", "slow-switch", "fast-switch",
                 "slow-color-change", "slow-fade", "slow-fade-warm-white")
        self.assertEqual(lights.match([m + "-x1" for m in ("demo",) + every]), dict((m, m + "-x1") for m in every))
        white, multi, twinkle = "steady-warm-white", "steady-multi", "twinkle-warm-white"
        for names, want in ((["Cool White", "Warm White", "Multicolor", "Twinkle"],
                             {white: "Warm White", multi: "Multicolor", twinkle: "Twinkle"}),
                            (["White", "Colors", "Sparkle"], {white: "White", multi: "Colors", twinkle: "Sparkle"}),
                            (["WarmWhite", "MultiColour"], {white: "WarmWhite", multi: "MultiColour"}),
                            (["Solid", "Twinkling colors"], {white: "Solid"})):
            self.assertEqual(lights.match(names), want)

    def test_lights_nobody_knows_have_none(self):
        for names in ([], None, ["rainbow", "off"], ["Fireplace", "Police"], ["", 3, None, "x" * 300], ["None"],
                      ["White and color wave"]):
            self.assertEqual(lights.match(names), {}, names)

    def test_the_list_holds_lights_and_plugs_only(self):
        got = lights.choices([{"entity_id": e, "state": "on", "attributes": {"friendly_name": n}} for e, n in (
            ("sensor.x", "X"), ("switch.b", "Beta"), ("light.a", "alpha"), ("light.string", "String"), ("light.c", None))],
            {"light.string"})
        self.assertEqual([(c["entity"], c["name"]) for c in got], [("light.a", "alpha"), ("switch.b", "Beta"), ("light.c", "light.c")])


class Account(unittest.TestCase):
    def test_addresses(self):
        for typed, want in (("homeassistant.local", "http://homeassistant.local:8123"), (" 192.0.2.5:8123/ ", "http://192.0.2.5:8123"),
                            ("http://ha.example.com:80", "http://ha.example.com:80"),
                            ("https://ha.example.com/lovelace", "https://ha.example.com"),
                            ("https://ha.example.com:8443", "https://ha.example.com:8443"), ("[2001:db8::5]", "http://[2001:db8::5]:8123")):
            self.assertEqual(account.tidy(typed), want)
        for bad in ("", None, 5, "ftp://x", "http://", "http://me:secret@ha.example.com", "a b", "http://x:99999999", "ha\r\nx: y"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                account.tidy(bad)

    def test_a_bad_token_is_not_repeated(self):
        for bad in ("short", "with\"quotes\"and-more", "\u00e9\u00e8" * 20):
            with self.assertRaises(ValueError) as e:
                account.tidy_token(bad)
            self.assertNotIn(bad, str(e.exception))
        self.assertEqual(account.tidy_token(" %s\n%s " % (TOKEN[:9], TOKEN[9:])), TOKEN)      # broken over two lines when copied
        self.assertNotIn(TOKEN, repr(account.Account("http://192.0.2.5:8123", TOKEN)))

    def test_an_add_on_is_signed_in_by_itself(self):
        a = account.load("/nowhere", {"SUPERVISOR_TOKEN": TOKEN})
        self.assertEqual((a.host, a.port, a.socket_path, a.path, a.addon), ("supervisor", 80, "/core/websocket", "/core", True))
        self.assertIsNone(account.load("/nowhere", {}))


class Linked(unittest.TestCase):
    """Two trees, and a Home Assistant they may be linked to."""
    TREES = [{"label": "Fir", "leds": 60}, {"label": "Spruce", "leds": 60}]

    def setUp(self):
        self.addCleanup(at_hour())
        for k, v in FAST.items():
            p = mock.patch.object(link, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.lines, self.answers = [], []
        p = mock.patch.object(log, "SINK", lambda *a: self.lines.append(" ".join(map(str, a))))
        p.start()
        self.addCleanup(p.stop)
        self.ha = PretendHomeAssistant()
        self.addCleanup(self.ha.close)
        self.home = PretendHome(trees=self.TREES, wait=False)
        self.addCleanup(self.home.close)
        self.player = self.home.player

    def ask(self, path, **body):
        """The answer to a GET of homeassistant/lights, or to a POST of anything else."""
        r = urllib.request.Request(self.home.url + path, None if path == "homeassistant/lights" else json.dumps(body).encode(),
                                   {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=60) as got:
                text = got.read().decode()
        except urllib.error.HTTPError as e:
            with e:
                text = e.read().decode()
        self.answers.append(text)
        return json.loads(text)

    def now(self):
        with urllib.request.urlopen(self.home.url + "now", timeout=30) as got:
            return json.loads(got.read())

    def tree(self, name="fir"):
        return next(t for t in self.now()["trees"] if t["name"] == name)

    def until(self, what, fn, wait=60):
        end = time.monotonic() + wait
        while time.monotonic() < end:
            got = fn()
            if got:
                return got
            time.sleep(0.05)
        self.fail("never: %s\n%s" % (what, "\n".join(self.lines[-20:])))

    def is_state(self, state):
        self.until("the link is " + state, lambda: self.now()["home_assistant"]["state"] == state)

    def connect(self):
        got = self.ask("homeassistant/connect", address=self.ha.address, token=TOKEN)
        self.assertNotIn("error", got)
        self.is_state("ok")
        self.until("what plays now is shown", lambda: self.ha.state("sensor.lamplighter_all_now"))


class TheControls(Linked):
    def test_they_appear_and_go_both_ways(self):
        ha = self.ha
        self.connect()
        self.assertEqual(ha.ours(), sorted(k % t for t in ("fir", "spruce", "all") for k in (
            "input_boolean.lamplighter_%s_on", "input_select.lamplighter_%s_look", "input_number.lamplighter_%s_brightness",
            "input_button.lamplighter_%s_schedule", "sensor.lamplighter_%s_now")))
        self.assertEqual([ha.name("input_" + n) for n in ("boolean.lamplighter_fir_on", "select.lamplighter_fir_look")],
                         ["Fir", "Fir look"])
        self.until("a look plays", lambda: self.tree()["look"])
        for t in ("fir", "all"):
            ha.act("input_select.select_option", "input_select.lamplighter_%s_look" % t, option="Ember")
            self.until("Ember plays", lambda: self.tree()["look"] == "Ember" and self.tree()["state"] == "picked")
        self.until("on both", lambda: self.tree("spruce")["look"] == "Ember")
        ha.act("input_number.set_value", "input_number.lamplighter_fir_brightness", value=35)
        self.until("35 %", lambda: self.home.strings["fir"].brightness == 35)
        ha.act("input_boolean.turn_off", "input_boolean.lamplighter_fir_on")
        self.until("off", lambda: self.home.strings["fir"].mode == "off")
        self.until("said so", lambda: ha.state("sensor.lamplighter_fir_now") == "Off"
                   and ha.state("input_select.lamplighter_fir_look") == "No look")
        ha.act("input_boolean.turn_on", "input_boolean.lamplighter_fir_on")
        ha.act("input_button.press", "input_button.lamplighter_all_schedule")
        self.until("all on the schedule", lambda: [t["state"] for t in self.now()["trees"]] == ["schedule"] * 2)
        # and what Lamplighter changes is shown, without coming back as a person's wish
        self.ask("tree/spruce/pick", look="Snowfall")
        self.until("shown", lambda: ha.state("input_select.lamplighter_spruce_look") == "Snowfall")
        self.ask("tree/spruce/program")
        self.until("shown", lambda: ha.state("input_select.lamplighter_spruce_look") != "Snowfall")
        time.sleep(0.5)
        self.assertEqual(self.tree("spruce")["state"], "schedule")

    def test_a_wish_that_cannot_be_is_put_back(self):
        self.connect()
        self.until("a look plays", lambda: self.tree()["look"])
        self.ask("tree/fir/pick", look="Ember")
        self.until("shown", lambda: self.ha.state("input_select.lamplighter_fir_look") == "Ember")
        for option in (controls.NONE, controls.MIXED, "There is no such look"):
            self.ha.act("input_select.select_option", "input_select.lamplighter_fir_look", option=option)
            self.until("put back", lambda: self.ha.state("input_select.lamplighter_fir_look") == "Ember")
        self.until("it plays, once it is drawn", lambda: self.tree()["look"] == "Ember")

    def test_they_follow_the_trees_and_leave_alone_what_is_not_theirs(self):
        ha = self.ha
        ha.items["input_boolean"]["vacation"] = {"id": "vacation", "name": "Vacation"}
        self.connect()
        self.ask("settings/tree-rename", tree="fir", label="Porch tree")
        self.until("renamed", lambda: ha.name("input_boolean.lamplighter_fir_on") == "Porch tree")
        self.ask("settings/tree-remove", tree="spruce")
        self.until("gone, and the ones for all trees", lambda: len(ha.ours()) == 5 and all("fir" in e for e in ha.ours()))
        self.assertIn("vacation", ha.items["input_boolean"])
        self.ask("homeassistant/forget")
        self.assertEqual(ha.ours(), [])
        self.assertIn("vacation", ha.items["input_boolean"])
        self.assertFalse(os.path.exists(os.path.join(self.home.root, account.FILE)))
        self.is_state("none")

    def test_a_person_who_is_no_administrator_and_missing_helpers_are_said(self):
        self.ha.admin = False
        self.ask("homeassistant/connect", address=self.ha.address, token=TOKEN)
        self.is_state("not-admin")
        self.assertIn("administrator", self.now()["home_assistant"]["said"])
        self.ask("homeassistant/forget")
        self.ha.admin, self.ha.helpers_on = True, False
        self.ask("homeassistant/connect", address=self.ha.address, token=TOKEN)
        self.is_state("no-helpers")


class ComingAndGoing(Linked):
    def test_away_and_back(self):
        self.connect()
        self.until("a look plays", lambda: self.tree()["look"] and self.home.strings["fir"].mode == "rt")
        self.ha.stop()
        self.is_state("away")
        self.ask("tree/fir/pick", look="Snowfall")
        self.until("it plays", lambda: self.tree()["look"] == "Snowfall")
        sent = self.player.trees["fir"].sent
        time.sleep(2)
        self.assertGreater(self.player.trees["fir"].sent, sent + 15)
        self.assertEqual(len([x for x in self.lines if "does not answer" in x]), 1)
        self.ha.running = False
        self.ha.start()
        self.is_state("starting")
        self.ha.running = True
        self.is_state("ok")
        self.until("the truth is shown", lambda: self.ha.state("input_select.lamplighter_fir_look") == "Snowfall")
        self.ha.act("input_select.select_option", "input_select.lamplighter_fir_look", option="Ember")
        self.until("the controls work again", lambda: self.tree()["look"] == "Ember")

    def test_a_refused_token_is_tried_seldom_and_taken_again(self):
        self.connect()
        self.ha.token = "another-token-altogether-12345"
        self.ha.stop()
        self.ha.start()
        self.is_state("refused")
        tried = self.ha.sign_ins
        time.sleep(0.3)
        self.assertEqual(self.ha.sign_ins, tried)
        self.ha.token = TOKEN
        self.is_state("ok")

    def test_one_that_says_nothing_any_more_is_given_up(self):
        self.connect()
        with mock.patch.object(client, "QUIET_S", 0.3), mock.patch.object(client, "ANSWER_S", 0.5):
            self.ha.silent = True
            self.is_state("away")
        self.ha.silent = False
        self.is_state("ok")

    def test_without_one_nothing_is_tried_or_said(self):
        self.home.homeassistant.make = tried = mock.Mock(side_effect=OSError)
        self.until("a look plays", lambda: self.tree()["look"])
        time.sleep(1)
        self.assertFalse(tried.called)
        d = self.now()["home_assistant"]
        self.assertEqual((d["state"], d["problem"], d["said"]), ("none", None, link.SAID["none"]))
        self.assertEqual([x for x in self.lines if "Home Assistant" in x], [])
        self.assertEqual(self.ask("homeassistant/lights"), {"lights": []})

    def test_what_does_not_work_is_said_when_it_is_typed_and_not_kept(self):
        for address, token, words in ((self.ha.address, "a-wrong-token-1234567890", "did not accept that token"),
                                      ("127.0.0.1:1", TOKEN, "did not answer"), (self.home.url, TOKEN, "it is not Home Assistant"),
                                      ("", TOKEN, "Type the address"), (self.ha.address, "", "Paste the token")):
            got = self.ask("homeassistant/connect", address=address, token=token)
            self.assertIn(words, got.get("error", ""))
        self.assertFalse(os.path.exists(os.path.join(self.home.root, account.FILE)))


class Moved(Linked):
    """A newer Home Assistant listens on port 80. Port 8123 sends its callers there for a while, and then is closed."""

    def test_an_address_without_a_port_is_tried_at_both(self):
        for typed, want in (("homeassistant.local", [8123, 80]), ("http://192.0.2.5/", [8123, 80]), ("192.0.2.5:8123", [8123]),
                            ("http://192.0.2.5:80", [80]), ("[2001:db8::5]", [8123, 80])):
            self.assertEqual([int(w.rpartition(":")[2]) for w in account.ways(typed)], want, typed)
        self.assertEqual(account.ways("https://ha.example.com"), ["https://ha.example.com"])
        with mock.patch.object(account, "ways", return_value=["http://127.0.0.1:1", self.ha.address]):
            self.assertNotIn("error", self.ask("homeassistant/connect", address="127.0.0.1", token=TOKEN))
        self.is_state("ok")
        self.assertEqual(account.load(self.home.root, {}).address, self.ha.address)

    def test_what_a_container_cannot_reach_is_explained(self):
        self.assertIn("is the container itself", self.ask("homeassistant/connect", address="localhost:1", token=TOKEN).get("error", ""))
        self.assertIn("address in numbers", client.why(socket.gaierror(8, "no such name"), "homeassistant.local"))

    def sends_to(self, where):
        """The address of a server that sends every caller to `where`; {path} is what was asked for."""
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(307)
                self.send_header("Location", where.format(path=self.path))
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return "http://127.0.0.1:%d" % srv.server_address[1]

    def test_the_old_address_still_signs_in_and_the_new_one_is_kept(self):
        got = self.ask("homeassistant/connect", address=self.sends_to(self.ha.address + "{path}"), token=TOKEN)
        self.assertNotIn("error", got)
        self.is_state("ok")
        self.assertEqual(account.load(self.home.root, {}).address, self.ha.address)

    def test_one_that_moves_later_is_found_too(self):
        self.connect()
        self.is_state("ok")
        old = account.Account(self.sends_to(self.ha.address + "{path}"), TOKEN)
        account.save(self.home.root, old)
        self.home.homeassistant._use(old)
        self.is_state("ok")
        self.assertEqual(account.load(self.home.root, {}).address, self.ha.address)

    def test_the_token_is_not_taken_to_another_host(self):
        there = self.ha.address.replace("127.0.0.1", "localhost")
        for where in (there + "{path}", "ftp://127.0.0.1/api/websocket", self.ha.address + "/elsewhere",
                      "http://127.0.0.1:x/api/websocket"):
            before = self.ha.sign_ins
            got = self.ask("homeassistant/connect", address=self.sends_to(where), token=TOKEN)
            self.assertIn("it is not Home Assistant", got.get("error", ""), where)
            self.assertEqual(self.ha.sign_ins, before)
        safe = account.Account("https://example.com", TOKEN)
        self.assertIsNone(account.moved(safe, "http://example.com/api/websocket"))
        self.assertEqual(account.moved(account.Account("http://example.com:8123", TOKEN), "https://example.com/api/websocket").address,
                         "https://example.com:443")


class TheToken(Linked):
    def test_it_is_said_nowhere(self):
        """In no page, answer, error or line of the log: signed in, refused, away, and when something breaks."""
        wrong = "another-secret-that-is-wrong-98765"
        self.ask("homeassistant/connect", address=self.ha.address, token=wrong)
        self.ask("homeassistant/connect", address="127.0.0.1:1", token=TOKEN)
        self.ask("homeassistant/connect", address=self.ha.address + "/" + TOKEN, token=TOKEN + "\u00e9")
        self.connect()
        path = os.path.join(self.home.root, account.FILE)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

        def look():
            for page in PAGES:
                with urllib.request.urlopen(self.home.url + page, timeout=60) as got:
                    self.answers.append(got.read().decode("utf-8", "replace") + str(got.headers))
        look()
        with mock.patch.object(client.Client, "wait", side_effect=RuntimeError("Bearer " + TOKEN)):
            self.is_state("away")
            look()
        self.is_state("ok")
        self.ha.token = wrong
        self.ha.stop()
        self.ha.start()
        self.is_state("refused")
        look()
        self.ask("homeassistant/connect", address=self.ha.address, token=TOKEN)
        # a new address alone does not send the token there
        self.assertIn("Paste the token", self.ask("homeassistant/connect", address="127.0.0.1:%d" % self.ha.port)["error"])
        for text in self.answers + self.lines:
            self.assertNotIn(TOKEN, text)
            self.assertNotIn(wrong, text)
        for folder, _, names in os.walk(self.home.root):
            for n in names:
                if n != account.FILE:
                    with open(os.path.join(folder, n), "rb") as fh:
                        self.assertNotIn(TOKEN.encode(), fh.read(), n)


class BuiltInLights(Linked):
    def pick(self, tree, entity):
        got = self.ask("settings/tree-change", tree=tree, clear_entity=entity)
        self.assertNotIn("error", got)
        return next(t for t in got["trees"]["trees"] if t["name"] == tree)

    def test_a_plug_a_light_with_modes_and_an_unknown_one(self):
        ha = self.ha
        ha.add("switch.window_plug")
        ha.add("light.garland", effect_list=GARLAND, effect="Demo")
        ha.add("light.lamp", effect_list=["rainbow", "off"])
        self.connect()
        got = set(c["entity"] for c in self.ask("homeassistant/lights")["lights"])
        self.assertEqual(got, {"switch.window_plug", "light.garland", "light.lamp"})
        fir = self.player.trees["fir"]                          # its map, once met, starts the look again
        self.until("a look plays on the string's own map", lambda: fir.string.layout and fir.feed)
        feed = fir.feed
        self.assertIs(self.pick("fir", "switch.window_plug").get("clear_modes"), False)
        self.until("taken in", lambda: self.player.trees["fir"].string.clear_entity)
        self.assertFalse(feed.closed)                          # picking lights does not start the show again
        self.assertEqual(self.pick("spruce", "light.garland")["clear_modes"], dict(zip(
            ("steady-warm-white", "steady-multi", "twinkle-warm-white"), GARLAND)))
        rules, trees = self.player.programs.rulebook, self.player.trees
        self.until("their looks play", lambda: all(self.tree(t)["own"] for t in ("fir", "spruce")))
        for look in ("Ember", "Snowfall", "Classic 4"):
            for tree in ("fir", "spruce"):
                self.ask("tree/%s/pick" % tree, look=look)
                self.until("the look plays", lambda: self.tree(tree)["look"] == look and trees[tree].wave is None)
                st = trees[tree].desired
                self.assertIsNone(rules.check(st.look, st.clear), st)
            want = lights.wanted(trees["spruce"], GARLAND)
            self.until("the garland goes with it", lambda: ha.state("light.garland") == want[1] and (
                want[2] is None or ha.states["light.garland"]["a"]["effect"] == want[2]))
            self.until("the plug too", lambda: ha.state("switch.window_plug") == lights.wanted(trees["fir"], [])[1])
        self.ask("tree/spruce/off")
        self.until("off with its tree", lambda: ha.state("light.garland") == "off")
        # by hand it stays as somebody has it, until something changes
        ha.act("light.turn_on", "light.garland")
        time.sleep(0.5)
        self.assertEqual(ha.state("light.garland"), "on")
        self.assertIs(self.pick("fir", "light.lamp").get("clear_modes"), False)
        self.ask("tree/fir/off")
        self.until("the lamp is told off", lambda: ("light.lamp", {}) in ha.did("light.turn_off"))
        self.assertFalse([d for e, d in ha.did("light.turn_on") if e == "light.lamp" and d])

    def test_the_pages_say_whether_they_are_on_or_off(self):
        """In `now`, which the first page, the trees page and the tree's box all show: on, off, or not known."""
        ha = self.ha
        ha.add("switch.window_plug", state="on")
        self.assertEqual(self.tree()["built_in"], "")                                   # it has none
        with edits.CHANGING:
            edits.change_tree(self.player.settings, "fir", clear_entity="switch.window_plug")

        def says(words):
            self.until(words, lambda: self.tree()["built_in"] == "Built-in lights: " + words)
            return self.tree()["clear_on"]
        says("not known. Home Assistant is not connected.")
        self.connect()
        for look, clear, state in (("Ember", None, "off"), ("Gold Solid", "on", "on"), ("Ember", None, "off")):
            self.ask("tree/fir/pick", look=look, **({"clear": clear} if clear else {}))
            self.assertIs(says(state + " for this look."), state == "on")
            self.assertEqual(ha.state("switch.window_plug"), state)
        with mock.patch.object(lights, "SOON_S", 0):
            ha.act("switch.turn_on", "switch.window_plug")                              # by hand
            self.assertIs(says("on, though this look goes with them off."), True)
            ha.act("switch.turn_off", "switch.window_plug")
            says("off for this look.")
        ha.add("switch.window_plug", state="unavailable")
        says("not known. They do not answer Home Assistant just now.")
        ha.drop("switch.window_plug")
        says("not known. Home Assistant has not said.")
        ha.add("switch.window_plug", state="off")
        says("off for this look.")
        self.ask("tree/fir/off")
        says("off, like the tree.")
        ha.stop()
        says("not known. Lamplighter cannot reach Home Assistant just now.")

    def test_the_words_for_every_way_they_can_stand(self):
        """Never "off" unless Home Assistant says off, and never "for this look" while another look is coming in."""
        def tree(own, look="Ember", wants="Ember", wave=None):
            d = SimpleNamespace(look=wants)
            string = self.player.trees["fir"].string._replace(clear_entity="switch.x", clear_modes=False)
            return SimpleNamespace(name="fir", string=string, own=own, look=look, desired=d, wave=wave)

        def says(t, state, told=None, at=0.0, failed=False, link_is="ok"):
            tell = SimpleNamespace(told={"fir": told}, at={"fir": at}, failed={"fir": 1} if failed else {})
            seen = {} if state is None else {"switch.x": {"state": state, "attributes": {}}}
            return lights.doing(t, SimpleNamespace(state=link_is, seen=seen, lights=tell))
        off, on = ("switch.x", "off", None), ("switch.x", "on", None)
        now = time.monotonic()
        for t, state, more, lit, words in (
                (tree("off"), "off", {}, False, "off for this look."), (tree("on"), "on", {}, True, "on for this look."),
                (tree(None), "on", {}, True, "on. Lamplighter leaves them as they are now."),
                (tree("off", look="Snowfall"), "off", {}, False, "off."), (tree("on", wave=1), "on", {}, True, "on."),
                (tree("off"), "on", {"told": on}, True, "on. They are being turned off."),
                (tree("on"), "off", {"told": on, "at": now}, False, "off. They are being turned on."),
                (tree("on"), "off", {"told": on, "at": now - 60}, False, "off, though this look goes with them on."),
                (tree("off"), "on", {"told": None, "failed": True}, True, "on, though this look goes with them off."),
                (tree("off", None, None), "off", {}, False, "off, like the tree."),
                (tree("off", None, None), "on", {"told": off, "at": now - 60}, True, "on, though the tree is off.")):
            self.assertEqual(says(t, state, **more), (lit, "Built-in lights: " + words))
        for state, link_is in ((None, "ok"), ("unavailable", "ok"), ("unknown", "ok"), (None, "ok"), ("off", "away"), ("off", "refused"),
                               ("off", "connecting"), ("off", "starting"), ("off", "none")):
            lit, words = says(tree("off"), state, link_is=link_is)
            self.assertIsNone(lit)
            self.assertTrue(words.startswith("Built-in lights: not known. "), words)

    def test_modes_corrected_on_the_page_are_used(self):
        self.ha.add("light.garland", effect_list=["Program A", "Program B"])
        self.connect()
        self.assertIs(self.pick("fir", "light.garland").get("clear_modes"), False)
        got = self.ask("settings/tree-change", tree="fir", clear_modes={"steady-multi": "Program B", "steady-warm-white": "Program A"})
        self.assertNotIn("error", got)
        self.ask("tree/fir/pick", look="Gold Solid", clear="steady-warm-white")
        self.until("used", lambda: [d for e, d in self.ha.did("light.turn_on") if d.get("effect") in ("Program A", "Program B")])
        self.assertIn("error", self.ask("settings/tree-change", tree="fir", clear_modes={"no such mode": "X"}))
        self.assertIn("error", self.ask("settings/tree-change", tree="fir", clear_entity="lock.front_door"))
        self.ask("settings/tree-change", tree="fir", clear_entity=None)
        self.until("let go", lambda: self.player.trees["fir"].string.clear_entity == "")

    def test_a_light_that_is_away_is_told_when_it_is_back_and_its_modes_are_learned(self):
        self.ha.add("light.garland", state="unavailable")
        self.connect()
        with edits.CHANGING:
            edits.change_tree(self.player.settings, "fir", clear_entity="light.garland")
        self.ask("tree/fir/pick", look="Ember")
        time.sleep(0.5)
        self.assertEqual(self.ha.did("light.turn_on") + self.ha.did("light.turn_off"), [])
        self.ha.add("light.garland", effect_list=GARLAND)
        self.until("its modes are written down", lambda: self.player.trees["fir"].string.clear_modes)
        self.until("told", lambda: self.ha.did("light.turn_on") + self.ha.did("light.turn_off"))

    def test_a_pick_before_the_first_look_is_kept(self):
        """Somebody picks while the first day is still being made: it is played when the control loop gets there."""
        with mock.patch.object(self.player, "control", lambda: None):
            self.until("no pass is under way", lambda: self.player.began is None)
            with self.player.lock:
                self.player.slot = None
            self.player.act("fir", "pick", "Gold Solid")
        self.until("it plays", lambda: self.tree()["look"] == "Gold Solid")
        self.assertEqual(self.player.trees["fir"].why, "picked")

    def test_a_failing_and_a_missing_light_are_said_in_words(self):
        self.ha.add("switch.window_plug")
        self.ha.fails = {"switch.turn_on": "home_assistant_error", "switch.turn_off": "home_assistant_error"}
        self.connect()
        self.pick("fir", "switch.window_plug")
        self.ask("tree/fir/pick", look="Gold Solid", clear="on")   # the lights on, whatever the day has
        said = self.until("said", lambda: [p for p in self.now()["problems"] if "switch.window_plug" in p])
        self.assertIn("could not switch Fir's built-in lights", said[0])
        with mock.patch.object(lights, "AGAIN_S", 0):
            self.ha.fails = {}
            self.until("over", lambda: not [p for p in self.now()["problems"] if "window_plug" in p])
            self.until("on", lambda: self.ha.state("switch.window_plug") == "on")
        with mock.patch.object(lights, "MISSING_S", 0):
            self.ha.drop("switch.window_plug")
            self.ask("tree/fir/off")
            self.until("missing", lambda: [p for p in self.now()["problems"] if "not in Home Assistant any more" in p])


class DrivenTwice(Linked):
    def test_a_string_that_its_twinkly_integration_drives_too_is_said_with_what_to_do(self):
        self.until("the string is met", lambda: self.player.trees["fir"].link.id)
        mac = ":".join("%02X" % b for b in self.home.strings["fir"].mac)
        self.ha.twinkly(mac)
        self.connect()
        said = self.until("noticed", lambda: [p for p in self.now()["problems"] if "Twinkly integration" in p])
        self.assertEqual(said, [link.SHARED % ("Fir", "Window string")])
        for words in ("Fir", "freeze or jump", "Settings, Devices & services, Twinkly", "disable Window string"):
            self.assertIn(words, said[0])
        self.ha.twinkly(mac, disabled="user")
        self.until("over", lambda: not [p for p in self.now()["problems"] if "Twinkly integration" in p])
        self.ha.twinkly("02:00:00:00:00:" + "01")                    # another string is no matter
        time.sleep(1)
        self.assertEqual([p for p in self.now()["problems"] if "Twinkly" in p], [])


class AsAnAddOn(unittest.TestCase):
    def test_nobody_types_anything(self):
        """The Supervisor's address and token are enough, through its own paths, and neither page nor person can change them."""
        ha = PretendHomeAssistant()
        self.addCleanup(ha.close)
        for p in (mock.patch.object(account, "SUPERVISOR", ha.address + "/core"), mock.patch.dict(os.environ, SUPERVISOR_TOKEN=TOKEN),
                  mock.patch.object(log, "SINK", lambda *a: None)):
            p.start()
            self.addCleanup(p.stop)
        home = PretendHome(trees=Linked.TREES[:1], wait=False)
        self.addCleanup(home.close)
        end = time.monotonic() + 30
        while time.monotonic() < end and not ha.state("sensor.lamplighter_fir_now"):
            time.sleep(0.05)
        self.assertEqual(len(ha.ours()), 5)              # one tree: none for all trees
        said = home.homeassistant.status()
        self.assertEqual((said["state"], said["addon"], said["address"]), ("ok", True, None))
        for change in (home.homeassistant.forget, lambda: home.homeassistant.connect(ha.address, TOKEN)):
            with self.assertRaises(ValueError):
                change()
        self.assertFalse(os.path.exists(os.path.join(home.root, account.FILE)))


class Stopping(Linked):
    def test_what_plays_now_is_not_known_when_it_stops(self):
        self.connect()
        self.home.homeassistant.stop()
        self.assertEqual(self.ha.state("sensor.lamplighter_fir_now"), "unavailable")
        self.assertFalse([t for t in threading.enumerate() if t.name == "homeassistant" and t.is_alive()])


if __name__ == "__main__":
    unittest.main()
