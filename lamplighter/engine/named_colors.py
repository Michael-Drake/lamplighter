"""The named colors and palettes the looks are drawn in. (R, G, B) tuples, 0-255, as sent to the strings.

Data only: no builder, no string. The builders use these as their defaults; a look entry names colors
from settings/colors.json. Full RGB white looks bluish on a Twinkly string, so a "white" here carries less blue.
"""

GOLDS = [
    (255, 62, 4),   # gold
    (255, 50, 3),   # deep gold
    (235, 55, 6),   # antique gold
    (220, 38, 3),   # bronze
    (255, 42, 2),   # amber
]


GOLDS2 = [  # yellower than GOLDS, so that none reads as red, plus a yellow-gold
    (255, 72, 6),   # gold
    (255, 68, 5),   # deep gold
    (235, 66, 8),   # antique gold
    (220, 62, 6),   # bronze
    (255, 66, 4),   # amber
    (255, 80, 8),   # soft yellow-gold
]


RED = (255, 0, 0)
GREEN = (0, 190, 0)
ORANGE = (255, 28, 0)
BLUE = (0, 0, 255)
PINK = (255, 40, 90)
PURPLE = (70, 0, 255)
WHITE = (255, 200, 140)  # slightly warm; full RGB white looks bluish
GOLD = (255, 62, 4)
YGOLD = (255, 80, 8)
AMBER = (255, 42, 2)
PWHITE = (255, 235, 200)  # "pure white": whiter than WHITE; a sparing accent on gold
DIM_GOLD = (64, 16, 1)    # GOLD at 25% (Dim Gold Pop's base)
CLEAR_MATCH = (255, 110, 16)  # candle: about the warm white of most trees' built-in lights (Candle Strings)
YELLOW = (255, 150, 0)    # Red Yellow Wink's yellow; Gold Green Snap's flash
CLASSIC_GOLD = (255, 92, 2)     # Classic Candle's gold, yellower than GOLD (GOLD can look orange beside warm white)
CLASSIC_YELLOW = (255, 125, 0)  # Classic Candle's yellow, less green than YELLOW
WARM_MIX = [RED, ORANGE, RED, GREEN, ORANGE, RED, BLUE, ORANGE]
HOT_MIX = [RED, ORANGE, RED, GREEN, ORANGE, RED, ORANGE, GREEN]
CLASSIC_CANDLE = [CLEAR_MATCH, CLASSIC_YELLOW, CLEAR_MATCH, CLASSIC_GOLD, CLEAR_MATCH, CLASSIC_GOLD, CLEAR_MATCH, CLASSIC_GOLD]


EMBERS = [(150, 4, 0), (200, 14, 0), (230, 26, 0), (255, 36, 0), (110, 2, 0)]


HARVEST = [(150, 3, 0), (200, 20, 0), (255, 34, 0), (255, 62, 4), (230, 48, 2)]  # deep red, rust, pumpkin, gold, amber
LEAVES = [(190, 10, 0), (255, 32, 0), (255, 64, 4), (150, 2, 0), (235, 45, 0)]   # red maple, pumpkin, gold, deep red, rust


CLASSIC6 = (RED, GREEN, ORANGE, BLUE, PINK, PURPLE)


CLASSIC_6_ALT = [RED, BLUE, ORANGE, GREEN, PURPLE, RED, BLUE, ORANGE, GREEN, PINK]
# Warm Shuffle's pattern: eight of twelve red or orange; one each of green, blue, pink and purple,
# the last two dimmed to about 55%.
WARM_SHUFFLE = [RED, ORANGE, GREEN, RED, ORANGE, (140, 22, 50), RED, ORANGE, BLUE, RED, ORANGE, (38, 0, 140)]
