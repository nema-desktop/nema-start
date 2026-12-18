# Changelog

## 1.2.1

- Ships its component file (`/etc/xdg/autostart/nema-start.desktop`), so the Nema session keeps it in
  memory and restarts it if it dies, without the session knowing about it.

## 1.2.0

First release as its own project (it was part of nema-desktop up to 1.1.0).

- **Power buttons rewritten**: each action tries several commands and shows a dialog
  with the reason when all fail (before, a failure was silent). Logout, restart and shut
  down ask for confirmation. Lock, suspend, restart and shut down work without the
  `nema-power` script.
- The list is a virtual tree view: opening is 3 to 5 times faster with 400 applications.
- Single instance by lock file; a frozen instance is replaced; stale files after a crash
  are cleaned up.
- Applications installed or removed while it runs appear without a restart.
- Opens on the monitor where the pointer is; the keyboard is grabbed, so typing always
  reaches the search box.
- Corrupt or unwritable state file no longer matters.
- `Super+Space` no longer closes it (that shortcut now switches the keyboard layout).
- `--reset-state`; errors go to `~/.cache/nema/start.log`.
- Tests: unit tests and an integration test on a virtual X server; CI workflow.
