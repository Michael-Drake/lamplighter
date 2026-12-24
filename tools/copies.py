"""Make the second copy of this repository the same as this one: its main and its tags.

    COPY_KEY=... python3 tools/copies.py ssh://github.com/WHO/lamplighter.git

.github/workflows/copies.yml runs it on every release. It sends what the checkout has of origin's main and all its tags,
in one step that happens as a whole or not at all, then asks the copy what it has now. Any difference is an error.
It only ever adds: a copy with a commit or a tag of its own is left as it is, and said.
COPY_KEY is a private SSH key that may write to the copy. It is in a file only while this runs.
"""
import argparse, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN = "refs/heads/main"
# GitHub's own public key, as https://api.github.com/meta states it: the key above is shown to nobody else.
GITHUB = "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl\n"


def git(*args, **env):
    r = subprocess.run(("git",) + args, cwd=HERE, env=dict(os.environ, **env), stdout=subprocess.PIPE, universal_newlines=True)
    if r.returncode:
        raise SystemExit("copies: git %s failed, so the two copies may differ. Run this again when the cause is gone." % args[0])
    return r.stdout


def refs(lines):
    """{name: id} of main and the tags, from "id name" lines."""
    found = {name: oid for oid, name in (line.split() for line in lines.splitlines())}
    return {n: oid for n, oid in found.items() if n == MAIN or n.startswith("refs/tags/") and not n.endswith("^{}")}


def send(to, key):
    if git("rev-parse", "--is-shallow-repository").strip() != "false":
        raise SystemExit("copies: this checkout has only a part of the history")
    ours = refs(git("for-each-ref", "--format=%(objectname) %(refname)", "refs/tags"))
    ours[MAIN] = git("rev-parse", "--verify", "refs/remotes/origin/main").strip()
    with tempfile.TemporaryDirectory() as folder:
        for name, text in (("key", key.strip() + "\n"), ("hosts", GITHUB)):
            with open(os.open(os.path.join(folder, name), os.O_WRONLY | os.O_CREAT, 0o600), "w") as fh:
                fh.write(text)
        ssh = ("ssh -F /dev/null -l git -i '{0}/key' -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes "
               "-o UserKnownHostsFile='{0}/hosts'").format(folder)
        git("push", "--atomic", to, *["%s:%s" % (oid, name) for name, oid in sorted(ours.items())], GIT_SSH_COMMAND=ssh)
        theirs = refs(git("ls-remote", to, GIT_SSH_COMMAND=ssh))
    differ = sorted(n for n in set(ours) | set(theirs) if ours.get(n) != theirs.get(n))
    if differ:
        raise SystemExit("copies: the two differ in " + ", ".join(differ))
    print("copies: the same main (%s) and tags (%d) in both" % (ours[MAIN][:7], len(ours) - 1))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 tools/copies.py", description=__doc__.split("\n")[0])
    ap.add_argument("to", help="the address of the second copy")
    a = ap.parse_args(argv)
    key = os.environ.pop("COPY_KEY", "")
    if not key.strip():
        raise SystemExit("copies: there is no key in COPY_KEY, so nothing was sent. docs/packages.md says how to make one.")
    send(a.to, key)


if __name__ == "__main__":
    sys.exit(main())
