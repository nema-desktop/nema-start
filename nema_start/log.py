"""Tiny size-limited log in ~/.cache/nema/start.log. Logging never raises."""
import os
import time

MAX_BYTES = 200_000


def log_path():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "nema", "start.log")


def log(message):
    try:
        path = log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            if os.path.getsize(path) > MAX_BYTES:
                os.replace(path, path + ".old")
        except OSError:
            pass
        with open(path, "a") as handle:
            handle.write("%s %s\n" % (time.strftime("%F %T"), message))
    except Exception:
        pass
