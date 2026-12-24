"""A clean install, as somebody who has never had Lamplighter: into an empty folder, and then the demo from it.

    python3 tools/clean_install.py

The files git knows are copied, installed with pip into a new virtual environment, and the installed `lamplighter` runs the
demo from another empty folder, with an empty home. Passes when three trees play, the pages answer with everything they load,
and nothing is left behind when it stops. pip needs the internet for its build tool.
"""
import json, os, re, shutil, signal, socket, subprocess, sys, tempfile, time, urllib.request, venv

from files import files, project

sys.path.insert(0, project([]))
import tests  # noqa: E402,F401 - starts nothing that may search


def main():
    here = project([])
    with tempfile.TemporaryDirectory(prefix="clean-install-") as top:
        copy, env, home, temp = (os.path.join(top, n) for n in ("copy", "env", "home", "temp"))
        for p in files(here):
            os.makedirs(os.path.dirname(os.path.join(copy, p)), exist_ok=True)
            shutil.copy(os.path.join(here, p), os.path.join(copy, p))
        os.mkdir(home)
        os.mkdir(temp)
        venv.create(env, with_pip=True)
        pip = [os.path.join(env, "bin", "python3"), "-m", "pip", "--quiet", "--disable-pip-version-check"]
        subprocess.run(pip + ["install", copy], check=True)
        shutil.rmtree(copy)                         # nothing but what was installed is there to be used
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        clean = {"PATH": os.environ.get("PATH", ""), "HOME": home, "TMPDIR": temp,
                 "LAMPLIGHTER_FIND": "off",
                 "PYTHONDONTWRITEBYTECODE": "1"}                    # Apple's Python keeps its bytecode in the home folder
        demo = subprocess.Popen([os.path.join(env, "bin", "lamplighter"), "demo", "--port", str(port)], cwd=home, env=clean,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            def get(path):
                with urllib.request.urlopen("http://127.0.0.1:%d/%s" % (port, path), timeout=30) as r:
                    return r.read().decode("utf-8", "replace")
            began, trees = time.monotonic(), []
            while not (len(trees) == 3 and all(t["connected"] and t["look"] for t in trees)):
                if demo.poll() is not None or time.monotonic() - began > 120:
                    raise SystemExit("clean install: the demo's trees do not play")
                time.sleep(0.5)
                try:
                    trees = json.loads(get("now"))["trees"]
                except OSError:
                    pass                            # it is not up yet
            took, loaded = time.monotonic() - began, 0
            for page in ("", "book", "look", "settings", "setup"):
                for part in set(re.findall(r'(?:src|href)="((?:static|icon|apple|manifest)[^"]*)"', get(page))):
                    get(part)                       # raises when it is not there
                    loaded += 1
        finally:
            demo.send_signal(signal.SIGINT)
            try:
                said = demo.communicate(timeout=30)[0].decode("utf-8", "replace")
            except subprocess.TimeoutExpired:
                demo.kill()
                raise SystemExit("clean install: the demo does not stop")
        left = os.listdir(home) + os.listdir(temp)
        if demo.returncode or left or "Traceback" in said:
            print(said[-2000:], file=sys.stderr)
            raise SystemExit("clean install: it ended with %s and left %s" % (demo.returncode, left))
    print("clean install: the demo plays three trees after %.0f s, 5 pages with %d parts answer, nothing is left behind" % (took, loaded))


if __name__ == "__main__":
    main()
