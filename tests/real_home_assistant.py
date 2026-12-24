"""Lamplighter with a real, fresh Home Assistant: the official image in a container on this computer, with invented lights.

    python3 -m tests.real_home_assistant              start one, prove everything below on it, take it away
    python3 -m tests.real_home_assistant start        only start one, and print its address, its sign-in and a token
    python3 -m tests.real_home_assistant stop         take that one away

It needs Docker, and nothing else: no account and no other device. The proof plays pretend strings:

    controls    nothing but the address and a token, and the controls of two trees are there; on and off, look, brightness
                and back to schedule from Home Assistant reach the tree and its string; what Lamplighter changes shows there
    lights      a plug, a light with modes and a light nobody knows are picked from the list and follow the schedule
    names       a tree renamed, added and removed: its controls too
    restart     Home Assistant is stopped and started: no frame is missed, and the controls work again by themselves
    twinkly     its own Twinkly integration on one of the strings is noticed, and so is its end
    token       the token is in no answer of Lamplighter's and no line of its log

HomeAssistant is the container for another script to use: with HomeAssistant() as ha: ha.url, ha.token, ha.states().
"""
import argparse, json, os, subprocess, sys, tempfile, threading, time, urllib.error, urllib.parse, urllib.request

IMAGE = os.environ.get("HOME_ASSISTANT_IMAGE", "ghcr.io/home-assistant/home-assistant:stable")
NAME, PORT = "lamplighter-try-home-assistant", 18123
WHO, WORD = "tester", "a password for trying"      # of a Home Assistant that is on this computer only and thrown away
PLUG, MODES, LAMP = "switch.window_plug", "light.garland", "light.cabin_lamp"
SETTINGS = """
default_config:
homeassistant:
  name: Try
  time_zone: UTC
input_boolean:
  plug_relay: {name: Plug relay}
  garland_relay: {name: Garland relay}
  lamp_relay: {name: Lamp relay}
input_text:
  garland_mode: {name: Garland mode, initial: Demo}
template:
  - switch:
      - name: Window plug
        unique_id: window_plug
        state: "{{ is_state('input_boolean.plug_relay', 'on') }}"
        turn_on: {action: input_boolean.turn_on, target: {entity_id: input_boolean.plug_relay}}
        turn_off: {action: input_boolean.turn_off, target: {entity_id: input_boolean.plug_relay}}
  - light:
      - name: Garland
        unique_id: garland
        state: "{{ is_state('input_boolean.garland_relay', 'on') }}"
        turn_on: {action: input_boolean.turn_on, target: {entity_id: input_boolean.garland_relay}}
        turn_off: {action: input_boolean.turn_off, target: {entity_id: input_boolean.garland_relay}}
        effect_list: "{{ ['Steady warm white', 'Steady multicolor', 'Twinkle warm white', 'Slow fade', 'Demo'] }}"
        effect: "{{ states('input_text.garland_mode') }}"
        set_effect:
          - action: input_text.set_value
            target: {entity_id: input_text.garland_mode}
            data: {value: "{{ effect }}"}
          - action: input_boolean.turn_on
            target: {entity_id: input_boolean.garland_relay}
      - name: Cabin lamp
        unique_id: cabin_lamp
        state: "{{ is_state('input_boolean.lamp_relay', 'on') }}"
        turn_on: {action: input_boolean.turn_on, target: {entity_id: input_boolean.lamp_relay}}
        turn_off: {action: input_boolean.turn_off, target: {entity_id: input_boolean.lamp_relay}}
"""


def docker(*args, **more):
    r = subprocess.run(("docker",) + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, **more)
    if r.returncode and not more.get("input") and args[0] != "rm":
        raise SystemExit("docker %s: %s" % (args[0], r.stdout.strip()[-400:]))
    return r.stdout


def until(what, fn, wait=60, every=0.25):
    """What fn() gives once it is true. AssertionError naming `what` when that takes longer than `wait` seconds."""
    end = time.monotonic() + wait
    while time.monotonic() < end:
        got = fn()
        if got:
            return got
        time.sleep(every)
    raise AssertionError("never: " + what)


class HomeAssistant(object):
    def __init__(self, port=PORT, name=NAME, settings=SETTINGS):
        self.port, self.name, self.url, self.token = port, name, "http://127.0.0.1:%d" % port, None
        docker("rm", "-f", "-v", name)
        docker("create", "--name", name, "-p", "127.0.0.1:%d:8123" % port, "--add-host", "host.docker.internal:host-gateway", IMAGE)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "configuration.yaml"), "w") as fh:
                fh.write(settings)
            docker("cp", os.path.join(d, "configuration.yaml"), name + ":/config/configuration.yaml")
        try:
            docker("start", name)
            self._first_run()
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def close(self):
        docker("rm", "-f", "-v", self.name)

    def stop(self):
        docker("stop", "-t", "60", self.name)

    def start(self):
        docker("start", self.name)

    def ask(self, method, path, body=None, form=False):
        data = None if body is None else (urllib.parse.urlencode(body) if form else json.dumps(body)).encode()
        r = urllib.request.Request(self.url + path, data, method=method, headers={
            "Content-Type": "application/x-www-form-urlencoded" if form else "application/json"})
        if self.token:
            r.add_header("Authorization", "Bearer " + self.token)
        with urllib.request.urlopen(r, timeout=30) as got:
            text = got.read()
        return json.loads(text) if text else None

    def _up(self):
        try:
            return self.ask("GET", "/api/onboarding") is not None
        except (OSError, ValueError):
            return False

    def _first_run(self):
        """What its own first pages do: an owner, then the few questions; and a long-lived token, as its profile page makes one."""
        from lamplighter.homeassistant import account, client
        until("Home Assistant answers", self._up, 300, 1)
        me = self.url + "/"
        code = self.ask("POST", "/api/onboarding/users", {"client_id": me, "name": "Tester", "username": WHO, "password": WORD,
                                                         "language": "en"})["auth_code"]
        self.token = self.ask("POST", "/auth/token", {"grant_type": "authorization_code", "code": code, "client_id": me},
                              form=True)["access_token"]
        for step, body in (("core_config", {}), ("analytics", {}), ("integration", {"client_id": me, "redirect_uri": me})):
            self.ask("POST", "/api/onboarding/" + step, body)
        c = client.Client(account.Account(self.url, self.token))
        self.token = c.call("auth/long_lived_access_token", client_name="Lamplighter", lifespan=30)
        c.close()
        until("Home Assistant has started", self.running, 300, 1)

    def running(self):
        try:
            return self.ask("GET", "/api/config")["state"] == "RUNNING"
        except (OSError, ValueError):
            return False

    def states(self):
        return dict((s["entity_id"], s) for s in self.ask("GET", "/api/states"))

    def state(self, entity):
        try:
            return self.ask("GET", "/api/states/" + entity)["state"]
        except urllib.error.HTTPError:
            return None

    def act(self, action, entity, **data):
        self.ask("POST", "/api/services/" + action.replace(".", "/"), dict(data, entity_id=entity))


class Proof(object):
    """The proof, step by step. Each step prints a line; the first thing that is not so ends it."""

    def __init__(self, ha):
        from lamplighter.demo import PretendHome
        from lamplighter.engine import log
        self.ha, self.lines = ha, []
        log.SINK = lambda *a: self.lines.append(" ".join(map(str, a)))
        self.home = PretendHome(trees=[{"label": "Fir", "leds": 400}, {"label": "Spruce", "leds": 600}])
        self.answers = []

    def post(self, path, **body):
        r = urllib.request.Request(self.home.url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=60) as got:
                text = got.read().decode()
        except urllib.error.HTTPError as e:
            text = e.read().decode()
        self.answers.append(text)
        return json.loads(text)

    def get(self, path):
        with urllib.request.urlopen(self.home.url + path, timeout=60) as got:
            text = got.read().decode()
        self.answers.append(text)
        return json.loads(text)

    def tree(self, name="fir"):
        return next(t for t in self.get("now")["trees"] if t["name"] == name)

    def shows(self, entity, value, wait=10):
        until("%s shows %s (it shows %s)" % (entity, value, self.ha.state(entity)), lambda: self.ha.state(entity) == value, wait)

    def controls(self):
        ha = self.ha
        said = self.post("homeassistant/connect", address="127.0.0.1:%d" % ha.port, token="not-the-right-token-at-all")
        assert "did not accept that token" in said["error"], said
        said = self.post("homeassistant/connect", address="127.0.0.1:%d" % ha.port, token=ha.token)
        assert "error" not in said, said
        until("the controls are made", lambda: self.get("now")["home_assistant"]["state"] == "ok", 30)
        until("what plays now is there", lambda: ha.state("sensor.lamplighter_all_now"), 10)
        have = ha.states()
        for t in ("fir", "spruce", "all"):
            for e in ("input_boolean.lamplighter_%s_on", "input_select.lamplighter_%s_look", "input_number.lamplighter_%s_brightness",
                      "input_button.lamplighter_%s_schedule", "sensor.lamplighter_%s_now"):
                assert e % t in have, "%s is not there" % (e % t)
        assert have["input_select.lamplighter_fir_look"]["attributes"]["friendly_name"] == "Fir look"
        fir = self.home.strings["fir"]
        until("the first look plays", lambda: self.tree()["look"], 60)
        ha.act("input_select.select_option", "input_select.lamplighter_fir_look", option="Ember")
        until("Ember plays on Fir", lambda: self.tree()["look"] == "Ember" and self.tree()["state"] == "picked", 30)
        self.shows("sensor.lamplighter_fir_now", "Ember")
        ha.act("input_number.set_value", "input_number.lamplighter_fir_brightness", value=35)
        until("the string is at 35 %", lambda: fir.brightness == 35, 10)
        ha.act("input_boolean.turn_off", "input_boolean.lamplighter_fir_on")
        until("the string is off", lambda: fir.mode == "off", 15)
        self.shows("sensor.lamplighter_fir_now", "Off")
        ha.act("input_boolean.turn_on", "input_boolean.lamplighter_fir_on")
        until("the string streams again", lambda: fir.mode == "rt", 30)
        ha.act("input_select.select_option", "input_select.lamplighter_all_look", option="Snowfall")
        until("Snowfall on both", lambda: all(self.tree(t)["look"] == "Snowfall" for t in ("fir", "spruce")), 30)
        ha.act("input_button.press", "input_button.lamplighter_all_schedule")
        until("both on the schedule", lambda: all(self.tree(t)["state"] == "schedule" for t in ("fir", "spruce")), 30)
        self.post("tree/spruce/pick", look="Ember")
        self.shows("input_select.lamplighter_spruce_look", "Ember")
        self.shows("input_select.lamplighter_all_look", "Different looks")
        self.post("tree/spruce/brightness", level=60)
        self.shows("input_number.lamplighter_spruce_brightness", "60.0")
        self.post("tree/spruce/off")
        self.shows("input_boolean.lamplighter_spruce_on", "off")
        self.post("tree/spruce/on")
        self.post("tree/spruce/program")
        self.shows("input_boolean.lamplighter_spruce_on", "on")
        return "15 controls made by themselves; look, brightness, on and off go both ways"

    def lights(self):
        ha, found = self.ha, dict((c["entity"], c) for c in self.get("homeassistant/lights")["lights"])
        assert {PLUG, MODES, LAMP} <= set(found), sorted(found)
        assert not [e for e in found if "lamplighter" in e], sorted(found)
        assert found[MODES]["match"]["steady-multi"] == "Steady multicolor" and "Demo" not in found[MODES]["match"].values(), found[MODES]
        self.post("settings/tree-change", tree="fir", clear_entity=PLUG)
        got = self.post("settings/tree-change", tree="spruce", clear_entity=MODES)
        assert next(t for t in got["trees"]["trees"] if t["name"] == "spruce")["clear_modes"], got
        until("Lamplighter's day has built-in lights", lambda: not self.get("now")["making"] and self.tree("spruce")["own"], 90)

        def right(tree, entity):
            """The entity is as the tree's own words say."""
            t = self.home.player.trees[tree]
            from lamplighter.homeassistant import lights
            s = ha.states()[entity]
            want = lights.wanted(t, lights.effects_of(s["attributes"]))
            return want and s["state"] == want[1] and (not want[2] or s["attributes"].get("effect") == want[2])
        rules = self.home.player.programs.rulebook
        for tree, entity in (("fir", PLUG), ("spruce", MODES)):
            until("%s follows %s's schedule" % (entity, tree), lambda: right(tree, entity), 30)
            for look in ("Ember", "Snowfall", "All Red", "Classic 4"):
                self.post("tree/%s/pick" % tree, look=look)
                until("%s goes with %s" % (entity, look), lambda: self.tree(tree)["look"] == look and right(tree, entity), 30)
                own = self.home.player.trees[tree].desired
                assert rules.check(own.look, own.clear) is None, own
        self.post("tree/spruce/off")
        until("the garland is off with its tree", lambda: ha.state(MODES) == "off", 30)
        self.post("tree/spruce/on")
        self.post("tree/spruce/program")
        until("the garland is back", lambda: right("spruce", MODES), 30)
        self.post("settings/tree-change", tree="fir", clear_entity=LAMP)
        until("nothing is known of the lamp's modes", lambda: self.home.player.trees["fir"].string.clear_modes == (), 20)
        self.post("tree/fir/program")
        until("the lamp follows", lambda: right("fir", LAMP), 60)
        self.post("tree/fir/off")
        until("the lamp is off with its tree", lambda: ha.state(LAMP) == "off", 30)
        self.post("tree/fir/on")
        until("the lamp follows again", lambda: right("fir", LAMP), 30)
        return "a plug, a light with modes and an unknown light picked from the list; each follows, within the pairing rules"

    def names(self):
        ha = self.ha
        self.post("settings/tree-rename", tree="fir", label="Porch tree")
        until("the controls have the new name", lambda: ha.states()["input_boolean.lamplighter_fir_on"]["attributes"]["friendly_name"]
              == "Porch tree", 15)
        until("so does what plays now", lambda: ha.states()["sensor.lamplighter_fir_now"]["attributes"]["friendly_name"]
              == "Porch tree now playing", 15)
        string = self.home._string(250)
        self.home.spare.append(string)
        self.post("settings/tree-add", label="Little tree", host=string.host)
        until("the new tree has controls", lambda: ha.state("sensor.lamplighter_little_tree_now"), 60)
        self.post("settings/tree-remove", tree="little_tree")
        until("they are gone with it", lambda: not [e for e in ha.states() if "little_tree" in e], 30)
        return "renamed, added and removed with the trees"

    def restart(self):
        ha, player = self.ha, self.home.player
        until("both play", lambda: all(t.feed is not None and t.wave is None for t in player.trees.values()), 60)
        late, strings, over = player.late, [self.home.strings[n] for n in ("fir", "spruce")], threading.Event()
        got, longest = [0, 0], [0.0, 0.0]

        def look():                                    # at the frames that reach each string, all the while
            last = [(s.last_frame, time.monotonic()) for s in strings]
            while not over.wait(0.005):
                for i, s in enumerate(strings):
                    if s.last_frame != last[i][0]:
                        longest[i] = max(longest[i], time.monotonic() - last[i][1])
                        last[i], got[i] = (s.last_frame, time.monotonic()), got[i] + 1
        watcher = threading.Thread(target=look, daemon=True)
        watcher.start()
        ha.stop()
        until("Lamplighter says it is away", lambda: self.get("now")["home_assistant"]["state"] == "away", 30)
        time.sleep(10)
        self.post("tree/spruce/pick", look="Snowfall")
        ha.start()
        until("it is back by itself", lambda: self.get("now")["home_assistant"]["state"] == "ok", 240)
        self.shows("input_select.lamplighter_spruce_look", "Snowfall", 20)
        ha.act("input_select.select_option", "input_select.lamplighter_spruce_look", option="Ember")
        until("the controls work again", lambda: self.tree("spruce")["look"] == "Ember", 30)
        over.set()
        watcher.join()
        assert min(got) > 200 and max(longest) < 0.3, "frames %s, the longest gaps %s s" % (got, longest)
        lines = [x for x in self.lines if "does not answer" in x]
        assert len(lines) == 1, lines
        return "stopped and started: %d and %d frames reached the strings, %d late, never %d ms between two; one line in the log" % (
            got[0], got[1], player.late - late, max(longest) * 1000 + 1)

    def twinkly(self):
        """Home Assistant's integration on the first string, which it reaches through the container's way to this computer."""
        ha, string = self.ha, self.home.strings["fir"]
        port = string.host.partition(":")[2]
        flow = ha.ask("POST", "/api/config/config_entries/flow", {"handler": "twinkly"})
        got = ha.ask("POST", "/api/config/config_entries/flow/" + flow["flow_id"], {"host": "host.docker.internal:" + port})
        if got.get("type") != "create_entry":
            return "NOT CHECKED on the real one: its Twinkly integration does not reach a string of this computer (%s)" % got.get("errors")
        said = until("it is noticed", lambda: [p for p in self.get("now")["problems"] if "Twinkly integration" in p], 90, 1)
        assert "Porch tree" in said[0], said
        ha.ask("DELETE", "/api/config/config_entries/entry/" + got["result"]["entry_id"])
        until("so is its end", lambda: not [p for p in self.get("now")["problems"] if "Twinkly integration" in p], 90, 1)
        return said[0]

    def token(self):
        from lamplighter.homeassistant import account
        path = os.path.join(self.home.root, account.FILE)
        assert os.stat(path).st_mode & 0o777 == 0o600
        for page in ("", "book", "settings", "setup", "settings.json", "state", "now", "health"):
            with urllib.request.urlopen(self.home.url + page, timeout=60) as got:
                self.answers.append(got.read().decode("utf-8", "replace"))
        assert not [x for x in self.lines + self.answers if self.ha.token in x], "the token was said"
        self.post("homeassistant/forget")
        assert not os.path.exists(path)
        until("the controls are gone", lambda: not [e for e in self.ha.states() if "lamplighter" in e], 20)
        return "in none of %d answers and %d log lines; forgotten on request, and the controls with it" % (
            len(self.answers), len(self.lines))

    STEPS = ("controls", "lights", "names", "restart", "twinkly", "token")

    def run(self):
        try:
            for name in self.STEPS:
                began = time.monotonic()
                print("%-9s ok  %s (%d s)" % (name, getattr(self, name)(), time.monotonic() - began), flush=True)
        except BaseException:
            print("the log:", *self.lines[-25:], sep="\n  ", file=sys.stderr)
            raise
        finally:
            self.home.close()


def main():
    ap = argparse.ArgumentParser(prog="python3 -m tests.real_home_assistant", description="Lamplighter with a real Home Assistant.")
    ap.add_argument("what", nargs="?", choices=("prove", "start", "stop"), default="prove")
    ap.add_argument("--port", type=int, default=PORT)
    a = ap.parse_args()
    from tests.home import at_hour
    at_hour(19)
    if a.what == "stop":
        docker("rm", "-f", "-v", NAME)
        return
    ha = HomeAssistant(a.port)
    if a.what == "start":
        print("address %s\nsign in %s / %s\ntoken %s" % (ha.url, WHO, WORD, ha.token))
        return
    with ha:
        print("Home Assistant %s is up" % ha.ask("GET", "/api/config")["version"], flush=True)
        Proof(ha).run()
    print("all of it holds")


if __name__ == "__main__":
    main()
