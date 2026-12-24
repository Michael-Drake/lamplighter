"""The player's log: one timestamped line to stdout.

SINK, when set (the tests set it), takes each line's parts instead of printing. A process the player starts to
draw or measure a look (CHILD in its environment) logs nothing: its stdout is the frames, and the player has
said it already.
"""
import os, time

CHILD = "LAMPLIGHTER_CHILD"
SINK = (lambda *a: None) if os.environ.get(CHILD) else None


def log(*a):
    if SINK is not None:
        return SINK(*a)
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)
