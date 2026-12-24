"""A Twinkly string that is one of the trees: the calls of client.py, and looks saved on it as movies.

Which string: Twinkly(host) looks the host up in trees.json ("spruce" and its address both work). An address
that is not there is taken to be the `string` named, else `default`, else the first tree. Saved looks are
built for that string (its bulbs and their positions) and checked against its movie memory.
"""
import uuid

from lamplighter.engine import looks
from lamplighter.engine.feeds import colored
from lamplighter.strings import about
from lamplighter.strings.client import Client


class Twinkly(Client):
    def __init__(self, host, timeout=30, string=None, default=None):
        s = looks.string_for(host)
        if s is None and "." not in host and ":" not in host:
            looks.get_string(host)         # a bare word is a string's name: KeyError lists the names
        if string is not None and s is not None and s.name != string:
            raise ValueError("%s is the %s string, not %s" % (host, s.name, string))
        self.string = s or looks.get_string(string or default or looks.first_tree())
        super().__init__(self.string.host if host == self.string.name else host, timeout=timeout)

    def info(self):
        self.login()
        return {"mode": self.req("/led/mode"), "movies": self.req("/movies"), "playlist": self.req("/playlist")}

    def upload(self, look_names=None, log=print):
        """Save looks to the string as movies (every look that is not streamed when look_names is empty),
        each at the string's own save step: 1 for a 20 fps string, 2 for a 10 fps one. A name already on
        the string is skipped: to replace a saved look, clear the string first."""
        step = looks.save_step(self.string)
        if look_names:
            plan = [(n, step) for n in look_names]
        else:
            plan = [(lk.name, step) for lk in looks.LOOKS if lk.name not in looks.STREAM_ONLY]
        return self.upload_plan(plan, log=log)

    def upload_plan(self, plan, log=print):
        """Save looks in order, each at its own frame step: [(name, step), ...]. Step 1 is the look as
        built; step 2 keeps every other frame and plays at half the rate, so a slow look takes half the
        memory. The names, steps and streamed looks of the whole plan are checked before anything is sent.
        A name already on the string is skipped. Frames are built for this string, and its bulbs and
        movie memory (trees.json) are the limits."""
        todo = []
        for entry in plan:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise ValueError("a plan entry is [name, step]: %r" % (entry,))
            name, step = entry
            lk = looks.find(name)
            if isinstance(step, bool) or not isinstance(step, int) or step < 1 or looks.FPS % step:
                raise ValueError("%s: step must divide %d (1, 2, 4, 5, 10, 20): %r" % (name, looks.FPS, step))
            if lk.name in looks.STREAM_ONLY:
                raise ValueError("%s is a streamed look (a simulation with no loop): it cannot be saved as a movie. "
                                 "The player streams it (a pick or a program slot)" % lk.name)
            if len(lk.name) > 15:              # the string refuses a longer one
                raise ValueError("movie names max 15 characters: %r" % lk.name)
            todo.append((lk, step))
        profile = about.who(self).wire[1]
        kind = {"RGBW": "rgbw_raw", "AWW": "aww_raw"}.get(profile, "rgb_raw")
        self.login()
        existing = {m["name"] for m in self.movies()}
        for lk, step in todo:
            if lk.name in existing:
                log("skip (exists): %s" % lk.name)
                continue
            frames = lk.build(self.string)[::step]
            if len(frames) > self.string.movie_frames:
                raise ValueError("%s is %d frames; the %s string holds %d" % (lk.name, len(frames), self.string.name,
                                                                             self.string.movie_frames))
            if any(len(f) != 3 * self.string.leds for f in frames):
                raise ValueError("%s: a frame is not %d bulbs" % (lk.name, self.string.leds))
            blob = b"".join(colored(f, profile) for f in frames)
            fps = looks.FPS // step
            self.login()  # building takes a while: another client may have logged in meanwhile
            r1 = self.req("/movies/new", {
                "name": lk.name, "unique_id": str(uuid.uuid4()).upper(), "descriptor_type": kind,
                "leds_per_frame": self.string.leds, "frames_number": len(frames), "fps": fps})
            r2 = self.req("/movies/full", blob, raw=True)
            existing.add(lk.name)
            log("%s %d frames @ %d fps, %d bytes %s %s" % (lk.name, len(frames), fps, len(blob), r1, r2))
        return self.movies()

    def play(self, movie_id):
        self.login()
        return self.req("/movies/current", {"id": int(movie_id)}), self.set_mode("movie")

    def clear(self):
        """Turn the string off and delete every saved movie."""
        self.login()
        self.set_mode("off")
        return self.req("/movies", method="DELETE")
