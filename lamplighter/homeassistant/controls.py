"""The controls that appear in Home Assistant by themselves: for each tree, and for all of them when there are two or more,

    on and off          input_boolean.lamplighter_<tree>_on
    the look            input_select.lamplighter_<tree>_look
    brightness          input_number.lamplighter_<tree>_brightness
    back to schedule    input_button.lamplighter_<tree>_schedule
    what plays now      sensor.lamplighter_<tree>_now

The first four are Home Assistant's own helpers, made over its WebSocket API the way its Helpers page makes them. This asks
the least of a person of the ways there are:

    MQTT discovery         needs a broker and the MQTT integration set up first
    a custom integration   needs files put in Home Assistant's folder, a restart, and adding it by hand
    helpers                need nothing but the token (an add-on has one by itself)

The price: they are separate helpers, not one device; they stay in Home Assistant, doing nothing, while Lamplighter is
stopped; and the commands that make them are those of Home Assistant's own pages, which its developer pages do not
describe. What plays now is a state put on show over the REST API, which nobody can change.

What Lamplighter does is always the truth: a control follows it. A change that is not Lamplighter's own (it knows its own
by their context) is a person's, and is done. The names follow the trees' until a person gives a control another in Home
Assistant. homeassistant-controls.json keeps which are Lamplighter's, so that only those are ever removed.
"""
import collections, json, os

from lamplighter.engine import looks, settings
from lamplighter.engine.log import log
from lamplighter.homeassistant.client import Failed

FILE = "homeassistant-controls.json"
PREFIX = "lamplighter_"
ALL = "all"
NONE, MIXED = "No look", "Different looks"      # an option of the look when there is none to show, or more than one
DOMAINS = ("input_boolean", "input_select", "input_number", "input_button")
SET = {"input_boolean": lambda v: ("input_boolean.turn_" + v, {}), "input_select": lambda v: ("input_select.select_option", {"option": v}),
       "input_number": lambda v: ("input_number.set_value", {"value": v})}
Control = collections.namedtuple("Control", "tree kind fields value")      # value None: a button has none


def snapshot(player):
    """[(tree, name, on, look, brightness, what plays now, attributes)] as Lamplighter has it, waiting for nothing."""
    out = []
    for t in list(player.trees.values()):
        d, s = t.desired, t.standing
        if d is None or d == "saved":
            on, look, plays = True, None, s.said
        else:
            on, look = d.look is not None, d.look
            plays = (t.look or look) if on else "Off"
        out.append((t.name, looks.label(t.string), on, look, t.brightness, plays, {"said": s.said, "until": s.until}))
    return out


def controls(trees, names):
    """({(domain, id): Control}, {sensor: (state, attributes)}) for a snapshot and the names of the kept looks."""
    out, shown = collections.OrderedDict(), collections.OrderedDict()

    def add(tree, label, on, look, level, plays, more, options):
        def one(domain, kind, name, icon, value, **fields):
            out[(domain, "%s%s_%s" % (PREFIX, tree, kind))] = Control(tree, kind, dict(fields, name=name, icon=icon), value)
        one("input_boolean", "on", label, "mdi:pine-tree", "on" if on else "off")
        one("input_select", "look", label + " look", "mdi:palette", look, options=list(dict.fromkeys(options + [look])))
        one("input_number", "brightness", label + " brightness", "mdi:brightness-6", float(level), min=0.0, max=100.0, step=1.0,
            mode="slider", unit_of_measurement="%")
        one("input_button", "schedule", label + " back to schedule", "mdi:calendar-clock", None)
        shown["sensor.%s%s_now" % (PREFIX, tree)] = (
            plays[:255], dict(more, friendly_name=label + " now playing", icon="mdi:string-lights"))
    names = list(names)
    for tree, label, on, look, level, plays, more in trees:
        add(tree, label, on, look or NONE, level, plays, more, [NONE] + names)
    if len(trees) > 1:
        lit = [t for t in trees if t[2]]
        same = set(t[3] for t in lit)
        look = NONE if not lit else (same.pop() or NONE) if len(same) == 1 else MIXED
        add(ALL, "All trees", bool(lit), look, round(sum(t[4] for t in trees) / float(len(trees))),
            ", ".join("%s: %s" % (t[1], t[5]) for t in trees), {}, [NONE, MIXED] + names)
    return out, shown


def same(domain, state, value):
    """Whether a helper's state (text) is `value`."""
    if domain == "input_number":
        try:
            return abs(float(state) - value) < 0.5
        except (TypeError, ValueError):
            return False
    return state == value


class Controls(object):
    """The controls over one connection. `seen` is the link's {entity: {"state", "attributes"}}."""

    def __init__(self, client, player):
        self.client, self.player = client, player
        self.path = os.path.join(player.root, FILE)
        self.kept = self._load()                   # {"domain.id": the name Lamplighter gave it}
        self.entities, self.made, self.shown = {}, None, {}          # (domain, id) -> its entity; what reconcile() last made
        self.not_taken = {}                        # entity -> the value it refused
        self.ours = collections.deque(maxlen=256)                    # the contexts of Lamplighter's own changes

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as fh:
                doc = json.load(fh)
            return dict((k, v) for k, v in doc.items() if isinstance(v, str)) if isinstance(doc, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self):
        try:
            settings.write_whole(self.path, self.kept, sync=False)
        except OSError as e:
            log("Home Assistant: could not write down which controls are Lamplighter's: %s" % e)

    def wanted(self):
        return controls(snapshot(self.player), [lk.name for lk in looks.approved()])

    def reconcile(self, want, again=False):
        """Make, change and remove helpers until they are those of `want`. True when anything was looked at: the
        entities may be others then."""
        about = dict((k, c.fields) for k, c in want.items())
        if about == self.made and not again:
            return False
        kept = dict(self.kept)
        try:
            for domain in DOMAINS:
                there = dict((i["id"], i) for i in self.client.call(domain + "/list"))
                for (_, uid), c in [(k, c) for k, c in want.items() if k[0] == domain]:
                    key, item = "%s.%s" % (domain, uid), there.get(uid)
                    if item is None:
                        # its id, and the entity's, come from the name it is made with
                        item = self.client.call(domain + "/create", **dict(c.fields, name=uid))
                        if item["id"] != uid:             # taken by a helper that is written in a file
                            self.client.call(domain + "/delete", **{domain + "_id": item["id"]})
                            raise Failed("%s is taken" % key)
                        self.kept.pop(key, None)
                    fields = dict(c.fields)
                    if self.kept.get(key) == c.fields["name"]:
                        fields["name"] = item.get("name")             # a person's own name for it stays
                    if any(item.get(k) != v for k, v in fields.items()):
                        self.client.call(domain + "/update", **dict(fields, **{domain + "_id": uid}))
                    self.kept[key] = c.fields["name"]
                for key in [k for k in self.kept if k.startswith(domain + ".") and (domain, k.partition(".")[2]) not in want]:
                    if key.partition(".")[2] in there:
                        self.client.call(domain + "/delete", **{domain + "_id": key.partition(".")[2]})
                    del self.kept[key]
        finally:
            if self.kept != kept:
                self._save()
        found = dict(((e.get("platform"), e.get("unique_id")), e.get("entity_id")) for e in self.client.call("config/entity_registry/list"))
        self.entities = dict((k, found.get(k) or "%s.%s" % k) for k in want)
        self.made = about
        return True

    def push(self, want, shown, seen):
        """Have every control show what is so."""
        for k, c in want.items():
            entity = self.entities.get(k)
            have = seen.get(entity)
            if c.value is None or have is None or have["state"] == "unavailable" or same(k[0], have["state"], c.value):
                continue
            action, data = SET[k[0]](c.value)
            if self.not_taken.get(entity) == c.value:
                continue
            try:
                self.ours.append(self.client.act(action, entity, **data))
                have["state"] = str(c.value)
                self.not_taken.pop(entity, None)
            except Failed as e:                         # not said again until there is something else to show
                self.not_taken[entity] = c.value
                log("Home Assistant: %s does not take %s: %s" % (entity, c.value, e.code))
        old = [e for e in self.kept if e.startswith("sensor.") and e not in shown]
        new = [e for e in shown if e not in self.kept]
        for entity, what in shown.items():
            if self.shown.get(entity) != what:
                self.client.show(entity, *what)
                self.shown[entity] = what
        for entity in old:
            self.client.unshow(entity)
            self.shown.pop(entity, None)
            del self.kept[entity]
        if old or new:
            self.kept.update((e, "") for e in new)
            self._save()

    def asked(self, entity, was, state, context, want):
        """A control's state changed. When a person did it, do it."""
        k = next((k for k, e in self.entities.items() if e == entity), None)
        if k is None or k not in want or context in self.ours or state in ("unavailable", "unknown") or was == "unavailable":
            return
        c = want[k]
        if c.value is not None and (same(k[0], state, c.value) or state in (NONE, MIXED)):
            return                                  # nothing to do; push() puts the look's own word back
        names = list(self.player.trees) if c.tree == ALL else [c.tree]
        for name in names:
            try:
                if c.kind == "brightness":
                    self.player.set_brightness(name, state)
                elif c.kind == "look":
                    self.player.act(name, "pick", state)
                else:
                    self.player.act(name, "program" if c.kind == "schedule" else state)
            except (KeyError, ValueError, TypeError) as e:
                log("Home Assistant: %s %s %s: %s" % (name, c.kind, state, e.args[0] if e.args else e))
        log("Home Assistant: %s %s%s" % (c.tree, c.kind, "" if c.value is None else " " + str(state)))

    def rest(self):
        """Lamplighter is stopping: what plays now is not known any more."""
        for entity, (_, more) in self.shown.items():
            self.client.show(entity, "unavailable", dict((k, v) for k, v in more.items() if k in ("friendly_name", "icon")))

    def remove(self):
        """Take every control of Lamplighter's away."""
        self.reconcile({}, again=True)
        self.push({}, {}, {})
