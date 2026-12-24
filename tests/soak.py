"""A timed run of the Player on pretend strings: do the streams go on with no gap longer than one frame?

    python3 -m tests.soak [--minutes 10] [--intrude 30]

A program with a slot every minute takes the trees through looped looks, streamed looks, the same look on
all of them and a different look on each (Starry Night, the heaviest to build, included), so the run crosses
slot changes as well as steady play. It prints, per string, the frames received and the longest gap between
two frames, and exits 1 if any gap is over 1.5 frame periods: a frame went missing.

--intrude N logs a second client in every N seconds, as Home Assistant's own Twinkly integration would. The
run then shows the freezes that causes, which is why the Player has to be the strings' only client.
"""
import argparse, datetime, json, os, shutil, sys, tempfile, threading, time

from lamplighter import app
from lamplighter.engine import looks
from lamplighter.strings.pretend import PretendString

CYCLE = [
    {"all": {"look": "Starry Night"}},
    {"fir": "Classic 6 Blink", "spruce": "Leaf Drift Plum"},
    {"all": "Snowdrift"},
    {"fir": "Red Strings", "spruce": "Harvest Twist"},
    {"all": "Gold Glow"},
]


def program(minutes, start):
    slots = []
    for i in range(int(minutes) + 2):
        t = start + datetime.timedelta(minutes=i)
        if t.date() != start.date():
            break
        s = {"at": t.strftime("%H:%M")}
        s.update(CYCLE[i % len(CYCLE)])
        slots.append(s)
    return {"note": "soak", "slots": slots, "fallback": {"fir": "Harvest Glow", "spruce": "Harvest Glow"}}


def soak(minutes, intrude=0, out=print):
    root = tempfile.mkdtemp(prefix="lamplighter-soak-")
    os.makedirs(os.path.join(root, "programs"))
    now = datetime.datetime.now().replace(second=0, microsecond=0)
    with open(os.path.join(root, "programs", now.date().isoformat() + ".json"), "w") as fh:
        json.dump(program(minutes, now), fh)
    strings = dict((n, PretendString(s.leds, keep=10 ** 6)) for n, s in looks.STRINGS.items())
    player = app.Player(root, app.StringLink, hosts=dict((n, f.addr) for n, f in strings.items())).start()
    t_end = time.monotonic() + minutes * 60
    warm = time.monotonic() + 10           # the first look's first build is not a stream going
    stop = threading.Event()
    if intrude:
        def intruder():
            while not stop.wait(intrude):
                for f in strings.values():
                    f.intrude()
        threading.Thread(target=intruder, daemon=True).start()
    last = None
    while time.monotonic() < t_end:
        time.sleep(5)
        s = player.state()["summary"]
        if s != last:
            out("%s  %s" % (time.strftime("%H:%M:%S"), s))
            last = s
    stop.set()
    st = player.state()
    player.stop(saved=False)
    shutil.rmtree(root, ignore_errors=True)
    ok = True
    for n, f in strings.items():
        period = 1.0 / looks.STRINGS[n].fps
        gaps = f.gaps(since=warm)
        worst = max(gaps) if gaps else float("inf")
        missed = sum(1 for g in gaps if g > 1.5 * period)
        ok = ok and missed == 0 and len(gaps) > 0
        out("%-6s %6d frames in %.1f min at %d fps; longest gap %.0f ms (one frame is %.0f ms); "
            "%d gap(s) over one frame; renderer underruns %d; logins %d"
            % (n, len(gaps) + 1, (minutes * 60 - 10) / 60.0, looks.STRINGS[n].fps, worst * 1000, period * 1000,
               missed, st["trees"][n]["underruns"], f.logins))
        f.close()
    out("late ticks (clock stalls over 1 s): %d" % st["late_ticks"])
    out("PASS: no gap longer than one frame" if ok else "FAIL: a gap longer than one frame")
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--intrude", type=float, default=0)
    a = ap.parse_args()
    sys.exit(0 if soak(a.minutes, a.intrude) else 1)
