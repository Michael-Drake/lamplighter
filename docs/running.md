# Running Lamplighter

## Who can open it

There is no password, except in Home Assistant. The pages are open to anyone on your home network, so never put them on the
internet or forward a port to them.

They answer to an address in numbers and to names a home network gives. If you open Lamplighter by another name, say so: add
`-e LAMPLIGHTER_NAMES=lights.example.com` to the Docker command, before the image's name. It also works behind a proxy that
serves it under a path of its own and takes that path away.

To keep it to the computer it runs on, write `-p 127.0.0.1:8790:8790` in place of `-p 8790:8790`.

In Home Assistant only people who are signed in there can open it, until you turn on the add-on's option "Open the pages at
home without signing in".

## Finding strings by themselves

The add-on does it. A Docker container cannot, unless it uses the computer's own network, which works on Linux: write
`--network host` in place of `-p 8790:8790`. Typing an address works on every setup.

Your router may give a string another address some day. Lamplighter then looks for it. Where it cannot search, type the new
address under Settings, Trees, or tell your router to keep the string's address.

## Updates

In Home Assistant, updates are offered like any other. With Docker, get the new version, take the old container away, and
run the command from the [README](../README.md#with-docker) again:

    docker pull ghcr.io/duckin-alabcoat/lamplighter
    docker rm -f lamplighter

With Docker Compose:

    docker compose pull
    docker compose up -d

Your trees and changes stay. An update can bring new looks, but it leaves alone what you changed, added or hid.

## Your data

Everything of yours is in one place: the volume `lamplighter` with Docker, the add-on's storage with Home Assistant, where it
is part of the backups. If you use a folder of your own in place of the volume, it has to belong to user 1000, as which
Lamplighter runs.

The looks, colors, rules and seasons that come with Lamplighter are never written over. Your changes lie on top of them, and
Settings can take back any one of them, or all.

If a settings file is damaged, its last good version plays on, and the pages say what is wrong.

## The time zone

A container takes it from the device you add the first tree with. Settings, The day, shows it and can change it.

## Home Assistant with Docker

Open Settings, Home Assistant, and give Lamplighter the address of your Home Assistant and a long-lived access token. You
make one in Home Assistant, in your profile, under Security. Its owner has to be an administrator. For each tree, and for all
of them, you then find on and off, look, brightness, back to schedule and what plays now under Settings, Devices & services,
Helpers.

## Stopping

When Lamplighter stops, each string that is on goes back to what it did before.

    docker stop lamplighter
