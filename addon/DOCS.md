# Lamplighter

## Start

1. Press **Start**, then **Open web UI**. Turn on **Show in sidebar** to have it at hand.
2. Lamplighter lists the strings it finds. If yours is not there, type its address: the Twinkly app shows it.
3. Give each tree a name and press Start. The first look plays within a minute or so.

Turn off Home Assistant's own Twinkly integration for these strings. A string accepts one sign-in at a time, so the lights
would freeze.

## Controls

For each tree, and for all of them, controls appear by themselves under Settings, Devices & services, Helpers: on and off,
the look, brightness, back to schedule, and what plays now.

## The option

**Open the pages at home without signing in** (`home_network`) is off at first: Lamplighter is only in Home Assistant, for
whoever is signed in there. On, every device at home can also open it at port 8790, for example a tablet on the wall.
There is no password then. Never forward that port to the internet.

## Your data

Your trees and everything you change are in the add-on's own storage, and part of Home Assistant's backups. An update
leaves them alone.

To take Lamplighter away, first remove your trees, in Lamplighter under Settings, Trees: their controls go with them. Then
uninstall the add-on, and let Home Assistant delete its data too.

## What it may do

- **Use the home network** as this computer does: strings answer a call to everyone at home, and an add-on's own network
  does not pass that on.
- **Use Home Assistant**: to make the controls, and to switch the built-in lights you pick.

Lamplighter itself runs as a user without any rights. When you stop the add-on, each string goes back to what it did before.
