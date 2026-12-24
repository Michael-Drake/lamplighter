"""Static and swapping styles: a repeating color pattern (Repeat), the pattern shifting on a beat
(Swap), a solid color with dots (Speckle), and a test card of dim blues. Loops of frames."""
import random

from lamplighter.engine.named_colors import BLUE, GREEN, ORANGE, RED
from lamplighter.engine.trees import FPS, clamp, tree_coords


def classic4(tree):
    """Red, green, orange, blue, repeating. Static."""
    pat = [RED, GREEN, ORANGE, BLUE]
    frame = b"".join(clamp(pat[i % 4]) for i in range(tree.leds))
    return [frame] * 2  # static; some strings want more than one frame in a movie


def alternate(tree, colors):
    """`colors` repeating along the string. Static."""
    frame = b"".join(clamp(colors[i % len(colors)]) for i in range(tree.leds))
    return [frame] * 2


def swap(tree, colors, every=10):
    """`colors` repeating along the string; every `every` seconds the pattern shifts one bulb and back."""
    a = alternate(tree, colors)[0]
    b = alternate(tree, colors[1:] + colors[:1])[0]
    n = FPS * every
    return [a] * n + [b] * n


def speckle(tree, base, dot, share=0.1, seed=41):
    """Solid `base` with a random `share` of bulbs in `dot`. Static."""
    dots = set(random.Random(seed).sample(range(tree.leds), int(tree.leds * share)))
    frame = b"".join(clamp(dot if i in dots else base) for i in range(tree.leds))
    return [frame] * 2


def blue_test(tree, levels=(2, 4, 7, 11, 16, 24)):
    """A test card: the tree in horizontal bands of dim blue (camera map), the top band darkest. It shows
    how dark a blue a string can still draw."""
    co = tree_coords(tree)
    ys = sorted(y for _, y, *_ in co)
    edges = [ys[int(len(ys) * k / len(levels))] for k in range(1, len(levels))]
    frame = bytearray()
    for _, y, *_ in co:
        band = sum(1 for e in edges if y >= e)          # 0 = bottom band
        frame += clamp((0, 0, levels[len(levels) - 1 - band]))
    return [bytes(frame)] * 2
