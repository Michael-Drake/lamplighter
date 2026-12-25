"""The look library's front door: `from lamplighter.engine import looks` gives every name its parts define.

A STYLE is how the lights behave (Sparkle, Toggle, Glow, ...). A LOOK is a style plus colors and
settings ("Red Sparks Dark" = Sparkle in red on dark, dense). A builder returns a list of frames (a
loop), or for a simulation (streams.STREAM_ONLY) a generator that makes frames as it plays and is
streamed, never looped or saved; a frame is N*3 bytes of RGB in wire order (bulb 0 first), at FPS
frames per second. Every look is an entry in settings/looks.json. A kept look's pixels are frozen
(tests/frames.json holds a digest per look): change a builder only to add a parameter whose default
leaves every existing look identical; a new look is a new entry.

The parts, one job each:
    settings        the settings folder: trees, colors, looks, rules, programs (data)
    trees           the strings (settings/trees.json), the bulb map, clamp
    named_colors    the named colors and palettes the builders use
    styles/         the builders, one module per style family
    look_numbers    each look's number (settings/looks.json), checked and given
    library         LOOKS, TEST_CARDS (settings/looks.json), find (by name or number), approved, load / refresh
    streams         stream-only looks and what to stream for a look
    clear_lights    the trees' built-in lights' modes
    drafts          the styles a look entry may name, and parsing an entry (a draft or a library look)
    night           which night it is

There is no current string: a look is built for the string it is given,
lk.build(looks.get_string("spruce")), and streams.stream_build(lk, tree) likewise. Nothing here talks to
a string: that is lamplighter/strings and the player.
"""
from lamplighter.engine import (clear_lights, drafts, library, look_numbers, named_colors, night, settings,
                                streams, trees)
from lamplighter.engine.styles import (blink as style_blink, chase as style_chase, drift as style_drift,
                                       fill as style_fill, glow as style_glow, night as style_night,
                                       repeat as style_repeat, snowfall as style_snowfall,
                                       sparkle as style_sparkle, strings as style_strings, twist as style_twist)

# Every part, in the order its names are gathered (the first to define a name wins).
_PARTS = (trees, named_colors, style_repeat, style_blink, style_sparkle, style_glow, style_chase, style_twist,
          style_snowfall, style_night, style_drift, style_strings, style_fill, night, look_numbers, library,
          clear_lights, streams, drafts, settings)

for _part in _PARTS:
    for _name, _value in vars(_part).items():
        if not _name.startswith("__"):
            globals().setdefault(_name, _value)
del _part, _name, _value
