"""The trees' built-in lights: which there are to choose from, what their modes mean, and having them follow the schedule.

A plug only turns on and off. A light may have modes, which Home Assistant calls effects and every maker names as it
likes: match() finds the ones the pairing rules know (engine/clear_lights.py CLEAR_MODES) by their words, and a person can
correct it on the page. A light with none of them is turned on and off like a plug.

Lamplighter tells the lights something only when what it wants of them changes. So lights that somebody switches by hand
stay that way until the schedule's next change.

doing() says for the pages whether they are on or off now, and whether that is right for the look. On and off are what Home
Assistant reports, never only what was asked for: lights that cannot be reached are "not known".
"""
import re, time

from lamplighter.engine import looks
from lamplighter.engine.log import log
from lamplighter.engine.program import clear_for
from lamplighter.homeassistant.client import Failed

SOON_S = 5             # s that lights just told something may take until they report it
AGAIN_S = 30           # s until a light that did not take an action is asked again
REACHED = ("ok", "not-admin", "no-helpers")      # the states of the link in which it hears of the lights
MISSING_S = 60         # s after signing in, before a light that is not there is called missing
NOT_A_MODE = re.compile(r"demo|test|random|auto|music|party|^\W*(off|none|on)\W*$")
MOTIONS = (("twinkle", r"twinkl|sparkl|glitter|shimmer"), ("fade", r"fad(e|ing)|breath"), ("switch", r"flip|switch|swap"),
           ("vary", r"chang|cycl|loop|varia|rainbow|chas|wave|strob|flash|blink|jump|puls|meteor|comet|\brun|alternat|flicker"))


def _meaning(name):
    """The mode an effect's name means, or None."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).lower()
    if NOT_A_MODE.search(text):
        return None
    motions = [m for m, words in MOTIONS if re.search(words, text)]
    multi, white = bool(re.search(r"multi|colou?r", text)), bool(re.search(r"white|warm|clear", text))
    if len(motions) > 1 or (multi and white):
        return None
    motion = motions[0] if motions else None
    if motion is None:
        return "steady-multi" if multi else "steady-warm-white" if white or re.search(r"steady|solid|static", text) else None
    if motion == "twinkle":
        return None if multi else "twinkle-warm-white"
    if motion == "fade":
        return "slow-fade-multi" if multi else "slow-fade-warm-white" if white else "slow-fade"
    if motion == "switch":
        return "fast-switch" if re.search(r"fast|quick", text) else "slow-switch"
    return "slow-color-change" if multi else None


def match(effects):
    """{mode: the effect that means it} for a light's own list of effects, in the order of CLEAR_MODES."""
    best = {}
    for e in effects or ():
        m = _meaning(e) if isinstance(e, str) and 0 < len(e) <= 200 else None
        if m is None:
            continue
        text = e.lower()
        rank = ("cool" in text or "cold" in text, "warm" not in text and "white" in m, "white" not in text and "white" in m,
                not re.search(r"steady|solid|static", text) and m.startswith("steady"), len(e))
        if m not in best or rank < best[m][0]:
            best[m] = (rank, e)
    return dict((m, best[m][1]) for m in looks.CLEAR_MODES if m in best)


def effects_of(attributes):
    got = (attributes or {}).get("effect_list")
    return [e for e in got if isinstance(e, str) and e] if isinstance(got, list) else []


def choices(states, leave_out=()):
    """What can be picked as built-in lights: [{"entity", "name", "modes": the light's own list, "match"}], by name."""
    out = []
    for s in states:
        entity = s.get("entity_id", "")
        if looks.trees.ENTITY.match(entity) and entity not in leave_out:
            name, modes = (s.get("attributes") or {}).get("friendly_name"), effects_of(s.get("attributes"))
            out.append({"entity": entity, "name": name if isinstance(name, str) and name.strip() else entity, "modes": modes,
                        "match": match(modes)})
    return sorted(out, key=lambda c: (c["name"].casefold(), c["entity"]))


def wanted(t, effects):
    """What tree `t`'s built-in lights should do now: (entity, "on" or "off", effect or None), or None to leave them."""
    s, own = t.string, t.own
    if not s.clear_entity or own is None:
        return None
    lit, mode = clear_for(t.name, own)
    names = match(effects) if s.clear_modes is True else dict(s.clear_modes or ())
    return s.clear_entity, lit, (names.get(mode) if s.clear_entity.startswith("light.") else None)


def doing(t, link):
    """(True, False or None for not known, a sentence for the pages) of tree `t`'s built-in lights; (None, "") without any.
    `link`: the link to Home Assistant (link.py), None where there is none."""
    entity = t.string.clear_entity
    if not entity:
        return None, ""
    state = link.state if link is not None else "none"
    have = link.seen.get(entity) if state in REACHED else None
    if have is None or have["state"] not in ("on", "off"):
        return None, "Built-in lights: not known. " + (
            "They do not answer Home Assistant just now." if have is not None else
            "Home Assistant has not said." if state in REACHED else
            "Home Assistant is not connected." if state == "none" else
            "Lamplighter is waiting for Home Assistant." if state in ("connecting", "starting") else
            "Lamplighter cannot reach Home Assistant just now.")
    lit, want, d = have["state"] == "on", wanted(t, effects_of(have["attributes"])), t.desired
    plays = getattr(d, "look", None) is not None
    said = "Built-in lights: %s" % have["state"]
    if want is None:
        return lit, said + ". Lamplighter leaves them as they are now."
    if want[1] != have["state"]:
        told = link.lights
        soon = told.told.get(t.name) != want or time.monotonic() - told.at.get(t.name, 0) < SOON_S
        if soon and t.name not in told.failed:
            return lit, said + ". They are being turned %s." % want[1]
        return lit, said + (", though the tree is off." if lit and not plays else ", though this look goes with them %s." % want[1])
    if not plays:
        return lit, said + ("." if lit else ", like the tree.")
    return lit, said + (" for this look." if t.look == d.look and t.wave is None else ".")


class BuiltIn(object):
    """What the lights were told, kept while connections come and go."""

    def __init__(self):
        self.told, self.failed = {}, {}       # tree -> what it was told; tree -> (what failed, when, in words)
        self.at = {}                          # tree -> when it was told

    def follow(self, client, player, seen, since):
        """Tell each tree's built-in lights what has changed. `seen`: {entity: {"state", "attributes"}}; `since`: when this
        connection began. Never waits for a light."""
        trees, now = list(player.trees.values()), time.monotonic()
        for name in set(self.told) | set(self.failed):
            if name not in player.trees:
                self.told.pop(name, None)
                self.failed.pop(name, None)
        for t in trees:
            entity = t.string.clear_entity
            have = seen.get(entity)
            want = wanted(t, effects_of(have and have["attributes"]))
            if want == self.told.get(t.name):
                self.failed.pop(t.name, None)
                continue
            if want is None:
                self.told[t.name] = None
                self.failed.pop(t.name, None)
                continue
            if have is None or have["state"] == "unavailable":     # told when it is back
                if now - since > MISSING_S:
                    self._fail(t, want, now, "%s's built-in lights (%s) %s" % (
                        looks.label(t.string), entity, "do not answer Home Assistant." if have else
                        "are not in Home Assistant any more. Choose them again in Settings, Trees."))
                continue
            was = self.failed.get(t.name)
            if was and was[0] == want and was[1] is not None and now - was[1] < AGAIN_S:
                continue
            try:
                client.act("%s.turn_%s" % (entity.partition(".")[0], want[1]), entity, **({"effect": want[2]} if want[2] else {}))
                self.told[t.name], self.at[t.name] = want, time.monotonic()
                self.failed.pop(t.name, None)
            except Failed as e:
                self._fail(t, want, now, "Home Assistant could not switch %s's built-in lights (%s): %s. It is tried again." % (
                    looks.label(t.string), entity, e.code.replace("_", " ")))

    def _fail(self, t, want, now, words):
        if (self.failed.get(t.name) or (0, 0, None))[2] != words:
            log("built-in lights:", words)
        self.failed[t.name] = (want, now, words)

    def problems(self):
        return [f[2] for f in list(self.failed.values())]
