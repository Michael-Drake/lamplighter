"""The frames behind the pages' pictures (pages/viewer.py) and the drafts format (engine/drafts.py).

Frames come for a kept look and for a draft, an unknown look is refused, any trees the settings name work, and
drawing never opens a connection to anything."""
import json, os, shutil, socket, subprocess, tempfile, threading, unittest, urllib.error, urllib.request
from unittest import mock

from lamplighter.engine import library, look_numbers, looks, settings
from lamplighter.pages import drawing, site, viewer

FIR, SPRUCE = looks.get_string('fir'), looks.get_string('spruce')

viewer.log = lambda line: None      # quiet "built ..." lines

DRAFT = {"name": "Blue Glow", "style": "glow", "clear_lights": "off", "note": "test",
         "settings": {"palette": [[0, 20, 255], [0, 60, 255]], "lo": 0.3, "hi": 0.6, "seconds": 2}}
STARTER = settings.seed_dir()
PAGES = os.path.dirname(viewer.__file__)


def settings_folder(parent):
    """A copy of the starter settings in `parent`, with no drafts."""
    folder = os.path.join(parent, 'settings')
    shutil.copytree(STARTER, folder, ignore=shutil.ignore_patterns('history'))
    write_drafts(folder, [])
    return folder


def write_drafts(path, entries):
    """`path` a drafts file ({"drafts": [...]}), or a settings folder, whose looks.json then gets `entries`
    as its draft entries."""
    if not os.path.isdir(path):
        with open(path, 'w') as fh:
            json.dump({"drafts": entries}, fh)
        return
    with open(os.path.join(STARTER, 'looks.json')) as fh:
        doc = json.load(fh)
    doc['looks'] = [e for e in doc['looks'] if e.get('status') != 'draft'] + [dict(e, status='draft') for e in entries]
    look_numbers.fill(doc)      # as the player numbers a new draft
    with open(os.path.join(path, 'looks.json'), 'w') as fh:
        json.dump(doc, fh)


class Here(object):
    """The drawing process's work done in this one, as a Drawing."""

    def __init__(self, folder):
        self.desk = drawing.Desk(folder)
        self.library = self.desk.library

    def ask(self, what, values):
        return self.desk.answer(what, json.loads(json.dumps(values)))


class Nobody(object):
    """As much of a Player as the pages' pictures need."""
    no_trees = False

    def __init__(self, folder):
        self.settings = folder


class Server(object):
    def __init__(self, folder):
        there = Here(folder)
        self.lib = there.library
        self.httpd = site.Server(('127.0.0.1', 0), site.make_handler(Nobody(folder), there))
        threading.Thread(target=self.httpd.serve_forever, args=(0.05,), daemon=True).start()
        self.addr = self.httpd.server_address
        self.base = 'http://127.0.0.1:%d' % self.addr[1]

    def get(self, path, headers=None):
        return urllib.request.urlopen(urllib.request.Request(self.base + path, headers=headers or {}), timeout=60)

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class ViewerCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.drafts = settings_folder(self.dir)
        write_drafts(self.drafts, [DRAFT])
        self.srv = Server(self.drafts)

    def tearDown(self):
        self.srv.close()
        shutil.rmtree(self.dir, ignore_errors=True)
        library.load(STARTER)


class Serves(ViewerCase):
    def test_icons_and_layout(self):
        icon = self.srv.get('/apple-touch-icon.png').read()
        self.assertEqual(icon[:8], b'\x89PNG\r\n\x1a\n')
        lay = json.loads(self.srv.get('/layout').read())
        self.assertEqual(len(lay['coordinates']), FIR.leds)

    def test_a_preview_is_the_look_it_would_be(self):
        entry = dict(DRAFT, name='')                        # not named yet
        lk, blob, stream = self.srv.lib.preview(entry, tree='spruce')
        saved = self.srv.lib.frames('Blue Glow', tree='spruce')
        self.assertEqual((blob, stream), (saved[1], None))
        self.assertNotIn(lk.name, [x.name for x in looks.LOOKS])
        with self.assertRaises(ValueError):
            self.srv.lib.preview(dict(DRAFT, style='wobble'))

    def test_look_list_groups_saved_and_drafts(self):
        path = os.path.join(self.drafts, 'looks.json')
        with open(path) as fh:
            doc = json.load(fh)
        doc['looks'].append({"name": "Card", "status": "test card", "style": "blue test", "settings": {},
                             "clear_lights": "off", "note": ""})
        look_numbers.fill(doc)
        with open(path, 'w') as fh:
            json.dump(doc, fh)
        d = json.loads(self.srv.get('/looks').read())
        self.assertEqual([e['name'] for e in d['saved']], [lk.name for lk in looks.approved()])
        names = [e['name'] for e in d['drafts']]
        for lk in looks.LOOKS:
            if not lk.approved:
                self.assertIn(lk.name, names)
        self.assertIn('Blue Glow', names)
        self.assertIn('Warm Pop', [e['name'] for e in d['saved']])
        self.assertEqual([lk.name for lk in looks.TEST_CARDS], ['Card'])
        self.assertNotIn('Card', names + [e['name'] for e in d['saved']])   # a test card, not a look
        self.assertTrue(all(e['clear_lights'] in looks.CLEAR_LIGHTS for e in d['saved'] + d['drafts']))
        self.assertEqual((d['fps'], d['bulbs'], d['idle_s']), (20, 400, 30 * 60))
        self.assertEqual(d['errors'], [])

    def test_frames_for_an_approved_look(self):
        r = self.srv.get('/frames?look=' + urllib.request.quote('Red Blue Swap'))
        blob = r.read()
        self.assertEqual(r.headers['Content-Type'], 'application/octet-stream')
        self.assertEqual(blob, b''.join(looks.find('Red Blue Swap').build(FIR)))
        self.assertEqual(r.headers['X-Look-Frames'], '400')
        self.assertEqual(r.headers['X-Look-FPS'], '20')
        self.assertEqual(r.headers['X-Look-Clear-Lights'], 'either')
        r = self.srv.get('/frames?look=' + urllib.request.quote('Red Sparks Dark'))
        self.assertEqual(r.headers['X-Look-Clear-Lights'], 'on')

    def test_frames_for_a_draft_and_an_edit_shows_without_restart(self):
        r = self.srv.get('/frames?look=Blue%20Glow')
        blob = r.read()
        self.assertEqual(len(blob), 40 * 1200)
        self.assertEqual(r.headers['X-Look-Clear-Lights'], 'off')
        self.assertEqual(blob, b''.join(looks.gold_glow(FIR, palette=[(0, 20, 255), (0, 60, 255)], lo=0.3, hi=0.6, seconds=2)))
        edited = dict(DRAFT, settings=dict(DRAFT['settings'], palette=[[255, 0, 0], [200, 0, 0]]))
        write_drafts(self.drafts, [edited])
        again = self.srv.get('/frames?look=Blue%20Glow').read()
        self.assertNotEqual(again, blob)
        self.assertEqual(len(again), 40 * 1200)

    def test_unknown_look_is_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.srv.get('/frames?look=No%20Such%20Look')
        self.assertEqual(cm.exception.code, 404)
        self.assertIn('No Such Look', json.loads(cm.exception.read())['error'])
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.srv.get('/frames')
        self.assertEqual(cm.exception.code, 400)

    def test_a_bad_draft_is_listed_as_an_error_and_not_served(self):
        write_drafts(self.drafts, [DRAFT, {"name": "Bad One", "style": "glow", "settings": {"palette": [[300, 0, 0]]}}])
        d = json.loads(self.srv.get('/looks').read())
        self.assertIn('Blue Glow', [e['name'] for e in d['drafts']])
        self.assertEqual(len(d['errors']), 1)
        self.assertIn('Bad One', d['errors'][0])
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.srv.get('/frames?look=Bad%20One')
        self.assertEqual(cm.exception.code, 404)


class NeverReachesTheTree(ViewerCase):
    """The only connections are the browser's to this listener. Every other way out raises."""
    def test_every_route_with_every_way_out_raising(self):
        real_connect = socket.socket.connect
        addr = self.srv.addr

        def connect(sock, target):
            if tuple(target[:2]) != tuple(addr[:2]):
                raise AssertionError('the viewer reached for %r' % (target,))
            return real_connect(sock, target)

        def boom(*a, **k):
            raise AssertionError('the viewer reached outside the browser')
        with mock.patch.object(socket.socket, 'connect', connect), \
             mock.patch.object(socket.socket, 'connect_ex', boom), \
             mock.patch.object(socket.socket, 'sendto', boom), \
             mock.patch.object(subprocess, 'Popen', boom):
            self.srv.get('/looks').read()
            self.srv.get('/layout').read()
            self.assertEqual(len(self.srv.get('/frames?look=Starry%20Night').read()),   # its endless form
                             viewer.STREAM_CHUNK * 1200)
            self.assertEqual(len(self.srv.get('/frames?look=Ember').read()), 400 * 1200)
            self.assertEqual(len(self.srv.get('/frames?look=Blue%20Glow').read()), 40 * 1200)
            self.assertEqual(len(self.srv.get('/frames?look=Leaf%20Drift%20Dark').read()),
                             viewer.STREAM_CHUNK * 1200)

    def test_never_imports_the_device_side(self):
        with open(os.path.join(PAGES, 'viewer.py')) as fh:
            src = fh.read()
        for name in ('lamplighter.strings', 'subprocess', 'urllib.request', 'http.client', 'import socket'):
            self.assertNotIn(name, src)


class Streams(ViewerCase):
    """Streamed looks (Drift, Strings) come in chunks, in order, never looped."""
    def test_a_streamed_look_comes_in_chunks_in_order(self):
        n = viewer.STREAM_CHUNK
        want = looks.first_frames(looks.find('Snowdrift').build(FIR), 2 * n)
        r = self.srv.get('/frames?look=Snowdrift')
        self.assertEqual((r.headers['X-Look-Stream'], r.headers['X-Look-Start'], r.headers['X-Look-Ended']),
                         ('1', '0', '0'))
        self.assertEqual(r.headers['X-Look-Clear-Lights'], 'off')
        self.assertEqual(r.read(), b''.join(want[:n]))
        r = self.srv.get('/frames?look=Snowdrift&start=%d' % n)
        self.assertEqual(r.headers['X-Look-Start'], str(n))
        self.assertEqual(r.read(), b''.join(want[n:]))
        # asking again from the start (a second viewer, a reload) starts the simulation over
        self.assertEqual(self.srv.get('/frames?look=Snowdrift&start=0').read(), b''.join(want[:n]))
        # ...and a jump ahead skips to it
        self.assertEqual(self.srv.get('/frames?look=Snowdrift&start=%d' % (n // 2)).read()[:1200], want[n // 2])

    def test_a_looped_look_has_no_stream_headers(self):
        r = self.srv.get('/frames?look=Classic%206%20Alt')
        self.assertNotIn('X-Look-Stream', r.headers)
        self.assertEqual(len(r.read()), 400 * 1200)

    def test_bad_starts_are_refused(self):
        for q in ('Snowdrift&start=abc', 'Snowdrift&start=-5', 'Snowdrift&start=%d' % (viewer.STREAM_MAX_FRAMES + 1)):
            with self.subTest(q=q), self.assertRaises(urllib.error.HTTPError) as cm:
                self.srv.get('/frames?look=' + q)
            self.assertEqual(cm.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.srv.get('/frames?look=Red%20Blue&start=20')
        self.assertEqual(cm.exception.code, 500)

    def test_a_stream_ends_at_the_preview_cap(self):
        with mock.patch.object(viewer, 'STREAM_MAX_FRAMES', 300):
            lk, blob, st = self.srv.lib.frames('Green Red', 200)
        self.assertEqual(len(blob), 100 * 1200)
        self.assertEqual(st, {'start': 200, 'ended': True})

    def test_open_streams_are_capped(self):
        lib = viewer.Library(settings_dir=STARTER)
        names = sorted(looks.STREAM_ONLY)
        self.assertGreater(len(names), 4)
        with mock.patch.object(viewer, 'STREAM_CHUNK', 2), mock.patch.object(viewer, 'STREAM_CURSORS', 4):
            for name in names:
                lib.frames(name)
            self.assertEqual(len(lib._streams), 4)


class Cache(unittest.TestCase):
    def test_cache_is_capped(self):
        lib = viewer.Library(settings_dir=STARTER, cache_bytes=500 * 1200)
        lib.frames('Red Blue Swap')          # 400 frames
        lib.frames('Classic 4')              # 2 frames
        lib.frames('Red Green Swap')         # 240 frames: Red Blue Swap goes
        self.assertLessEqual(sum(len(b) for b in lib._cache.values()), 500 * 1200)
        self.assertEqual([k[:2] for k in lib._cache], [('fir', 'Classic 4'), ('fir', 'Red Green Swap')])


class Trees(ViewerCase):
    """tree=<name> on /looks, /layout and /frames."""
    def test_looks_and_layout_per_tree(self):
        d = json.loads(self.srv.get('/looks?tree=spruce').read())
        self.assertEqual((d['tree'], d['bulbs']), ('spruce', 600))
        self.assertEqual([t['name'] for t in d['trees']], ['fir', 'spruce', 'cedar'])
        d = json.loads(self.srv.get('/looks?tree=cedar').read())
        self.assertEqual((d['tree'], d['bulbs']), ('cedar', 200))
        lay = json.loads(self.srv.get('/layout?tree=cedar').read())
        self.assertEqual((lay['tree'], len(lay['coordinates'])), ('cedar', 200))
        self.assertEqual(json.loads(self.srv.get('/looks').read())['bulbs'], 400)
        lay = json.loads(self.srv.get('/layout?tree=spruce').read())
        self.assertEqual((lay['tree'], len(lay['coordinates'])), ('spruce', 600))
        self.assertEqual(len(json.loads(self.srv.get('/layout').read())['coordinates']), 400)

    def test_frames_are_built_for_the_tree_asked_for(self):
        r = self.srv.get('/frames?look=Red%20Green%20Swap&tree=spruce')
        blob = r.read()
        want = b''.join(looks.find('Red Green Swap').build(SPRUCE))
        self.assertEqual(blob, want)
        self.assertEqual((r.headers['X-Look-Tree'], r.headers['X-Look-Bulbs'], r.headers['X-Look-Frames']),
                         ('spruce', '600', '240'))
        fir = self.srv.get('/frames?look=Red%20Green%20Swap').read()
        self.assertEqual(fir, b''.join(looks.find('Red Green Swap').build(FIR)))

    def test_two_trees_streaming_at_once_stay_apart(self):
        n = viewer.STREAM_CHUNK
        spruce = looks.first_frames(looks.find('Green Red').build(SPRUCE), 2 * n)
        fir = looks.first_frames(looks.find('Green Red').build(FIR), 2 * n)
        got = {}
        for start in (0, n):            # interleaved: each tree's generator advanced under its own string
            for tree in ('spruce', 'fir'):
                got[(tree, start)] = self.srv.get('/frames?look=Green%%20Red&tree=%s&start=%d' % (tree, start)).read()
        self.assertEqual(got[('spruce', 0)] + got[('spruce', n)], b''.join(spruce))
        self.assertEqual(got[('fir', 0)] + got[('fir', n)], b''.join(fir))

    def test_an_unknown_tree_is_a_400(self):
        for path in ('/looks?tree=maple', '/layout?tree=maple', '/frames?look=Ember&tree=maple'):
            with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError) as cm:
                self.srv.get(path)
            self.assertEqual(cm.exception.code, 400)


class AnyTrees(ViewerCase):
    """The settings name the trees: any names, any number of them."""
    def setUp(self):
        super().setUp()
        self.were = list(looks.STRINGS.items())

    def tearDown(self):
        looks.STRINGS.clear()
        looks.STRINGS.update(self.were)
        super().tearDown()

    def write_trees(self, names):
        path = os.path.join(self.drafts, 'trees.json')
        with open(os.path.join(STARTER, 'trees.json')) as fh:
            doc = json.load(fh)
        plain = dict((k, v) for k, v in doc['trees'][0].items() if k != 'theme')
        doc['trees'] = [dict(plain, name=n, host='192.0.2.%d' % (50 + i)) for i, n in enumerate(names)]
        with open(path, 'w') as fh:
            json.dump(doc, fh)

    def test_one_tree_with_a_name_of_its_own(self):
        self.write_trees(['balsam'])
        # the very first request already goes by the folder's trees, for every route
        self.assertEqual(json.loads(self.srv.get('/layout').read())['tree'], 'balsam')
        self.assertEqual(self.srv.get('/frames?look=Classic%204').headers['X-Look-Tree'], 'balsam')
        d = json.loads(self.srv.get('/looks').read())
        self.assertEqual((d['tree'], [t['name'] for t in d['trees']]), ('balsam', ['balsam']))
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.srv.get('/looks?tree=fir')
        self.assertEqual(cm.exception.code, 400)

    def test_five_trees_and_a_change_shows_without_restart(self):
        names = ['pine', 'balsam', 'larch', 'juniper', 'yew']
        self.write_trees(names)
        self.assertEqual([t['name'] for t in json.loads(self.srv.get('/looks').read())['trees']], names)
        self.write_trees(names[1:])
        self.assertEqual(json.loads(self.srv.get('/looks').read())['tree'], 'balsam')


class DraftsFormat(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'drafts.json')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def load(self, entries):
        write_drafts(self.path, entries)
        return looks.load_drafts(self.path)

    def test_missing_file_is_no_drafts(self):
        self.assertEqual(looks.load_drafts(os.path.join(self.dir, 'none.json')), ([], []))

    def test_bad_json_and_bad_shape(self):
        with open(self.path, 'w') as fh:
            fh.write('{nope')
        out, errs = looks.load_drafts(self.path)
        self.assertEqual(out, [])
        self.assertIn('not valid JSON', errs[0])
        with open(self.path, 'w') as fh:
            fh.write('[]')
        self.assertIn('expected', looks.load_drafts(self.path)[1][0])

    def test_entry_errors_say_what_is_wrong(self):
        cases = [
            ({"name": "A", "style": "wobble"}, 'style'),
            ({"name": "A", "style": "glow", "settings": {"color": [1, 2, 3]}}, 'not color'),
            ({"name": "A", "style": "repeat", "settings": {"colors": [[1, 2]]}}, 'three whole numbers'),
            ({"name": "A", "style": "repeat"}, 'needs colors'),
            ({"name": "A", "style": "glow", "settings": {"seconds": 1000}}, 'seconds'),
            ({"name": "A", "style": "twist", "settings": {"colors": [[1, 2, 3]]}}, 'exactly two'),
            ({"name": "Gold Glow", "style": "glow"}, 'already a look'),
            ({"name": "A name far too long", "style": "glow"}, '15 characters'),
            ({"name": "A", "style": "glow", "clear_lights": "maybe"}, 'clear_lights'),
        ]
        for d, words in cases:
            with self.subTest(draft=d):
                out, errs = self.load([d])
                self.assertEqual(out, [])
                self.assertIn(words, errs[0])

    def test_duplicate_draft_names_keep_the_first(self):
        out, errs = self.load([DRAFT, dict(DRAFT, note='second')])
        self.assertEqual([lk.note for lk in out], ['test'])
        self.assertIn('already a look', errs[0])

    def test_every_style_builds_from_a_draft(self):
        c, d = [255, 28, 0], [0, 0, 30]
        drafts = [
            {"name": "s repeat", "style": "repeat", "settings": {"colors": [c, d]}},
            {"name": "s blink", "style": "blink", "settings": {"colors": [c, d], "share": 0.2, "seconds": 2}},
            {"name": "s speckle", "style": "speckle", "settings": {"base": c, "dot": d, "share": 0.2}},
            {"name": "s swap", "style": "swap", "settings": {"colors": [c, d], "every": 2}},
            {"name": "s sparkle", "style": "sparkle", "settings": {"flash": c, "base": d, "fade": "soft",
                                                                  "per_bulb": [1, 2], "share": 0.5, "seconds": 2}},
            {"name": "s toggle", "style": "toggle", "settings": {"state_a": d, "state_b": c, "per_bulb": [2, 4],
                                                                "seconds": 2}},
            {"name": "s glow", "style": "glow", "settings": {"palette": [c, d], "accent": [c, 0.2, 0.5, 0.7],
                                                            "seconds": 2}},
            {"name": "s chase", "style": "chase", "settings": {"base": d, "head": c, "seconds": 2}},
            {"name": "s chasers", "style": "chasers", "settings": {"base": d, "head": c, "seconds": 4, "every": 2}},
            {"name": "s twist", "style": "twist", "settings": {"colors": [c, d], "stripes": 3, "seconds": 2}},
            {"name": "s swirl", "style": "swirl", "settings": {"colors": [d, c], "seconds": 2}},
            {"name": "s snowfall", "style": "snowfall", "settings": {"sky": d, "snow": c, "seconds": 2}},
            {"name": "s night sky", "style": "night sky", "settings": {"sky": [d, c], "stars": [c, c], "seconds": 4}},
            {"name": "s drift", "style": "drift", "settings": {"sky_top": d, "sky_bottom": d, "flake_cols": [c],
                                                              "every": 0.5, "fall": [3, 4], "sigma": 0.08,
                                                              "seconds": 4}},
            {"name": "s fill", "style": "fill", "settings": {"colors": [d, c], "seconds": 2, "rest": 0.5}},
            {"name": "s shuffle", "style": "shuffle", "settings": {"colors": [d, c, c], "every": 2}},
            {"name": "s chaser over", "style": "chaser over", "settings": {"over": "s glow", "head": c, "count": 2,
                                                                          "seconds": 4}},
        ]
        # the general styles; the named ones (the library's one-off builders) are built by every library entry
        self.assertEqual(sorted(d["style"] for d in drafts), sorted(set(looks.STYLES) - looks.NAMED_STYLES))
        out, errs = self.load(drafts)
        self.assertEqual(errs, [])
        for lk in out:
            with self.subTest(look=lk.name):
                fr = lk.build(FIR)
                fr = looks.first_frames(fr, 40) if looks.is_stream(fr) else fr   # shuffle: an endless stream
                self.assertGreaterEqual(len(fr), 2)
                self.assertTrue(all(len(f) == 1200 for f in fr))
                self.assertFalse(lk.approved)

    def test_a_drift_draft_is_bounded(self):
        # Drift's own default is 600 s; a draft defaults to the drafts cap instead (SECONDS_MAX), and a
        # zero or negative `every` (which would spawn flakes forever) or a zero `sigma` is refused.
        out, errs = self.load([{"name": "d", "style": "drift"}])
        self.assertEqual(errs, [])
        self.assertEqual(len(out[0].build(FIR)), looks.SECONDS_MAX * looks.FPS)
        for bad in ({"every": 0}, {"every": -1}, {"sigma": 0}, {"seconds": 600}):
            with self.subTest(settings=bad):
                out, errs = self.load([{"name": "d", "style": "drift", "settings": bad}])
                self.assertEqual(out, [])
                self.assertEqual(len(errs), 1)


if __name__ == '__main__':
    unittest.main()
