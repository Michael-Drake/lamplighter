"""The link to Home Assistant, on a thread of its own. The trees never wait for it, and play the same without it.

    signed in     the controls are made (controls.py), the built-in lights follow (lights.py), and another program that
                  drives one of the strings is looked for (Home Assistant's own Twinkly integration)
    away          tried again after 2 seconds, then ever longer, a minute at the most. One line in the log, not one a try
    refused       tried again seldom: Home Assistant tells its owner of every wrong sign-in, and may lock the address out
    not set up    the thread sleeps until it is

A page asks for `status` and for `choices` (the lights to pick from), and says `connect` and `forget`.
"""
import re, threading, time

from lamplighter.engine import edits, looks
from lamplighter.engine.log import log
from lamplighter.homeassistant import account as accounts
from lamplighter.homeassistant import lights
from lamplighter.homeassistant.client import Client, Failed, Refused, why
from lamplighter.homeassistant.controls import Controls
from lamplighter.homeassistant.websocket import NotHere

LOOK_S = 0.5           # s between looks at what the trees do
AWAY_S = (2, 3, 5, 10, 20, 30, 60)
REFUSED_S = (60, 300, 900, 3600)
STARTING_S = 2         # s between looks at whether Home Assistant has finished starting
TWINKLY_S = 60         # s between looks for its Twinkly integration
CHOICES_S = 8          # s a page waits for the lights

SAID = {
    "none": "Home Assistant is not connected. Lamplighter does not need it.",
    "connecting": "Connecting to Home Assistant…",
    "starting": "Home Assistant is starting. The controls follow in a moment.",
    "ok": "Connected. The controls for your trees are in Home Assistant.",
    "away": "Home Assistant does not answer just now. Your trees play on, and Lamplighter keeps trying.",
    "refused": "Home Assistant does not accept the token. Your trees play on. Make a new token there and paste it here.",
    "refused-addon": "Home Assistant did not let Lamplighter in. Your trees play on. Restart the Lamplighter add-on.",
    "not-admin": "Connected, but the controls cannot be made: the token belongs to someone who is not an administrator in Home "
                 "Assistant. Paste the token of someone who is.",
    "no-helpers": "Connected, but the controls cannot be made: Home Assistant runs without its helpers. Add the line default_config: "
                  "to its configuration.yaml and restart it.",
}
SHARED = ("Home Assistant's own Twinkly integration also controls the string of %s. A string follows whoever spoke to it last, so its "
          "lights will freeze or jump. In Home Assistant open Settings, Devices & services, Twinkly, and disable %s there.")


class Link(object):
    def __init__(self, player, make=Client):
        self.player, self.root, self.make = player, player.root, make
        self.account = accounts.load(self.root)
        self.state, self.detail, self.logged = "connecting" if self.account else "none", None, None
        self.lights, self.seen = lights.BuiltIn(), {}       # seen: {entity: {"state", "attributes"}} of what is watched
        self.twinkly = {}                 # {hardware address: what Home Assistant calls it} of the strings it drives itself
        self.wake, self.changing = threading.Event(), threading.Lock()
        self.jobs, self.stopping, self.changed, self.thread = [], False, False, None

    # -- for the pages --
    def status(self):
        a = self.account
        key = "refused-addon" if self.state == "refused" and a is not None and a.addon else self.state
        return {"state": self.state, "said": SAID[key], "address": a.address if a is not None and not a.addon else None,
                "addon": bool(a is not None and a.addon), "problem": self.detail}

    def problems(self):
        """What is wrong between Home Assistant and the trees, in plain words."""
        return ([SHARED % (looks.label(t.string), name) for t in list(self.player.trees.values())
                 for name in [self.shared(t.link.id)] if name] + self.lights.problems())

    def shared(self, string):
        """What Home Assistant calls the string with that id when it drives it too, else None."""
        return self.twinkly.get(_plain(string)) if string else None

    def choices(self):
        """The lights to pick from, [] when Home Assistant cannot be asked."""
        if self.state in ("none", "connecting", "away", "refused"):
            return []
        got, done = [], threading.Event()

        def job(client):
            strings = set(e.get("entity_id") for e in client.call("config/entity_registry/list") if e.get("platform") == "twinkly")
            got.extend(lights.choices(client.call("get_states"), strings))
        self.jobs.append((job, done))
        done.wait(CHOICES_S)
        return got

    def modes_for(self, entity):
        """trees.json's clear_modes for a light just picked, None when it is not known yet."""
        c = next((c for c in self.choices() if c["entity"] == entity), None)
        return None if c is None else c["match"] or False

    def connect(self, address, token):
        """Sign in with what a person typed, and keep it when that works. ValueError says why it does not."""
        if self.account is not None and self.account.addon:
            raise ValueError("As an add-on, Lamplighter is signed in by itself.")
        token, failed = accounts.tidy_token(token), None
        for way in accounts.ways(address):
            typed = accounts.Account(way, token)
            try:
                client, typed = self._reach(typed)
                client.close()
                break
            except Refused as e:
                raise ValueError(why(e)) from None
            except OSError as e:
                failed = failed or e
        else:
            raise ValueError(why(failed, typed.host)) from None
        with self.changing:
            accounts.save(self.root, typed)
            self._use(typed)

    def _reach(self, account):
        """(a connection, the account it goes by): the one asked for, or the same Home Assistant where it has moved to."""
        try:
            return self.make(account), account
        except NotHere as e:
            there = accounts.moved(account, e.where)
            if there is None:
                raise
            return self.make(there), there

    def forget(self):
        """Take the controls out of Home Assistant and forget the token."""
        if self.account is not None and self.account.addon:
            raise ValueError("As an add-on, Lamplighter is signed in by itself.")
        if self.state in ("ok", "starting"):
            done = threading.Event()

            def job(client):
                Controls(client, self.player).remove()
                self.account, self.changed = None, True       # here, so that this thread does not make them again
            self.jobs.append((job, done))
            done.wait(CHOICES_S)
        with self.changing:
            accounts.forget(self.root)
            self._use(None)

    def _use(self, account):
        self.account, self.changed = account, True
        self._say("connecting" if account else "none")
        self.wake.set()

    # -- the thread --
    def start(self):
        self.thread = threading.Thread(target=self.run, name="homeassistant", daemon=True)
        self.thread.start()
        return self

    def stop(self, wait=5.0):
        self.stopping = True
        self.wake.set()
        if self.thread is not None:
            self.thread.join(wait)

    def _say(self, state, detail=None):
        self.state, self.detail = state, detail
        if state not in ("connecting", "starting") and (state, detail) != self.logged:
            if state != "none" or self.logged is not None:
                log("Home Assistant:", detail or SAID[state])
            self.logged = (state, detail)

    def _over(self):
        return self.stopping or self.changed

    def run(self):
        tries = 0
        while not self.stopping:
            self.changed = False
            self.wake.clear()
            account = self.account
            if account is None:
                self.twinkly, self.player.others_problems = {}, ()
                self.wake.wait()
                tries = 0
                continue
            began, waits = time.monotonic(), AWAY_S
            try:
                self._session(account)
            except Refused:
                waits = REFUSED_S
                if not self._over():
                    self._say("refused")
            except OSError:
                if not self._over():
                    self._say("away")
            except Exception as e:  # noqa: BLE001 - whatever Home Assistant says, the trees play on and it is tried again
                if not self._over():
                    self._say("away", "Something went wrong with Home Assistant (%s). Your trees play on, and it is tried again."
                              % type(e).__name__)
            self._drop_jobs()
            self.twinkly, self.player.others_problems = {}, ()       # not known while it is away
            if self._over():
                tries = 0
                continue
            tries = 0 if time.monotonic() - began > 30 and waits is AWAY_S else tries
            self.wake.wait(waits[min(tries, len(waits) - 1)])
            tries += 1

    def _drop_jobs(self):
        while self.jobs:
            self.jobs.pop(0)[1].set()

    def _session(self, account):
        client, there = self._reach(account)
        try:
            with self.changing:
                if there is not account and self.account is account:       # moved since the address was typed
                    accounts.save(self.root, there)
                    self.account = there
            while not self._over() and (client.call("get_config") or {}).get("state") not in (None, "RUNNING"):
                self._say("starting")
                self.wake.wait(STARTING_S)
            if not self._over():
                self._follow(client)
        finally:
            client.close()

    def _follow(self, client):
        """While the connection lasts: do what is asked in Home Assistant, and show there what is so."""
        self.seen, self.subscription, self.about = {}, None, None
        since, twinkly_at, again, able, tried = time.monotonic(), 0.0, True, True, 0.0
        controls = Controls(client, self.player)
        client.call("subscribe_events", event_type="entity_registry_updated")
        registry = client.number                          # a subscription goes by the number of its request
        while not self._over():
            while client.events and not self._over():
                sub, event = client.events.popleft()
                if sub == registry:
                    d = event.get("data") or {}
                    again = again or bool(set((d.get("entity_id"), d.get("old_entity_id"))) & set(self.about or ()))
                elif sub == self.subscription:
                    again = self._news(event, controls) or again
            while self.jobs:
                job, done = self.jobs.pop(0)
                try:
                    job(client)
                except Failed as e:
                    log("Home Assistant could not answer:", e.code)
                finally:
                    done.set()
            if self._over():
                break
            want, shown = controls.wanted()
            now = time.monotonic()
            if able or now - tried > TWINKLY_S:
                tried = now
                try:
                    controls.reconcile(want, again)
                    able, again = True, False
                    self._say("ok")
                except Failed as e:
                    able = False
                    self._say("not-admin" if e.code == "unauthorized" else "no-helpers" if e.code == "unknown_command" else "ok",
                              None if e.code in ("unauthorized", "unknown_command") else
                              "Home Assistant could not make a control (%s). It is tried again in a minute." % e.code)
            self._watch(client, set(controls.entities.values()) | set(
                t.string.clear_entity for t in list(self.player.trees.values()) if t.string.clear_entity))
            if client.events:
                continue                                  # a person's change goes first
            if able:
                controls.push(want, shown, self.seen)
            self._learn_modes()
            self.lights.follow(client, self.player, self.seen, since)
            if not twinkly_at or now - twinkly_at > TWINKLY_S:
                twinkly_at = now
                self.twinkly = strings_of_its_own(client)
            self.player.others_problems = tuple(self.problems())
            if not self.wake.is_set():
                client.wait(LOOK_S)
        if self.stopping and able:
            controls.rest()

    def _watch(self, client, entities):
        """Have Home Assistant send the states of these entities, and no others."""
        if entities == self.about:
            return
        if self.subscription is not None:
            client.call("unsubscribe_events", subscription=self.subscription)
        self.seen, self.subscription, self.about = {}, None, entities
        if entities:
            client.call("subscribe_entities", entity_ids=sorted(entities))
            self.subscription = client.number
            # the states as they are now come right after the answer
            end = time.monotonic() + 5
            while time.monotonic() < end and not any(sub == self.subscription for sub, _ in client.events):
                client.wait(0.5)
            for one in [e for e in client.events if e[0] == self.subscription]:
                client.events.remove(one)
                self._news(one[1], None)

    def _news(self, event, controls):
        """Take in what a subscription says: added, changed, removed. True when a control is gone."""
        for entity, s in (event.get("a") or {}).items():
            self.seen[entity] = {"state": s.get("s"), "attributes": s.get("a") or {}}
        gone = False
        for entity in event.get("r") or ():
            self.seen.pop(entity, None)
            gone = True
        for entity, diff in (event.get("c") or {}).items():
            have, plus = self.seen.setdefault(entity, {"state": None, "attributes": {}}), diff.get("+") or {}
            for k in (diff.get("-") or {}).get("a") or ():
                have["attributes"].pop(k, None)
            have["attributes"].update(plus.get("a") or {})
            if "s" in plus:
                was, have["state"] = have["state"], plus["s"]
                context = plus.get("c")
                context = context.get("id") if isinstance(context, dict) else context
                if controls is not None:
                    controls.asked(entity, was, plus["s"], context, controls.wanted()[0])
        return gone

    def _learn_modes(self):
        """Write down the modes of a tree's built-in lights once Home Assistant has said them."""
        for t in list(self.player.trees.values()):
            s = t.string
            have = self.seen.get(s.clear_entity) if s.clear_entity and s.clear_modes is None else None
            if have is None or have["state"] == "unavailable" or not self.player.settings:
                continue
            try:
                with edits.CHANGING:
                    now = next((e for e in edits.trees_of(self.player.settings)["trees"] if e["name"] == t.name), {})
                    if now.get("clear_entity") == s.clear_entity and now.get("clear_modes") is None:
                        edits.change_tree(self.player.settings, t.name, clear_modes=lights.match(
                            lights.effects_of(have["attributes"])) or False)
                self.player.notice(0)
            except (OSError, ValueError) as e:
                log("%s: could not write down the modes of its built-in lights: %s" % (t.name, e))


def _plain(address):
    """A hardware address without what stands between its digits."""
    return re.sub(r"[^0-9a-f]", "", address.lower()) if isinstance(address, str) else ""


def strings_of_its_own(client):
    """{hardware address: name} of the strings Home Assistant's own Twinkly integration drives."""
    try:
        entries = dict((e["entry_id"], e.get("title")) for e in client.call("config_entries/get", domain="twinkly")
                       if not e.get("disabled_by"))
        if not entries:
            return {}
        out = {}
        for d in client.call("config/device_registry/list"):
            mine = [i for i in d.get("config_entries") or () if i in entries]
            if mine and not d.get("disabled_by"):
                ids = [i[1] for i in d.get("identifiers") or () if len(i) > 1] + [c[1] for c in d.get("connections") or () if len(c) > 1]
                out.update((_plain(i), d.get("name_by_user") or d.get("name") or entries[mine[0]] or "it") for i in ids if _plain(i))
        return out
    except Failed:
        return {}


def attach(player):
    """Give `player` its link, started with it and stopped with it by whoever does that."""
    player.homeassistant = Link(player)
    return player.homeassistant
