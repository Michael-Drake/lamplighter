"""Make the live page: the Light Book as a folder of plain files, for GitHub's page hosting or any other file server.

    python3 tools/page.py [FOLDER]            make it (default: build/page), and check it
    python3 tools/page.py --check FOLDER      only check one that is made
    python3 tools/page.py --serve [PORT]      make it, and serve it here at http://localhost:8792/lamplighter/

Everything on it comes from the starter set as it is now: every look with its frames, drawn in the browser by the program's
own code, and one sample day of the demo's three trees. The page works at any address and asks nobody else for anything.
A look that never ends is shown for STREAM_S seconds, faded into its beginning.
"""
import argparse, concurrent.futures, datetime, functools, gzip, hashlib, http.server, json, os, re, shutil, sys, tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from lamplighter import app, demo  # noqa: E402
from lamplighter.engine import edits, library, looks, settings  # noqa: E402
from lamplighter.pages import book, icons, viewer  # noqa: E402

PAGE = os.path.join(HERE, "tools", "page")
PAGES = os.path.join(HERE, "lamplighter", "pages")
PROGRAM = ("common.js", "lights.js", "book-parts.js", "common.css", "book.css")        # the program's own files the page uses
DAY = datetime.date(2026, 12, 12)
DAY_TITLE = "A Saturday in December"
STAGE = 21 * 60                # the three large trees show the looks of this minute
STREAM_S, FADE_S = 60, 1
KEEP = ("fps", "stage", "pictures", "trees", "intro", "day", "styles", "combine", "saved")
OURS = ("https://duckin-alabcoat.github.io/lamplighter/", "https://duckin-alabcoat.github.io/lamplighter/preview.png",
        "https://github.com/duckin-alabcoat/lamplighter")
ADDRESS = re.compile(r"https?://[^\"'\s)<]+", re.I)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write(path, body):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(body if isinstance(body, bytes) else body.encode())


def demo_settings(root):
    """The starter set with the demo's trees: its folder, and the library is read from it."""
    app.start_settings(root)
    folder = os.path.join(root, "settings")
    for i, t in enumerate(demo.TREES):
        edits.add_tree(folder, host="192.0.2.%d" % (11 + i), **t)
    library.load(folder)
    return folder


def the_book(folder):
    """book.json of the page: the program's own book, with one day and nothing that only a running Lamplighter has."""
    lib = viewer.Library(settings_dir=folder)
    b = book.doc(folder, key_of=viewer.short_key, examples=lib.examples(), day=DAY)
    day = b["day"]["days"][0]
    if day["problems"]:
        raise SystemExit("the sample day: " + "; ".join(day["problems"]))
    b["day"] = dict(day, title=DAY_TITLE, heading=b["day"]["heading"], sub=b["day"]["sub"])
    b["stage"] = [s["minute"] for s in day["slots"] if s["trees"] and s["minute"] <= STAGE][-1]
    b["fps"] = looks.FPS
    return b


def wanted(b):
    """{(tree, look): the frame it opens at}: every picture on the page."""
    home, out = b["trees"][0]["name"], {}
    for r in b["styles"]["rows"]:
        out[home, r["look"]] = r["start"]
    for g in b["saved"]["groups"]:
        for lk in g["looks"]:
            out[home, lk["name"]] = lk["start"]
    for s in b["day"]["slots"]:
        for e in s["trees"] or ():
            if e["look"]:
                out[e["tree"], e["look"]] = e["start"]
    return out


def faded(frames, n, fade):
    """The first `n` of `frames` as a loop: what would have followed them fades into the beginning."""
    out = frames[:n]
    for k in range(min(fade, len(frames) - n)):
        a = (k + 1) / float(fade + 1)
        out[k] = bytes(int(old + (new - old) * a + 0.5) for old, new in zip(frames[n + k], frames[k]))
    return out


def draw(lib, tree, look, start, seconds=STREAM_S):
    """A look's frames on a tree, as the pages get them; a stream for `seconds`."""
    size = looks.get_string(tree).leds * 3
    _, blob, stream = lib.frames(look, start, tree)
    if stream is None:
        return [blob[i:i + size] for i in range(0, len(blob), size)]
    if not blob:                                          # it is over before the frame it would open at
        return draw(lib, tree, look, 0, seconds)
    n, fade = seconds * looks.FPS, FADE_S * looks.FPS
    while not stream["ended"] and len(blob) < (n + fade) * size:
        _, more, stream = lib.frames(look, start + len(blob) // size, tree)
        blob += more
    got = [blob[i:i + size] for i in range(0, len(blob), size)]
    n = min(n, max(1, len(got) - fade))
    return faded(got, n, fade)


def packed(frames):
    """gzip of the first frame and of what changes from each to the next (XOR): live.js undoes it."""
    size, blob = len(frames[0]), b"".join(frames)
    change = (int.from_bytes(blob[size:], "big") ^ int.from_bytes(blob[:-size], "big")).to_bytes(len(blob) - size, "big")
    return gzip.compress(blob[:size] + change, 9, mtime=0)


def unpacked(body, size):
    data = bytearray(gzip.decompress(body))
    for i in range(size, len(data)):
        data[i] ^= data[i - size]
    return bytes(data)


_LIB = []


def _begin(folder):
    library.load(folder)
    _LIB[:] = [viewer.Library(settings_dir=folder)]


def _one(seconds, job):
    (tree, look), start = job
    return tree + "|" + look, packed(draw(_LIB[0], tree, look, start, seconds))


def make(out, seconds=STREAM_S):
    """The page in the folder `out`, which is made anew."""
    if os.path.isdir(out) and os.listdir(out) and not os.path.isfile(os.path.join(out, "data", "book.json")):
        raise SystemExit("%s holds something else: name another folder" % out)
    shutil.rmtree(out, ignore_errors=True)
    with tempfile.TemporaryDirectory() as root:
        folder = demo_settings(root)
        b = the_book(folder)
        b["pictures"] = {}
        with concurrent.futures.ProcessPoolExecutor(initializer=_begin, initargs=(folder,)) as pool:
            for key, body in pool.map(functools.partial(_one, seconds), sorted(wanted(b).items())):
                name = b["pictures"][key] = hashlib.sha256(body).hexdigest()[:16] + ".bin"
                write(os.path.join(out, "data", name), body)
        for t in b["trees"]:
            write(os.path.join(out, "data", "map-%s.json" % t["name"]),
                  json.dumps(viewer.layout_doc(None, t["name"])["coordinates"], separators=(",", ":")))
        library.load(settings.STARTER)
    write(os.path.join(out, "data", "book.json"), json.dumps(dict((k, b[k]) for k in KEEP), separators=(",", ":")))
    for name in PROGRAM:
        write(os.path.join(out, "static", name), read(os.path.join(PAGES, "static", name)))
    for name in ("live.js", "live.css"):
        write(os.path.join(out, "static", name), read(os.path.join(PAGE, name)))
    write(os.path.join(out, "index.html"), read(os.path.join(PAGE, "index.html")))
    shutil.copy(os.path.join(PAGE, "preview.png"), os.path.join(out, "preview.png"))
    shutil.copytree(os.path.join(PAGES, "fonts"), os.path.join(out, "fonts"))
    for name in ("icon-192.png", "apple-touch-icon.png"):
        write(os.path.join(out, name), icons.png(icons.SIZES[name]))
    write(os.path.join(out, ".nojekyll"), b"")            # GitHub serves the files as they are


def starter_looks():
    """The names of the looks the starter set comes with, but its drafts."""
    return [e["name"] for e in settings.read_file(settings.STARTER, settings.LOOKS_FILE)["looks"] if e.get("status") != "draft"]


def wrong(out):
    """What the page in `out` lacks or should not have, in words."""
    b, bad = json.loads(read(os.path.join(out, "data", "book.json"))), []
    shown = [lk["name"] for g in b["saved"]["groups"] for lk in g["looks"]]
    starter = starter_looks()
    bad += ["the starter set's look %s is not on the page" % n for n in starter if n not in shown]
    bad += ["%s is on the page and not in the starter set" % n for n in shown if n not in starter]
    if len(shown) != len(set(shown)):
        bad.append("a look is there twice")
    bulbs = dict((t["name"], t["bulbs"]) for t in b["trees"])
    for tree, look in sorted(wanted(b)):
        name = b["pictures"].get(tree + "|" + look)
        try:
            with open(os.path.join(out, "data", name or "-"), "rb") as fh:
                data = unpacked(fh.read(), bulbs[tree] * 3)
        except (OSError, ValueError, EOFError):
            bad.append("%s has no picture on %s" % (look, tree))
            continue
        if len(data) % (bulbs[tree] * 3) or max(data) < 40:
            bad.append("the picture of %s on %s is dark or broken" % (look, tree))
    for folder, _, names in os.walk(out):
        for n in names:
            if n.endswith((".html", ".css", ".js", ".json")):
                text = read(os.path.join(folder, n))
                bad += ["%s names another address: %s" % (n, a) for a in ADDRESS.findall(text) if a not in OURS]
                if n.endswith((".html", ".css")):
                    for a in re.findall(r"(?:\bsrc|\bhref)=\"([^\"#]+)\"|url\(([^)]+)\)", text):
                        a = a[0] or a[1]
                        if not a.startswith("https:") and not os.path.isfile(os.path.join(folder, a)):
                            bad.append("%s asks for %s, which is not there" % (n, a))
    return bad


def serve(out, port):
    """`out` under /lamplighter/, as GitHub serves it, on this computer only."""
    class Files(http.server.SimpleHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def translate_path(self, path):
            path = path.partition("?")[0]
            if not path.startswith("/lamplighter/"):
                return os.path.join(out, "nothing", "here")
            return super().translate_path(path[len("/lamplighter"):])
    class Server(http.server.ThreadingHTTPServer):
        request_queue_size, daemon_threads = 64, True
    srv = Server(("127.0.0.1", port), functools.partial(Files, directory=out))
    print("open http://localhost:%d/lamplighter/" % port, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 tools/page.py", description=__doc__.split("\n")[0])
    ap.add_argument("folder", nargs="?", default=os.path.join(HERE, "build", "page"))
    ap.add_argument("--check", action="store_true", help="only check the one that is there")
    ap.add_argument("--serve", type=int, nargs="?", const=8792, metavar="PORT", help="serve it on this computer when it is made")
    a = ap.parse_args(argv)
    out = os.path.abspath(a.folder)
    if not a.check:
        make(out)
    bad = wrong(out)
    for w in bad:
        print("page:", w)
    size = sum(os.path.getsize(os.path.join(f, n)) for f, _, names in os.walk(out) for n in names)
    print("page: %s, %d looks, %.1f MB in %s" % ("WRONG" if bad else "all there", len(starter_looks()), size / 1e6, out))
    if a.serve and not bad:
        serve(out, a.serve)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
