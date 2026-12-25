# The link to Home Assistant

The code is in `lamplighter/homeassistant`. The link has a thread of its own; the trees never wait for it.

## How the controls get there

Something has to exist in Home Assistant for a control to appear. These are the ways, by what each asks of a person:

| Way | What a person has to do |
|---|---|
| [MQTT discovery](https://www.home-assistant.io/integrations/mqtt/) | set up a broker and the MQTT integration |
| [a custom integration](https://developers.home-assistant.io/docs/creating_component_index) | put files in Home Assistant's folder, restart it, add the integration |
| a package of YAML | put a file in its folder, name each tree in it, restart, and edit it again for each new tree |
| [states over REST](https://developers.home-assistant.io/docs/api/rest) alone | nothing more than a token, but a state cannot be pressed or turned |
| [helpers](https://www.home-assistant.io/integrations/input_boolean/), made over the [WebSocket API](https://developers.home-assistant.io/docs/api/websocket) | nothing more than a token; nothing at all with the add-on |

Lamplighter makes helpers, with the commands Home Assistant's own Helpers page uses. What it costs:

- The controls of a tree are five separate entities, not one device.
- They stay while Lamplighter is stopped, and do nothing then. "What plays now" says unavailable.
- Those commands (`input_boolean/create` and the like) are not in the developer documentation, so a release could
  change them. `tests/real_home_assistant.py` checks them on the official image; last run on 2026.12.3.

| Control | Entity |
|---|---|
| on and off | `input_boolean.lamplighter_<tree>_on` |
| look | `input_select.lamplighter_<tree>_look` |
| brightness | `input_number.lamplighter_<tree>_brightness` |
| back to schedule | `input_button.lamplighter_<tree>_schedule` |
| what plays now | `sensor.lamplighter_<tree>_now`, a state over REST: only to look at |

`<tree>` is the tree's short name, which never changes; `all` is all trees, there from two trees on. A new tree, a new
name or a removed tree changes them within a second. `homeassistant-controls.json` in the data folder lists the ones
Lamplighter made: only those are ever removed. A control you give another entity id keeps working.

What Lamplighter does is the truth. When the link comes back, the controls are set to it.

## What it needs

- The token of an administrator. Only an administrator can make helpers.
- `default_config:` in Home Assistant's configuration, which is there unless somebody took it out.

The settings page says so when either is missing. The token is kept in `homeassistant.json` in the data folder, a file
only the program's own user can read. It is never shown again or logged, and a new address needs it typed again.

## The add-on

It is the Docker image with `lamplighter/homeassistant/addon.py` around the program. The Supervisor gives it a token
(`SUPERVISOR_TOKEN`), so nobody types one, and its page is reached through Home Assistant, which has signed the person
in. The add-on uses the host's network to find strings, so it listens on the one address the Supervisor reaches it at,
and answers the Supervisor only. With the option `home_network` it also answers every device at home.

[The packages](packages.md) says how it is built and checked.

## Built-in lights

Any `light` or `switch` can be a tree's built-in lights. The modes of a light are matched by their names: steady white,
steady multicolor, twinkling white and a few more. You can correct them under Settings, Trees. A light with none of the
first three is turned on and off like a plug.

The lights are told something only when it changes, so what somebody switches by hand stays until the next change.

Under each tree the pages say whether they are on or off, as Home Assistant reports it, and whether that is right for the
look. When Home Assistant does not know, they say so.

## When something is wrong

| What | What Lamplighter does |
|---|---|
| Home Assistant is away or restarting | plays on; tries after 2 s, then ever longer, up to a minute |
| it refuses the token | plays on; tries after 1, 5 and 15 minutes, then every hour, as Home Assistant reports each try |
| a built-in light is away | tells it once it is back |
| its own Twinkly integration drives one of the strings | says which, and where to turn it off |
