"""The real `lamplighter serve` without any Home Assistant, for some minutes: its log must not repeat itself.

    python3 -m tests.quiet [--minutes 5]

Two pretend strings on this computer, a throwaway data folder. Exit 0: Home Assistant is not mentioned, no error came, and
no line but the news of what plays came again and again.
"""
import argparse, collections, json, os, re, shutil, signal, subprocess, sys, tempfile, time, urllib.request

from lamplighter import app
from lamplighter.engine import edits
from lamplighter.strings.pretend import PretendString
from tests.home import at_hour

PORT = 18790
USUAL = re.compile(r" state: |comes in by transition|brightness|cue ")       # one for each change of look, or each minute
BAD = re.compile(r"error|fail|traceback|exception|refus|could not|cannot|home ?assistant", re.I)


def main():
    ap = argparse.ArgumentParser(prog="python3 -m tests.quiet")
    ap.add_argument("--minutes", type=float, default=5)
    a = ap.parse_args()
    at_hour(19)
    root, strings = tempfile.mkdtemp(prefix="quiet-"), [PretendString(400), PretendString(600)]
    try:
        app.start_settings(root)
        for label, s in zip(("Fir", "Spruce"), strings):
            edits.add_tree(os.path.join(root, "settings"), label, host=s.host, leds=s.leds)
        env = dict((k, v) for k, v in os.environ.items() if k != "SUPERVISOR_TOKEN")
        serve = ["serve", "--root", root, "--port", str(PORT), "--listen", "127.0.0.1"]
        p = subprocess.Popen([sys.executable, "-B", "-m", "lamplighter"] + serve,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, env=env)
        time.sleep(a.minutes * 60)
        with urllib.request.urlopen("http://127.0.0.1:%d/now" % PORT, timeout=30) as r:
            now = json.loads(r.read())
        p.send_signal(signal.SIGTERM)
        lines = p.communicate(timeout=60)[0].splitlines()
    finally:
        for s in strings:
            s.close()
        shutil.rmtree(root, ignore_errors=True)
    same = collections.Counter(re.sub(r"\d+", "#", x) for x in lines if not USUAL.search(x))
    wrong = [x for x in lines if BAD.search(x)] + ["%d times: %s" % (n, x) for x, n in same.items() if n > 2]
    if [bool(t["on"] and t["look"] and t["connected"]) for t in now["trees"]] != [True, True]:
        wrong.append("a tree does not play")
    wrong += [] if now["home_assistant"]["state"] == "none" and not now["problems"] else [str(now["home_assistant"]) + str(now["problems"])]
    print("%d lines in %g minutes; %s" % (len(lines), a.minutes, "nothing wrong or repeated" if not wrong else "WRONG:"))
    print("\n".join(wrong))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
