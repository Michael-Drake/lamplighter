"""The frames behind every picture on the pages: any look on any tree, and the change from one look to another.

What it gives is a preview, not a reading: the same frames a string would get, computed here. It runs in the
program's drawing process (drawing.py), never beside the trees' clock, and talks to no string. Every request
re-reads the settings files that changed, so a look just saved shows at once.

What a page may ask for (the addresses are site.py's):

    looks           the look list: saved (kept looks) and drafts (every other look), and the trees
    layout          a tree's bulb map
    frames?look=    one look's frames as one binary blob: frame after frame, bulbs*3 bytes each, FPS a
                    second, for the page to loop; gzip when the browser takes it
    preview         the same for a look that is not saved, given as an entry of looks.json
    transitions     the transition settings (transitions.json) and what may be picked
    transition?from=<look>&to=<look>   the change from one look to the other as frames, drawn by the
                    player's own code (engine/transitions.py). Any setting (type, seconds, rings, TRY_RING,
                    TRY_TWO) may be tried in place of the file's; base_look= is none. Nothing is saved.

looks, layout, frames and transition take tree=<name>; without it they mean the first tree in
trees.json. An unknown look is a 404, an unknown tree a 400.

Streamed looks (Drift, Strings: looks.STREAM_ONLY) have no loop and most never end, so frames sends them
in chunks: frames?look=<name>&start=<frame> answers with up to STREAM_CHUNK frames from <frame> and the
headers X-Look-Stream: 1, X-Look-Start and X-Look-Ended (1 once a finite look has run out, or at
STREAM_MAX_FRAMES). The page asks for the next chunk before it needs it and plays them in order; an ended
look holds its last frame. The look's generator is kept where the last chunk stopped
(STREAM_CURSORS of them, least recently used out), so the next chunk costs only that chunk. A look with an
endless form, like Starry Night, is shown in that form, as the player streams it.

Built frames are cached up to CACHE_BYTES, least recently used out first. Builds run one at a time, and what is
built already is answered meanwhile.
"""
import collections, gzip, itertools, json, sys, threading, time, zlib

from lamplighter.engine import drafts, library, looks as lib, settings, transitions, trees
from lamplighter.pages import book

PREVIEW_IDLE_S = 30 * 60
CACHE_BYTES = 128 * 1024 * 1024     # the most built frames held in memory (the book plays every look)
GZIP_CACHE_BYTES = 32 * 1024 * 1024  # the most compressed answers held
STREAM_CHUNK = 10 * lib.FPS         # frames per /frames answer for a streamed look (10 s)
STREAM_CURSORS = 32                 # streamed looks held open at once (the book shows many)
SLOW_S = 2.0                        # s: a look that takes longer to build is named in the log
CHANGE_BEFORE, CHANGE_AFTER = 30, 40    # frames of the old look before a transition, and of the new one after
STREAM_MAX_FRAMES = PREVIEW_IDLE_S * lib.FPS   # a streamed preview never runs past the page's idle stop


def log(line):
    sys.stderr.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), line))
    sys.stderr.flush()


# ------------------------------------------------------------------ looks ----
def first_tree():
    """The tree a request means when it names none: the first in trees.json."""
    return next(iter(lib.STRINGS))


def entry(lk, source):
    return {'name': lk.name, 'style': lk.style, 'clear_lights': lk.clear_lights, 'note': lk.note,
            'source': source}


def build_key(lk):
    """What a look's frames depend on: its builder and settings. A look whose entry changes gets a
    new key, so its cached frames are never served stale."""
    b = lk.build
    kw = dict((k, build_key(v) if isinstance(v, lib.Look) else v)       # a layer: the look underneath too
              for k, v in (getattr(b, 'keywords', None) or {}).items())
    fn = getattr(b, 'func', b)
    return (getattr(fn, '__module__', ''), getattr(fn, '__name__', repr(fn)),
            repr(sorted(kw.items())) if kw else '', repr(getattr(b, 'args', ())))


class Library(object):
    """The looks and their frames, from the settings folder `settings_dir` (else settings.default_dir()).
    One Library serves every page open on it."""
    def __init__(self, settings_dir=None, cache_bytes=CACHE_BYTES):
        self.settings_dir, self.cache_bytes = settings_dir, cache_bytes
        self._cache = collections.OrderedDict()     # key -> bytes
        self._gz = collections.OrderedDict()        # key -> gzip of the bytes
        self._streams = collections.OrderedDict()   # (key, next frame) -> the look's generator, there
        self._lock = threading.Lock()               # the three caches: held for a moment
        self._build = threading.Lock()              # one build at a time
        self._fresh_lock = threading.Lock()
        self._trees = None

    def folder(self):
        return self.settings_dir or settings.default_dir()

    def fresh(self):
        """Re-read what changed in the settings folder: the looks and colors (library.refresh) and the
        trees (in place: looks.STRINGS is the same dict). Returns the folder."""
        folder = self.folder()
        with self._fresh_lock:
            library.refresh(folder)
            now = list(lib.STRINGS.values())
            if now != self._trees:
                self._trees = now
                with self._lock:
                    self._cache.clear()
                    self._gz.clear()
                    self._streams.clear()
        return folder

    def drafts(self):
        """(draft looks, errors): the folder's draft entries (looks.json, status draft)."""
        self.fresh()
        out, errors, _ = library.drafts_of()
        return out, errors

    def examples(self):
        """The book's style examples (book.json), built like drafts; {name: Look}."""
        return book.built_examples(self.folder())

    def listing(self, tree=None):
        self.fresh()
        st = lib.get_string(tree or first_tree())
        found, errors = self.drafts()
        return {'saved': [entry(lk, 'library') for lk in lib.LOOKS if lk.approved],
                'drafts': ([entry(lk, 'library') for lk in lib.LOOKS if not lk.approved]
                           + [entry(lk, 'draft') for lk in found]),
                'errors': errors + list(library.PROBLEMS), 'fps': lib.FPS, 'bulbs': st.leds, 'idle_s': PREVIEW_IDLE_S,
                'tree': st.name, 'trees': [{'name': t.name, 'label': trees.label(t), 'bulbs': t.leds} for t in lib.STRINGS.values()]}

    def book(self, no_trees=False):
        """The Light Book's contents (book.py), from the same settings."""
        folder = self.fresh()
        found, errors = self.drafts()
        d = book.doc(folder, key_of=short_key, drafts=found, draft_errors=errors,
                     examples=self.examples(), no_trees=no_trees)
        return d

    def find(self, name):
        """(Look, cache key) or (None, None). Library looks and test cards first, then drafts, then the
        book's style examples."""
        self.fresh()
        for lk in lib.LOOKS + lib.TEST_CARDS + self.drafts()[0] + list(self.examples().values()):
            if lk.name == name:
                return lk, (name,) + build_key(lk)
        return None, None

    def gzipped(self, key, blob):
        """The gzip of a cached blob, compressed once (kept up to GZIP_CACHE_BYTES)."""
        with self._lock:
            if key in self._gz:
                self._gz.move_to_end(key)
                return self._gz[key]
        gz = gzip.compress(blob, 1)
        with self._lock:
            self._gz[key] = gz
            while sum(len(b) for b in self._gz.values()) > GZIP_CACHE_BYTES:
                self._gz.popitem(last=False)
        return gz

    def frames(self, name, start=0, tree=None):
        """(Look, blob, stream) for `name` on `tree` (default the first), or (None, None, None) when
        there is no such look. stream is None for a looped look (blob = every frame). For a
        streamed look it is {'start': frame, 'ended': bool} and blob is up to STREAM_CHUNK frames
        from `start`. KeyError for an unknown tree."""
        st = lib.get_string(tree or first_tree())
        lk, key = self.find(name)
        if lk is None:
            return None, None, None
        return self._drawn(name, lk, (st.name,) + key, start, st)

    def preview(self, entry, start=0, tree=None):
        """frames() for a look that is not saved: `entry` is one of looks.json's. ValueError says what is wrong with it."""
        self.fresh()
        st = lib.get_string(tree or first_tree())
        if not isinstance(entry, dict):
            raise ValueError('a look is an object with name, style and settings')
        entry = dict((k, v) for k, v in entry.items() if k not in ('number', 'status'))
        entry['name'] = entry['name'] if isinstance(entry.get('name'), str) and entry['name'].strip() else 'Your look'
        lk = drafts.entry_look(dict(entry, status='kept'), library=True)
        return self._drawn(lk.name, lk, (st.name, 'preview') + build_key(lk), start, st)

    def _drawn(self, name, lk, key, start, st):
        got = self._have(lk, key)
        if got is not None:
            return got
        with self._build:                           # a streamed look's generator is only ever advanced under this too
            got = self._have(lk, key)               # it may have been built while this waited
            if got is not None:
                return got
            with self._lock:
                gen = self._streams.pop((key, start), None)
            if gen is not None:
                return self._chunk(name, lk, key, start, gen, start, st)
            t = time.monotonic()
            fr, at = lib.streams.stream_from(lk, st, start)     # Starry Night: its endless form, as the player streams it
            if lib.is_stream(fr):
                return self._chunk(name, lk, key, start, fr, at, st)
            if start:
                raise ValueError('%s is not a streamed look: it has no start' % name)
            bad = [i for i, f in enumerate(fr) if len(f) != st.leds * 3]
            if not fr or bad:
                raise ValueError('%s built %d frames, %d of the wrong size' % (name, len(fr), len(bad)))
            blob = b''.join(fr)
            if time.monotonic() - t > SLOW_S:
                log('built %s: %d frames in %.2fs' % (name, len(fr), time.monotonic() - t))
            if len(blob) <= self.cache_bytes:
                with self._lock:
                    self._cache[key] = blob
                    while sum(len(b) for b in self._cache.values()) > self.cache_bytes:
                        self._cache.popitem(last=False)
            return lk, blob, None

    def _have(self, lk, key):
        with self._lock:
            if key not in self._cache:
                return None
            self._cache.move_to_end(key)
            return lk, self._cache[key], None

    def transition_doc(self):
        """(transitions.json as a dict, why it is bad or None): the folder's, else the starter's."""
        for folder in (self.fresh(), settings.seed_dir()):
            try:
                doc = transitions.read_doc(folder)
                transitions.parse(doc, is_look=transitions._is_look)
                return doc, None
            except FileNotFoundError:
                continue
            except (OSError, ValueError) as e:
                return {}, str(e)
        return {}, None

    def transition_settings(self):
        doc, problem = self.transition_doc()
        return {'settings': doc, 'problem': problem, 'types': [[n, w] for n, w in transitions.TYPES.items()],
                'colors': list(drafts.NAMED_COLORS), 'palettes': list(drafts.NAMED_PALETTES)}

    def _first(self, name, st, n):
        """(Look, its first n frames on string `st`, a loop repeated)."""
        lk, _ = self.find(name)
        if lk is None:
            raise KeyError(name)
        fr = lib.stream_build(lk, st)
        if lib.is_stream(fr):
            fr = lib.first_frames(fr, n)
            return lk, fr + fr[-1:] * (n - len(fr))
        return lk, [fr[i % len(fr)] for i in range(n)]

    def transition(self, frm, to, tree=None, tried=None):
        """(frames blob, Cfg, [[frame, built-in lights]]) for the change from look `frm` to `to` on `tree`.
        `tried`: {setting: text} in place of the file's. KeyError names a look there is not; ValueError a
        bad setting."""
        st = lib.get_string(tree or first_tree())
        cfg = transitions.parse(tried_doc(self.transition_doc()[0], tried or {}), is_look=transitions._is_look)
        length = transitions.ticks(cfg)
        with self._build:                           # one build at a time
            old_lk, old = self._first(frm, st, CHANGE_BEFORE + length)
            new_lk, new = self._first(to, st, length + CHANGE_AFTER)
            base = self._first(cfg.base_look, st, length)[1] if cfg.type == 3 and cfg.base_look else None
        out = old[:CHANGE_BEFORE]
        for k in range(length):
            out.append(transitions.compose(cfg, st, k, old[CHANGE_BEFORE + k], new[k], base[k] if base else None))
        base_at, new_at = transitions.own_steps(cfg)
        own = [[0, old_lk.clear_lights]]
        if base_at is not None:
            own.append([CHANGE_BEFORE + base_at, cfg.base_own_lights])
        own.append([CHANGE_BEFORE + new_at, new_lk.clear_lights])
        return b''.join(out + new[length:]), cfg, own

    def _chunk(self, name, lk, key, start, gen, at, st):
        """Up to STREAM_CHUNK frames of a streamed look on string `st` from `start`; `gen` is its
        generator at frame `at`."""
        if isinstance(start, bool) or not isinstance(start, int) or not 0 <= start <= STREAM_MAX_FRAMES:
            raise ValueError('start: a frame number 0-%d' % STREAM_MAX_FRAMES)
        if at > start:                              # behind us: start the simulation again
            gen, at = lib.streams.stream_from(lk, st, start)
        skipped = sum(1 for _ in itertools.islice(gen, start - at))   # consumed, not kept
        want = min(STREAM_CHUNK, STREAM_MAX_FRAMES - start)
        fr = lib.first_frames(gen, want) if skipped == start - at else []
        bad = [i for i, f in enumerate(fr) if len(f) != st.leds * 3]
        if bad:
            raise ValueError('%s streamed %d frames of the wrong size' % (name, len(bad)))
        ended = len(fr) < want or start + len(fr) >= STREAM_MAX_FRAMES
        if not ended:
            with self._lock:
                self._streams[(key, start + len(fr))] = gen
                while len(self._streams) > STREAM_CURSORS:
                    self._streams.popitem(last=False)
        return lk, b''.join(fr), {'start': start, 'ended': ended}


TRY_RING = ('color', 'brightness', 'thickness')
TRY_TWO = ('between_color', 'base_look', 'base_own_lights', 'gap', 'ring_one', 'ring_two')


def tried_doc(doc, tried):
    """transitions.json `doc` with the settings `tried` ({name: text}, from a URL) in place of its own."""
    doc = dict(doc, on=True, ring=dict(doc.get('ring', {})), two_rings=dict(doc.get('two_rings', {})))
    for k, v in tried.items():
        if k in ('type', 'seconds', 'rings', 'brightness', 'thickness', 'gap'):
            try:
                v = float(v) if k == 'seconds' else int(v)
            except ValueError:
                raise ValueError('%s: a number' % k)
        if k == 'base_look':
            v = v or None
        if k in ('color', 'between_color') and v.startswith('['):     # a color of the person's own, or several
            try:
                v = json.loads(v)
            except ValueError:
                raise ValueError('%s: a color is three whole numbers 0-255, like [255, 28, 0]' % k)
        (doc['ring'] if k in TRY_RING else doc['two_rings'] if k in TRY_TWO else doc)[k] = v
    return doc


def short_key(lk):
    """A short form of build_key for the page (?v=), so a changed look is fetched again."""
    return '%08x' % (zlib.crc32(repr(build_key(lk)).encode()) & 0xffffffff)


def layout_doc(path=None, tree=None):
    """The bulb map for the page: [x, y, z] per bulb, wire order, y 0 at the bottom. `path`
    overrides the file; otherwise it is `tree`'s (default the first). KeyError for an unknown tree."""
    st = lib.get_string(tree or first_tree())
    path = path or st
    return {'tree': st.name, 'coordinates': [[round(p['x'], 4), round(p['y'], 4), round(p['z'], 4)]
                                             for p in lib.load_layout(path)]}
