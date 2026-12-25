"""Which strings the first page takes: the page's own code (static/setup-choose.js), run by Node where there is one."""
import json, os, re, shutil, subprocess, unittest

STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lamplighter", "pages", "static")
RUN = """
const [code, steps] = JSON.parse(require("fs").readFileSync(0, "utf8"));
import("data:text/javascript," + encodeURIComponent(code)).then(function (m) {
  const cards = [], out = [];
  let others = 0;
  steps.forEach(function (s) {
    if (s[0] === "found") {
      for (let i = 0; i < s[1]; i++) cards.push({ use: { checked: false } });
      others += s[2] || 0; m.tickTheOnly(cards, others);
    }
    if (s[0] === "ticks") { cards[s[1]].chosen = true; cards[s[1]].use.checked = s[2]; }
    out.push([m.taken(cards).map(function (c) { return cards.indexOf(c); }), m.toTick(cards, others)]);
  });
  console.log(JSON.stringify(out));
});
"""


@unittest.skipUnless(shutil.which("node"), "Node is not on this computer")
class Choosing(unittest.TestCase):
    def after(self, *steps):
        """[(the strings Start would take, what the page says)] after each step."""
        with open(os.path.join(STATIC, "setup-choose.js"), encoding="utf-8") as fh:
            code = fh.read()
        got = subprocess.run(["node", "-e", RUN], input=json.dumps([code, steps]), stdout=subprocess.PIPE, universal_newlines=True,
                             check=True, timeout=60)
        return json.loads(got.stdout)

    def test_the_only_string_is_ticked_so_start_is_the_one_step(self):
        self.assertEqual(self.after(["found", 1]), [[[0], ""]])

    def test_with_two_only_the_ones_a_person_ticks_are_taken(self):
        none, one, two = self.after(["found", 2], ["ticks", 1, True], ["ticks", 0, True])
        self.assertEqual(none[0], [])
        self.assertIn("none is ticked for you", none[1])
        self.assertEqual((one[0], one[1]), ([1], "Tick every string that is yours."))
        self.assertEqual(two, [[0, 1], ""])

    def test_a_second_one_found_later_takes_back_a_tick_that_nobody_made(self):
        self.assertEqual([s[0] for s in self.after(["found", 1], ["found", 1])], [[0], []])
        self.assertEqual([s[0] for s in self.after(["found", 1], ["ticks", 0, True], ["found", 1])], [[0], [0], [0]])
        self.assertEqual(self.after(["found", 1], ["ticks", 0, False], ["found", 0])[-1][0], [])      # nor is one put back

    def test_one_that_could_not_be_read_counts_as_found(self):
        self.assertEqual(self.after(["found", 1, 1])[0][0], [])


class ThePage(unittest.TestCase):
    def test_start_takes_what_setup_choose_says_and_nothing_else_ticks_a_string(self):
        with open(os.path.join(STATIC, "setup.js"), encoding="utf-8") as fh:
            code = fh.read()
        self.assertIn("const list = taken(cards);", code)
        self.assertIn('use = check("", false)', code)
        self.assertEqual(re.findall(r"[^\n]*checked = [^\n]*", code),
                         ["function choose(c) { c.chosen = c.use.checked = true; c.show(); }"])
        self.assertEqual(len(re.findall(r"[^n] choose\(c\);", code)), 2)      # an address typed by hand, and one asked for that failed


if __name__ == "__main__":
    unittest.main()
