"""Command line entry point: the fast path never loads GTK."""
import os
import sys
import time

from . import __version__, ipc
from .log import log

USAGE = """Usage: nema-start [option]

  (no option)    open Nema Start, or close it if it is already open
  --show         open it                --hide   close it
  --daemon       keep it in memory, hidden, so that it opens instantly
  --quit         stop a running instance
  --reset-state  forget favorites and recent apps
  --version      print the version
"""


def _run(cmd):
    result = ipc.send_command(cmd)
    if result == "ok":
        return 0
    if result == "hung":
        log("the running instance does not answer; replacing it")
        ipc.kill_hung_instance()
        time.sleep(0.1)
    if cmd in ("--hide", "--quit"):
        return 0                                  # nothing is running

    deadline = time.time() + 3.0
    while True:
        lock = ipc.acquire_lock()
        if lock is not None:
            break
        if ipc.send_command(cmd) == "ok":         # another instance was just starting
            return 0
        if time.time() > deadline:
            log("could not reach the instance that holds the lock")
            sys.stderr.write("nema-start: another instance is not responding\n")
            return 1
        time.sleep(0.05)

    try:
        from . import ui
    except (ImportError, ValueError) as exc:
        sys.stderr.write("nema-start needs python-gobject and gtk3: %s\n" % exc)
        return 1
    return ui.run(cmd, lock)


def main(argv):
    os.environ.setdefault("NO_AT_BRIDGE", "1")      # no accessibility bus: faster start
    if argv and argv[0] in ("-V", "--version"):
        print("Nema Start " + __version__)
        return 0
    if argv and argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    if argv == ["--reset-state"]:
        from .core import default_state_path
        try:
            os.unlink(default_state_path())
        except FileNotFoundError:
            pass
        except OSError as exc:
            sys.stderr.write("nema-start: %s\n" % exc)
            return 1
        print("Favorites and recent apps were reset. Restart Nema Start to apply.")
        return 0
    cmd = argv[0] if argv else "--toggle"
    if cmd not in ipc.COMMANDS or len(argv) > 1:
        sys.stderr.write(USAGE)
        return 2
    try:
        return _run(cmd)
    except Exception as exc:                          # never leave a traceback behind
        log("fatal: %r" % (exc,))
        sys.stderr.write("nema-start: %s\n" % exc)
        return 1
