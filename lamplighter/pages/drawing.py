"""The drawing process: a child of the program that builds everything a page shows and that takes a computer some work
(frames, transitions, the book), so that the clock that feeds the trees never waits for a page.

It is started when it is first needed, runs at low priority, ends when the program does, and is started again if it
dies. Requests go to it over a pipe, each with a number, and are answered in whatever order they are ready.

    Drawing(folder).ask("frames", {"look": "Ember"}) -> Answer(code, kind, extra headers, body)

Both ways a message is two lengths (4 bytes each, big-endian), a JSON head and a body.

    python3 -m lamplighter.pages.drawing FOLDER         the child
"""
import collections, gzip, json, os, signal, struct, subprocess, sys, threading, time

from lamplighter.engine.log import CHILD, log

Answer = collections.namedtuple("Answer", "code kind extra body")
WAIT = 90.0            # s: a request not answered by then is given up, and the process with it
IN_FLIGHT = 24         # the most requests at once; the next ones wait their turn
TURN = 30.0            # s: how long one waits for its turn
NICE = 10
GONE = "Lamplighter could not draw that just now. Try again in a moment."


def _write(pipe, head, body=b""):
    raw = json.dumps(head).encode()
    pipe.write(struct.pack(">II", len(raw), len(body)) + raw)
    pipe.write(body)
    pipe.flush()


def _read(pipe):
    """(head, body), or None at the end."""
    lead = pipe.read(8)
    if len(lead) < 8:
        return None
    n, m = struct.unpack(">II", lead)
    raw, body = pipe.read(n), pipe.read(m) if m else b""
    return (json.loads(raw), body) if len(raw) == n and len(body) == m else None


def refusal(code, why):
    return Answer(code, "application/json", [], json.dumps({"error": why}).encode())


# ---------------------------------------------------------------- the program's side ----

class _Child(object):
    def __init__(self, folder, python):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, (
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), os.environ.get("PYTHONPATH")))))
        env[CHILD] = "1"
        self.proc = subprocess.Popen([python or sys.executable, "-m", "lamplighter.pages.drawing", folder], env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.waiting, self.dead, self.lock, self.n = {}, False, threading.Lock(), 0
        self.sending = threading.Lock()
        threading.Thread(target=self._answers, name="drawing", daemon=True).start()

    def _answers(self):
        try:
            while True:
                got = _read(self.proc.stdout)
                if got is None:
                    break
                head, body = got
                with self.lock:
                    slot = self.waiting.pop(head["id"], None)
                if slot is not None:
                    slot["got"] = Answer(head["code"], head["kind"], head["extra"], body)
                    slot["done"].set()
        except (OSError, ValueError):
            pass
        with self.lock:
            self.dead, waiting, self.waiting = True, self.waiting, {}
        for slot in waiting.values():
            slot["done"].set()
        self.kill()
        for pipe in (self.proc.stdin, self.proc.stdout):
            try:
                pipe.close()
            except OSError:                      # something was still on its way there
                pass

    def ask(self, what, values, wait):
        """An Answer, or None when the process died first."""
        slot = {"done": threading.Event(), "got": None}
        with self.lock:
            if self.dead:
                return None
            self.n += 1
            n = self.n
            self.waiting[n] = slot
        try:
            with self.sending:
                _write(self.proc.stdin, dict(values, id=n, what=what))
        except (OSError, ValueError):
            return None
        if not slot["done"].wait(wait):
            log("pages: %s took over %d s to draw; the drawing process is started again" % (what, wait))
            self.kill()
            return refusal(503, GONE)
        return slot["got"]

    def kill(self):
        try:
            self.proc.kill()
        except OSError:
            pass
        self.proc.wait()


class Drawing(object):
    def __init__(self, folder, python=None):
        self.folder, self.python = folder, python
        self.child, self.lock, self.closed = None, threading.Lock(), False
        self.turns = threading.BoundedSemaphore(IN_FLIGHT)

    def _living(self):
        with self.lock:
            if self.closed:
                return None
            if self.child is None or self.child.dead or self.child.proc.poll() is not None:
                if self.child is not None:
                    log("pages: the drawing process stopped; starting it again")
                self.child = _Child(self.folder, self.python)
            return self.child

    def ask(self, what, values, wait=WAIT):
        if not self.turns.acquire(timeout=TURN):
            return refusal(503, "Lamplighter is busy drawing. Try again in a moment.")
        try:
            for _ in range(2):                   # once more if it died under this request
                child = self._living()
                got = child and child.ask(what, values, wait)
                if got is not None:
                    return got
            return refusal(503, GONE)
        finally:
            self.turns.release()

    def close(self):
        with self.lock:
            self.closed, child = True, self.child
        if child is not None:
            child.kill()


# ---------------------------------------------------------------- the child's side ----

class Desk(object):
    """Answers one request at a time per thread; the frames themselves are built one at a time (viewer.Library)."""

    def __init__(self, folder):
        from lamplighter.pages import viewer
        self.viewer, self.library, self.folder = viewer, viewer.Library(settings_dir=folder), folder
        self.booking, self.booked = threading.Lock(), (None, None)

    def answer(self, what, ask):
        from lamplighter.engine import looks
        if what in ("looks", "layout", "frames", "transition", "preview"):
            self.library.fresh()                 # the trees may have changed
            ask["tree"] = ask.get("tree") or self.viewer.first_tree()
            if ask["tree"] not in looks.STRINGS:
                return refusal(400, "There is no tree called %s; there are %s." % (ask["tree"], ", ".join(looks.STRINGS)))
        return getattr(self, "on_" + what)(ask)

    def _json(self, doc, ask, code=200, extra=()):
        return self._zipped(Answer(code, "application/json", list(extra), json.dumps(doc).encode()), ask)

    @staticmethod
    def _zipped(a, ask):
        if not ask.get("gzip") or len(a.body) < 1000:
            return a
        return a._replace(body=gzip.compress(a.body, 1), extra=a.extra + [["Content-Encoding", "gzip"], ["Vary", "Accept-Encoding"]])

    def on_looks(self, ask):
        return self._json(self.library.listing(ask["tree"]), ask)

    def on_layout(self, ask):
        return self._json(self.viewer.layout_doc(None, ask["tree"]), ask)

    def on_transitions(self, ask):
        return self._json(self.library.transition_settings(), ask)

    def on_book(self, ask):
        """The same book is made once, however many pages ask."""
        from lamplighter.engine import settings
        with self.booking:
            key = (settings.version(self.folder), settings.now(self.folder).date(), ask.get("no_trees"))
            if key != self.booked[0]:
                try:
                    self.booked = (key, self.library.book(no_trees=bool(ask.get("no_trees"))))
                except (OSError, ValueError) as e:
                    return refusal(500, "The book could not be made: %s" % e)
            doc = self.booked[1]
        return self._json(doc, ask)

    def on_styles(self, ask):
        try:
            from lamplighter.pages import styles
        except ImportError:
            return refusal(404, "There is no list of styles yet.")
        self.library.fresh()
        return self._json(styles.styles_doc(self.folder), ask)

    def on_icon(self, ask):
        from lamplighter.pages import icons
        return Answer(200, "image/png", [], icons.png(icons.SIZES[ask["name"]]))

    def on_frames(self, ask):
        v, name, start = self.viewer, ask.get("look"), str(ask.get("start") or "0")
        if not name:
            return refusal(400, "Pick a look to preview.")
        if not start.isdigit() or int(start) > v.STREAM_MAX_FRAMES:
            return refusal(400, "start: a frame number 0-%d" % v.STREAM_MAX_FRAMES)
        try:
            lk, blob, stream = self.library.frames(name, int(start), ask["tree"])
        except Exception as e:  # noqa: BLE001 - a draft whose settings the builder rejects
            v.log("frames %r failed: %s: %s" % (name, type(e).__name__, e))
            return refusal(500, "%s could not be drawn: %s" % (name, e))
        if lk is None:
            return refusal(404, "There is no look called %s." % name)
        return self._frames(lk, blob, stream, ask, (ask["tree"], name) + v.build_key(lk))

    def on_preview(self, ask):
        start = ask.get("start", 0)
        if isinstance(start, bool) or not isinstance(start, int) or not 0 <= start <= self.viewer.STREAM_MAX_FRAMES:
            return refusal(400, "start: a frame number 0-%d" % self.viewer.STREAM_MAX_FRAMES)
        try:
            lk, blob, stream = self.library.preview(ask.get("entry"), start, ask["tree"])
        except Exception as e:  # noqa: BLE001 - whatever a builder makes of settings a person is trying
            return refusal(400, "This look cannot be drawn: %s" % (e.args[0] if e.args else e))
        return self._frames(lk, blob, stream, ask, (ask["tree"], "preview", lk.name) + self.viewer.build_key(lk))

    def _frames(self, lk, blob, stream, ask, key):
        from lamplighter.engine import looks
        bulbs = looks.get_string(ask["tree"]).leds
        extra = [["X-Look-Frames", str(len(blob) // (bulbs * 3))], ["X-Look-FPS", str(looks.FPS)],
                 ["X-Look-Clear-Lights", lk.clear_lights], ["X-Look-Tree", ask["tree"]], ["X-Look-Bulbs", str(bulbs)]]
        if stream is not None:
            extra += [["X-Look-Stream", "1"], ["X-Look-Start", str(stream["start"])], ["X-Look-Ended", "1" if stream["ended"] else "0"]]
        a = Answer(200, "application/octet-stream", extra, blob)
        if stream is not None or not ask.get("gzip"):
            return self._zipped(a, ask)
        return a._replace(body=self.library.gzipped(key, blob), extra=extra + [["Content-Encoding", "gzip"], ["Vary", "Accept-Encoding"]])

    def on_transition(self, ask):
        from lamplighter.engine import looks, transitions
        v, frm, to = self.viewer, ask.get("from"), ask.get("to")
        if not frm or not to:
            return refusal(400, "Pick a look to change from and one to change to.")
        tried = dict((k, ask[k]) for k in ("type", "seconds", "rings") + v.TRY_RING + v.TRY_TWO if k in ask)
        try:
            blob, cfg, own = self.library.transition(frm, to, ask["tree"], tried)
        except KeyError as e:
            return refusal(404, "There is no look called %s." % e.args[0])
        except ValueError as e:
            return refusal(400, str(e))
        bulbs = looks.get_string(ask["tree"]).leds
        extra = [["X-Look-Frames", str(len(blob) // (bulbs * 3))], ["X-Look-FPS", str(looks.FPS)], ["X-Look-Tree", ask["tree"]],
                 ["X-Look-Bulbs", str(bulbs)], ["X-Transition-Own", json.dumps(own)], ["X-Transition-Type", transitions.TYPES[cfg.type]]]
        return self._zipped(Answer(200, "application/octet-stream", extra, blob), ask)


def main(argv):
    signal.signal(signal.SIGINT, signal.SIG_IGN)       # Ctrl-C is for the program: this ends with it
    if hasattr(os, "nice"):
        os.nice(NICE)
    asks, answers = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)                                    # the pipes are for the messages alone
    os.dup2(2, 1)
    desk, sending = Desk(argv[0]), threading.Lock()

    def one(ask):
        n, what = ask.pop("id"), ask.pop("what")
        try:
            a = desk.answer(what, ask)
        except Exception as e:  # noqa: BLE001 - said to whoever asked; the next request is another matter
            print("%s pages: %s failed: %s: %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), what, type(e).__name__, e), file=sys.stderr)
            a = refusal(500, "That could not be drawn: %s" % (e.args[0] if e.args else type(e).__name__))
        with sending:
            _write(answers, {"id": n, "code": a.code, "kind": a.kind, "extra": a.extra}, a.body)
    while True:
        got = _read(asks)
        if got is None:
            os._exit(0)                                  # the program is gone: so is whatever was being drawn
        threading.Thread(target=one, args=(got[0],), daemon=True).start()


if __name__ == "__main__":
    main(sys.argv[1:])
