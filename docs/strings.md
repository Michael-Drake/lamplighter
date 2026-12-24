# How Lamplighter talks to a string

For developers. The code is in `lamplighter/strings`; `lamplighter/engine/feeds.py` writes the frames.

Twinkly has not published its local interface. What is here comes from people who worked it out, and from the
strings Lamplighter was tested on: 400 and 600 bulbs, firmware 2.9.1 and 2.11.0.

- [xled-docs](https://xled-docs.readthedocs.io/en/latest/): the
  [HTTP calls](https://xled-docs.readthedocs.io/en/latest/rest_api.html),
  [finding, streaming and colors](https://xled-docs.readthedocs.io/en/latest/protocol_details.html) and the
  [models](https://xled-docs.readthedocs.io/en/latest/hardware.html)
- [xled](https://github.com/scrool/xled): `discover.py` (the answer to a search) and `control.py` (the three streaming protocols)
- [ttls](https://github.com/jschlyter/ttls): `colours.py` (white comes first) and `client.py`
- [Home Assistant's Twinkly integration](https://github.com/home-assistant/core/tree/dev/homeassistant/components/twinkly):
  a string is known by its hardware address

## Finding one

The nine bytes `\x01discover` go to UDP port 5555, by broadcast. A string answers with its address (last number
first), `OK`, its name and a zero byte. Lamplighter uses the address the answer came from, then reads the string.

`LAMPLIGHTER_FIND` changes where it asks: `off`, or addresses with commas between them, such as a second network's
broadcast address. A typed address never needs a search.

A real string uses ports 80 (HTTP), 5555 (search) and 7777 (frames). An address with a port, `127.0.0.1:18080`, means
a string with all three on that port, which is how pretend strings share one computer.

## What it says of itself

| What | Where | Notes |
|---|---|---|
| identity | `mac` in `/gestalt` | kept as `id` in `trees.json`; without one, `hw_id` or `uuid` |
| bulbs | `number_of_led` | 20 to 2,000 are played |
| colors | `led_profile`, else `bytes_per_led` | see below |
| frame rate | `frame_rate` | lower than what a string takes: one that says 12 or more draws 20 a second, one that says 6 or more draws 10 |
| movie memory | `movie_capacity` | frames |
| bulb map | `/led/layout/full` | see below |

Anything may be missing. A string is then tried with the usual values.

**Bulb map.** The Twinkly app makes it with a camera and stores it on the string. The public documents do not give the
ranges; on the tested strings x and z run from -1 to 1 and y from 0 at the bottom to 1 at the top. `bulbmap.py` brings
other scales to that and gives a flat (`2d`) map depth. `linear`, `synthesized` or a wrong number of points means the
string was never mapped: it is drawn as a made-up tree, and the person is told how to map it. The map is read at each
connection and after somebody else was signed in, at most every five minutes. A copy is kept in the data folder's
`settings/shapes/`. The package holds no maps.

## Streaming

Sign in (`/login`, `/verify`), set `/led/mode` to `rt`, then send frames to UDP port 7777.

| Protocol | For | A packet |
|---|---|---|
| 1 | the first generation (family D) | `01`, token (8 bytes), number of bulbs (1 byte), the frame |
| 2 | firmware before 2.4.14 | `02`, token, `00`, the frame |
| 3 | firmware since | `03`, token, `00 00`, part number, up to 900 bytes of the frame |

Only protocol 3 has been tested on real strings.

Looks are made in red, green and blue. For `RGBW` (white, red, green, blue) the white the three share goes to the white
light. For `AWW`, whose byte order nobody has written down, all three get the color's brightness. A profile nobody
knows gets red, green and blue in its last three bytes.

## What goes wrong, and what happens

`link.py` checks each string once a second, on a thread of its own, so none waits for another.

| What | What Lamplighter does |
|---|---|
| no answer | tries every second; after three tries, looks for the string by its `id` every 15 s |
| slow | keeps streaming on the sign-in it has, and waits up to 10 s for an answer |
| restarted | seen by its `uptime` going back; signs in and streams again |
| left `rt` by itself | no frame had reached it for half a second: streams again |
| somebody used the app | leaves it until the schedule's next change, and does not sign in meanwhile |
| another client keeps signing in | signs in again each time, and says so: a string accepts one sign-in |
| another string answers at its address | does not play on it; looks for the right one |
| will not go into `rt` | leaves it on its own look and tries once a minute |

What each says to the person is in `client.explain`, `StringLink.trouble` and `about.notes`; `/state` has it as
`problem` and `string_notes` of each tree.

**Giving it back.** Before a string is taken over, its mode, movie or effect, and brightness are read and kept in
`before.json`. They are put back when Lamplighter stops or the tree is removed. A string that is off by then stays off
(it keeps Lamplighter's brightness, because setting one would light it), and one a person has taken over in the app is
left alone. The color of the `color` mode and a playlist's place are the string's to remember.

## The pretend string

`pretend.py` speaks the same interface over real sockets on 127.0.0.1, and can act out everything in the table. Tests
send to no other address: `tests/__init__.py` refuses it.
