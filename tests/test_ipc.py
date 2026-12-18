import os
import socket
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from nema_start import ipc  # noqa: E402


class IpcTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.old = os.environ.get("XDG_RUNTIME_DIR")
        os.environ["XDG_RUNTIME_DIR"] = self.dir.name

    def tearDown(self):
        if self.old is None:
            del os.environ["XDG_RUNTIME_DIR"]
        else:
            os.environ["XDG_RUNTIME_DIR"] = self.old
        self.dir.cleanup()

    def serve(self, reply=b"ok\n", delay=0.0):
        server = socket.socket(socket.AF_UNIX)
        server.bind(ipc.sock_path())
        server.listen(4)
        received = []

        def loop():
            while True:
                try:
                    conn, _ = server.accept()
                except OSError:
                    return
                received.append(conn.recv(64).decode().strip())
                time.sleep(delay)
                try:
                    if reply:
                        conn.sendall(reply)
                except OSError:
                    pass
                conn.close()
        threading.Thread(target=loop, daemon=True).start()
        return server, received

    def test_nobody_listening(self):
        self.assertEqual(ipc.send_command("--toggle"), "none")

    def test_stale_socket_file(self):
        server = socket.socket(socket.AF_UNIX)
        server.bind(ipc.sock_path())
        server.close()                       # file stays, nobody listens
        self.assertEqual(ipc.send_command("--toggle"), "none")

    def test_round_trip(self):
        server, received = self.serve()
        self.assertEqual(ipc.send_command("--show"), "ok")
        self.assertEqual(received, ["--show"])
        server.close()

    def test_hung_instance(self):
        server, _ = self.serve(delay=1.0)
        self.assertEqual(ipc.send_command("--show", timeout=0.2), "hung")
        server.close()

    def test_lock_is_exclusive(self):
        first = ipc.acquire_lock()
        self.assertIsNotNone(first)
        self.assertIsNone(ipc.acquire_lock())
        os.close(first)
        second = ipc.acquire_lock()
        self.assertIsNotNone(second)
        os.close(second)

    def test_lock_released_when_process_dies(self):
        pid = os.fork()
        if pid == 0:
            fd = ipc.acquire_lock()
            os._exit(0 if fd is not None else 1)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(status, 0)
        fd = ipc.acquire_lock()
        self.assertIsNotNone(fd)
        os.close(fd)

    def test_kill_refuses_foreign_process(self):
        with open(ipc.pid_path(), "w") as handle:
            handle.write(str(os.getpid()))   # this test process is not "nema-start"
        self.assertFalse(ipc.kill_hung_instance())

    def test_kill_with_garbage_pid_file(self):
        with open(ipc.pid_path(), "w") as handle:
            handle.write("not a number")
        self.assertFalse(ipc.kill_hung_instance())

    def test_private_fallback_directory(self):
        del os.environ["XDG_RUNTIME_DIR"]
        path = ipc.runtime_dir()
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o700)
        os.environ["XDG_RUNTIME_DIR"] = self.dir.name
        os.rmdir(path) if not os.listdir(path) else None


if __name__ == "__main__":
    unittest.main()
