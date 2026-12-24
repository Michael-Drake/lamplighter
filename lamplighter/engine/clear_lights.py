"""The built-in lights of the trees: the modes the pairing rules know.

Many artificial trees come with lights of their own, separate from the Twinkly string. Some only turn on and off; some
have modes, each called whatever its maker called it. trees.json "clear_modes" says which of the modes here a tree's
lights have, and by what name (homeassistant/lights.py matches the names).
"""

# Which mode may go with which look is not decided here: that is the pairing rules, data in settings/rules.json,
# evaluated by rules.py. Lamplighter never sets a brightness for these lights.
CLEAR_MODES = ("steady-warm-white", "twinkle-warm-white", "slow-fade-warm-white", "steady-multi",
               "slow-fade-multi", "slow-switch", "fast-switch", "slow-color-change", "slow-fade")
CLEAR_LIGHTS = ("on", "off", "either") + CLEAR_MODES
# A pick or hold that names no mode, of a look the schedule never pairs with one, takes the first of
# these the pairing rules (and the tree's days.json own_lights list) accept, else off. Steady warm
# white comes first: it is the quietest under any look.
PICK_OWN_LIGHTS = ("steady-warm-white", "steady-multi", "twinkle-warm-white")
