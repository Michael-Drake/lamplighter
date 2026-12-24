"""What a string says it is: how many bulbs, how many colors in each, how fast it draws, its bulb map.

look(client) asks the string. facts(gestalt, firmware) reads the answers, which are taken for what they are: words
from the network. A string that leaves something out, or is of a kind nobody has tried, is still tried; notes(about)
tells the person what to know about it.
"""
import collections, re, urllib.error

from lamplighter.engine.trees import FPS, LEDS_MAX, LEDS_MIN
from lamplighter.strings import bulbmap
from lamplighter.strings.client import StringError

# id: the same for as long as the string lives, whatever its address. wire: (protocol version, how a bulb's color is
# written), for engine/feeds.py. map: [{x, y, z}], None: never mapped, UNREAD: it would not say.
_Fields = collections.namedtuple("About", "id model name leds colors fps firmware movie_frames wire uptime map")
UNREAD = "unread"
TESTED_MODELS = ("TWS400STP", "TWS600STP")
TESTED_FIRMWARE = ("2.9.1", "2.11.0")
TESTED = "400 and 600 bulb strings, with firmware 2.9.1 and 2.11.0"


class About(_Fields):
    __slots__ = ()

    @property
    def device(self):
        """The string in a few words, like "TWS400STP, 400 bulbs, firmware 2.9.1"."""
        return ", ".join(filter(None, (self.model or "Twinkly string", "%d bulbs" % self.leds,
                                       "four colors a bulb" if self.colors == 4 else "",
                                       "firmware " + self.firmware if self.firmware else "")))


def _text(v, most=40):
    return "".join(c for c in v if c.isprintable()).strip()[:most] if isinstance(v, str) else ""


def _whole(v, low, high):
    return v if isinstance(v, int) and not isinstance(v, bool) and low <= v <= high else None


def _id(g):
    """The hardware address, as twelve plain digits; else another number that belongs to this string alone."""
    for k in ("mac", "hw_id", "uuid"):
        v = re.sub(r"[^0-9a-f]", "", _text(g.get(k)).lower())
        if len(v) >= 6 and v.strip("0"):
            return v
    return None


def _version(firmware):
    return tuple(int(n) for n in re.findall(r"\d+", firmware)[:3])


def _protocol(g, firmware):
    """The version of the realtime protocol: the first generation speaks 1, the second 2 before firmware 2.4.14 and 3
    since. A string that says neither is taken to be a new one."""
    v = _version(firmware)
    if v and v < (2, 4) and g.get("fw_family", "D") == "D":
        return 1
    return 2 if v and v < (2, 4, 14) else 3


def _fps(rate, leds):
    """The frames a second to send, 20, 10 or 5. A string says less than it takes: about
    12 to 15 for one that draws 20, and about 9 for one that draws 10. Some firmware says 1, which is no rate at all."""
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 1 < rate < 1000:
        return FPS if leds <= 500 else FPS // 2
    return FPS if rate >= 12 else FPS // 2 if rate >= 6 else FPS // 4


def facts(g, firmware=""):
    """gestalt's answer -> About, its map UNREAD. StringError: it cannot be a string Lamplighter can play."""
    leds = g.get("number_of_led")
    if "product_name" not in g and "product_code" not in g and leds is None:
        raise StringError("strange", "What answers there is not a Twinkly string.")
    if _whole(leds, 1, 10 ** 6) is None:
        raise StringError("strange", "The string does not say how many bulbs it has, so Lamplighter cannot draw on it.")
    if not LEDS_MIN <= leds <= LEDS_MAX:
        raise StringError("strange", "The string has %d bulbs. Lamplighter plays on strings of %d to %d." % (leds, LEDS_MIN, LEDS_MAX))
    profile, each = _text(g.get("led_profile")).upper(), _whole(g.get("bytes_per_led"), 3, 8)
    if profile not in ("RGB", "RGBW", "AWW"):           # not said, or a new one: by the size of a bulb's color
        profile = {None: "RGB", 3: "RGB", 4: "RGBW"}.get(each, "+%d" % ((each or 3) - 3))
    colors = {"RGB": 3, "AWW": 3, "RGBW": 4}.get(profile, each)
    uptime = _text(g.get("uptime")) if not isinstance(g.get("uptime"), int) else str(g["uptime"])
    return About(_id(g), _text(g.get("product_code")), _text(g.get("device_name")), leds, colors, _fps(g.get("frame_rate"), leds),
                 _text(firmware, 20), _whole(g.get("movie_capacity"), 1, 100000), (_protocol(g, firmware), profile),
                 int(uptime) if uptime.isdigit() else None, UNREAD)


def restarted(was, now, seconds):
    """Whether a string whose uptime said `was`, and `now` that many seconds later, was off in between. It counts in
    ms on most strings and in whole seconds on the first ones, so one that kept up with either was on all the time."""
    if was is None or now is None:
        return False
    grew = now - was
    return grew < 800 * seconds - 500 and abs(grew - seconds) > 2 + 0.2 * seconds


def who(client):
    """What the string is, without its map and without a login."""
    g = client.gestalt()
    try:
        firmware = client.firmware()
    except (urllib.error.HTTPError, ValueError):
        firmware = ""
    return facts(g, firmware)


def with_map(client, about):
    """`about` with the string's bulb map. The client is logged in."""
    try:
        doc = client.layout()
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise
        return about._replace(map=None)                  # this firmware keeps none
    except ValueError:
        return about._replace(map=None)
    return about._replace(map=bulbmap.read(doc, about.leds))


def look(client):
    """All a string says of itself. Any error of the calls comes out as it is (client.explain)."""
    about = who(client)
    client.login()
    return with_map(client, about)


def notes(about):
    """What a person should know about this string, in plain words: []."""
    out = []
    if about.map is None:
        out.append("This string has no bulb map yet, so looks are drawn on a made-up tree shape. For looks that fit your tree, open the "
                   "string in the Twinkly app and map it with the phone's camera (Layout). Lamplighter picks the map up by itself.")
    if about.model not in TESTED_MODELS or about.firmware not in TESTED_FIRMWARE:
        out.append("Lamplighter has been tested on %s. This one is new to it (%s): it is tried the same way and should work."
                   % (TESTED, about.device))
    if about.wire[1] == "AWW":
        out.append("This string has only shades of white, so every color shows as white.")
    elif about.wire[1].startswith("+"):
        out.append("This string has %s colors in each bulb, which Lamplighter does not know. It uses red, green and blue only."
                   % about.colors)
    return out
