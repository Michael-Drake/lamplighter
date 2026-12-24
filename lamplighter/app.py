"""Lamplighter put together: the engine with the strings and the pages. `app.<name>` is each part's name.

The engine never imports the strings, so its Player is told how to reach one. This Player already knows:
it takes the real string link unless it is given another."""
import functools

from lamplighter.cli import main, parse_hosts, start_settings  # noqa: F401
from lamplighter.engine import player
from lamplighter.engine.actions import Actions  # noqa: F401
from lamplighter.engine.clock import FEEDS_MIN, Clock, feeds_max  # noqa: F401
from lamplighter.engine.control import Control  # noqa: F401
from lamplighter.engine.feeds import FRAGMENT, UDP_PORT, Cue, Feed, packets, render  # noqa: F401
from lamplighter.engine.keep import drop_draft, keep_look  # noqa: F401
from lamplighter.engine.log import log  # noqa: F401
from lamplighter.engine.player import LEAD  # noqa: F401
from lamplighter.engine.program import (  # noqa: F401
    CLEAR_VALUES, OFF, PROGRAM_MAX_BYTES, SLOTS_MAX, Setting, _minutes, brightness_level, clear_for,
    clear_want, find_look, parse_program, settings_dir)
from lamplighter.engine.programs import (  # noqa: F401
    DAYS_AHEAD_MAX, Programs, day_starts_after, first_look, program_brightness, program_state, schedule_look)
from lamplighter.engine.settings import begin  # noqa: F401
from lamplighter.engine.store import BRIGHTNESS_DEFAULT, StateStore, Tree  # noqa: F401
from lamplighter.pages.api import PORT  # noqa: F401
from lamplighter.pages.site import serve_http  # noqa: F401
from lamplighter.strings import find
from lamplighter.strings.link import CHECK_EVERY, CONFIRM_WAITS, UNSET, StringLink  # noqa: F401


class Player(player.Player):
    """`finder` (strings/find.py): where a string that is gone is looked for."""

    def __init__(self, root, link=StringLink, finder=None, **more):
        self.finder = finder or find.DEFAULT
        super().__init__(root, functools.partial(link, finder=self.finder) if link is StringLink else link, **more)
