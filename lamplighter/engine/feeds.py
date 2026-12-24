"""Rendering and the wire: a look's frames for one string, made in a child process, and the UDP packets
that carry a frame to a string.

RENDERING NEVER RUNS ON THE CLOCK. Every look is rendered in its own child process (`lamplighter
render`), so a look that takes seconds to build cannot stall the clock. A looped look's frames are read
whole and indexed by frame number; a streamed look (one that never repeats, looks.stream_build) arrives
through a bounded queue. Each tree renders its own stream, so what is random in one (a shooting star)
does not happen on every tree at once. A Cue is trees switching to one look together, on the same tick,
once every feed is ready.
"""
import json, operator, os, queue, subprocess, sys, threading, time

from lamplighter.engine import library
from lamplighter.engine import looks
from lamplighter.engine.log import CHILD, log
from lamplighter.engine.program import find_look

UDP_PORT = looks.trees.UDP_PORT
FRAGMENT = 900
READY_FRAMES = 20      # a streamed look is ready once this many frames are queued
QUEUE_FRAMES = 60      # the most frames a streamed look keeps queued; past it the renderer waits
LIST_MAX_BYTES = 64 * 1024 * 1024   # the most a looped look may be; most are a few MB


def packets(frame, tok, version=3, profile="RGB"):
    """The UDP payloads for one frame (three bytes a bulb), as the string's realtime protocol has them (docs/strings.md).
    3: 0x03, the 8-byte token, 2 zero bytes, a fragment index, then up to FRAGMENT bytes of color (2 fragments for
    301-600 bulbs of three colors). 2: 0x02, the token, a zero byte, the whole frame. 1: 0x01, the token, the number
    of bulbs in one byte, the whole frame."""
    if profile != "RGB":
        leds, frame = len(frame) // 3, colored(frame, profile)
    else:
        leds = len(frame) // 3
    if version == 1:
        return [b"\x01" + tok + bytes([min(leds, 255)]) + frame]
    if version == 2:
        return [b"\x02" + tok + b"\x00" + frame]
    return [b"\x03" + tok + b"\x00\x00" + bytes([i]) + frame[off:off + FRAGMENT]
            for i, off in enumerate(range(0, len(frame), FRAGMENT))]


def colored(frame, profile):
    """A frame of red, green and blue as a string of another kind takes it.
    "RGBW": white first, then the three, the white they share taken out of them and given to the white light.
    "AWW": three shades of white, all as bright as the color is. "+n": n lights nobody knows, dark, before the three."""
    if profile == "RGB":
        return frame
    r, g, b = frame[0::3], frame[1::3], frame[2::3]
    if profile == "AWW":
        lit = bytes((3 * x + 6 * y + z) // 10 for x, y, z in zip(r, g, b))
        return bytes(v for v in lit for _ in range(3))
    if profile == "RGBW":
        w = bytes(map(min, r, g, b))
        parts = (w, bytes(map(operator.sub, r, w)), bytes(map(operator.sub, g, w)), bytes(map(operator.sub, b, w)))
    else:
        parts = (bytes(len(r)),) * int(profile[1:]) + (r, g, b)
    out = bytearray(len(parts) * len(r))
    for i, part in enumerate(parts):
        out[i::len(parts)] = part
    return bytes(out)


def render(string, name, out=None, drafts_path=None, settings_path=None):
    """Write a look's frames for `string` to `out` (stdout): a looped look once, whole, after a
    header line {"kind": "loop", "frames": n}; a streamed look as {"kind": "stream"} then every
    save_step-th frame for as long as the reader takes them."""
    out = out or sys.stdout.buffer
    # stream_build: a look with an endless form (the night sky style) streams it, never its loop
    if settings_path:
        library.load(settings_path)            # the trees too
        drafts = library.drafts_of()[0]
    else:
        drafts = looks.load_drafts(drafts_path)[0] if drafts_path else ()
    tree = looks.get_string(string)
    fr = looks.stream_build(find_look(name, drafts), tree)
    step = looks.save_step(tree)
    try:
        if not looks.is_stream(fr):
            out.write((json.dumps({"kind": "loop", "frames": len(fr)}) + "\n").encode())
            for f in fr:
                out.write(f)
            out.flush()
            return
        out.write(b'{"kind": "stream"}\n')
        out.flush()
        for i, f in enumerate(fr):
            if i % step == 0:
                out.write(f)
                out.flush()
    except BrokenPipeError:
        pass


class Feed(object):
    """One look rendering for one string in a child process. ready() once it can be played
    without a gap; frame(f) is the frame for this string's frame number f (f counts at FPS)."""

    def __init__(self, string, look, python=None, drafts_path=None, settings_path=None):
        self.string, self.look = string, look
        self.size = 3 * looks.STRINGS[string].leds
        self.step = looks.save_step(looks.STRINGS[string])
        self.kind = None
        self.frames = None
        self.q = queue.Queue(maxsize=QUEUE_FRAMES)
        self.ended = False
        self.failed, self.closed = None, False
        self.last = None
        self.underruns = 0
        self.started = time.monotonic()
        argv = [python or sys.executable, "-m", "lamplighter", "render", string, look]
        if settings_path:
            argv += ["--settings", settings_path]
        elif drafts_path:
            argv += ["--drafts", drafts_path]
        self.proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                     env=dict(os.environ, **{CHILD: "1"}))
        threading.Thread(target=self._read, name="feed-%s-%s" % (string, look), daemon=True).start()

    def _read(self):
        """The thread that reads the renderer. It alone touches the pipe, and closes it: closed by another thread while this
        one reads, it can end the whole program (Python 3.9). It waits for the renderer's end too: close() may be the clock's."""
        src = self.proc.stdout
        try:
            head = json.loads(src.readline().decode() or "null")
            if not isinstance(head, dict) or head.get("kind") not in ("loop", "stream"):
                raise ValueError("the renderer said nothing")
            if head["kind"] == "loop":
                n = head["frames"]
                if not isinstance(n, int) or n < 1 or n * self.size > LIST_MAX_BYTES:
                    raise ValueError("a looped look of %r frames" % (n,))
                blob = src.read(n * self.size)
                if len(blob) != n * self.size:
                    raise ValueError("the renderer stopped after %d of %d frames" % (len(blob) // self.size, n))
                self.frames = [blob[i * self.size:(i + 1) * self.size] for i in range(n)]
                self.kind = "loop"
                return
            self.kind = "stream"
            while True:
                b = src.read(self.size)
                if len(b) < self.size:
                    break
                while not self.closed:
                    try:
                        self.q.put(b, timeout=0.5)
                        break
                    except queue.Full:
                        pass
                if self.closed:
                    break
            self.ended = True
            if self.proc.wait() != 0 and self.last is None and self.q.empty():
                self.failed = "the renderer exited %s" % self.proc.returncode
        except Exception as e:  # noqa: BLE001 - a broken renderer is reported, never raised into the clock
            self.failed = "%s: %s" % (type(e).__name__, e)
        finally:
            src.close()
            if self.failed:
                self.ended = True
            if self.failed and not self.closed:         # one that was let go has not failed
                log("render %s on %s failed: %s" % (self.look, self.string, self.failed))
            self.proc.wait()

    def ready(self):
        if self.failed:
            return False
        if self.kind == "loop":
            return True
        return self.kind == "stream" and (self.q.qsize() >= min(READY_FRAMES, QUEUE_FRAMES) or
                                          (self.ended and not self.q.empty()))

    def frame(self, f):
        if self.kind == "loop":
            return self.frames[f % len(self.frames)]
        try:
            self.last = self.q.get_nowait()
        except queue.Empty:
            if not self.ended:
                self.underruns += 1      # renderer behind: hold the last frame (a finite stream that ends holds too)
        return self.last

    def close(self):
        """Let it go. The renderer ends, which brings the reading thread to the end of the pipe."""
        self.closed = True
        try:
            self.proc.kill()
        except OSError:
            pass


class Cue(object):
    """Trees switching to one look together: they switch on the same tick once every feed is ready."""

    def __init__(self, look, feeds):
        self.look = look
        self.feeds = feeds        # {tree name: Feed}
        self.plans = {}           # {tree name: transitions.Cfg}: the trees that change by a transition
        self.bases = {}           # {tree name: Feed}: the look between, for a type 3 with one
        self.group = None         # cues made together start their transitions together
        self.made = time.monotonic()

    def ready(self):
        return (all(f.ready() for f in self.feeds.values())
                and all(f.ready() or f.failed for f in self.bases.values()))

    def drop(self, name):
        """Close one tree's part of the cue."""
        for d in (self.feeds, self.bases):
            if name in d:
                d.pop(name).close()
        self.plans.pop(name, None)

    def close(self):
        for name in list(self.feeds):
            self.drop(name)

    def failed(self):
        return any(f.failed for f in self.feeds.values())
