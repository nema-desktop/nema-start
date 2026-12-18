"""Talking to a running instance. Deliberately free of GTK: this is the fast path."""
import fcntl
import os
import signal
import socket
import stat

COMMANDS = ("--toggle", "--show", "--hide", "--daemon", "--quit")


def runtime_dir():
    """A private per-user directory for the socket, lock and pid files."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base and os.path.isdir(base) and os.access(base, os.W_OK):
        return base
    path = "/tmp/nema-start-%d" % os.getuid()
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        pass
    info = os.lstat(path)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise OSError("unsafe runtime directory: " + path)
    os.chmod(path, 0o700)
    return path


def _path(suffix):
    return os.path.join(runtime_dir(), "nema-start-%d.%s" % (os.getuid(), suffix))


def sock_path():
    return _path("sock")


def lock_path():
    return _path("lock")


def pid_path():
    return _path("pid")


def send_command(cmd, timeout=1.0):
    """Send a command to the running instance.

    Returns "ok", "none" (nobody is listening) or "hung" (it did not answer).
    """
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    conn.settimeout(timeout)
    try:
        conn.connect(sock_path())
        conn.sendall(cmd.encode() + b"\n")
        return "ok" if conn.recv(16).startswith(b"ok") else "hung"
    except socket.timeout:
        return "hung"
    except OSError:
        return "none"
    finally:
        conn.close()


def acquire_lock():
    """Become the one running instance. Returns the lock file descriptor, or None."""
    try:
        fd = os.open(lock_path(), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def write_pid():
    try:
        with open(pid_path(), "w") as handle:
            handle.write(str(os.getpid()))
    except OSError:
        pass


def remove_runtime_files():
    for path in (sock_path(), pid_path()):
        try:
            os.unlink(path)
        except OSError:
            pass


def kill_hung_instance():
    """Kill a Nema Start that holds the lock but no longer answers."""
    try:
        with open(pid_path()) as handle:
            pid = int(handle.read().strip())
        with open("/proc/%d/comm" % pid) as handle:
            if not handle.read().startswith("nema-start"):
                return False
        os.kill(pid, signal.SIGKILL)
        return True
    except (OSError, ValueError):
        return False
    finally:
        for path in (sock_path(), pid_path()):
            try:
                os.unlink(path)
            except OSError:
                pass
