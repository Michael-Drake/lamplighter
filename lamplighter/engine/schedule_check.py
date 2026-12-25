"""The schedule check: does each look suit its tree's color theme and the season? Measured, not judged by name.

    python3 -m lamplighter.engine.schedule_check [--settings DIR] measure TREE "<Look>" ...
                                                          each look's color makeup on TREE (JSON)
    python3 -m lamplighter.engine.schedule_check [--settings DIR] makeup TREE
                                                          every library look's makeup on TREE, as text

What suits a tree is settings; this code only measures and checks:
- COLOR FAMILIES (colors.json "families"): hue and saturation ranges, in order, the first that
  fits a bulb's color names its family. A look's MAKEUP on a tree is the share of its lit brightness
  (a bulb's brightest channel, bulbs under lit_min left out) in each family, over its rendered frames
  for that tree: a loop's frames sampled evenly, a stream's first minute.
- A TREE'S THEME (trees.json "theme"): families it forbids (anything over `trace` fails: "allows
  none") and families it allows up to a share ("at_most"). Not by the look's name: Red Sparkles is a
  green tree with red sparkles and measures 97% green.
- A THEME'S PREFER: what the tree mostly plays. A look outside it is an "other"; a day holds at most
  the theme's others_a_day of those slots. A look in its "always" list is never refused by the theme.
- SEASONS (seasons.json): named date spans, each end a month-day or the nth weekday of a month plus
  days. A look's entry may carry "season": a program day outside it fails; and "skips": a program day
  inside one of those fails. An untagged look plays in any season.
The built-in lights' modes are a pairing rule in rules.json (rules.py), checked with the program.

A makeup is cached per look, settings and tree in the player root's color-measure.json: the key
is a digest of the look's entry, colors.json and the tree's entry, so a retuned color or family
measures again and nothing else does. Measuring renders the look, so the player measures in a
child process (this file's `measure`), never on its clock. Nothing here talks to a string.
"""
import argparse, colorsys, datetime, hashlib, json, os, subprocess, sys, threading

from lamplighter.engine import example, settings
from lamplighter.engine.log import CHILD
from lamplighter.engine.trees import called
from lamplighter.engine.settings import MONTHS, _on, parse_families, parse_seasons, parse_theme

PACKAGE_PARENT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SEASONS_FILE = settings.SEASONS_FILE
CACHE_FILE = "color-measure.json"
CACHE_MAX = 2000            # the most makeups kept
SAMPLE_FRAMES = 240         # a loop's frames are sampled down to about this many
STREAM_FRAMES = 1200        # a stream is measured over its first minute (20 fps)
MEASURE_TIMEOUT = 120.0     # s: one child measuring one tree's missing looks
MEASURE_VERSION = 1         # part of the cache key: a change to how a makeup is measured measures again
MEASURE_CHUNK = 12          # looks one child measures, so a whole library never meets MEASURE_TIMEOUT


def pct(x):
    return "%d%%" % round(100 * x)


# ---------------------------------------------------------------- the settings ----

def span(season, day):
    """(first, last) of the span of `season` that holds `day`, else of the next one to start after it."""
    for y in (day.year - 1, day.year):
        a = _on(season["from"], y)
        b = _on(season["to"], y)
        if b < a:
            b = _on(season["to"], y + 1)
        if a <= day <= b:
            return a, b
    a = _on(season["from"], day.year)
    if a < day:
        a = _on(season["from"], day.year + 1)
    b = _on(season["to"], a.year)
    return a, (b if b >= a else _on(season["to"], a.year + 1))


def last_span(season, day):
    """(first, last) of the latest span of `season` to start on or before `day` (the one a day after
    it has just left), else the next one."""
    for y in (day.year, day.year - 1):
        a = _on(season["from"], y)
        if a <= day:
            b = _on(season["to"], y)
            return a, (b if b >= a else _on(season["to"], y + 1))
    return span(season, day)


def in_season(season, day):
    a, b = span(season, day)
    return a <= day <= b


def _short(d):
    return "%s %d" % (MONTHS[d.month], d.day)


# ---------------------------------------------------------------- measuring ----

def family_of(rgb, fams):
    """The color family of an (r, g, b), or None (below lit_min, or no family fits)."""
    r, g, b = rgb
    mx = max(rgb)
    if mx < fams["lit_min"]:
        return None
    s = 1.0 - min(rgb) / float(mx)
    h = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)[0] * 360.0
    for name, hue, (slo, shi) in fams["families"]:
        if slo <= s <= shi and (hue is None or any(lo <= h < hi for lo, hi in hue)):
            return name
    return None


def makeup(frames, fams):
    """{family: share of the lit brightness} over `frames` (bytes, wire RGB). {} when nothing is lit."""
    tot, memo = {}, {}
    for f in frames:
        for i in range(0, len(f), 3):
            px = f[i:i + 3]
            mx = max(px)
            if mx < fams["lit_min"]:
                continue
            k = bytes(px)
            if k not in memo:
                memo[k] = family_of(tuple(px), fams) or "other"
            tot[memo[k]] = tot.get(memo[k], 0) + mx
    s = float(sum(tot.values()))
    return dict((k, round(v / s, 4)) for k, v in tot.items()) if s else {}


def frames_for(lk, tree):
    """The frames a makeup is measured over on string `tree`: a loop sampled to about SAMPLE_FRAMES, a
    stream's first minute."""
    from lamplighter.engine import looks
    fr = lk.build(tree)
    if looks.is_stream(fr):
        fr = looks.first_frames(fr, STREAM_FRAMES)
        return fr[::max(1, len(fr) // SAMPLE_FRAMES)]
    return fr[::max(1, len(fr) // SAMPLE_FRAMES)]


def measure_here(folder, tree, names):
    """{look: makeup} for `names` on `tree`, rendered in this process from settings `folder`."""
    from lamplighter.engine import library, looks
    library.load(folder)
    fams = parse_families(settings.read_file(folder, settings.COLORS_FILE)["families"])
    drafts = library.drafts_of()[0]
    out, string = {}, looks.get_string(tree)
    for n in names:
        try:
            lk = looks.find(n)
        except KeyError:
            lk = next((d for d in drafts if d.name == n), None)
            if lk is None:
                continue
        out[n] = makeup(frames_for(lk, string), fams)
    return out


# ---------------------------------------------------------------- the checker ----

class Checker(object):
    """The theme and season check for a player root. Re-reads its settings when they change.

    check_slot(tree, look, day) -> [why]: what a slot (or a pick or hold) breaks, in plain words without
    the slot. A setting it cannot read is in `problem` and nothing is checked against it (the trees keep
    playing: these checks are advice to the program, never a safety catch)."""

    def __init__(self, root, folder=None, python=None):
        self.root = root
        self.folder = folder
        self.python = python or sys.executable
        self.cache_path = os.path.join(root, CACHE_FILE)
        self._key = None
        self.version = 0
        self.problem = None
        self.fams, self.themes, self.seasons, self.entries, self.colors_doc, self.tree_docs = None, {}, {}, {}, None, {}
        self.notes = []           # makeups that could not be measured (said once each)
        self._cache = None
        self._mlock = threading.Lock()

    def _folder(self):
        if self.folder:
            return self.folder
        d = os.path.join(self.root, "settings")
        return d if os.path.isdir(d) else None

    def get(self):
        """Re-read the settings when they changed. True when there is anything to check."""
        folder = self._folder()
        if folder is None:
            return False
        key = settings.key(folder, settings.COLORS_FILE, settings.TREES_FILE, settings.LOOKS_FILE, SEASONS_FILE,
                           settings.EXAMPLE_FILE)
        if key == self._key:
            return self.fams is not None or bool(self.seasons)
        self._key, self.version, problems = key, self.version + 1, []
        self.fams, self.themes, self.seasons, self.entries, self.tree_docs = None, {}, {}, {}, {}
        try:
            self.colors_doc = settings.read_file(folder, settings.COLORS_FILE)
            if isinstance(self.colors_doc, dict) and "families" in self.colors_doc:
                self.fams = parse_families(self.colors_doc["families"])
        except (OSError, ValueError) as e:
            problems.append("colors.json: %s" % e)
        try:
            docs = [t for t in settings.read_file(folder, settings.TREES_FILE).get("trees", [])
                    if isinstance(t, dict) and isinstance(t.get("name"), str)]
            example_of = example.tastes(folder, [t["name"] for t in docs])
            for t in docs:
                self.tree_docs[t["name"]] = dict((k, t.get(k)) for k in ("name", "leds", "layout"))
                if "theme" not in t and "theme" in example_of.get(t["name"], {}):
                    t = dict(t, theme=example_of[t["name"]]["theme"])
                if "theme" in t:
                    if self.fams is None:
                        problems.append("trees.json tree %s has a theme, but colors.json has no families: "
                                        "its theme is not checked" % t["name"])
                    else:
                        self.themes[t["name"]] = parse_theme(t["name"], t["theme"], self.fams["families"])
        except (OSError, ValueError, AttributeError) as e:
            problems.append("trees.json: %s" % e)
        try:
            self.seasons = parse_seasons(settings.read_file(folder, SEASONS_FILE))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            problems.append(str(e))
        try:
            for e in settings.read_file(folder, settings.LOOKS_FILE).get("looks", []):
                if isinstance(e, dict) and isinstance(e.get("name"), str):
                    self.entries[e["name"]] = e
        except (OSError, ValueError, AttributeError) as e:
            problems.append("looks.json: %s" % e)
        self.problem = "schedule check: " + "; ".join(problems) if problems else None
        return self.fams is not None or bool(self.seasons)

    # -- makeups, cached on disk --
    def _cache_key(self, tree, look):
        e = self.entries.get(look)
        over = e["settings"].get("over") if isinstance(e, dict) and isinstance(e.get("settings"), dict) else None
        doc = {"v": MEASURE_VERSION, "look": self.entries.get(look), "tree": self.tree_docs.get(tree),
               "colors": dict((k, v) for k, v in (self.colors_doc or {}).items() if k != "note")}
        if over is not None:          # a layer's makeup is also the look's underneath
            doc["over"] = self.entries.get(over) if isinstance(over, str) else None
        return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()[:24]

    def _read_cache(self):
        if self._cache is None:
            try:
                with open(self.cache_path) as fh:
                    self._cache = json.load(fh)
                if not isinstance(self._cache, dict):
                    self._cache = {}
            except (OSError, ValueError):
                self._cache = {}
        return self._cache

    def _write_cache(self):
        c = self._cache
        if len(c) > CACHE_MAX:
            for k in sorted(c, key=lambda k: c[k].get("at", ""))[:len(c) - CACHE_MAX]:
                del c[k]
        tmp = self.cache_path + ".tmp"
        try:
            with open(tmp, "w") as fh:
                json.dump(c, fh, indent=0, sort_keys=True)
            os.replace(tmp, self.cache_path)
        except OSError:
            pass                  # a root we cannot write: measured again next time, nothing else lost

    def makeups(self, tree, names):
        """{look: makeup} for `names` on `tree`: from the cache, the rest measured in one child process."""
        self.get()
        out, missing = {}, []
        with self._mlock:
            cache = self._read_cache()
            for n in names:
                if n not in self.entries:
                    continue
                hit = cache.get(self._cache_key(tree, n))
                if hit is not None:
                    out[n] = hit["makeup"]
                else:
                    missing.append(n)
            if missing:
                got, why = {}, None
                for i in range(0, len(missing), MEASURE_CHUNK):
                    g, w = self._measure(tree, missing[i:i + MEASURE_CHUNK])
                    got.update(g)
                    why = why or w
                now = datetime.datetime.now().isoformat(timespec="seconds")
                for n in missing:
                    if n in got:
                        out[n] = got[n]
                        cache[self._cache_key(tree, n)] = {"look": n, "tree": tree, "makeup": got[n], "at": now}
                    else:
                        note = "%s on %s: not measured (%s); its theme is not checked" % (n, called(tree), why or "no frames")
                        if note not in self.notes:
                            self.notes.append(note)
                if got:
                    self._write_cache()
        return out

    def _measure(self, tree, names):
        cmd = [self.python, "-m", "lamplighter.engine.schedule_check", "--settings", self._folder(), "measure", tree] + list(names)
        try:
            path = os.pathsep.join(filter(None, (PACKAGE_PARENT, os.environ.get("PYTHONPATH"))))   # found from any folder
            env = dict(os.environ, LAMPLIGHTER_SETTINGS=self._folder(), PYTHONPATH=path, **{CHILD: "1"})
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=MEASURE_TIMEOUT, env=env)
            if p.returncode != 0:
                return {}, (p.stderr.decode(errors="replace").strip().splitlines() or ["exit %d" % p.returncode])[-1]
            return json.loads(p.stdout.decode()), None
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            return {}, str(e)

    # -- the check --
    def season_whys(self, look, day):
        """[why] for `look` on `day` from the seasons: outside its season, or inside one it skips."""
        if not self.get():
            return []
        out = []
        entry = self.entries.get(look) or {}
        sname = entry.get("season")
        if sname is not None and sname in self.seasons and not in_season(self.seasons[sname], day):
            a, b = last_span(self.seasons[sname], day)
            out.append("a %s look, and %s is not in %s (%s to %s)" % (sname, day.isoformat(), sname, _short(a), _short(b)))
        for x in entry.get("skips") or ():
            if x in self.seasons and in_season(self.seasons[x], day):
                a, b = span(self.seasons[x], day)
                out.append("%s sits out %s, and %s is in it (%s to %s)" % (look, x, day.isoformat(), _short(a), _short(b)))
        return out

    def theme_verdict(self, tree, look, mk=None):
        """("free" | "always" | "prefer" | "other" | "refused", [why]) for `look` on `tree` by its theme:
        free when the tree has no theme; always when the look is in its always list (never refused, and
        never drawn into the tree's day by the day maker: it is there for the ending); refused when it breaks forbid or
        at_most (the whys); other when the theme has a prefer and the look is outside it (the whys say
        how); else prefer."""
        theme = self.themes.get(tree) if self.get() else None
        if theme is None:
            return "free", []
        if look in theme.get("always", ()):
            return "always", []
        if mk is None:
            mk = self.makeups(tree, [look]).get(look)
        hard = _breaks(theme, mk or {}, called(tree))
        if hard:
            return "refused", hard
        if theme.get("prefer") is None:
            return "prefer", []
        soft = _breaks(theme["prefer"], mk or {}, called(tree), prefer=True)
        return ("other", soft) if soft else ("prefer", [])

    def check_slot(self, tree, look, day, mk=None):
        """[why, ...] for `look` on `tree` on `day`: its theme's refusals (measured) and its season. A look
        outside the theme's prefer is not refused here: check_program counts those in a day."""
        if look is None or not self.get():
            return []
        verdict, whys = self.theme_verdict(tree, look, mk)
        return self.season_whys(look, day) + (whys if verdict == "refused" else [])

    def check_program(self, prog, day):
        """Every theme and season failure of a parsed program (program.parse_program) on `day`:
        ["<Look> on <tree> at HH:MM: <why>", ...]. A tree whose theme has a prefer fails each slot past
        its others_a_day with a look outside prefer."""
        if not self.get():
            return []
        need = {}
        for m, trees in prog["slots"]:
            for t, st in trees.items():
                if st.look is not None and t in self.themes:
                    need.setdefault(t, set()).add(st.look)
        mks = dict((t, self.makeups(t, sorted(names))) for t, names in need.items())
        out, others = [], {}
        for m, trees in prog["slots"]:
            for t, st in sorted(trees.items()):
                if st.look is None:
                    continue
                at = "%s on %s at %02d:%02d: " % (st.look, called(t), m // 60, m % 60)
                for why in self.season_whys(st.look, day):
                    out.append(at + why)
                if t not in self.themes:
                    continue
                if prog.get("ending") == (m, st.look):
                    continue                # the evening's last look is the same on every tree, whatever a theme says
                verdict, whys = self.theme_verdict(t, st.look, mks.get(t, {}).get(st.look))
                if verdict == "other" and st.look in prog.get("staples", {}).get(t, ()):
                    verdict = "prefer"      # a tree's staple is a look it prefers (days.json)
                if verdict == "refused":
                    out += [at + w for w in whys]
                elif verdict == "other":
                    others.setdefault(t, []).append((at, whys))
        for t, slots in sorted(others.items()):
            most = self.themes[t].get("others_a_day")
            for at, whys in slots[most or 0:] if most is not None else ():
                out.append("%snot a look %s prefers (%s); %s takes at most %d other a day"
                           % (at, called(t), "; ".join(whys), called(t), most))
        return out


def _breaks(theme, mk, tree, prefer=False):
    """What a makeup breaks of a theme's (or its prefer's) forbid, at_most and mostly, in words."""
    shares = sorted(mk.items(), key=lambda x: (-x[1], x[0]))
    out = []
    none = ["%s %s" % (pct(v), f) for f, v in shares if f in theme["forbid"] and v > theme["trace"]]
    if none:
        out.append("%s; %s %s none" % (", ".join(none), tree, "prefers" if prefer else "allows"))
    for f, v in shares:
        if f in theme["at_most"] and v > theme["at_most"][f] + 1e-9:
            out.append("%s %s; %s %s at most %s" % (pct(v), f, tree, "prefers" if prefer else "allows",
                                                    pct(theme["at_most"][f])))
    if theme.get("mostly"):
        got = sum(mk.get(f, 0) for f in theme["mostly"])
        if got + 1e-9 < theme.get("mostly_share", 0.5):
            out.append("%s %s; %s prefers at least %s" % (pct(got), " and ".join(theme["mostly"]), tree,
                                                          pct(theme.get("mostly_share", 0.5))))
    return out


# ---------------------------------------------------------------- the command ----

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--settings", default=None)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("measure")
    p.add_argument("tree")
    p.add_argument("looks", nargs="+")
    p = sub.add_parser("makeup")
    p.add_argument("tree")
    p.add_argument("--root", default=settings.default_dir())
    a = ap.parse_args(argv)
    folder = a.settings or settings.default_dir()
    if a.cmd == "measure":
        if hasattr(os, "nice"):
            os.nice(5)              # the lights that play now come first
        sys.stdout.write(json.dumps(measure_here(folder, a.tree, a.looks), sort_keys=True))
        return 0
    if a.cmd == "makeup":
        from lamplighter.engine import library
        library.load(folder)
        names = sorted(lk.name for lk in library.LOOKS)
        ck = Checker(a.root, folder=folder)
        for n, mk in sorted(ck.makeups(a.tree, names).items()):
            print("%-22s %s" % (n, ", ".join("%s %s" % (pct(v), k) for k, v in sorted(mk.items(), key=lambda x: -x[1]))))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
