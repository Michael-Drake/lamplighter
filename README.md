# Lamplighter

Light shows for Christmas trees with Twinkly strings: a fresh schedule every day, from a book of 91 looks.

![Three trees on a dark page. A bright band runs down each one, and a new look comes in behind it.](docs/images/trees.webp)

**[See every look move in the live demo](https://duckin-alabcoat.github.io/lamplighter/)**, or run the whole program on three
pretend trees. Nothing leaves your computer and nothing is kept:

    docker run --rm --name lamplighter-demo -p 8790:8790 ghcr.io/duckin-alabcoat/lamplighter demo

Then open http://localhost:8790/. Press Ctrl and C in the terminal to end it.

Install it from https://github.com/duckin-alabcoat/lamplighter, and
[report a problem](https://github.com/duckin-alabcoat/lamplighter/issues/new/choose) there too.

## What it is

Lamplighter is a program for a computer at home that is always on. It streams its own looks to your strings, twenty times
a second, and gives you a website for them.

- **Every day is different.** It makes a schedule for each tree: when the lights come on, which look plays when, and one
  quiet look for the end of the evening.
- **It knows where the bulbs are.** The Twinkly app maps your string with the phone's camera. Lamplighter reads that map,
  so snow falls down your tree and stripes wind around it.
- **You can step in at any time.** Play a look, hold it, dim a tree, or go back to the schedule.
- **Home Assistant is optional.** With it, controls appear there by themselves, and a tree's built-in lights follow the looks.
- **It stays at home.** No account and no cloud.

## What you need

- One or more Twinkly strings, set up in the Twinkly app and on your home Wi-Fi.
- A computer that is always on: an ordinary PC, or a Raspberry Pi or the like, with a 64-bit system.
- On it, **either** [Docker](https://docs.docker.com/get-started/get-docker/) **or** [Home Assistant](https://www.home-assistant.io/)
  with its add-on store, which Home Assistant OS has.

## Install

Choose one way. Both are the same program.

### With Docker

You need not know Home Assistant for this. In a terminal, run:

    docker run -d --name lamplighter --restart unless-stopped -p 8790:8790 -v lamplighter:/data ghcr.io/duckin-alabcoat/lamplighter

It is up a few seconds after the command is done. Then open http://localhost:8790/ on that computer. It starts again by
itself after a restart. If you prefer Docker Compose, download [compose.yaml](compose.yaml) and run this beside it instead:

    docker compose up -d

### With Home Assistant

1. Open **[Lamplighter in your Home Assistant](https://my.home-assistant.io/redirect/supervisor_addon/?addon=af47d607_lamplighter&repository_url=https://github.com/duckin-alabcoat/lamplighter)**
   with this link. Press **Open link**, then **Add**: that adds this address to its store. Home Assistant now calls add-ons apps.
2. Press **Install**, then **Start**.
3. Press **Open Web UI**. With **Show in sidebar** on the same page you have it at hand later.

Without the link: open Settings, Apps (called Add-ons before 2026), then **Install app**. In the menu with three dots choose
Repositories, press **Add** and paste `https://github.com/duckin-alabcoat/lamplighter`. Go back, and search for Lamplighter.

## First run

1. Lamplighter lists the strings it finds. If yours is not there, which is usual with Docker, type its address and press
   **Look there**. The Twinkly app shows the address in the string's device details.
2. With more than one string found, tick yours: a neighbor's can answer too, so none is ticked for you.
3. Change the tree's name if you like, and press **Start the lights**.

The first look plays within a minute or so. At night the schedule has the trees off; **Turn it on now** lights yours anyway.

**Built-in lights.** If the tree came with lights on it, and Home Assistant knows their plug or light, they can follow the
looks: on with some, off with others. Under each tree the pages say whether they are on or off now, and the day in the Light
Book says it for the whole day. With the add-on, choose them under the tree's name before you start. Later, or with Docker,
press **See your trees**, then **Settings** at the top of Lamplighter's own page, and choose them under Trees; Docker first
needs connecting there, under Home Assistant.

**One app at a time.** A string listens to one program. If Home Assistant has the Twinkly integration for these strings
(Settings, Devices & services), turn it off there, and any timer in the Twinkly app, or the lights freeze and jump.

**There is no password**, except inside Home Assistant. Anyone on your home network can open the pages, so never put them on
the internet. [Running Lamplighter](docs/running.md) has updates, backups, finding strings by themselves, other settings, and
how to take it away again.

## The Light Book

![The Light Book: numbered looks in a list, each with a small moving tree, a strip of its bulbs and buttons to play it.](docs/images/book.webp)

The book shows every look as it moves on your own trees. Press a tree's name to play a look there. It stays until the
schedule's next change, or for as long as you **Hold** it. Near the top is the day: today's schedule, and tomorrow's.

![Six cards of the day's schedule, each with a time and what the three trees play then.](docs/images/day.webp)

## Making a look

![The look editor: a large tree on the left, and its name, style, colors and stripes on the right.](docs/images/look.webp)

A look is a style plus colors and settings. Press **Make a look** in the book, or **Change** beside one you like, and the
picture follows what you do. No files and no code. Your looks are kept apart from the ones that come with Lamplighter, so an
update never touches them.

- [Making looks](docs/looks.md)
- [Pairing rules](docs/pairing-rules.md): which looks go with a tree's built-in lights
- [Seasons](docs/seasons.md): what plays when in the year
- [Troubleshooting](docs/troubleshooting.md)

## What is tested

- **Strings:** 400 and 600 bulbs, firmware 2.9.1 and 2.11.0. Other sizes are tried the same way, from 20 to 2,000 bulbs, and
  one that does not work gets a plain message.
- **The two packages** have so far run with pretend strings only: programs that answer as a real string does. They were
  built for ordinary PCs and for Raspberry Pi class computers, but not yet tried on a real Raspberry Pi.
- **Home Assistant** 2026.12, on Home Assistant OS and in its own container.
- **The pages** in Safari on Mac, iPhone and iPad.

Every change has to pass the tests, and both packages have to build and start.

## What is not supported

- Lights of other brands.
- A 32-bit system.
- The add-on, if your Home Assistant has no add-on store. Use Docker beside it, and connect the two in Settings.
- Use from outside your home. There is no sign-in of its own.
- Older strings, and those with only white tones, are untested. They may work; please
  [say how it went](https://github.com/duckin-alabcoat/lamplighter/issues/new/choose).

Lamplighter works with Twinkly strings but is not made, endorsed or supported by Twinkly, and has no connection with the
company.

## How this was built

Made by [Michael Drake](https://github.com/Michael-Drake).

The author set the goals and made every decision of taste and product: which looks are worth keeping, which colors go
together, how a day should feel, what the pages say and leave out. Agents (Claude) wrote the code, the tests and these
pages.

The work was cut into pieces, each with written conditions it had to meet. Whoever took up the next piece checked those
conditions again before building on it. The program was tried against pretend strings that speak over a real network
connection, a real Home Assistant, and a real browser, where the pages were looked at and not only tested.

### Work on it

It is Python 3.9 or later with nothing to install. From a copy of this repository:

    python3 -m lamplighter demo
    ./check

The first runs the demo at http://localhost:8790/, the second the checks that every change has to pass. [For developers](docs/developers.md) explains
the four parts and how to run everything else. [Contributing](CONTRIBUTING.md) says what helps,
[the change log](CHANGELOG.md) what is new, and [security](SECURITY.md) how to report a weakness.

## License

[MIT](LICENSE). Lamplighter is shared as-is: use it as you like, without a promise of any kind.
