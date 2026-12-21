# Nema Start

The application menu of [Nema Desktop](https://github.com/nema-desktop). It is a small
GTK 3 program that works with any X11 window manager and any taskbar: the taskbar only has
to run `nema-start` when its start button is clicked (the Nema panel does).

## Features

- **Instant search** while you type: names, descriptions, keywords, executables. Arabic
  search ignores diacritics and alef variants; Arabic-Indic digits work in sums.
- **Favorites** (right-click an app), **recent apps**, and **categories**.
- **Calculator**: type `12*(3+4)` and press Enter to copy the result.
- **Command runner**: type any command and press Enter.
- **Power buttons**: lock, suspend, log out, restart, shut down (see below).
- Full keyboard use (type, Up/Down, PageUp/PageDown, Enter, Esc), closes when you click
  outside, opens on the monitor where the pointer is, follows installs and removals of
  applications without a restart.
- English and Arabic interface; right-to-left layout when the language is Arabic.

## Install

```bash
makepkg -si          # Arch / Helwan Linux
# or, anywhere:
sudo make install
```

Needs `python`, `python-gobject`, `gtk3` and `librsvg`.

## Use

```
nema-start             open it, or close it if it is already open
nema-start --show      open            nema-start --hide    close
nema-start --daemon    keep it in memory, hidden, so that it opens instantly
nema-start --quit      stop a running instance
nema-start --reset-state    forget favorites and recent apps
```

Bind `nema-start` to a key and to your taskbar's start button. In Nema Desktop it is on the
Nema button, `Alt+F1` and `Ctrl+Esc`.

## The power buttons

Each button tries several commands in turn and stops at the first that works. If none
works, a dialog says why instead of failing silently (for example, that no polkit
authentication agent is running).

| Button | Commands tried, in order |
| --- | --- |
| Lock | `nema-power lock`, `xdg-screensaver lock`, `i3lock`, `xsecurelock`, `slock`, `xscreensaver-command -lock`, `light-locker-command -l`, `dm-tool lock`, `loginctl lock-session` |
| Suspend | `systemctl suspend`, `loginctl suspend`, `nema-power suspend` |
| Log out | `nema-session -y logout`, `nema-launch --logout`, `nema-power logout`, `loginctl terminate-session`, `pkill icewm-session` |
| Restart | confirmation, then `systemctl reboot`, `loginctl reboot`, `nema-power reboot` |
| Shut down | confirmation, then `systemctl poweroff`, `loginctl poweroff`, `nema-power poweroff` |

Log out, restart and shut down ask for confirmation first.

## Files

| File | Content |
| --- | --- |
| `~/.local/state/nema/start.json` | favorites and recent apps (safe to delete) |
| `~/.cache/nema/start.log` | what went wrong, if anything (size-limited) |
| `$XDG_RUNTIME_DIR/nema-start-UID.{sock,lock,pid}` | control socket, single-instance lock |

## How it works

`bin/nema-start` is a tiny launcher. When an instance is already running it only sends a
command over a Unix socket and exits, without loading GTK. A new instance takes an
exclusive lock first, so simultaneous starts end with exactly one instance; a frozen
instance is detected (it does not answer) and replaced; a stale socket after a crash is
removed. The list is a virtual `GtkTreeView`, so hundreds of applications cost no more than
a few.

## Measured

On a virtual X server with 400 fake applications:

- opens in about 0.35 s when started on demand, and about 0.07 s when it is kept in memory
  (this includes starting the client);
- the resident process uses about 100 MB RSS, of which about 25 MB is private; the rest is
  the shared GTK libraries, so it is not a tiny program. It does not depend on the number
  of applications, and it does not grow over repeated use. If memory matters more than
  speed, do not run `--daemon`.

## Tests

```bash
make test
```

39 unit tests (search, calculator, Arabic, state file, control socket, power chains) and an
integration test with a real window on a virtual X server (open/close, search, launch,
Escape, click outside, installing an app while running, a frozen instance, a crash, six
simultaneous starts, a corrupt state file). The CI workflow runs both.

**Verified in the Nema session test, with real clicks:** lock (a real `i3lock` covers the
screen), log out (the real session ends), and the call made by suspend, restart and shut
down (`systemctl suspend|reboot|poweroff`, recorded by stand-in commands, because the test
machine cannot actually power off). Please repeat suspend, restart and shut down once on a
real virtual machine.

## License

GPL-3.0-or-later (add the full `COPYING` text before publishing).
