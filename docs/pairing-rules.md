# Pairing rules

Many artificial trees come with lights of their own, besides the string you add. If you name them, Lamplighter turns them on
and off, or changes their mode, to go with each look. The pairing rules say what goes with what. Without built-in lights, or
with ones you did not name, they change nothing.

## Name a tree's built-in lights

This needs Home Assistant, since that is what can switch them.

1. Connect Home Assistant, if you do not use the add-on: Settings, Home Assistant.
2. Under Settings, Trees, open the tree and pick its built-in lights from the list. A plug, a light with modes and any other
   light all work. One that Lamplighter knows nothing about is turned on and off.

For a light with modes, check **Which mode is which**. Lamplighter matches them by their names, and the first three matter
most.

## The rules it comes with

![The rules in Settings, each as a sentence with its reason.](images/rules.webp)

They are under Settings, Built-in lights, each in one sentence with its reason. In short:

| The look | The built-in lights |
|---|---|
| three or more colors, or gold | anything steady, multicolor too |
| one or two colors | warm white, steady or twinkling |
| gold with white | warm white, steady or twinkling |
| red and white | off: beside warm-white lights its white looks dingy |
| any look | off is always allowed |

Modes that flip, fade or change color by themselves are never used: they fight with every look. One bright
solid red does go over multicolor lights.

## Change them

Turn a rule off, change it, or add one, at the same place. You choose from kinds of looks and modes of the lights, and see
the rule in words before you save it. A look's kinds are listed there too, and you can add a look to a kind.

Two more settings are below the rules: what the built-in lights prefer, in order, and the same for lights that only turn on
and off. Each look takes the first one that the rules allow.
