"""The two copies of the repository: a release makes them the same, and only one of them publishes.

Two bare repositories in a temporary folder stand in for the two on GitHub, and a small program for ssh. What runs is the
command in .github/workflows/copies.yml as it is written there, in a fresh clone."""
import os, re, shutil, stat, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import images, version  # noqa: E402
from files import files  # noqa: E402

FLOWS = os.path.join(HERE, ".github", "workflows")
WORKING = images.NAME.split("/", 1)[1]                   # the copy whose packages these are
KEY = "a key made up for this test"
SSH = """#!/bin/sh
# Stands in for ssh and for the server behind it: looks at the key, then answers from the folder $STAND_IN.
while [ $# -gt 1 ]; do
  [ "$1" = -i ] && key=$2
  shift
done
[ "$(cat "$key")" = "$WANTED_KEY" ] || { echo "Permission denied" >&2; exit 255; }
[ -d "$STAND_IN" ] || { echo "Connection refused" >&2; exit 255; }
exec "${1%% *}" "$STAND_IN"
"""


def flow(name):
    with open(os.path.join(FLOWS, name), encoding="utf-8") as fh:
        return fh.read()


def jobs(name):
    """{job: its text}"""
    parts = re.split(r"(?m)^  ([\w-]+):\n", flow(name).split("\njobs:\n")[1])
    return dict(zip(parts[1::2], parts[2::2]))


class WhichPublishes(unittest.TestCase):
    def runs_in(self, repository, text):
        found = re.search(r"(?m)^    if: (.*)$", text)
        only = re.findall(r"github\.repository == '([^']+)'", found.group(1)) if found else []
        self.assertNotIn("||", found.group(1) if found else "")
        return all(o == repository for o in only)

    def test_the_release_and_the_copying_run_in_one_copy_only(self):
        for name in ("release.yml", "copies.yml"):
            for job, text in jobs(name).items():
                self.assertTrue(self.runs_in(WORKING, text), (name, job))
                self.assertFalse(self.runs_in("somebody/lamplighter", text), (name, job))

    def test_what_runs_in_both_sends_nothing(self):
        self.assertEqual(sorted(os.listdir(FLOWS)), ["checks.yml", "copies.yml", "home-assistant.yml", "release.yml"])
        for name in ("checks.yml", "home-assistant.yml"):
            for sends in (": write", "secrets", "github.token", "--push", "docker login", "deploy-pages", "copies.py"):
                self.assertNotIn(sends, flow(name))
            for job, text in jobs(name).items():
                self.assertTrue(self.runs_in("somebody/lamplighter", text), (name, job))

    def test_a_release_runs_the_copying(self):
        text = jobs("release.yml")["copy"]
        self.assertIn("uses: ./.github/workflows/copies.yml\n", text)
        self.assertIn("COPY_KEY: ${{ secrets.COPY_KEY }}\n", text)


class TwoCopies(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.here, self.there, self.desk = (os.path.join(self.root, n) for n in ("working.git", "second.git", "desk"))
        tools = os.path.join(self.root, "bin")
        os.mkdir(tools)
        with open(os.path.join(tools, "ssh"), "w") as fh:
            fh.write(SSH)
        os.chmod(os.path.join(tools, "ssh"), stat.S_IRWXU)
        who = {"GIT_%s_%s" % (a, b): v for a in ("AUTHOR", "COMMITTER") for b, v in (("NAME", "Someone"), ("EMAIL", "someone@example.com"))}
        keep = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env = dict(keep, PATH=tools + os.pathsep + os.environ["PATH"], GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        STAND_IN=self.there, WANTED_KEY=KEY, COPY_KEY=KEY, **who)
        for bare in (self.here, self.there):
            self.git(self.root, "init", "-q", "--bare", bare)
            self.git(bare, "symbolic-ref", "HEAD", "refs/heads/main")
        for p in files(HERE):
            os.makedirs(os.path.dirname(os.path.join(self.desk, p)), exist_ok=True)
            shutil.copy(os.path.join(HERE, p), os.path.join(self.desk, p))
        self.git(self.root, "init", "-q", self.desk)
        self.git(self.desk, "symbolic-ref", "HEAD", "refs/heads/main")

    def git(self, folder, *args):
        return subprocess.run(("git", "-C", folder) + args, env=self.env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True).stdout

    def publish(self, number, annotated=False):
        """What a person does: set the version, commit, and publish a release, which makes its tag."""
        version.put(number, self.desk)
        self.git(self.desk, "add", "-A")
        self.git(self.desk, "commit", "-q", "--allow-empty", "-m", "Version " + number)
        self.git(self.desk, "tag", *(["-a", "-m", number] if annotated else []), "v" + number)
        self.git(self.desk, "push", "-q", self.here, "main", "v" + number)

    def workflow(self, **env):
        """What GitHub does then: a whole, fresh checkout, and the command of copies.yml."""
        clone = tempfile.mkdtemp(dir=self.root)
        self.git(self.root, "clone", "-q", "file://" + self.here, clone)
        commands = re.findall(r"(?m)^ +(?:- )?run: (.*)$", flow("copies.yml"))
        self.assertEqual(len(commands), 1)
        r = subprocess.run(commands[0], shell=True, cwd=clone, env=dict(self.env, **env), stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, universal_newlines=True)
        self.assertNotIn(KEY, r.stdout)
        return r.returncode, r.stdout

    def has(self, bare):
        """Its branches and tags, and every file of its main; None for main while there is none."""
        names = self.git(bare, "for-each-ref", "--format=%(refname) %(objectname)")
        return names, self.git(bare, "ls-tree", "-r", "main") if "refs/heads/main " in names else None

    def test_each_release_leaves_the_same_in_both(self):
        for number, annotated in (("1.0.0", False), ("1.0.1", True)):
            self.publish(number, annotated)
            self.assertNotEqual(self.has(self.here), self.has(self.there))
            code, said = self.workflow()
            self.assertEqual(code, 0, said)
            self.assertEqual(self.has(self.here), self.has(self.there))
            self.assertIn("refs/tags/v" + number, self.has(self.there)[0])
        self.assertEqual(self.workflow()[0], 0)                      # once more changes nothing
        self.assertEqual(self.has(self.here), self.has(self.there))

    def test_a_release_that_reaches_one_copy_fails_and_the_next_run_mends_it(self):
        self.publish("1.0.0")
        self.assertEqual(self.workflow()[0], 0)
        for i, broken in enumerate(({"STAND_IN": "/nowhere"}, {"WANTED_KEY": "another"}, {"COPY_KEY": ""}), 1):
            self.publish("1.0.%d" % i)
            code, said = self.workflow(**broken)
            self.assertEqual(code, 1, said)
            self.assertIn("copies: ", said)
            self.assertNotEqual(self.has(self.here), self.has(self.there))
        self.assertEqual(self.workflow()[0], 0)
        self.assertEqual(self.has(self.here), self.has(self.there))
        self.assertEqual(len(self.git(self.there, "tag").split()), 4)

    def test_what_only_the_second_copy_has_is_kept_and_said(self):
        self.publish("1.0.0")
        self.assertEqual(self.workflow()[0], 0)
        self.git(self.there, "tag", "extra", "main")
        code, said = self.workflow()
        self.assertEqual((code, "refs/tags/extra" in said), (1, True), said)
        self.git(self.there, "tag", "-d", "extra")
        own = self.git(self.there, "commit-tree", "-p", "main", "-m", "Its own", "main^{tree}").strip()
        self.git(self.there, "update-ref", "refs/heads/main", own)
        self.publish("1.0.1")
        self.assertEqual(self.workflow()[0], 1)
        self.assertEqual(self.git(self.there, "rev-parse", "main").strip(), own)
        self.assertEqual(self.git(self.there, "tag").split(), ["v1.0.0"])           # all or nothing: no tag without its main


if __name__ == "__main__":
    unittest.main()
