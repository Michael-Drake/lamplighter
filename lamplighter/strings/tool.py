"""Save looks on a string by hand, and look at what a string holds.

    python3 -m lamplighter.strings.tool <command>

    strings                          the strings: name, address, bulbs, frame rate, movie memory
    list                             every look: approved or not, built-in lights, style, note
    show "<Look>"                    one look: frames, seconds, bytes and digest (a streamed look: the
                                     digest of its first frames)
    info <string>                    the string's mode, saved movies and playlist
    upload <string> ["<Look>" ...]   save looks as movies at the string's own frame rate (every look
                                     when none is named)
    upload-plan <string> '<json>'    save looks in order, each at its own frame step:
                                     '[["Harvest Glow", 1], ["Ember", 2]]'. Step 2 is half the frames, so
                                     a slow look takes half the memory
    play <string> <movie id>         play a saved movie
    clear <string>                   turn the string off and delete every movie saved on it

<string> is a name from `strings` (such as fir) or an IP address. A known address is that string; an
unknown one is taken to be the --string one. --string <name> goes anywhere on the line and defaults to
LAMPLIGHTER_STRING, else the first tree in trees.json. It also says which string `show` builds for.
Naming a known address as a different string is refused. LAMPLIGHTER_LAYOUT makes `show` draw with another
file of bulb positions.

Streamed looks are made as they play, and most never end, so they cannot be saved as movies: naming one is
an error, and `upload` with no names skips them. The Player streams them instead.

Stop the Player before using info, upload, upload-plan, play or clear: a string keeps only its latest login.
"""
import hashlib, json, os, sys

from lamplighter.engine import looks


def digest(frames):
    return hashlib.sha256(b"".join(frames)).hexdigest()


def main(argv):
    argv = list(argv)
    string = None          # --string: which string an unknown address is, and one a known address must be
    if "--string" in argv:
        k = argv.index("--string")
        if k + 1 >= len(argv):
            print("--string needs a name: %s" % ", ".join(looks.STRINGS), file=sys.stderr)
            return 2
        string = argv[k + 1]
        del argv[k:k + 2]
    try:
        tree = looks.with_layout(looks.get_string(string or os.environ.get("LAMPLIGHTER_STRING") or looks.first_tree()),
                                 os.environ.get("LAMPLIGHTER_LAYOUT"))
    except KeyError as e:
        print(e.args[0], file=sys.stderr)
        return 2
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    cmd, args = argv[0], argv[1:]
    if cmd == "strings":
        for st in looks.STRINGS.values():
            print("%-6s %-15s %4d bulbs  %2d fps  %4d movie frames  save step %d  %s%s" % (
                st.name, st.host, st.leds, st.fps, st.movie_frames, looks.save_step(st), st.device,
                "  (default)" if st.name == looks.first_tree() else ""))
        return 0
    if cmd == "list":
        for lk in looks.LOOKS + looks.TEST_CARDS:
            mark = "approved" if lk.approved else ("test card" if lk in looks.TEST_CARDS else "not approved")
            print("%-20s %-12s clear:%-6s %-24s %s" % (lk.name, mark, lk.clear_lights, lk.style, lk.note))
        return 0
    if cmd == "show" and len(args) == 1:
        try:
            lk = looks.find(args[0])
        except KeyError as e:
            print(e.args[0], file=sys.stderr)
            return 2
        fr = lk.build(tree)
        doc = {"name": lk.name, "string": tree.name, "bulbs": tree.leds, "approved": lk.approved,
               "clear_lights": lk.clear_lights, "style": lk.style}
        if looks.is_stream(fr):
            first = looks.first_frames(fr, looks.STREAM_DIGEST_FRAMES)
            doc.update({"streamed": True, "frames": None, "digest_frames": len(first),
                        "sha256": digest(first)})
        else:
            doc.update({"streamed": False, "frames": len(fr), "seconds": len(fr) / looks.FPS,
                        "bytes": sum(map(len, fr)), "sha256": digest(fr)})
        print(json.dumps(doc, indent=2))
        return 0
    if cmd in ("info", "upload", "upload-plan", "play", "clear") and args:
        from lamplighter.strings import device
        try:
            tw = device.Twinkly(args[0], string=string, default=tree.name)
        except (KeyError, ValueError) as e:
            print("%s: %s" % (cmd, e.args[0] if e.args else e), file=sys.stderr)
            return 2
        if cmd == "info":
            for k, v in tw.info().items():
                print(k, json.dumps(v))
        elif cmd == "upload":
            try:
                print("movies", json.dumps(tw.upload(args[1:])))
            except (ValueError, KeyError) as e:   # checked before anything is sent
                print("upload: %s" % (e.args[0] if e.args else e), file=sys.stderr)
                return 2
        elif cmd == "upload-plan" and len(args) == 2:
            try:
                plan = json.loads(args[1])
            except ValueError as e:
                print("upload-plan: not JSON: %s" % e, file=sys.stderr)
                return 2
            if not isinstance(plan, list):
                print('upload-plan: expected a list like [["Ember", 2]]', file=sys.stderr)
                return 2
            try:
                print("movies", json.dumps(tw.upload_plan(plan)))
            except (ValueError, KeyError) as e:   # checked before anything is sent
                print("upload-plan: %s" % (e.args[0] if e.args else e), file=sys.stderr)
                return 2
        elif cmd == "play" and len(args) == 2:
            for r in tw.play(args[1]):
                print(r)
        elif cmd == "clear":
            print(tw.clear())
        else:
            print(__doc__.strip(), file=sys.stderr)
            return 2
        return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
