# For developers

The program is plain Python, 3.9 or later, and plain JavaScript in the pages. There is nothing to install and nothing to
compile.

    python3 -m lamplighter demo      three pretend trees at http://localhost:8790/
    python3 -m lamplighter serve     your own trees, with the data in ~/.local/share/lamplighter
    python3 -m lamplighter --help    the other commands

## The four parts

Each can be read, tested and replaced by itself.

| Part | Folder | What it does |
|---|---|---|
| Engine | `lamplighter/engine` | The looks and their styles, the pairing rules, the seasons, the maker of each day's schedule, and the Player, which writes every tree's frames twenty times a second. It knows nothing about Home Assistant or a web page. |
| Strings | `lamplighter/strings` | Finds Twinkly strings, reads what they say of themselves, and streams frames to them. `pretend.py` is a string made of software. |
| Pages | `lamplighter/pages` | The website, its control API, and the drawing of looks. It has one process of its own for drawing, so a busy page never holds up the lights. |
| Home Assistant | `lamplighter/homeassistant` | The optional link: controls, built-in lights, and the add-on's wrapper. `pretend.py` is a Home Assistant made of software. |

`lamplighter/app.py` puts them together. `tests/test_engine_alone.py` keeps the engine from needing the others.

**Settings are data.** `lamplighter/starter/` holds the looks, colors, rules, seasons and the day's settings that come with
the program. A person's changes are a second layer in the data folder, holding only what differs. A new look or rule needs no
code.

**A demo is the real program.** Tests and demo play pretend strings through the same code as real ones, over real
connections on your own computer.

More: [how it talks to a string](strings.md), [the link to Home Assistant](home-assistant.md), [the packages and a
release](packages.md).

## Change it from a program

What the pages do, a program can do with one request. This adds a tree:

    curl -H 'Content-Type: application/json' http://localhost:8790/settings/tree-add -d '{"label": "Window tree", "host": "192.0.2.10", "height_ft": 6}'

`GET /settings.json` gives every setting, with the original beside each change. `lamplighter/engine/edits.py` lists the other
changes and what each takes.

## Check a change

    ./check

needs nothing but Python: the tests, the code style, the hygiene check (nothing from anybody's own network or computer in a file) and the
version number. Every change has to pass it.

    ./check-all

is everything, and takes about twice as long. It needs Docker. Name steps to run only those:

| Step | What it proves |
|---|---|
| `workflows` | the workflow files are sound ([actionlint](https://github.com/rhysd/actionlint)) |
| `install` | a clean install into an empty folder, and the demo running from it |
| `page` | the live page can be made from the starter set |
| `build` | both packages build, for ordinary PCs and Raspberry Pi class computers |
| `packages` | they start, play and keep a person's changes; the add-on in a pretend Home Assistant |
| `readme` | every command of the README, as it is written, from a fresh clone |
| `home-assistant` | the link works with the official Home Assistant image |
| `check` | `./check` |

GitHub runs the same steps by the same names on every change, and `home-assistant` before a release or when somebody asks for
it, under Actions. `install` and `build` download things; `readme` uses port 8790 and Docker's name `lamplighter`, and stops if
you have them in use.

Tests never reach a network: `tests/__init__.py` refuses every address but this computer's own, and starts no program that
may look for strings. One that a test starts has `LAMPLIGHTER_FIND=off` in its environment, or it is not started.

A frame that comes late is a stutter on a tree, so some tests time the frames. A busy computer makes frames late too:
`tests/steady.py` tells the two apart, by doing the same again. After a change to the clock or the control loop, try both:

    python3 -m tests.steady --busy 20
    python3 -m tests.steady --busy 20 --pause 100

The first runs the change from one look to the next twenty times beside twenty busy processes, and every run has to pass.
The second puts a pause of 100 ms into the program, and every run has to find it.
