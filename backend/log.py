"""One readable log of what the app did and what went wrong: .data/logs/app.log.
It never holds resume text, job descriptions, names, contact details or keys."""

import logging, re, traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

log = logging.getLogger("wizard")
path = None
SECRET = re.compile(
    r"AQ\.[\w-]{12,}|sb_(?:secret|publishable)_[\w-]{12,}|sk-[\w-]{12,}|AIza[\w-]{12,}|Bearer\s+\S+|[\w.+-]+@[\w-]+\.[\w.]+",
    re.I,
)


def setup(folder):
    """Called once, when the data folder is known. Problems also show in the terminal."""
    global path
    if log.handlers:
        return
    folder.mkdir(exist_ok=True, parents=True, mode=0o700)
    path = folder / "app.log"
    shape = logging.Formatter(
        "%(asctime)s  %(levelname)-7s  %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    file = RotatingFileHandler(
        path, maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    screen = logging.StreamHandler()
    screen.setLevel(logging.WARNING)
    for handler in (file, screen):
        handler.setFormatter(shape)
        log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


def safe(text, size=240):
    """Text from outside, with anything that looks like a key or an address removed."""
    return SECRET.sub("[hidden]", " ".join(str(text).split()))[:size]


def note(id, text, level=logging.INFO):
    """One line about a resume, or about the app itself when there is no id."""
    log.log(level, "%s  %s", f"resume {id[:8]}" if id else "app", text)


def warn(id, text):
    note(id, text, logging.WARNING)


def crash(id, text, error):
    """An unexpected error: what and where, but not the data it was working on."""
    steps = traceback.extract_tb(error.__traceback__)[-6:]
    where = " < ".join(
        f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(steps)
    )
    first = safe((str(error).splitlines() or [""])[0], 160)
    note(id, f"{text}. {type(error).__name__}: {first} [{where}]", logging.ERROR)


def tail(lines=200, id=""):
    """The latest lines, newest last. With an id, only those about that resume."""
    if not path or not path.exists():
        return []
    found = path.read_text("utf-8", "replace").splitlines()
    if id:
        found = [x for x in found if f"resume {id[:8]}" in x]
    return found[-lines:]
