"""./check-all and the workflows: one list of steps, said in three places."""
import os, re, subprocess, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    with open(os.path.join(HERE, path), encoding="utf-8") as fh:
        return fh.read()


class Checks(unittest.TestCase):
    def test_github_runs_the_steps_of_check_all(self):
        steps = re.search(r"&& set -- (.*)", read("check-all")).group(1).split()
        flows = {n: re.findall(r"run: \./check-all (.*)", read(".github/workflows/" + n))
                 for n in ("checks.yml", "home-assistant.yml")}
        self.assertEqual(" ".join(flows["checks.yml"]).split(), [s for s in steps if s != "home-assistant"])
        self.assertEqual(flows["home-assistant.yml"], ["home-assistant"])
        for name in ("checks.yml", "home-assistant.yml"):
            self.assertIn("uses: ./.github/workflows/" + name, read(".github/workflows/release.yml"))
        listed = re.findall(r"(?m)^\| `([\w-]+)` \|", read("docs/developers.md"))
        self.assertEqual(listed, steps)

    def test_a_step_nobody_knows_fails(self):
        r = subprocess.run([os.path.join(HERE, "check-all"), "nonsense"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(r.returncode, 1)
