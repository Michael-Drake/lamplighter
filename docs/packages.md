# The packages

One `Dockerfile` makes both. Its targets `docker` and `addon` share every layer: Alpine Linux, its Python, the world's
time zones, and the program. Nothing is compiled, and both are about 21 MB to download.

    python3 tools/images.py               builds all four images: both packages, for amd64 and arm64
    python3 -m tests.real_packages        starts them, and proves what the README says of them

Both need Docker with buildx. `tests/real_packages.py` says what is proved; `open` leaves an add-on running in a pretend
Home Assistant, to look at.

| | Docker | Add-on |
|---|---|---|
| runs | `lamplighter serve`, as user 1000 from the start | `homeassistant/addon.py`: starts as root, takes over the storage, becomes user 1000 |
| data | the volume at `/data` | the add-on's own storage, which Home Assistant mounts at `/data` |
| after a crash | Docker starts it again (`--restart`) | the wrapper does, after 2 seconds |
| pages | port 8790, for everyone at home | inside Home Assistant; port 8790 too when its option says so |
| time zone | from the device the first tree is added with, or `-e TZ=Europe/Paris` | Home Assistant's |

The program writes nowhere but `/data` and `/tmp`, so the container can be read-only, as in `compose.yaml`.

## Version and release

The version is in `lamplighter/__init__.py`. Home Assistant needs it in `addon/config.yaml` too, where it is also the
image's tag.

1. `python3 tools/version.py 1.0.0` sets both. Write the change log's part for it: `./check` fails until it is there.
2. Commit, and publish a release on GitHub with the tag `v1.0.0`.
3. `.github/workflows/release.yml` checks everything again, builds the images and sends them to ghcr.io. Home Assistant
   offers the new version at once, and can install it once they are there, some minutes later.

4. The same workflow makes the live page again from the version's own looks and puts it up on GitHub Pages.
5. It also makes the second copy of the repository the same: `main` and every tag.

A pre-release, like 1.0.0-beta.1, does not become `latest`. The first time, make both packages public on GitHub, and choose
"GitHub Actions" as the source under the repository's Settings, Pages. GitHub shows no page for a private repository, so
that step is left out while it is private.

## The two copies

The repository is on GitHub twice, with the same files, commits and tags. The packages, the releases, the live page and the
problem reports belong to one of them, which the workflow files name. In the other one the same files run the checks and
publish nothing.

`.github/workflows/copies.yml` keeps them the same. It runs on every release, and by hand under Actions. `tools/copies.py`
sends `main` and the tags together or not at all, and then compares. When the second copy was not reached, the run fails, and
the next one makes up for it. A commit or a tag that only the second copy has is never overwritten: the run fails and names
the difference, so make every change in the first.

It needs a key that opens the second copy and nothing else. Make a pair with `ssh-keygen -t ed25519 -N "" -f copy-key`. The
public half becomes a deploy key of the second copy, with write access. The private half becomes the secret `COPY_KEY` of the
first, under Settings, Secrets and variables, Actions. Then delete both files.

## The live page

    python3 tools/page.py --serve

makes it in `build/page` and serves it at http://localhost:8792/lamplighter/. It is the Light Book as plain files: the
program's own pages code draws every look of the starter set from its real frames, and a sample day on the demo's trees.
It works on any file server and under any path, and asks no other computer for anything. `--check build/page` says what a
page that is made lacks. The words around the book are in `tools/page/`.
