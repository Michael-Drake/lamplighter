"""Several settings files changed in one step: all of them, or none, whatever happens in between.

What is to be written is first written down whole in JOURNAL. If the power goes while the files are being replaced, the next
start finishes the step (finish(), called by settings.begin). If a file cannot be written, the ones before it go back.
"""
import os

from lamplighter.engine import layer, look_numbers, settings
from lamplighter.engine.log import log

JOURNAL = "being-changed.json"          # in settings/, there only while a step runs


def write(folder, docs, now=None):
    """Write {file: whole document} into `folder`: settings files, programs/*.json, or a file beside the folder ("../x").
    Each is checked first, against the others as they will be. ValueError says what is wrong, and nothing is written."""
    with settings._LOCK:
        settings._not_the_starter(folder)
        put = {}
        for name, doc in docs.items():
            if name not in settings.LAYERED:
                put[name] = doc
                continue
            settings.validate(name, doc)
            doc = settings.with_unknown(folder, name, doc)
            if name == settings.LOOKS_FILE:
                look_numbers.on_write(settings.read_file(folder, name), doc)
            if settings.is_layer(folder) and name not in layer.WHOLE:
                doc = layer.split(name, settings.starter(name), settings.changes(folder, name), doc)
            put[name] = doc
            if settings.is_layer(folder):
                put["%s/%s" % (settings.GOOD_DIR, name)] = doc
        was = dict((name, _raw(os.path.join(folder, name))) for name in put)
        journal = os.path.join(folder, JOURNAL)
        try:
            settings.write_whole(journal, {"files": put})
            _apply(folder, put, now)
        except Exception:
            for name, raw in was.items():
                _back(os.path.join(folder, name), raw)
            _forget(folder, put)
            _done(journal)
            raise
        _done(journal)


def _done(journal):
    if os.path.exists(journal):
        os.remove(journal)


def finish(folder):
    """At the start: finish a step that was cut off. True when there was one."""
    path = os.path.join(folder, JOURNAL)
    if not os.path.exists(path):
        return False
    with settings._LOCK:
        try:
            files = settings.read(path, 16 * 1024 * 1024)["files"]
            _apply(folder, files)
            log("settings: finished a change that was cut off (%s)" % ", ".join(n for n in files if "/" not in n))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log("settings: could not finish a change that was cut off: %s" % e)
            return False
        os.remove(path)
    return True


def _apply(folder, put, now=None):
    for name, doc in put.items():
        if not name.startswith(("../", settings.GOOD_DIR + "/")):
            settings.keep_history(folder, name, now)
        settings.write_whole(os.path.join(folder, name), doc)
    _forget(folder, put)


def _forget(folder, put):
    for name in put:
        settings._READ.pop((os.path.abspath(folder), name), None)


def _raw(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def _back(path, raw):
    """Put a file back as it was. One that is already so is not touched: the disk may be full."""
    try:
        if raw == _raw(path):
            return
        if raw is None:
            os.remove(path)
        else:
            with open(path + ".new", "wb") as fh:
                fh.write(raw)
            os.replace(path + ".new", path)
    except OSError as e:
        log("settings: could not put %s back: %s" % (path, e))
