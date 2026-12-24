"""A look that is let go while its renderer still sends frames."""
import os, subprocess, sys, unittest

LETTING_GO = '''
import io, os, sys, threading, time
from lamplighter.engine import feeds, looks

RENDERER = """import json, time
print(json.dumps({"kind": "loop", "frames": 400}))
print("." * 99, flush=True)
time.sleep(SECONDS)"""
here, going = threading.Event(), threading.Event()

class Raw(io.FileIO):
    def close(self):                # closing takes a moment, and the reader comes back meanwhile
        if not self.closed:
            going.set()
            time.sleep(0.3)
        super().close()

class Pipe(io.BufferedReader):
    def readline(self):
        line = super().readline()
        here.set()
        going.wait(1)
        time.sleep(0.05)
        return line

real = feeds.subprocess.Popen
def popen(argv, **kw):
    p = real([sys.executable, "-c", RENDERER.replace("SECONDS", "30")], **kw)
    p.stdout = Pipe(Raw(os.dup(p.stdout.fileno())))
    return p

feeds.subprocess.Popen = popen
feed = feeds.Feed(looks.first_tree(), "Ember")
here.wait(10)
feed.close()
end = time.monotonic() + 10
while not feed.proc.stdout.closed and time.monotonic() < end:
    time.sleep(0.01)
time.sleep(0.5)
print("closed" if feed.proc.stdout.closed else "open")
'''


class LettingGo(unittest.TestCase):
    def test_while_the_frames_are_read(self):
        """In a process of its own: a pipe closed under the thread that reads it ends some Pythons."""
        r = subprocess.run([sys.executable, "-B", "-W", "ignore", "-c", LETTING_GO], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), universal_newlines=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "closed"))
