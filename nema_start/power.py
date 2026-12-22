"""Power actions: which commands to try, in which order, and how to explain a failure.

No GTK here. The user interface runs the commands one by one until one of them
succeeds; if none does, it shows the reason from `explain()` instead of failing
silently.
"""
import os
import shutil

CONFIRM = {"logout", "reboot", "poweroff"}


def candidates(action, env=None):
    """Commands to try for an action, best first (not yet filtered by availability)."""
    env = os.environ if env is None else env
    uid = str(os.getuid())
    sid = env.get("XDG_SESSION_ID")
    table = {
        "lock": [["nema-power", "lock"], ["xdg-screensaver", "lock"],
                 ["nema-lock"], ["i3lock", "-c", "233448"], ["xsecurelock"], ["slock"],
                 ["xscreensaver-command", "-lock"], ["light-locker-command", "-l"],
                 ["dm-tool", "lock"], ["loginctl", "lock-session"]],
        "suspend": [["nema-power", "suspend"], ["systemctl", "suspend"],
                    ["loginctl", "suspend"]],
        # The session knows best how to end itself; the rest are generic fallbacks.
        "logout": ([["nema-session", "-y", "logout"], ["nema-launch", "--logout"], ["nema-power", "logout", "--yes"]]
                   + ([["loginctl", "terminate-session", sid]] if sid else [])
                   + [["pkill", "-TERM", "-u", uid, "-x", "icewm-session"]]),
        "reboot": [["systemctl", "reboot"], ["loginctl", "reboot"],
                   ["nema-power", "reboot", "--yes"]],
        "poweroff": [["systemctl", "poweroff"], ["loginctl", "poweroff"],
                     ["nema-power", "poweroff", "--yes"]],
    }
    return table[action]


def plan(action, env=None, which=shutil.which):
    """The commands of `candidates` whose program is installed."""
    return [cmd for cmd in candidates(action, env) if which(cmd[0])]


def needs_confirm(action):
    return action in CONFIRM


INSTALL_HINT = {
    "lock": "Install a screen locker, for example i3lock.",
    "suspend": "systemd (systemctl) is needed.",
    "logout": "nema-session or nema-launch is needed.",
    "reboot": "systemd (systemctl) is needed.",
    "poweroff": "systemd (systemctl) is needed.",
}


def missing_message(action):
    return "No command was found for this action. " + INSTALL_HINT[action]


def explain(action, errors):
    """A readable reason, from the stderr texts of the commands that failed."""
    text = " ".join(errors).strip()
    low = text.lower()
    if "authentication" in low or "polkit" in low or "not authorized" in low \
            or "access denied" in low or "permission denied" in low:
        reason = ("You are not allowed to do this from this session. Most often no "
                  "authentication agent is running: start polkit-gnome "
                  "(polkit-gnome-authentication-agent-1) and try again.")
    elif "no such file" in low or "not found" in low:
        reason = "A required program is missing."
    else:
        reason = "The command failed."
    detail = text.splitlines()[0][:160] if text else ""
    return reason + ("\n\n" + detail if detail else "")
