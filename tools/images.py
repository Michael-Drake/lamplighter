"""Build both packages, for amd64 and arm64: four images, from the one Dockerfile.

    python3 tools/images.py                    build them all
    python3 tools/images.py --only arm64       for one kind of machine
    python3 tools/images.py --save FOLDER      and write each image to a file there, with the system they stand on
    python3 tools/images.py --push             and send them to the registry: what the release workflow does
    python3 tools/images.py --list             only say their names

It needs Docker with buildx, and for the other kind of machine its emulation (Docker Desktop and Colima have it). The
images are called NAME:VERSION-amd64, NAME-addon:VERSION-arm64 and so on (--name).
--push also makes the names without the machine, which fit every machine: VERSION, and `latest` unless the version is
a pre-release. The version is the program's (tools/version.py).
"""
import argparse, os, subprocess, sys

import version

HERE = version.HERE
NAME = "ghcr.io/duckin-alabcoat/lamplighter"
PACKAGES = {"docker": "", "addon": "-addon"}         # the Dockerfile's targets, and what each adds to the name
MACHINES = {"amd64": "amd64", "arm64": "aarch64"}    # Docker's word for each, and Home Assistant's
SYSTEM = "lamplighter-system"


def run(*args, **env):
    print("+", " ".join(args), flush=True)
    subprocess.run(args, check=True, cwd=HERE, env=dict(os.environ, **env))


def made_at():
    """The last commit's time, for the times the images state: else they would tell this computer's time zone."""
    r = subprocess.run(("git", "log", "-1", "--format=%ct"), cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                       universal_newlines=True)
    return r.stdout.strip() or "0"


def tag(package, machine=None, name=NAME, what=None):
    return "%s%s:%s%s" % (name, PACKAGES[package], what or version.version(), "-" + machine if machine else "")


def build(target, machine, name):
    # no attestations: they would make a list of images out of each one, and note where on this computer it was built
    run("docker", "buildx", "build", "--platform", "linux/" + machine, "--target", target, "--provenance=false", "--sbom=false",
        "--build-arg", "VERSION=" + version.version(), "--build-arg", "HASS_ARCH=" + MACHINES[machine], "--load", "--tag", name, ".",
        SOURCE_DATE_EPOCH=made_at())


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 tools/images.py", description=__doc__.split("\n")[0])
    ap.add_argument("--only", choices=sorted(MACHINES), help="for this kind of machine only")
    ap.add_argument("--name", default=NAME, help="the images' name, without its version (default: %(default)s)")
    ap.add_argument("--save", metavar="FOLDER", help="write each image to a file in this folder")
    ap.add_argument("--push", action="store_true", help="send them to the registry; sign in to it first")
    ap.add_argument("--list", action="store_true", help="only print the names")
    a = ap.parse_args(argv)
    if version.wrong():
        return version.main([])
    machines = [a.only] if a.only else sorted(MACHINES)
    made = [(p, m, tag(p, m, a.name)) for p in PACKAGES for m in machines]
    if a.list:
        print("\n".join(name for _, _, name in made))
        return 0
    for package, machine, name in made:
        build(package, machine, name)
    if a.save:
        os.makedirs(a.save, exist_ok=True)
        for machine in machines:
            system = "%s:%s" % (SYSTEM, machine)
            build("system", machine, system)
            run("docker", "save", "--output", os.path.join(a.save, "system-%s.tar" % machine), system)
        for package, machine, name in made:
            run("docker", "save", "--output", os.path.join(a.save, "%s-%s.tar" % (package, machine)), name)
    if a.push:
        if a.only:
            ap.error("--push sends the images for every machine")
        for _, _, name in made:
            run("docker", "push", name)
        for p in PACKAGES:
            names = [version.version()] + ([] if "-" in version.version() else ["latest"])
            run("docker", "buildx", "imagetools", "create",
                *[x for n in names for x in ("--tag", tag(p, None, a.name, n))], *[tag(p, m, a.name) for m in machines])
    print("\n".join(name for _, _, name in made))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as e:
        sys.exit("that failed: " + " ".join(e.cmd))
