import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from nema_start import power  # noqa: E402


class Plan(unittest.TestCase):
    def test_only_installed_commands_are_planned(self):
        have = {"systemctl", "loginctl"}
        plan = power.plan("reboot", {}, which=lambda c: c if c in have else None)
        self.assertEqual([c[0] for c in plan], ["systemctl", "loginctl"])

    def test_nothing_installed(self):
        self.assertEqual(power.plan("lock", {}, which=lambda c: None), [])
        self.assertIn("screen locker", power.missing_message("lock"))

    def test_logout_prefers_the_session_and_has_fallbacks(self):
        cmds = power.candidates("logout", {"XDG_SESSION_ID": "7"})
        self.assertEqual(cmds[0], ["nema-session", "-y", "logout"])
        self.assertIn(["loginctl", "terminate-session", "7"], cmds)
        self.assertEqual(cmds[-1][0], "pkill")
        self.assertNotIn("terminate-session", sum(power.candidates("logout", {}), []))

    def test_every_action_has_candidates(self):
        for action in ("lock", "suspend", "logout", "reboot", "poweroff"):
            self.assertTrue(power.candidates(action, {}))

    def test_confirmation(self):
        self.assertTrue(all(power.needs_confirm(a) for a in ("logout", "reboot", "poweroff")))
        self.assertFalse(power.needs_confirm("lock") or power.needs_confirm("suspend"))

    def test_nema_power_is_told_it_was_already_confirmed(self):
        for action in ("reboot", "poweroff", "logout"):
            for cmd in power.candidates(action, {}):
                if cmd[0] == "nema-power":
                    self.assertIn("--yes", cmd)


class Explain(unittest.TestCase):
    def test_polkit_hint(self):
        text = power.explain("reboot", ["Failed to reboot system via logind: Interactive authentication required."])
        self.assertIn("polkit-gnome", text)
        self.assertIn("Interactive authentication required", text)

    def test_other_errors(self):
        self.assertIn("missing", power.explain("lock", ["bash: i3lock: No such file or directory"]))
        self.assertIn("failed", power.explain("lock", ["boom"]))
        self.assertTrue(power.explain("lock", []))


try:
    import gi
    gi.require_version("GLib", "2.0")
    from gi.repository import GLib
    HAVE_GI = True
except Exception:  # pragma: no cover
    HAVE_GI = False


@unittest.skipUnless(HAVE_GI, "PyGObject not installed")
class Job(unittest.TestCase):
    """Runs PowerJob (the real class) against small shell scripts, without a display."""

    @classmethod
    def setUpClass(cls):
        from nema_start import ui  # imports GTK; no display is needed for that
        cls.ui = ui

    def script(self, body):
        handle, path = tempfile.mkstemp(suffix=".sh")
        os.write(handle, ("#!/bin/sh\n" + body + "\n").encode())
        os.close(handle)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        self.addCleanup(os.unlink, path)
        return path

    def run_job(self, commands, grace=400):
        events = {"failed": None, "started": 0, "finished": 0}

        class App:
            def job_started(self_):
                events["started"] += 1

            def job_finished(self_):
                events["finished"] += 1
                if events["finished"] >= events["started"]:
                    loop.quit()

        loop = GLib.MainLoop()
        job = self.ui.PowerJob(App(), "reboot", commands,
                               lambda action, msg: events.__setitem__("failed", msg))
        job.GRACE_MS = grace
        job.start()
        GLib.timeout_add(8000, loop.quit)
        loop.run()
        return events

    def test_first_success_stops_the_chain(self):
        marker = self.script("exit 0")
        events = self.run_job([[marker], ["/nonexistent/never"]])
        self.assertIsNone(events["failed"])

    def test_falls_back_to_the_next_command(self):
        bad = self.script("echo 'Interactive authentication required.' >&2; exit 1")
        good = self.script("exit 0")
        events = self.run_job([[bad], [good]])
        self.assertIsNone(events["failed"])

    def test_all_failing_reports_the_reason(self):
        bad = self.script("echo 'Interactive authentication required.' >&2; exit 1")
        events = self.run_job([[bad], ["/nonexistent/prog"]])
        self.assertIsNotNone(events["failed"])
        self.assertIn("polkit-gnome", events["failed"])

    def test_long_running_command_counts_as_success(self):
        slow = self.script("sleep 3")
        events = self.run_job([[slow]], grace=300)
        self.assertIsNone(events["failed"])


if __name__ == "__main__":
    unittest.main()
